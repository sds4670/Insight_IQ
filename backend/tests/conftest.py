import pytest
from fastapi.testclient import TestClient

from app import db, embeddings
from app.main import app
from app.settings import settings


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "embeddings: test loads the real local embedding model")


@pytest.fixture(autouse=True)
def _no_live_provider(monkeypatch):
    # The suite must be deterministic and never reach a real provider, regardless of
    # any developer .env. Tests that want a mock patch app.llm.plan directly.
    monkeypatch.setattr(settings, "llm_base_url", None)
    monkeypatch.setattr(settings, "llm_model", None)
    monkeypatch.setattr(settings, "llm_api_key", None)


@pytest.fixture(autouse=True)
def _default_no_embeddings(request, monkeypatch):
    # Loading sentence-transformers pulls in torch (~20s). Tests default to
    # no-embeddings so the suite stays fast; only tests marked `embeddings` load the
    # real model (and skip if it is not present locally).
    if request.node.get_closest_marker("embeddings"):
        if not embeddings.available():
            pytest.skip("local embedding model not present")
        return
    monkeypatch.setattr(embeddings, "available", lambda: False)


@pytest.fixture()
def client(tmp_path):
    settings.catalog_path = str(tmp_path / "catalog.db")
    db._makers.clear()
    with TestClient(app) as c:
        yield c


def default_project_id(client) -> int:
    projects = client.get("/api/projects").json()
    return next(p["id"] for p in projects if p["is_default"])


def upload_csv(client, project_id, name, text, encoding="utf-8"):
    files = {"file": (name, text.encode(encoding), "text/csv")}
    return client.post("/api/datasets/upload", data={"project_id": project_id}, files=files)
