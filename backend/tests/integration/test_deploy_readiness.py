import pytest
from fastapi.testclient import TestClient

from backend.api.main import create_app
from backend.config.settings import Settings
from backend.database.session import normalize_database_url


def test_postgres_url_normalization_and_health_endpoints(test_client):
    assert normalize_database_url("postgres://u:p@host:5432/db") == "postgresql+psycopg2://u:p@host:5432/db"
    assert normalize_database_url("postgresql://u:p@host:5432/db") == "postgresql+psycopg2://u:p@host:5432/db"
    assert normalize_database_url("sqlite:///./data/vigil.db") == "sqlite:///./data/vigil.db"

    client, _ = test_client
    for path in ("/health", "/api/v1/health"):
        res = client.get(path)
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "OK"
        assert body["database_connected"] is True


def test_cors_regex_allows_render_static_site_origin(monkeypatch):
    monkeypatch.setenv("VIGIL_CORS_ORIGIN_REGEX", r"https://.*\.onrender\.com")
    from backend.config.settings import get_settings

    get_settings.cache_clear()
    try:
        app = create_app()
        with TestClient(app) as client:
            res = client.options(
                "/api/v1/health",
                headers={
                    "Origin": "https://vigil-frontend.onrender.com",
                    "Access-Control-Request-Method": "GET",
                },
            )
            assert res.headers.get("access-control-allow-origin") == "https://vigil-frontend.onrender.com"
            assert res.headers.get("access-control-allow-credentials") == "true"
    finally:
        get_settings.cache_clear()

