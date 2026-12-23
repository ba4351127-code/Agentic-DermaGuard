import io
import json
import time
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader

from backend import pipeline
from backend.auth.supabase import SupabaseAuth
from backend.history.api import create_router
from backend.storage.private import PrivateStore

ROOT = "/api/v2/screenings"
A = {"Authorization": "Bearer session-a"}
B = {"Authorization": "Bearer session-b"}


@pytest.fixture
def env(tmp_path, monkeypatch):
    ids = {"Bearer session-a": str(uuid4()), "Bearer session-b": str(uuid4())}

    def provider(request):
        path = request.url.path
        if path.endswith("/user"):
            owner = ids.get(request.headers.get("authorization"))
            if owner:
                return httpx.Response(200, json={"id": owner, "role": "authenticated"})
            return httpx.Response(401, json={"detail": "provider-private"})
        if path.endswith("/signup"):
            return httpx.Response(200, json={"id": str(uuid4())})
        if path.endswith("/token"):
            return httpx.Response(
                200,
                json=dict(
                    access_token="session-a",
                    refresh_token="refresh",
                    expires_in=300,
                    token_type="bearer",
                ),
            )
        if path.endswith("/logout"):
            return httpx.Response(204)
        raise AssertionError(path)

    auth = SupabaseAuth(
        "https://project.example", "sb_publishable_test", httpx.MockTransport(provider)
    )
    store = PrivateStore(tmp_path / "history.db")

    def agent(stage, *args):
        if stage == "A0":
            return {"status": "VALID", "valid": True, "reason_code": "OK"}
        return {
            "quality_status": "FAIL",
            "issues": ["blur"],
            "reasons": ["Retake the image."],
        }

    monkeypatch.setattr(pipeline, "_run_module_agent", agent)
    stream = io.BytesIO()
    Image.new("L", (20, 18), 128).save(stream, format="PNG")
    data = stream.getvalue()
    visuals = {
        "segmentation_mask": lambda *args: (
            data,
            {
                "mask_reliable": True,
                "labels": [dict(id=0, name="background", color="#000000")],
            },
        ),
        "quality_overlay": lambda *args: (_ for _ in ()).throw(
            ValueError("provider-private")
        ),
    }
    measured = {
        "available": True,
        "reliability": "passed_checks",
        "method": "synthetic alignment",
        "overlap_iou": 0.8,
        "area_delta_fraction": 0.02,
    }
    app = FastAPI()
    app.include_router(
        create_router(
            auth, store, "synthetic-v1", visuals, lambda *args, **kwargs: measured
        )
    )
    with TestClient(app) as client:
        yield client, store, data, measured


def submit(env, headers=A, **form):
    client, _, data, _ = env
    response = client.post(
        ROOT,
        headers=headers,
        files={"image": ("test.png", data, "image/png")},
        data=form,
    )
    assert response.status_code == 202, response.text
    url = response.json()["result_url"]
    for _ in range(200):
        if client.get(url, headers=headers).json()["screening"]["status"] in {
            "completed",
            "failed",
        }:
            return url
        time.sleep(0.01)
    pytest.fail("Worker did not finish")


def test_auth_session(env):
    client = env[0]
    for headers in ({}, {"Authorization": "Bearer expired"}):
        response = client.get(ROOT, headers=headers)
        assert (
            response.status_code == 401
            and response.headers["cache-control"] == "no-store"
        )
        assert "provider-private" not in response.text
    creds = {"email": "person@example.test", "password": "synthetic"}
    base = "/api/v2/auth/"
    assert client.post(base + "register", json=creds).json() == {
        "confirmation_required": True
    }
    assert client.post(base + "login", json=creds).json()["access_token"] == "session-a"
    assert (
        client.post(base + "refresh", json={"refresh_token": "refresh"}).status_code
        == 200
    )
    assert client.post(base + "logout", headers=A).status_code == 204
    assert client.get(ROOT, headers=A).json()["items"] == []


