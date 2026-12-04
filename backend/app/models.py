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
    # XLSX-1: sha256 of the uploaded source file (xlsx bytes, or the CSV bytes for a CSV
    # upload). content_version above is keyed on the produced CSV text.
    source_file_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    # C1: owner opt-in to let eligible short-text columns send their distinct value
    # NAMES (never rows/numbers) to the AI. Default OFF.
    share_category_values: Mapped[bool] = mapped_column(Boolean, default=False)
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
    # C1: per-column opt-in for sharing distinct value names. share_values is the owner's
    # tick (default ON, but OFF by default for personal-data-looking names). values_eligible
    # is computed from the data (set at confirm). category_values is the JSON list of the
    # sanitised distinct value names that would be shared (empty when ineligible).
    share_values: Mapped[bool] = mapped_column(Boolean, default=True)
    values_eligible: Mapped[bool] = mapped_column(Boolean, default=False)
    category_values: Mapped[str | None] = mapped_column(String, nullable=True)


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


class Chart(Base):
    """P4: a saved chart from an answer. No result rows are stored; reopen re-runs the
    guard and re-executes the SQL on current data. Project-scoped."""
    __tablename__ = "charts"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    dataset_id: Mapped[int] = mapped_column(ForeignKey("datasets.id"))
    title: Mapped[str] = mapped_column(String)
    question: Mapped[str] = mapped_column(String)
    sql: Mapped[str] = mapped_column(String)
    chart_spec: Mapped[str] = mapped_column(String, default="{}")   # JSON (type + labels)
    matched_metric: Mapped[str | None] = mapped_column(String, nullable=True)
    explanation: Mapped[str] = mapped_column(String, default="")
    currency: Mapped[str | None] = mapped_column(String, nullable=True)
    content_version: Mapped[str | None] = mapped_column(String, nullable=True)
    prompt_version: Mapped[str] = mapped_column(String, default="")
    workflow_version: Mapped[str] = mapped_column(String, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Dashboard(Base):
    """P4: one default dashboard per project (created on demand)."""
    __tablename__ = "dashboards"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    is_default: Mapped[bool] = mapped_column(Boolean, default=True)


class DashboardItem(Base):
    """P4: a pinned chart on a dashboard, ordered by position (pin order; no reordering)."""
    __tablename__ = "dashboard_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    dashboard_id: Mapped[int] = mapped_column(ForeignKey("dashboards.id"))
    chart_id: Mapped[int] = mapped_column(ForeignKey("charts.id"))
    position: Mapped[int] = mapped_column(Integer, default=0)


class Revision(Base):
    __tablename__ = "revisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    column_id: Mapped[int] = mapped_column(ForeignKey("columns.id"))
    description: Mapped[str] = mapped_column(String, default="")
    unit: Mapped[str] = mapped_column(String, default="none")
    currency: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
