from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.pipeline import (
    AgentProcessingError,
    AgentsNotReady,
    AgentContractError,
)

client = TestClient(app)


def send_image():
    return client.post(
        "/predict",
        files={
            "image": (
                "test.jpg",
                b"mock-image",
                "image/jpeg",
            )
        },
    )


def test_health():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.parametrize(
    "decision",
    ["INVALID_INPUT", "RE_IMAGE"],
)
def test_early_exit(decision):
    result = {
        "image_id": "test",
        "prediction": None,
        "decision": decision,
        "confidence": None,
        "class_probabilities": {},
        "agents": {},
        "rationale": ["Mock test"],
    }

    with patch(
        "backend.main.pipeline.predict",
        return_value=result,
    ):
        response = send_image()

    assert response.status_code == 200
    assert response.json()["decision"] == decision
    assert response.json()["prediction"] is None


@pytest.mark.parametrize(
    "error,status",
    [
        (AgentProcessingError("Mock failure"), 500),
        (AgentsNotReady("Mock unavailable"), 503),
        (AgentContractError("Mock contract error"), 502),
    ],
)
def test_processing_errors(error, status):
    with patch(
        "backend.main.pipeline.predict",
        side_effect=error,
    ):
        response = send_image()

    assert response.status_code == status
    assert response.json()["detail"]["code"] == "PROCESSING_ERROR"


def test_unavailable_agent_logs_cause_but_keeps_public_response_safe(caplog):
    cause = FileNotFoundError("private-model-dir/secret-checkpoint.pth")
    unavailable = AgentsNotReady("A2 required artifact is unavailable.", agent_id="A2")
    unavailable.__cause__ = cause
    with patch("backend.main.pipeline.predict", side_effect=unavailable):
        with caplog.at_level("ERROR", logger="backend.main"):
            response = send_image()

    assert response.status_code == 503
    assert response.json() == {
        "detail": {
            "code": "PROCESSING_ERROR",
            "message": "Required agent or model is unavailable.",
        }
    }
    assert "A2" in caplog.text
    assert "FileNotFoundError" in caplog.text
    assert "secret-checkpoint.pth" in caplog.text


def test_empty_image():
    response = client.post(
        "/predict",
        files={
            "image": ("empty.jpg", b"", "image/jpeg")
        },
    )

    assert response.status_code == 400


def test_unsupported_extension():
    response = client.post(
        "/predict",
        files={
            "image": ("test.txt", b"mock", "text/plain")
        },
    )

    assert response.status_code == 415


def test_missing_image():
    response = client.post("/predict")

    assert response.status_code == 422
