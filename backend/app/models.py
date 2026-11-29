from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .catalog import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)


class Dataset(Base):
    __tablename__ = "datasets"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    name: Mapped[str] = mapped_column(String)
    duckdb_path: Mapped[str] = mapped_column(String)
    row_count: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String, default="")
    # P3b: fingerprint of the data file + confirmed mappings; part of the SQL cache key.
    content_version: Mapped[str | None] = mapped_column(String, nullable=True)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Column(Base):
    __tablename__ = "columns"
    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("datasets.id"))
    name: Mapped[str] = mapped_column(String)
    ordinal: Mapped[int] = mapped_column(Integer)
    sql_type: Mapped[str] = mapped_column(String)
    raw_type: Mapped[str] = mapped_column(String, default="VARCHAR")
    missing_count: Mapped[int] = mapped_column(Integer, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, default=0)
    description: Mapped[str] = mapped_column(String, default="")
    unit: Mapped[str] = mapped_column(String, default="none")
    currency: Mapped[str | None] = mapped_column(String, nullable=True)
    suggested_unit: Mapped[str] = mapped_column(String, default="none")
    suggested_currency: Mapped[str | None] = mapped_column(String, nullable=True)
    # Date handling (P3a.1): detected family from profiling, and the owner-confirmed
    # family used to cast to TIMESTAMP. Both nullable; NULL means "not a date".
    detected_date_format: Mapped[str | None] = mapped_column(String, nullable=True)
    date_format: Mapped[str | None] = mapped_column(String, nullable=True)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)


class Metric(Base):
    __tablename__ = "metrics"
    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("datasets.id"))
    name: Mapped[str] = mapped_column(String)
    description: Mapped[str] = mapped_column(String, default="")
    sql: Mapped[str] = mapped_column(String)
    currency: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SqlCache(Base):
    """P3b: one guard-passed, successfully-executed SQL per composite key. Clarifications
    and failures are never stored. A hit re-runs the guard and re-executes on live data."""
    __tablename__ = "sql_cache"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String, unique=True, index=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("datasets.id"))
    sql: Mapped[str] = mapped_column(String)
    explanation: Mapped[str] = mapped_column(String, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class MlExperiment(Base):
    """P5a: one saved prediction run. The result card is persisted to result.json in the
    experiment dir, so it can be reopened without retraining."""
    __tablename__ = "ml_experiments"
    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("datasets.id"))
    task: Mapped[str] = mapped_column(String)
    target: Mapped[str] = mapped_column(String)
    features: Mapped[str] = mapped_column(String, default="[]")   # JSON list
    status: Mapped[str] = mapped_column(String, default="running")  # running|done|failed
    verdict: Mapped[str | None] = mapped_column(String, nullable=True)
    error: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Revision(Base):
    __tablename__ = "revisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    column_id: Mapped[int] = mapped_column(ForeignKey("columns.id"))
    description: Mapped[str] = mapped_column(String, default="")
    unit: Mapped[str] = mapped_column(String, default="none")
    currency: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
