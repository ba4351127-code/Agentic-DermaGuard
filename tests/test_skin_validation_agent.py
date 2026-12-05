"""Tests for A0 (SkinValidationAgent).

Run from the repository root:
    A0_MODEL_DIR=<folder with a0_config.json, a0_model.joblib, a0_backbone.pth>  python -m pytest tests/test_skin_validation_agent.py -v
Optional, for the real-image test:
    A0_SAMPLE_DIR=<folder with genuine dermoscopy images (.jpg/.png)>

If A0_MODEL_DIR is not set, data/a0 from the repo is used. It has no a0_backbone.pth, so torchvision downloads the
same stock ImageNet ResNet50 weights once (needs internet).
"""
import glob
import io
import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from backend.agents.skin_validation_agent import SkinValidationAgent

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = os.environ.get("A0_MODEL_DIR", str(ROOT / "data" / "a0"))
SAMPLE_DIR = os.environ.get("A0_SAMPLE_DIR")
KEYS = {"status", "valid", "score", "ood_ratio", "reason_code", "reason", "model_version"}
CODES = {"OK", "UNREADABLE", "TOO_SMALL", "DEGENERATE", "NOT_DERMOSCOPIC", "OUT_OF_DISTRIBUTION", "PROCESSING_ERROR"}
rng = np.random.RandomState(0)


def _noise(h=300, w=300):
    return rng.randint(0, 256, (h, w, 3), dtype=np.uint8)


def _jpeg_bytes(arr):
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, "JPEG")
    return buf.getvalue()


@pytest.fixture(scope="module")
def a0():
    return SkinValidationAgent(MODEL_DIR)


def _check_schema(r):
    assert set(r) == KEYS
    assert r["status"] in ("VALID", "INVALID", "ERROR")
    assert r["valid"] == (r["status"] == "VALID")
    assert r["reason_code"] in CODES
    assert (r["status"] == "VALID") == (r["reason_code"] == "OK")
    assert isinstance(r["reason"], str) and r["reason"]
    assert r["model_version"]
    for k in ("score", "ood_ratio"):
        assert r[k] is None or isinstance(r[k], float)


UNREADABLE = {
    "empty bytes": b"",
    "plain text": b"hello",
    "random bytes": np.random.RandomState(1).bytes(2000),
    "truncated jpeg": _jpeg_bytes(_noise())[:200],
    "None": None,
    "int": 123,
    "missing file": "/no/such/file.jpg",
    "object": object(),
}


@pytest.mark.parametrize("name", list(UNREADABLE))
def test_unreadable_input(a0, name):
    r = a0.validate(UNREADABLE[name])
    _check_schema(r)
    assert (r["status"], r["reason_code"]) == ("INVALID", "UNREADABLE")
    assert r["score"] is None and r["ood_ratio"] is None


@pytest.mark.parametrize("h,w", [(10, 10), (1, 1), (99, 300), (300, 99)])
def test_too_small(a0, h, w):
    r = a0.validate(Image.fromarray(_noise(h, w)))
    _check_schema(r)
    assert r["reason_code"] == "TOO_SMALL" and r["score"] is None
    assert "100 px" in r["reason"]


@pytest.mark.parametrize("value", [0, 255, 128])
def test_blank_image_is_degenerate(a0, value):
    r = a0.validate(Image.fromarray(np.full((300, 300, 3), value, np.uint8)))
    _check_schema(r)
    assert r["reason_code"] == "DEGENERATE" and r["score"] is None


def test_never_raises_and_schema_for_odd_inputs(a0):
    odd = [_noise(), _noise(300, 300)[:, :, 0], np.random.RandomState(2).randint(0, 255, (300, 300, 4), dtype=np.uint8),
           Image.fromarray(_noise(2000, 3000)), np.zeros((0, 0, 3), np.uint8)]
    for v in odd:
        _check_schema(a0.validate(v))


def test_random_noise_is_rejected(a0):
    r = a0.validate(Image.fromarray(_noise()))
    _check_schema(r)
    assert r["status"] == "INVALID" and r["reason_code"] in ("NOT_DERMOSCOPIC", "OUT_OF_DISTRIBUTION")


def test_input_types_give_the_same_result(a0, tmp_path):
    arr = _noise()
    p = tmp_path / "x.png"
    Image.fromarray(arr).save(p)
    results = [a0.validate(str(p)), a0.validate(p.read_bytes()), a0.validate(Image.open(p)), a0.validate(arr)]
    for r in results:
        _check_schema(r)
    assert len({(r["status"], r["reason_code"]) for r in results}) == 1
    scores = [r["score"] for r in results]
    assert max(scores) - min(scores) < 1e-3


def test_deterministic(a0):
    img = Image.fromarray(_noise())
    assert a0.validate(img)["score"] == a0.validate(img)["score"]


def test_internal_failure_returns_error_not_exception(a0, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("boom")
    monkeypatch.setattr(a0, "_embed", boom)
    r = a0.validate(Image.fromarray(_noise()))
    _check_schema(r)
    assert (r["status"], r["reason_code"], r["valid"]) == ("ERROR", "PROCESSING_ERROR", False)


@pytest.mark.skipif(not SAMPLE_DIR, reason="set A0_SAMPLE_DIR to a folder of genuine dermoscopy images")
def test_genuine_dermoscopy_images_are_accepted(a0):
    paths = sorted(p for p in glob.glob(os.path.join(SAMPLE_DIR, "**", "*"), recursive=True)
                   if p.lower().endswith((".jpg", ".jpeg", ".png")))
    assert len(paths) >= 10, "need at least 10 images"
    results = [(p, a0.validate(p)) for p in paths]
    for _, r in results:
        _check_schema(r)
        if r["status"] == "VALID":
            assert r["score"] >= a0.cfg["t_clf"] and r["ood_ratio"] <= 1.0
    rejected = [(os.path.basename(p), r["reason_code"], r["score"]) for p, r in results if r["status"] != "VALID"]
    print("rejected:", rejected)
    assert len(rejected) / len(results) <= 0.10, f"too many genuine images rejected: {rejected}"