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
# Base.metadata.create_all in init_catalog). Each ALTER is guarded by a column check,
# so this is safe to run on every start and upgrades v1 or v2 straight to the target.
_V2_COLUMNS = ("detected_date_format", "date_format")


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
