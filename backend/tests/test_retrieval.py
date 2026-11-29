import json
import socket
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import embeddings, knowledge
from conftest import default_project_id, upload_csv
from test_metrics import RETAIL, setup_dataset

FIX = json.loads((Path(__file__).parent / "fixtures/retrieval_questions.json").read_text())


def _col(i: int):
    return SimpleNamespace(
        name=f"col{i}", ordinal=i, sql_type="VARCHAR", raw_type="VARCHAR",
        missing_count=0, failed_count=0, unit="none", currency=None,
        description="x" * 5000,
    )


def test_doc_limits():
    ds = SimpleNamespace(name="big", row_count=10, description="")
    docs = knowledge.build_docs(ds, [_col(i) for i in range(400)], [])
    assert len(docs) <= 256
    assert all(len(d["text"]) <= 3000 for d in docs)


def test_relationship_candidate_unconfirmed():
    ds = SimpleNamespace(name="d", row_count=1, description="")
    cols = [
        SimpleNamespace(name="CustomerID", ordinal=0, sql_type="BIGINT", raw_type="VARCHAR",
                        missing_count=0, failed_count=0, unit="none", currency=None, description=""),
        SimpleNamespace(name="CustomerName", ordinal=1, sql_type="VARCHAR", raw_type="VARCHAR",
                        missing_count=0, failed_count=0, unit="none", currency=None, description=""),
    ]
    rels = [d for d in knowledge.build_docs(ds, cols, []) if d["kind"] == "relationship"]
    assert len(rels) == 1 and "UNCONFIRMED" in rels[0]["text"]


def test_unavailable_embeddings_returns_flag(monkeypatch):
    monkeypatch.setattr(embeddings, "available", lambda: False)
    out = embeddings.retrieve(123, "anything", 6)
    assert out == {"embeddings_available": False, "docs": []}


def test_retrieve_endpoint_unavailable(client, monkeypatch):
    did = setup_dataset(client)
    monkeypatch.setattr(embeddings, "available", lambda: False)
    r = client.post(f"/api/datasets/{did}/retrieve", json={"question": "sales", "k": 6})
    assert r.status_code == 200
    assert r.json() == {"embeddings_available": False, "docs": []}


@pytest.mark.embeddings
def test_real_model_offline_build_and_retrieve(client, monkeypatch):
    """The one marked test that loads the real embedding model: it builds the index,
    proves retrieval works with the network blocked, and hits the demo questions."""
    did = setup_dataset(client)  # confirm builds the FAISS index with the real model
    for m in FIX["metrics"].values():
        client.post(f"/api/datasets/{did}/metrics", json=m)

    # From here every outbound connection must fail; the local, offline model still works.
    def boom(*a, **k):
        raise AssertionError("network access attempted at runtime")

    monkeypatch.setattr(socket.socket, "connect", boom)
    monkeypatch.setattr(socket, "create_connection", boom)
    monkeypatch.setattr(socket, "getaddrinfo", boom)
    vecs = embeddings.embed(["net revenue"])
    assert vecs.shape[0] == 1 and vecs.shape[1] > 0

    hits = 0
    for item in FIX["questions"]:
        r = client.post(f"/api/datasets/{did}/retrieve",
                        json={"question": item["q"], "k": 6}).json()
        want = FIX["metrics"][item["expect"]]["name"]
        if want in [d["title"] for d in r["docs"] if d["kind"] == "metric"]:
            hits += 1
    assert hits >= 9  # honest floor; exact n/12 is reported by scripts/verify_p2.py
