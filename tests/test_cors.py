"""Tests for CORS middleware configuration on the FastAPI app."""

from fastapi.testclient import TestClient

from app.main import app


def test_cors_wildcard_origin_does_not_allow_credentials():
    client = TestClient(app)
    response = client.get("/", headers={"Origin": "https://evil.example"})

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "*"
    assert "access-control-allow-credentials" not in response.headers


def test_cors_preflight_allows_only_get():
    client = TestClient(app)
    get_preflight = client.options(
        "/",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert get_preflight.status_code == 200
    assert get_preflight.headers.get("access-control-allow-origin") == "*"
    assert "access-control-allow-credentials" not in get_preflight.headers

    delete_preflight = client.options(
        "/",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "DELETE",
        },
    )
    assert delete_preflight.status_code == 400
    assert "access-control-allow-credentials" not in delete_preflight.headers
