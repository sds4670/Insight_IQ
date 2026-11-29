import hashlib
import json
import uuid
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select

from . import embeddings, knowledge, ml, profiling, sqlcache, workflow
from .db import get_sessionmaker
from .metric_run import MetricRunError, run_metric
from .models import Column, Dataset, Metric, MlExperiment, Project, Revision
from .settings import settings
from .sql_validator import InvalidSQL, validate

router = APIRouter(prefix="/api")

MAX_BYTES = 60 * 1024 * 1024
MAX_ROWS = 1_000_000
CHUNK = 1024 * 1024


def _data_dir() -> Path:
    d = Path(settings.catalog_path).parent
    (d / "uploads").mkdir(parents=True, exist_ok=True)
    (d / "duckdb").mkdir(parents=True, exist_ok=True)
    return d


# ---------- projects ----------
class ProjectIn(BaseModel):
    name: str


@router.get("/projects")
def list_projects():
    Session = get_sessionmaker()
    with Session() as s:
        rows = s.execute(select(Project)).scalars().all()
        return [{"id": p.id, "name": p.name, "is_default": p.is_default} for p in rows]


@router.post("/projects")
def create_project(body: ProjectIn):
    Session = get_sessionmaker()
    with Session() as s:
        p = Project(name=body.name, is_default=False)
        s.add(p)
        s.commit()
        return {"id": p.id, "name": p.name, "is_default": p.is_default}


# ---------- datasets ----------
def _column_dict(c: Column) -> dict:
    return {
        "id": c.id,
        "name": c.name,
        "ordinal": c.ordinal,
        "sql_type": c.sql_type,
        "raw_type": c.raw_type,
        "missing_count": c.missing_count,
        "failed_count": c.failed_count,
        "description": c.description,
        "unit": c.unit,
        "currency": c.currency,
        "suggested_unit": c.suggested_unit,
        "suggested_currency": c.suggested_currency,
        "is_date_like": c.detected_date_format is not None,
        "detected_date_format": c.detected_date_format,
        "date_format": c.date_format,
        "confirmed": c.confirmed,
    }


