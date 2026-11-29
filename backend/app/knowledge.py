"""Build the per-dataset knowledge docs that feed retrieval.

One dataset doc, one per column, one per metric, plus UNCONFIRMED relationship
candidates (an `x_id` column that may be named by a sibling `x_name` column).
Rebuilt from scratch on any change. Hard caps: <= 256 docs, each <= 3000 chars.
"""

MAX_DOCS = 256
MAX_CHARS = 3000


def _clip(text: str) -> str:
    return text if len(text) <= MAX_CHARS else text[:MAX_CHARS]


def _id_base(name: str) -> str | None:
    """'CustomerID' / 'customer_id' -> 'customer'; None if not an id column."""
    low = name.lower()
    if low.endswith("id") and low not in ("id",):
        return low[:-2].rstrip("_") or None
    return None


def build_docs(dataset, columns, metrics) -> list[dict]:
    """Return a list of {kind, title, text} docs (deterministic order)."""
    docs: list[dict] = []

    docs.append({
        "kind": "dataset",
        "title": dataset.name,
        "text": _clip(
            f"Dataset: {dataset.name}\n"
            f"Rows: {dataset.row_count}\n"
            f"Description: {dataset.description or '(none)'}"
        ),
    })

    for c in sorted(columns, key=lambda c: c.ordinal):
        unit = c.unit + (f" ({c.currency})" if c.currency else "")
        docs.append({
            "kind": "column",
            "title": c.name,
            "text": _clip(
                f"Column: {c.name}\n"
                f"SQL type: {c.sql_type}\n"
                f"Raw type: {c.raw_type}\n"
                f"Missing values: {c.missing_count}\n"
                f"Failed conversions: {c.failed_count}\n"
                f"Unit: {unit}\n"
                f"Description: {c.description or '(none)'}"
            ),
        })

    for m in metrics:
        text = f"Metric: {m.name}\nDescription: {m.description or '(none)'}\nSQL: {m.sql}"
        if m.currency:
            text += f"\nCurrency: {m.currency}"
        docs.append({"kind": "metric", "title": m.name, "text": _clip(text)})

    by_lower = {c.name.lower(): c.name for c in columns}
    for c in columns:
        base = _id_base(c.name)
        if not base:
            continue
        for cand in (f"{base}name", f"{base}_name"):
            if cand in by_lower:
                name_col = by_lower[cand]
                docs.append({
                    "kind": "relationship",
                    "title": f"{c.name} ~ {name_col}",
                    "text": _clip(
                        f"Relationship candidate (UNCONFIRMED): the id column "
                        f"{c.name} may be named by {name_col}."
                    ),
                })
                break

    return docs[:MAX_DOCS]
