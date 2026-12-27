"""Smoke tests for the FastAPI application health endpoint."""

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app, create_app


client = TestClient(app)


def test_health_check():
    response = client.get("/api/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert "service" in payload
    assert "version" in payload


def test_cors_origins_normalization():
    settings = Settings(
        _env_file=None,
        cors_origins=(
            'https://ecopulse-frontend-dmsk.onrender.com, '
            '"https://ecopulse-frontend-lilac.vercel.app/",\n'
            'https://ecopulse-frontend-lilac.vercel.app'
        ),
    )
    assert settings.cors_origins_list == [
        "https://ecopulse-frontend-dmsk.onrender.com",
        "https://ecopulse-frontend-lilac.vercel.app",
    ]


def test_login_cors_preflight_allows_configured_origin(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv(
        "CORS_ORIGINS",
        "https://ecopulse-frontend-dmsk.onrender.com,https://ecopulse-frontend-lilac.vercel.app/",
    )
    get_settings.cache_clear()
    try:
        test_client = TestClient(create_app())
        response = test_client.options(
            "/api/auth/login",
            headers={
                "Origin": "https://ecopulse-frontend-lilac.vercel.app",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,authorization",
            },
        )
        assert response.status_code == 200
        assert (
            response.headers.get("access-control-allow-origin")
            == "https://ecopulse-frontend-lilac.vercel.app"
        )
        assert response.headers.get("access-control-allow-credentials") == "true"

        blocked = test_client.options(
            "/api/auth/login",
            headers={
                "Origin": "https://unauthorized.example.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert blocked.status_code == 400
        assert "access-control-allow-origin" not in blocked.headers
    finally:
        get_settings.cache_clear()
