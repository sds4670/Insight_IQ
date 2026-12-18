from pathlib import Path

from sqlalchemy import Integer, create_engine, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


class Base(DeclarativeBase):
    pass


class SchemaVersion(Base):
    __tablename__ = "schema_version"

    version: Mapped[int] = mapped_column(Integer, primary_key=True)


def init_catalog(catalog_path: str, schema_version: int) -> None:
    """Create the SQLite catalog on start with a one-row schema_version table."""
    path = Path(catalog_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        existing = session.execute(select(SchemaVersion)).scalars().first()
        if existing is None:
            session.add(SchemaVersion(version=schema_version))
            session.commit()
    engine.dispose()


# Additive, idempotent in-place upgrades (no data loss). v2 added date columns to
# `columns`; v3 added `datasets.content_version` (the `sql_cache` table is created by
# Base.metadata.create_all in init_catalog); v5 added the C1 category-sharing columns;
# v6 added the charts / dashboards / dashboard_items tables (also created by create_all,
# so the only v6 migration step is the version bump). Each ALTER is guarded by a column
# check, so this is safe to run on every start and upgrades any older version to the target.
_V2_COLUMNS = ("detected_date_format", "date_format")
# C1 (v5): each is (table, column, "TYPE [DEFAULT ...]"). Added only when absent.
_V5_COLUMNS = (
    ("columns", "share_values", "BOOLEAN DEFAULT 1"),
    ("columns", "values_eligible", "BOOLEAN DEFAULT 0"),
    ("columns", "category_values", "VARCHAR"),
    ("datasets", "share_category_values", "BOOLEAN DEFAULT 0"),
)
# XLSX-1 (v7): source file hash (xlsx bytes) kept alongside the produced-CSV content_version.
_V7_COLUMNS = (("datasets", "source_file_hash", "VARCHAR"),)
# DQ-1 (v8): cached data-check result, keyed by the content_version it was computed for.
_V8_COLUMNS = (
    ("datasets", "check_version", "VARCHAR"),
    ("datasets", "check_result", "VARCHAR"),
)
# DQ-2 (v9): edit operations (the edit_log table is new and created by create_all).
_V9_COLUMNS = (
    ("datasets", "edit_version", "INTEGER DEFAULT 0"),
    ("datasets", "pristine_path", "VARCHAR"),
    ("datasets", "pristine_meta", "VARCHAR"),
    ("metrics", "stale", "BOOLEAN DEFAULT 0"),
    ("charts", "stale", "BOOLEAN DEFAULT 0"),
)
# DQ-3 (v10): the dataset content_version an experiment trained on.
_V10_COLUMNS = (("ml_experiments", "content_version", "VARCHAR"),)
# CURRENCY-1 (v11): optional per-project display currency.
_V11_COLUMNS = (("projects", "display_currency", "VARCHAR"),)


def _table_columns(conn, table: str) -> set[str]:
    return {row[1] for row in conn.execute(text(f"PRAGMA table_info({table})"))}


def migrate_catalog(catalog_path: str, target_version: int) -> None:
    engine = create_engine(f"sqlite:///{Path(catalog_path)}")
    try:
        with engine.begin() as conn:
            current = conn.execute(text("SELECT version FROM schema_version LIMIT 1")).scalar()
            if current is None or current >= target_version:
                return
            cols = _table_columns(conn, "columns")
            if cols:
                for name in _V2_COLUMNS:
                    if name not in cols:
                        conn.execute(text(f"ALTER TABLE columns ADD COLUMN {name} VARCHAR"))
            datasets = _table_columns(conn, "datasets")
            if datasets and "content_version" not in datasets:
                conn.execute(text("ALTER TABLE datasets ADD COLUMN content_version VARCHAR"))
            for table, name, decl in (*_V5_COLUMNS, *_V7_COLUMNS, *_V8_COLUMNS, *_V9_COLUMNS, *_V10_COLUMNS, *_V11_COLUMNS):
                existing = _table_columns(conn, table)
                if existing and name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {decl}"))
            conn.execute(text("UPDATE schema_version SET version = :v"), {"v": target_version})
    finally:
        engine.dispose()


def get_schema_version(catalog_path: str) -> int:
    engine = create_engine(f"sqlite:///{Path(catalog_path)}")
    try:
        with Session(engine) as session:
            row = session.execute(select(SchemaVersion)).scalars().first()
            return row.version if row else 0
    finally:
        engine.dispose()