def test_private_objects_and_deletion(env):
    client, store, data, _ = env
    url = submit(env, retain_images="true", owner=str(uuid4()))
    for suffix in (
        "",
        "/events",
        "/image",
        "/visuals",
        "/visuals/segmentation_mask",
        "/report.pdf",
    ):
        assert client.get(url + suffix, headers=B).status_code == 404
    assert client.delete(url, headers=B).status_code == 404
    assert not client.get(ROOT, headers=B).json()["items"]
    assert client.get(url + "/image", headers=A).content == data
    listing = client.get(url + "/visuals", headers=A).json()
    assert listing["capabilities"] == dict(
        segmentation_mask="available",
        gradcam_heatmap="unavailable",
        quality_overlay="failed",
    )
    assert client.get(listing["assets"][0]["url"], headers=A).content == data
    report = client.get(url + "/report.pdf", headers=A)
    assert (
        report.headers["cache-control"] == "no-store"
        and "attachment" in report.headers["content-disposition"]
    )
    pdf = PdfReader(io.BytesIO(report.content))
    words = " ".join(page.extract_text() for page in pdf.pages)
    assert all(
        word in words
        for word in (
            "RE_IMAGE",
            "Original image",
            "Measured lesion boundary",
            "Research prototype",
            "synthetic-v1",
        )
    )
    assert "Grad-CAM" not in words
    assert client.delete(url, headers=A).status_code == 204
    with store.transaction() as db:
        for table in ("assets", "screenings", "consents", "lesions", "events"):
            assert db.execute(f"select count(*) from {table}").fetchone()[0] == 0


@pytest.mark.parametrize("reject", [True, False])
def test_short_circuit_order_and_replay(env, monkeypatch, reject):
    if reject:
        monkeypatch.setattr(
            pipeline,
            "_run_module_agent",
            lambda *args: dict(status="INVALID", valid=False),
        )
    client = env[0]
    url = submit(env)
    assert client.get(url + "/image", headers=A).status_code == 404
    assert client.get(url + "/visuals", headers=A).json()["assets"] == []

    def read(headers):
        response = client.get(url + "/events", headers=headers)
        return [
            json.loads(line[6:])
            for line in response.text.splitlines()
            if line.startswith("data: ")
        ]

    events = read(A)
    assert all(e["screening_id"] == url.split("/")[-1] for e in events)
    assert [e["sequence"] for e in events] == list(range(1, len(events) + 1))
    assert read({**A, "Last-Event-ID": "3"}) == events[3:]
    assert events[-1]["type"] == "completed" and events[-1]["progress"] == 100
    done = [
        e["stage"]
        for e in events
        if e["status"] == "completed" and e["stage"].startswith("A")
    ]
    assert done == (["A0"] if reject else ["A0", "A1"])
    assert {e["stage"] for e in events if e["status"] == "skipped"} >= set(
        ("A2", "A3", "A4", "A5", "A6")
    )