@router.get("/datasets")
def list_datasets(project_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        rows = s.execute(
            select(Dataset).where(Dataset.project_id == project_id)
        ).scalars().all()
        return [
            {"id": d.id, "name": d.name, "row_count": d.row_count, "confirmed": d.confirmed}
            for d in rows
        ]


@router.get("/datasets/{dataset_id}")
def get_dataset(dataset_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        d = s.get(Dataset, dataset_id)
        if d is None:
            raise HTTPException(404, "Dataset not found.")
        cols = s.execute(
            select(Column).where(Column.dataset_id == dataset_id).order_by(Column.ordinal)
        ).scalars().all()
        return {
            "id": d.id,
            "project_id": d.project_id,
            "name": d.name,
            "row_count": d.row_count,
            "confirmed": d.confirmed,
            "columns": [_column_dict(c) for c in cols],
        }


@router.post("/datasets/upload")
async def upload(project_id: int = Form(...), file: UploadFile = File(...)):
    Session = get_sessionmaker()
    with Session() as s:
        if s.get(Project, project_id) is None:
            raise HTTPException(404, "Project not found.")

    data = _data_dir()
    token = uuid.uuid4().hex
    csv_path = data / "uploads" / f"{token}.csv"

    size = 0
    hasher = hashlib.sha256()
    with open(csv_path, "wb") as out:
        while True:
            chunk = await file.read(CHUNK)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_BYTES:
                out.close()
                csv_path.unlink(missing_ok=True)
                raise HTTPException(
                    413, "This file is larger than the 60 MB limit. Please upload a smaller file."
                )
            hasher.update(chunk)
            out.write(chunk)
    file_hash = hasher.hexdigest()

    try:
        read_path, _enc = profiling.ensure_utf8(str(csv_path))
        rows = profiling.count_rows(read_path)
    except Exception:
        csv_path.unlink(missing_ok=True)
        raise HTTPException(400, "This file could not be read as CSV. Please upload a valid CSV file.")
    if rows > MAX_ROWS:
        csv_path.unlink(missing_ok=True)
        raise HTTPException(
            413, "This file has more than 1,000,000 rows. Please upload a smaller file."
        )

    duckdb_path = str(data / "duckdb" / f"{token}.duckdb")
    total, prof = profiling.profile(read_path, duckdb_path)

    name = (file.filename or "dataset").rsplit("/", 1)[-1]
    unconfirmed = [
        {"name": p["name"], "sql_type": p["sql_type"], "unit": "none",
         "currency": None, "date_format": None, "confirmed": False}
        for p in prof
    ]
    with Session() as s:
        d = Dataset(project_id=project_id, name=name, duckdb_path=duckdb_path, row_count=total,
                    content_version=sqlcache.make_content_version(file_hash, unconfirmed))
        s.add(d)
        s.flush()
        for p in prof:
            s.add(
                Column(
                    dataset_id=d.id,
                    name=p["name"],
                    ordinal=p["ordinal"],
                    sql_type=p["sql_type"],
                    raw_type=p["raw_type"],
                    missing_count=p["missing_count"],
                    failed_count=p["failed_count"],
                    unit="none",
                    currency=None,
                    suggested_unit=p["suggested_unit"],
                    suggested_currency=p["suggested_currency"],
                    detected_date_format=p["suggested_date_format"],
                    date_format=None,
                    confirmed=False,
                )
            )
        s.commit()
        return get_dataset(d.id)


# ---------- confirm ----------
class ColumnConfirm(BaseModel):
    name: str
    sql_type: str
    unit: str = "none"
    currency: str | None = None
    description: str = ""
    date_format: str | None = None


class ConfirmIn(BaseModel):
    columns: list[ColumnConfirm]


def _rebuild_view(s, dataset_id: int, duckdb_path: str) -> None:
    cols = s.execute(select(Column).where(Column.dataset_id == dataset_id)).scalars().all()
    profiling.rebuild_typed_view(
        duckdb_path,
        [{"name": c.name, "sql_type": c.sql_type, "confirmed": c.confirmed,
          "date_format": c.date_format} for c in cols],
    )


def _rebuild_knowledge(s, dataset_id: int) -> None:
    """Rebuild this dataset's knowledge docs + FAISS index. Best-effort: if the
    embedding model is unavailable the docs are still written and retrieval
    degrades to an empty result."""
    d = s.get(Dataset, dataset_id)
    if d is None:
        return
    cols = s.execute(
        select(Column).where(Column.dataset_id == dataset_id).order_by(Column.ordinal)
    ).scalars().all()
    mets = s.execute(select(Metric).where(Metric.dataset_id == dataset_id)).scalars().all()
    docs = knowledge.build_docs(d, cols, mets)
    try:
        embeddings.build(dataset_id, docs)
    except Exception:
        pass


@router.post("/datasets/{dataset_id}/confirm")
def confirm(dataset_id: int, body: ConfirmIn):
    Session = get_sessionmaker()
    with Session() as s:
        d = s.get(Dataset, dataset_id)
        if d is None:
            raise HTTPException(404, "Dataset not found.")
        by_name = {c.name: c for c in
                   s.execute(select(Column).where(Column.dataset_id == dataset_id)).scalars().all()}
        for item in body.columns:
            c = by_name.get(item.name)
            if c is None:
                raise HTTPException(400, f"Unknown column: {item.name}")
            c.sql_type = item.sql_type
            c.unit = item.unit
            c.currency = item.currency
            c.description = item.description
            # Date columns: resolve the family to cast with. Ambiguous (d/m vs m/d)
            # has NO default: the owner must pick. Others default to the detection.
            if item.sql_type == "TIMESTAMP":
                if c.detected_date_format == "ambiguous" and item.date_format not in ("dmy", "mdy"):
                    raise HTTPException(
                        400,
                        f"The date format of '{c.name}' is ambiguous (day/month vs "
                        "month/day). Please choose dmy or mdy before confirming.",
                    )
                fmt = item.date_format or c.detected_date_format
                if fmt not in ("iso_datetime", "dmy", "mdy"):
                    raise HTTPException(
                        400, f"'{c.name}' needs a known date format (iso_datetime, dmy, or mdy)."
                    )
                c.date_format = fmt
            else:
                c.date_format = None
            c.confirmed = True
            c.failed_count = profiling.recompute_failed(
                d.duckdb_path, c.name, c.sql_type, c.date_format
            )
            s.add(Revision(column_id=c.id, description=c.description, unit=c.unit, currency=c.currency))
        # Content version now reflects the confirmed types/units/currency/date formats,
        # so changing any of them invalidates cached SQL for this dataset.
        d.content_version = sqlcache.make_content_version(
            sqlcache.file_hash_of(d.content_version),
            [{"name": c.name, "sql_type": c.sql_type, "unit": c.unit, "currency": c.currency,
              "date_format": c.date_format, "confirmed": c.confirmed} for c in by_name.values()],
        )
        d.confirmed = True
        _rebuild_view(s, dataset_id, d.duckdb_path)
        _rebuild_knowledge(s, dataset_id)
        s.commit()
        return get_dataset(dataset_id)


# ---------- catalog editor ----------
class ColumnEdit(BaseModel):
    description: str | None = None
    unit: str | None = None
    currency: str | None = None


@router.put("/columns/{column_id}")
def edit_column(column_id: int, body: ColumnEdit):
    Session = get_sessionmaker()
    with Session() as s:
        c = s.get(Column, column_id)
        if c is None:
            raise HTTPException(404, "Column not found.")
        # Archive the current description/unit as a revision before changing.
        s.add(Revision(column_id=c.id, description=c.description, unit=c.unit, currency=c.currency))
        if body.description is not None:
            c.description = body.description
        if body.unit is not None:
            c.unit = body.unit
        if body.currency is not None:
            c.currency = body.currency
        _rebuild_knowledge(s, c.dataset_id)
        s.commit()
        return _column_dict(c)


@router.get("/columns/{column_id}/revisions")
def list_revisions(column_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        rows = s.execute(
            select(Revision).where(Revision.column_id == column_id).order_by(Revision.id)
        ).scalars().all()
        return [
            {
                "id": r.id,
                "description": r.description,
                "unit": r.unit,
                "currency": r.currency,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]


# ---------- metrics ----------
class MetricIn(BaseModel):
    name: str
    description: str = ""
    sql: str
    currency: str | None = None


def _metric_dict(m: Metric) -> dict:
    return {
        "id": m.id,
        "dataset_id": m.dataset_id,
        "name": m.name,
        "description": m.description,
        "sql": m.sql,
        "currency": m.currency,
    }


def _validate_sql_or_400(sql: str) -> None:
    try:
        validate(sql)
    except InvalidSQL as e:
        raise HTTPException(400, str(e))


@router.get("/datasets/{dataset_id}/metrics")
def list_metrics(dataset_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        if s.get(Dataset, dataset_id) is None:
            raise HTTPException(404, "Dataset not found.")
        rows = s.execute(
            select(Metric).where(Metric.dataset_id == dataset_id).order_by(Metric.id)
        ).scalars().all()
        return [_metric_dict(m) for m in rows]


@router.post("/datasets/{dataset_id}/metrics")
def create_metric(dataset_id: int, body: MetricIn):
    Session = get_sessionmaker()
    with Session() as s:
        if s.get(Dataset, dataset_id) is None:
            raise HTTPException(404, "Dataset not found.")
        if not body.name.strip():
            raise HTTPException(400, "The metric needs a name.")
        _validate_sql_or_400(body.sql)
        m = Metric(
            dataset_id=dataset_id,
            name=body.name.strip(),
            description=body.description,
            sql=body.sql.strip(),
            currency=body.currency,
        )
        s.add(m)
        s.flush()
        _rebuild_knowledge(s, dataset_id)
        s.commit()
        return _metric_dict(m)


@router.get("/metrics/{metric_id}")
def get_metric(metric_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        m = s.get(Metric, metric_id)
        if m is None:
            raise HTTPException(404, "Metric not found.")
        return _metric_dict(m)


@router.put("/metrics/{metric_id}")
def update_metric(metric_id: int, body: MetricIn):
    Session = get_sessionmaker()
    with Session() as s:
        m = s.get(Metric, metric_id)
        if m is None:
            raise HTTPException(404, "Metric not found.")
        if not body.name.strip():
            raise HTTPException(400, "The metric needs a name.")
        _validate_sql_or_400(body.sql)
        m.name = body.name.strip()
        m.description = body.description
        m.sql = body.sql.strip()
        m.currency = body.currency
        _rebuild_knowledge(s, m.dataset_id)
        s.commit()
        return _metric_dict(m)


@router.delete("/metrics/{metric_id}")
def delete_metric(metric_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        m = s.get(Metric, metric_id)
        if m is None:
            raise HTTPException(404, "Metric not found.")
        dataset_id = m.dataset_id
        s.delete(m)
        s.flush()
        _rebuild_knowledge(s, dataset_id)
        s.commit()
        return {"deleted": metric_id}


@router.post("/metrics/{metric_id}/test-run")
def test_run_metric(metric_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        m = s.get(Metric, metric_id)
        if m is None:
            raise HTTPException(404, "Metric not found.")
        d = s.get(Dataset, m.dataset_id)
        sql, duckdb_path = m.sql, d.duckdb_path
    try:
        return run_metric(duckdb_path, sql)
    except InvalidSQL as e:
        raise HTTPException(400, str(e))
    except MetricRunError as e:
        raise HTTPException(400, str(e))


# ---------- retrieval ----------
class RetrieveIn(BaseModel):
    question: str
    k: int = 6


@router.post("/datasets/{dataset_id}/retrieve")
def retrieve(dataset_id: int, body: RetrieveIn):
    Session = get_sessionmaker()
    with Session() as s:
        if s.get(Dataset, dataset_id) is None:
            raise HTTPException(404, "Dataset not found.")
    k = max(1, min(body.k, 10))
    return embeddings.retrieve(dataset_id, body.question, k)


# ---------- ask ----------
class ThreadTurn(BaseModel):
    question: str = ""
    sql: str | None = None


class AskIn(BaseModel):
    dataset_id: int
    question: str
    thread: list[ThreadTurn] = []
    clarification_choice: str | None = None
    # Eval-only knobs; honoured only when settings.eval_mode is on, otherwise ignored.
    retrieval: bool = True
    use_cache: bool = True


@router.post("/ask")
def ask(body: AskIn):
    Session = get_sessionmaker()
    with Session() as s:
        d = s.get(Dataset, body.dataset_id)
        if d is None:
            raise HTTPException(404, "Dataset not found.")
        cols = s.execute(
            select(Column).where(Column.dataset_id == d.id).order_by(Column.ordinal)
        ).scalars().all()
        mets = s.execute(select(Metric).where(Metric.dataset_id == d.id)).scalars().all()
        columns = [
            {"name": c.name, "sql_type": c.sql_type, "raw_type": c.raw_type,
             "unit": c.unit, "currency": c.currency, "confirmed": c.confirmed,
             "missing_count": c.missing_count, "failed_count": c.failed_count,
             "description": c.description,
             "detected_date_format": c.detected_date_format, "date_format": c.date_format}
            for c in cols
        ]
        saved = [{"name": m.name, "sql": m.sql, "currency": m.currency} for m in mets]
        did, pid = d.id, d.project_id
        row_count, duckdb_path, content_version = d.row_count, d.duckdb_path, d.content_version
    thread = [t.model_dump() for t in body.thread]
    ev = settings.eval_mode
    retrieval = body.retrieval if ev else True
    bypass = (not body.use_cache) if ev else False
    return workflow.run_ask(
        did, body.question, columns, row_count, duckdb_path, saved,
        project_id=pid, content_version=content_version, thread=thread,
        clarification_choice=body.clarification_choice,
        retrieval=retrieval, bypass_cache=bypass, eval_fields=ev,
    )


# ---------- predictions (P5a) ----------
class PredictIn(BaseModel):
    task: str
    target: str
    features: list[str] | None = None


def _experiment_row(e: MlExperiment) -> dict:
    return {
        "id": e.id, "dataset_id": e.dataset_id, "task": e.task, "target": e.target,
        "features": json.loads(e.features or "[]"), "status": e.status,
        "verdict": e.verdict, "error": e.error, "created_at": e.created_at.isoformat(),
    }


@router.post("/datasets/{dataset_id}/predict")
def predict(dataset_id: int, body: PredictIn):
    if body.task not in ml.TASKS:
        raise HTTPException(400, "Task must be 'regression' or 'classification'.")
    Session = get_sessionmaker()
    with Session() as s:
        d = s.get(Dataset, dataset_id)
        if d is None:
            raise HTTPException(404, "Dataset not found.")
        cols = s.execute(
            select(Column).where(Column.dataset_id == d.id).order_by(Column.ordinal)
        ).scalars().all()
        by_name = {c.name: c for c in cols}
        if body.target not in by_name:
            raise HTTPException(400, f"Unknown target column: {body.target}")
        if body.features is not None:
            unknown = [f for f in body.features if f not in by_name]
            if unknown:
                raise HTTPException(400, f"Unknown feature column(s): {', '.join(unknown)}")
            if body.target in body.features:
                raise HTTPException(400, "The target column cannot also be a feature.")
        tcol = by_name[body.target]
        exp = MlExperiment(dataset_id=d.id, task=body.task, target=body.target,
                           features=json.dumps(body.features or []), status="running")
        s.add(exp)
        s.flush()
        exp_id = exp.id
        job = {
            "csv_path": ml.uploaded_csv(d.duckdb_path),
            "task": body.task, "target": body.target, "features": body.features,
            "unit": tcol.unit, "currency": tcol.currency,
            "experiment_dir": str(ml.exp_dir(exp_id)),
        }
        s.commit()
    ml.start(exp_id, job)
    return {"experiment_id": exp_id, "status": "running"}


@router.get("/datasets/{dataset_id}/experiments")
def list_experiments(dataset_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        rows = s.execute(
            select(MlExperiment).where(MlExperiment.dataset_id == dataset_id)
            .order_by(MlExperiment.id.desc())
        ).scalars().all()
        return [_experiment_row(e) for e in rows]


@router.get("/experiments/{experiment_id}")
def get_experiment(experiment_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        e = s.get(MlExperiment, experiment_id)
        if e is None:
            raise HTTPException(404, "Experiment not found.")
        row = _experiment_row(e)
    if row["status"] == "done":          # reopen reads the saved card -- no retraining
        row["result"] = ml.result_card(experiment_id)
    return row
