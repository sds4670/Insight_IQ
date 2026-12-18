import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.settings import settings


def test_health_returns_status_version_schema():
    with TestClient(app) as client:
        resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["version"] == "0.1.0"
    assert body["schema_version"] == 11


def test_schema_version_row_is_v11_in_sqlite():
    # Independent check: read the catalog file directly, not via the app.
    with TestClient(app):
        pass
    db = Path(settings.catalog_path)
    assert db.exists()
    rows = sqlite3.connect(db).execute("SELECT version FROM schema_version").fetchall()
    assert rows == [(11,)]


def test_health_never_returns_llm_key():
    with TestClient(app) as client:
        body = client.get("/api/health").json()
    assert "llm_api_key" not in body
    assert "llm" not in str(body).lower()