def test_compare_and_pagination(env, monkeypatch):
    def full(stage, *args):
        return {
            "A0": dict(status="VALID", valid=True, reason_code="OK"),
            "A1": dict(quality_status="PASS", issues=[]),
            "A2": dict(
                predicted_class="nv", confidence=0.8, class_probabilities={"nv": 0.8}
            ),
            "A3": dict(
                suspicion_score=0.1,
                feature_evidence={"available": True},
                reliability_flags=[],
                conflict_flags=[],
            ),
        }[stage]

    monkeypatch.setattr(pipeline, "_run_module_agent", full)
    client, _, _, measured = env
    baseline = submit(env, retain_images=True)
    events = client.get(baseline + "/events", headers=A).text
    running = [
        json.loads(line[6:])
        for line in events.splitlines()
        if line.startswith("data: ")
    ]
    assert [e["stage"] for e in running if e["status"] == "running"] == [
        "A0",
        "A1",
        "A2",
        "A3",
        "A4",
        "A5",
        "A6",
        "visuals",
        "persistence",
    ]
    assert client.get(baseline, headers=A).json()[
        "result"
    ] == pipeline.pipeline.predict(
        env[2], "test", dict(image_id="test", age=None, sex=None, lesion_location=None)
    )
    lesion = client.get(baseline, headers=A).json()["screening"]["lesion_id"]
    current = submit(env, lesion_id=lesion, retain_images=True)
    foreign = submit(env, headers=B)
    other = submit(env)

    def compare(url, key):
        return client.post(
            url + "/compare",
            headers=A,
            json={"baseline_screening_id": key.split("/")[-1]},
        )

    assert (
        compare(current, foreign).status_code
        == compare(foreign, baseline).status_code
        == 404
    )
    assert (
        compare(other, baseline).status_code
        == compare(baseline, current).status_code
        == 409
    )
    assert compare(current, baseline).json()["comparison"]["lesion"]["available"]
    report = client.get(
        current + "/report.pdf",
        params={"baseline_screening_id": baseline.split("/")[-1]},
        headers=A,
    )
    assert "Registered historical comparison" in " ".join(
        page.extract_text() for page in PdfReader(io.BytesIO(report.content)).pages
    )
    measured["reliability"] = "unavailable"
    assert not compare(current, baseline).json()["comparison"]["lesion"]["available"]
    first = client.get(ROOT, params={"limit": 1, "lesion_id": lesion}, headers=A).json()
    second = client.get(
        ROOT,
        params={"limit": 1, "lesion_id": lesion, "cursor": first["next_cursor"]},
        headers=A,
    ).json()
    assert (
        second["items"][0]["screening_id"] == baseline.split("/")[-1]
        and second["next_cursor"] is None
    )
    absent = submit(env, lesion_id=lesion)
    assert not compare(absent, baseline).json()["comparison"]["lesion"]["available"]


def test_storage_rollback_and_safe_errors(env, monkeypatch):
    client, store, data, _ = env

    def fail(*args):
        raise OSError("secret/private-path")

    monkeypatch.setattr(store, "put", fail)
    response = client.post(
        ROOT,
        headers=A,
        files={"image": ("test.png", data, "image/png")},
        data={"retain_images": "true"},
    )
    assert response.status_code == 500 and "private-path" not in response.text
    with store.transaction() as db:
        for table in ("screenings", "consents", "assets", "profiles", "lesions"):
            assert not db.execute(f"select 1 from {table}").fetchall()


def test_worker_error_and_busy(env, monkeypatch):
    import threading

    entered, release = threading.Event(), threading.Event()

    def fail(*args):
        entered.set()
        release.wait(5)
        raise ValueError("private-secret")

    monkeypatch.setattr(pipeline, "_run_module_agent", fail)
    client, _, data, _ = env
    files = {"image": ("test.png", data, "image/png")}
    url = client.post(ROOT, headers=A, files=files).json()["result_url"]
    try:
        assert entered.wait(2)
        assert client.post(ROOT, headers=A, files=files).status_code == 429
        assert client.delete(url, headers=A).status_code == 409
    finally:
        release.set()
    stream = client.get(url + "/events", headers=A)
    assert '"type": "failed"' in stream.text and "private-secret" not in stream.text
    assert client.get(url, headers=A).json()["screening"]["status"] == "failed"
    assert client.get(url + "/report.pdf", headers=A).status_code == 409


@pytest.mark.parametrize(
    "files,status",
    [
        ({}, 422),
        ({"image": ("x.jpg", b"", "image/jpeg")}, 400),
        ({"image": ("x.txt", b"test", "text/plain")}, 415),
    ],
)
def test_invalid_upload(env, files, status):
    assert env[0].post(ROOT, headers=A, files=files).status_code == status
