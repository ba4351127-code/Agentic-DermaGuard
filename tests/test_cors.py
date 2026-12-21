import pytest
from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)


@pytest.mark.parametrize(
    "origin",
    [
        "http://127.0.0.1:5500",
        "http://localhost:5500",
    ],
)
def test_allowed_origin(origin):
    response = client.options(
        "/predict",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


@pytest.mark.parametrize(
    "origin",
    [
        "http://localhost:5173",
        "https://untrusted.example",
    ],
)
def test_disallowed_origin(origin):
    response = client.options(
        "/predict",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_health_cors_header():
    origin = "http://127.0.0.1:5500"

    response = client.get(
        "/health",
        headers={"Origin": origin},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


def test_prediction_error_cors_header():
    origin = "http://127.0.0.1:5500"

    response = client.post(
        "/predict",
        headers={"Origin": origin},
    )

    assert response.status_code == 422
    assert response.headers["access-control-allow-origin"] == origin
