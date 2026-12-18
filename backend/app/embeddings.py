"""Local embeddings + per-dataset FAISS index.

The model is loaded once from a local folder with Hugging Face forced offline:
no network is touched at runtime. Vectors are L2-normalized and stored in a FAISS
IndexFlatIP, so inner product == cosine similarity. If the model or its libraries
are unavailable, retrieval degrades to an empty result with a flag (never a crash).
"""

import json
import os
from pathlib import Path

from .settings import settings

# Force offline before any Hugging Face import does its first lookup.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

_MODEL = None
_LOAD_FAILED = False


def model_path() -> Path:
    return Path(settings.model_dir) / settings.model_name


def _data_dir() -> Path:
    return Path(settings.catalog_path).parent


def _index_dir(dataset_id: int) -> Path:
    d = _data_dir() / "retrieval" / str(dataset_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def available() -> bool:
    """True only if the local model folder is present and the libraries import. The
    folder check runs first (cheap, no import) so a deployment with no local model
    (e.g. a small free-tier host) never pays torch's ~150-300MB resident import cost
    just to find out retrieval is off -- the app already runs fully without it."""
    if not model_path().exists():
        return False
    try:
        import faiss  # noqa: F401
        import numpy  # noqa: F401
        import sentence_transformers  # noqa: F401
    except Exception:
        return False
    return True


def _load():
    global _MODEL, _LOAD_FAILED
    if _MODEL is not None:
        return _MODEL
    if _LOAD_FAILED:
        return None
    try:
        from sentence_transformers import SentenceTransformer

        _MODEL = SentenceTransformer(str(model_path()), device="cpu")
    except Exception:
        _LOAD_FAILED = True
        return None
    return _MODEL


def embed(texts: list[str]):
    """Normalized float32 embeddings for `texts`. Raises if model unavailable."""
    model = _load()
    if model is None:
        raise RuntimeError("embedding model unavailable")
    vecs = model.encode(
        list(texts), normalize_embeddings=True, convert_to_numpy=True
    )
    return vecs.astype("float32")


def build(dataset_id: int, docs: list[dict]) -> bool:
    """Persist docs and (if possible) their FAISS index. Returns True if indexed."""
    d = _index_dir(dataset_id)
    (d / "docs.json").write_text(json.dumps(docs), encoding="utf-8")
    if not available():
        (d / "index.faiss").unlink(missing_ok=True)
        return False
    import faiss

    vecs = embed([doc["text"] for doc in docs])
    index = faiss.IndexFlatIP(vecs.shape[1])
    index.add(vecs)
    faiss.write_index(index, str(d / "index.faiss"))
    return True


def _reason(doc: dict, question: str, score: float) -> str:
    import re

    qw = {w for w in re.findall(r"[a-z]+", question.lower()) if len(w) > 2}
    dw = set(re.findall(r"[a-z]+", (doc["title"] + " " + doc["text"]).lower()))
    shared = sorted(qw & dw)[:3]
    reason = f"cosine {score:.2f}; {doc['kind']} '{doc['title']}'"
    if shared:
        reason += f"; shared terms: {', '.join(shared)}"
    return reason


def retrieve(dataset_id: int, question: str, k: int = 6) -> dict:
    """Top-k docs by cosine similarity. Empty list + flag if embeddings are off."""
    if not available():
        return {"embeddings_available": False, "docs": []}
    d = _index_dir(dataset_id)
    idx_path, docs_path = d / "index.faiss", d / "docs.json"
    if not idx_path.exists() or not docs_path.exists():
        return {"embeddings_available": True, "docs": []}

    import faiss

    docs = json.loads(docs_path.read_text(encoding="utf-8"))
    if not docs:
        return {"embeddings_available": True, "docs": []}
    index = faiss.read_index(str(idx_path))
    k = max(1, min(k, 10, len(docs)))
    q = embed([question])
    scores, ids = index.search(q, k)
    out = []
    for score, i in zip(scores[0], ids[0]):
        if i < 0:
            continue
        doc = docs[int(i)]
        out.append({
            "kind": doc["kind"],
            "title": doc["title"],
            "text": doc["text"],
            "score": float(score),
            "reason": _reason(doc, question, float(score)),
        })
    return {"embeddings_available": True, "docs": out}
