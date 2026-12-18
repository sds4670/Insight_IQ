import hashlib
import json
import re
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import charts as charts_mod
from . import autodash, datacheck, dataedit, embeddings, explain as explain_mod, fx, knowledge, llm, ml, pdf as pdf_mod, profiling, sqlcache, suggestions, timeseries, workflow, worker, xlsx
from . import sql_validator
from .sql_validator import is_valid
from .db import get_sessionmaker
from .metric_run import MetricRunError, run_metric
from .models import (Chart, Column, Dashboard, DashboardItem, Dataset, EditLog, Metric,
                     MlExperiment, Project, Revision)
from .prompts import PROMPT_VERSION
from .settings import settings
from .sql_validator import InvalidSQL, validate
from .workflow import WORKFLOW_VERSION

MAX_PINS = 20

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


def _project_dict(p: Project) -> dict:
    return {"id": p.id, "name": p.name, "is_default": p.is_default,
            "display_currency": p.display_currency}


@router.get("/projects")
def list_projects():
    Session = get_sessionmaker()
    with Session() as s:
        rows = s.execute(select(Project)).scalars().all()
        return [_project_dict(p) for p in rows]


@router.post("/projects")
def create_project(body: ProjectIn):
    Session = get_sessionmaker()
    with Session() as s:
        p = Project(name=body.name, is_default=False)
        s.add(p)
        s.commit()
        return _project_dict(p)


# CURRENCY-1: an optional, per-project display currency. Null means "show each value
# in its own confirmed currency" (today's behaviour). Conversion itself happens where
# each value is already formatted (answer.build / charts.render) -- this just stores
# the choice and reports it back.
class ProjectCurrencyIn(BaseModel):
    currency: str | None = None


@router.put("/projects/{project_id}/currency")
def set_project_currency(project_id: int, body: ProjectCurrencyIn):
    if body.currency is not None and body.currency not in fx.SUPPORTED:
        raise HTTPException(400, f"Unsupported currency. Choose one of: {', '.join(fx.SUPPORTED)}")
    Session = get_sessionmaker()
    with Session() as s:
        p = s.get(Project, project_id)
        if p is None:
            raise HTTPException(404, "Project not found")
        p.display_currency = body.currency
        s.commit()
        return _project_dict(p)


class CurrencyParseIn(BaseModel):
    text: str


_CURRENCY_WORDS = re.compile(
    r"\b(currency|dollars?|usd|pounds?|gbp|sterling|euros?|eur|yen|jpy)\b", re.I)


@router.post("/projects/{project_id}/currency/parse")
def parse_currency_request(project_id: int, body: CurrencyParseIn):
    """CURRENCY-1: does this free-text question ask to change the display currency? A
    cheap keyword check gates the LLM call (never spent on an ordinary question); with
    no LLM configured, or no match, this is just {"currency": null} -- the normal /ask
    flow is unaffected either way."""
    if not _CURRENCY_WORDS.search(body.text):
        return {"currency": None}
    return {"currency": llm.parse_currency(body.text, fx.SUPPORTED)}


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
        # C1 category-value sharing (names only).
        "share_values": c.share_values,
        "values_eligible": c.values_eligible,
        "category_values": json.loads(c.category_values) if c.category_values else [],
    }


@router.get("/datasets")
def list_datasets(project_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        rows = s.execute(
            select(Dataset).where(Dataset.project_id == project_id).order_by(Dataset.id.desc())
        ).scalars().all()
        out = []
        for d in rows:
            col_count = s.execute(
                select(Column).where(Column.dataset_id == d.id)
            ).scalars().all()
            out.append({
                "id": d.id, "name": d.name, "row_count": d.row_count, "confirmed": d.confirmed,
                "column_count": len(col_count), "created_at": d.created_at.isoformat(),
            })
        return out


@router.get("/datasets/{dataset_id}/preview")
def preview_dataset(dataset_id: int, limit: int = 10):
    """First rows of the typed view, read-only, for the Datasets page preview."""
    Session = get_sessionmaker()
    with Session() as s:
        d = s.get(Dataset, dataset_id)
        if d is None:
            raise HTTPException(404, "Dataset not found.")
        duckdb_path = d.duckdb_path
    n = max(1, min(limit, 50))
    res = workflow.worker.run_sql(duckdb_path, f"SELECT * FROM data LIMIT {n}")
    if "ok" not in res:
        return {"columns": [], "rows": []}
    return {"columns": res["ok"]["columns"], "rows": res["ok"]["rows"]}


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
            "share_category_values": d.share_category_values,
            "columns": [_column_dict(c) for c in cols],
            # DQ-1: the last cached check result, shown automatically on open (never recomputed here).
            "check_result": (
                {**json.loads(d.check_result), "cached": True}
                if d.check_result and d.check_version == d.content_version else None
            ),
            # DQ-2: whether a pristine copy exists (an edit has been applied at least once).
            "has_edits": bool(d.pristine_path),
        }


# ---------- data check (DQ-1; 0 provider calls) ----------
def _check_columns(cols: list[Column]) -> list[dict]:
    return [{"name": c.name, "sql_type": c.sql_type, "confirmed": c.confirmed,
             "failed_count": c.failed_count, "date_format": c.date_format} for c in cols]


@router.post("/datasets/{dataset_id}/check")
def check_dataset(dataset_id: int, force: bool = False):
    Session = get_sessionmaker()
    with Session() as s:
        d = s.get(Dataset, dataset_id)
        if d is None:
            raise HTTPException(404, "Dataset not found.")
        cols = s.execute(
            select(Column).where(Column.dataset_id == dataset_id).order_by(Column.ordinal)
        ).scalars().all()
        if not force and d.check_version == d.content_version and d.check_result:
            return {**json.loads(d.check_result), "cached": True}
        col_dicts = _check_columns(cols)
        duckdb_path, content_version, row_count = d.duckdb_path, d.content_version, d.row_count

    t0 = time.perf_counter()
    raw = datacheck.run_check(duckdb_path, col_dicts, row_count)
    findings = datacheck.build_findings(raw, col_dicts)
    seconds = round(time.perf_counter() - t0, 3)
    body = {
        "row_count": raw["row_count"], "column_count": len(col_dicts),
        "duplicate_rows": raw["duplicate_rows"], "extra_copies": raw["extra_copies"],
        "date_ranges": raw["date_ranges"],
        "findings": findings, "truncated": raw["truncated"], "seconds": seconds,
    }
    with Session() as s:
        d = s.get(Dataset, dataset_id)
        if d is not None:
            d.check_version = content_version
            d.check_result = json.dumps(body)
            s.commit()
    return {**body, "cached": False}


@router.get("/datasets/{dataset_id}/check/examples")
def check_examples(dataset_id: int, column: str, kind: str, limit: int = 20, offset: int = 0):
    Session = get_sessionmaker()
    with Session() as s:
        d = s.get(Dataset, dataset_id)
        if d is None:
            raise HTTPException(404, "Dataset not found.")
        col = s.execute(select(Column).where(Column.dataset_id == dataset_id,
                                             Column.name == column)).scalar_one_or_none()
        if col is None:
            raise HTTPException(400, f"Unknown column: {column}")
        duckdb_path, sql_type = d.duckdb_path, col.sql_type
    n = max(1, min(int(limit), 20))
    sql = datacheck.example_sql(kind, column, n, max(0, int(offset)), sql_type=sql_type)
    if sql is None:
        raise HTTPException(400, "No examples are available for this finding.")
    ok, _msg = is_valid(sql)
    if not ok:
        raise HTTPException(400, "This example query is not allowed.")
    res = worker.run_sql(duckdb_path, sql)
    if "ok" not in res:
        return {"rows": []}
    return {"rows": [{"row_number": r[0], "value": r[1]} for r in res["ok"]["rows"]]}


# ---------- dataset edit operations (DQ-2; 0 provider calls) ----------
class EditIn(BaseModel):
    op: str
    column: str | None = None
    new_name: str | None = None
    find: str | None = None
    replace_to: str | None = None
    case_sensitive: bool = True
    fill_value: str | None = None


def _column_snapshot(c: Column) -> dict:
    return {"name": c.name, "ordinal": c.ordinal, "sql_type": c.sql_type, "raw_type": c.raw_type,
            "missing_count": c.missing_count, "failed_count": c.failed_count,
            "description": c.description, "unit": c.unit, "currency": c.currency,
            "suggested_unit": c.suggested_unit, "suggested_currency": c.suggested_currency,
            "detected_date_format": c.detected_date_format, "date_format": c.date_format,
            "confirmed": c.confirmed, "share_values": c.share_values,
            "values_eligible": c.values_eligible, "category_values": c.category_values}


def _edit_validate(body: EditIn, cols: list[Column]) -> None:
    if body.op not in dataedit.OPS:
        raise HTTPException(400, f"Unknown operation: {body.op}")
    by_name = {c.name: c for c in cols}
    if body.op in ("rename", "drop", "trim", "delete_missing", "replace", "fill"):
        if not body.column or body.column not in by_name:
            raise HTTPException(400, f"Unknown column: {body.column}")
    if body.op == "rename":
        if not body.new_name or not body.new_name.strip():
            raise HTTPException(400, "Enter a new column name.")
        if body.new_name in by_name and body.new_name != body.column:
            raise HTTPException(400, f"A column named '{body.new_name}' already exists.")
    if body.op == "replace" and body.find is None:
        raise HTTPException(400, "Enter the exact value to find.")
    if body.op == "fill" and body.fill_value is None:
        raise HTTPException(400, "Enter a value to fill missing cells with.")


def _rename_blockers_or_400(column: str, new_name: str, mets: list[Metric], charts: list[Chart]):
    upd_m, upd_c, blockers = dataedit.plan_rename_references(
        column, new_name,
        [{"id": m.id, "name": m.name, "sql": m.sql} for m in mets],
        [{"id": c.id, "title": c.title, "sql": c.sql} for c in charts])
    if blockers:
        labels = ", ".join(f"{b['kind']} '{b['label']}'" for b in blockers)
        raise HTTPException(
            400, f"Renaming '{column}' would break: {labels}. Nothing was changed. "
                 "Update or remove them first.")
    return upd_m, upd_c


@router.post("/datasets/{dataset_id}/edit/preview")
def edit_preview(dataset_id: int, body: EditIn):
    Session = get_sessionmaker()
    with Session() as s:
        d = s.get(Dataset, dataset_id)
        if d is None:
            raise HTTPException(404, "Dataset not found.")
        cols = s.execute(select(Column).where(Column.dataset_id == dataset_id)).scalars().all()
        _edit_validate(body, cols)
        duckdb_path = d.duckdb_path
        all_col_names = [c.name for c in cols]
        if body.op == "rename":
            mets = s.execute(select(Metric).where(Metric.dataset_id == dataset_id)).scalars().all()
            charts = s.execute(select(Chart).where(Chart.dataset_id == dataset_id)).scalars().all()
            _rename_blockers_or_400(body.column, body.new_name, mets, charts)
    try:
        return dataedit.preview(
            duckdb_path, body.op, column=body.column, new_name=body.new_name, find=body.find,
            case_sensitive=body.case_sensitive, fill_value=body.fill_value,
            all_columns=all_col_names)
    except dataedit.EditError as e:
        code = 409 if "in use" in str(e).lower() else 400
        raise HTTPException(code, str(e))


@router.post("/datasets/{dataset_id}/edit/apply")
def edit_apply(dataset_id: int, body: EditIn):
    Session = get_sessionmaker()
    with Session() as s:
        d = s.get(Dataset, dataset_id)
        if d is None:
            raise HTTPException(404, "Dataset not found.")
        cols = s.execute(
            select(Column).where(Column.dataset_id == dataset_id).order_by(Column.ordinal)
        ).scalars().all()
        _edit_validate(body, cols)
        mets = s.execute(select(Metric).where(Metric.dataset_id == dataset_id)).scalars().all()
        charts = s.execute(select(Chart).where(Chart.dataset_id == dataset_id)).scalars().all()
        duckdb_path = d.duckdb_path
        all_col_names = [c.name for c in cols]

        rename_plan = None
        if body.op == "rename":
            rename_plan = _rename_blockers_or_400(body.column, body.new_name, mets, charts)
        drop_refs = None
        if body.op == "drop":
            drop_refs = dataedit.find_drop_references(
                body.column, [{"id": m.id, "sql": m.sql} for m in mets],
                [{"id": c.id, "sql": c.sql} for c in charts])

        # Pristine snapshot on the FIRST edit only -- captures the state before this edit.
        if not d.pristine_path:
            snap = {"content_version": d.content_version, "row_count": d.row_count,
                    "columns": [_column_snapshot(c) for c in cols],
                    "metrics": [{"id": m.id, "sql": m.sql, "stale": m.stale} for m in mets],
                    "charts": [{"id": c.id, "sql": c.sql, "stale": c.stale} for c in charts]}
            pristine_path = dataedit.snapshot_file_if_first_edit(duckdb_path, None)
            d.pristine_path = pristine_path
            d.pristine_meta = json.dumps(snap)

        try:
            if body.op == "rename":
                confirmed = [{"name": c.name, "sql_type": c.sql_type, "confirmed": c.confirmed,
                             "date_format": c.date_format} for c in cols]
                new_count = dataedit.apply_rename(duckdb_path, body.column, body.new_name, confirmed)
                affected = {"rows_affected": new_count, "columns_affected": 1}
            elif body.op == "drop":
                remaining = [{"name": c.name, "sql_type": c.sql_type, "confirmed": c.confirmed,
                             "date_format": c.date_format} for c in cols if c.name != body.column]
                new_count = dataedit.apply_drop(duckdb_path, body.column, remaining)
                affected = {"rows_affected": new_count, "columns_affected": 1}
            elif body.op == "trim":
                n = dataedit.apply_trim(duckdb_path, body.column)
                affected = {"rows_affected": n, "columns_affected": 1}
            elif body.op == "delete_duplicates":
                before, after = dataedit.apply_delete_duplicates(duckdb_path, all_col_names)
                affected = {"rows_affected": before - after, "columns_affected": 0}
                d.row_count = after
            elif body.op == "delete_missing":
                removed, after = dataedit.apply_delete_missing(duckdb_path, body.column)
                affected = {"rows_affected": removed, "columns_affected": 0}
                d.row_count = after
            elif body.op == "replace":
                n = dataedit.apply_replace(duckdb_path, body.column, body.find,
                                           body.replace_to or "", body.case_sensitive)
                affected = {"rows_affected": n, "columns_affected": 1}
            elif body.op == "fill":
                n = dataedit.apply_fill(duckdb_path, body.column, body.fill_value or "")
                affected = {"rows_affected": n, "columns_affected": 1}
            else:
                raise HTTPException(400, f"Unknown operation: {body.op}")
        except dataedit.EditError as e:
            code = 409 if "in use" in str(e).lower() else 400
            raise HTTPException(code, str(e))

        # ---- catalog side effects (only reached once the physical write succeeded) ----
        if body.op == "rename":
            by_id_m = {m.id: m for m in mets}
            by_id_c = {c.id: c for c in charts}
            for u in rename_plan[0]:
                by_id_m[u["id"]].sql = u["sql"]
            for u in rename_plan[1]:
                by_id_c[u["id"]].sql = u["sql"]
            for c in cols:
                if c.name == body.column:
                    c.name = body.new_name
        elif body.op == "drop":
            m_ids, c_ids = drop_refs
            by_id_m = {m.id: m for m in mets}
            by_id_c = {c.id: c for c in charts}
            for mid in m_ids:
                by_id_m[mid].stale = True
            for cid in c_ids:
                by_id_c[cid].stale = True
            dropped = next(c for c in cols if c.name == body.column)
            s.delete(dropped)

        d.edit_version += 1
        d.content_version = dataedit.bump_content_version(d.content_version, d.edit_version)
        s.add(EditLog(dataset_id=dataset_id, op=body.op, column_name=body.column,
                      affected_count=affected["rows_affected"]))
        s.flush()
        _rebuild_view(s, dataset_id, duckdb_path)
        _rebuild_knowledge(s, dataset_id)
        s.commit()
        detail = get_dataset(dataset_id)
    return {**affected, "dataset": detail}


@router.post("/datasets/{dataset_id}/edit/reset")
def edit_reset(dataset_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        d = s.get(Dataset, dataset_id)
        if d is None:
            raise HTTPException(404, "Dataset not found.")
        if not d.pristine_path:
            raise HTTPException(400, "No edits have been made yet, so there is nothing to reset.")
        duckdb_path, pristine_path, meta_json = d.duckdb_path, d.pristine_path, d.pristine_meta

    try:
        result = dataedit.reset_to_pristine(duckdb_path, pristine_path)
    except dataedit.EditError as e:
        code = 409 if "in use" in str(e).lower() else 400
        raise HTTPException(code, str(e))

    meta = json.loads(meta_json or "{}")
    with Session() as s:
        d = s.get(Dataset, dataset_id)
        d.row_count = result["row_count"]
        d.content_version = meta.get("content_version") or d.content_version
        d.edit_version = 0
        existing = {c.name: c for c in s.execute(
            select(Column).where(Column.dataset_id == dataset_id)).scalars().all()}
        snap_names = set()
        for cs in meta.get("columns", []):
            snap_names.add(cs["name"])
            c = existing.get(cs["name"])
            if c is None:
                c = Column(dataset_id=dataset_id, name=cs["name"])
                s.add(c)
            for k, v in cs.items():
                if k != "name":
                    setattr(c, k, v)
        for name, c in existing.items():
            if name not in snap_names:
                s.delete(c)
        # restore saved metrics / charts to their pre-edit SQL and staleness
        mets_by_id = {m.id: m for m in s.execute(
            select(Metric).where(Metric.dataset_id == dataset_id)).scalars().all()}
        for ms in meta.get("metrics", []):
            m = mets_by_id.get(ms["id"])
            if m is not None:
                m.sql, m.stale = ms["sql"], ms["stale"]
        charts_by_id = {c.id: c for c in s.execute(
            select(Chart).where(Chart.dataset_id == dataset_id)).scalars().all()}
        for cs in meta.get("charts", []):
            c = charts_by_id.get(cs["id"])
            if c is not None:
                c.sql, c.stale = cs["sql"], cs["stale"]
        s.add(EditLog(dataset_id=dataset_id, op="reset", column_name=None,
                      affected_count=result["row_count"]))
        s.flush()
        _rebuild_view(s, dataset_id, duckdb_path)
        _rebuild_knowledge(s, dataset_id)
        s.commit()
        return get_dataset(dataset_id)


@router.get("/datasets/{dataset_id}/edit/log")
def edit_log_list(dataset_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        if s.get(Dataset, dataset_id) is None:
            raise HTTPException(404, "Dataset not found.")
        rows = s.execute(
            select(EditLog).where(EditLog.dataset_id == dataset_id).order_by(EditLog.id.desc())
        ).scalars().all()
        return [{"id": r.id, "op": r.op, "column": r.column_name,
                "affected_count": r.affected_count, "created_at": r.created_at.isoformat()}
                for r in rows]


class _SheetChoice(Exception):
    def __init__(self, sheets):
        self.sheets = sheets


@router.post("/datasets/upload")
async def upload(project_id: int = Form(...), file: UploadFile = File(...),
                 sheet: str | None = Form(None)):
    Session = get_sessionmaker()
    with Session() as s:
        if s.get(Project, project_id) is None:
            raise HTTPException(404, "Project not found.")

    data = _data_dir()
    token = uuid.uuid4().hex
    csv_path = data / "uploads" / f"{token}.csv"
    name = (file.filename or "dataset").rsplit("/", 1)[-1]
    low = name.lower()
    if low.endswith((".xls", ".xlsm", ".xlsb")):
        raise HTTPException(400, "Only .xlsx Excel files are supported. Please re-save as .xlsx "
                                 "(not .xls, .xlsm, or .xlsb).")
    is_xlsx = low.endswith(".xlsx")
    src_path = data / "uploads" / (f"{token}.xlsx" if is_xlsx else f"{token}.csv")

    size = 0
    hasher = hashlib.sha256()
    with open(src_path, "wb") as out:
        while True:
            chunk = await file.read(CHUNK)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_BYTES:
                out.close()
                src_path.unlink(missing_ok=True)
                raise HTTPException(
                    413, "This file is larger than the 60 MB limit. Please upload a smaller file."
                )
            hasher.update(chunk)
            out.write(chunk)
    source_hash = hasher.hexdigest()

    import_summary = None
    if is_xlsx:
        try:
            xlsx.validate(str(src_path))
            sheets = xlsx.visible_nonempty_sheets(str(src_path))
            if not sheets:
                raise xlsx.XlsxError("This workbook has no visible, non-empty sheet.")
            chosen = sheet or (sheets[0]["name"] if len(sheets) == 1 else None)
            if chosen is None:
                raise _SheetChoice(sheets)
            if chosen not in {s["name"] for s in sheets}:
                raise xlsx.XlsxError("That sheet is not in this workbook.")
            summary = xlsx.sheet_to_csv(str(src_path), chosen, str(csv_path),
                                        max_rows=settings.xlsx_max_rows)
        except xlsx.XlsxError as e:
            csv_path.unlink(missing_ok=True)
            Path(str(csv_path) + ".2").unlink(missing_ok=True)
            raise HTTPException(400, str(e))
        except _SheetChoice as e:
            raise HTTPException(409, {"needs_sheet": True, "sheets": e.sheets})
        finally:
            src_path.unlink(missing_ok=True)          # the source .xlsx is never kept
        name = f"{name} - {chosen}"
        import_summary = xlsx.summary_line(summary)
        with open(csv_path, "rb") as fh:              # content_version keys on the produced CSV
            file_hash = hashlib.sha256(fh.read()).hexdigest()
    else:
        file_hash = source_hash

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

    unconfirmed = [
        {"name": p["name"], "sql_type": p["sql_type"], "unit": "none",
         "currency": None, "date_format": None, "confirmed": False}
        for p in prof
    ]
    with Session() as s:
        d = Dataset(project_id=project_id, name=name, duckdb_path=duckdb_path, row_count=total,
                    content_version=sqlcache.make_content_version(file_hash, unconfirmed),
                    source_file_hash=source_hash)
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
                    # C1: privacy default -- columns whose name looks personal start unticked.
                    share_values=not profiling.is_personal_name(p["name"]),
                )
            )
        s.commit()
        resp = get_dataset(d.id)
    if import_summary:
        resp["import_summary"] = import_summary
    return resp


# ---------- confirm ----------
class ColumnConfirm(BaseModel):
    name: str
    sql_type: str
    unit: str = "none"
    currency: str | None = None
    description: str = ""
    date_format: str | None = None
    # C1: per-column share tick. None = keep current value.
    share_values: bool | None = None


class ConfirmIn(BaseModel):
    columns: list[ColumnConfirm]
    # C1: dataset-level opt-in to category-value sharing. Default OFF.
    share_category_values: bool = False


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
    # DQ-2: a stale metric (its column was dropped) is excluded from the retrieval index too.
    docs = knowledge.build_docs(d, cols, [m for m in mets if not m.stale])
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
            if item.share_values is not None:
                c.share_values = item.share_values
            # C1: recompute eligibility + the exact value names from the (now confirmed)
            # type. Ineligible columns store no values and can never send any.
            eligible, values = profiling.category_values(d.duckdb_path, c.name, c.sql_type)
            c.values_eligible = eligible
            c.category_values = json.dumps(values) if eligible else None
            s.add(Revision(column_id=c.id, description=c.description, unit=c.unit, currency=c.currency))
        d.share_category_values = body.share_category_values
        # The exact value names that would actually be sent: eligible AND opted-in AND the
        # dataset setting ON. Folded into content_version so the cache invalidates on any
        # change to the setting, the ticks, or the values themselves.
        shared = {
            c.name: json.loads(c.category_values)
            for c in by_name.values()
            if d.share_category_values and c.share_values and c.values_eligible and c.category_values
        }
        # Content version now reflects the confirmed types/units/currency/date formats and
        # the category-sharing setting, so changing any of them invalidates cached SQL.
        d.content_version = sqlcache.make_content_version(
            sqlcache.file_hash_of(d.content_version),
            [{"name": c.name, "sql_type": c.sql_type, "unit": c.unit, "currency": c.currency,
              "date_format": c.date_format, "confirmed": c.confirmed} for c in by_name.values()],
        ) + ":" + sqlcache.category_hash(d.share_category_values, shared)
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
        "stale": m.stale,   # DQ-2: true once a column it references was dropped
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


@router.get("/datasets/{dataset_id}/suggestions")
def dataset_suggestions(dataset_id: int):
    """ASK-UX-1: deterministic suggested questions from the confirmed columns and saved
    metrics of this dataset. No provider calls."""
    Session = get_sessionmaker()
    with Session() as s:
        if s.get(Dataset, dataset_id) is None:
            raise HTTPException(404, "Dataset not found.")
        cols = s.execute(
            select(Column).where(Column.dataset_id == dataset_id).order_by(Column.ordinal)
        ).scalars().all()
        mets = s.execute(
            select(Metric).where(Metric.dataset_id == dataset_id).order_by(Metric.id)
        ).scalars().all()
        col_dicts = [
            {
                "name": c.name, "ordinal": c.ordinal, "sql_type": c.sql_type,
                "unit": c.unit, "currency": c.currency,
                "confirmed": c.confirmed, "date_format": c.date_format,
                "values_eligible": c.values_eligible,
                "category_values": json.loads(c.category_values) if c.category_values else [],
            }
            for c in cols
        ]
        met_dicts = [{"name": m.name, "sql": m.sql} for m in mets]
        return {"suggestions": suggestions.build(col_dicts, met_dicts)}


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
             "detected_date_format": c.detected_date_format, "date_format": c.date_format,
             # C1: value names only when eligible AND opted-in AND the dataset setting is ON.
             # Otherwise None, so build_user_message omits the section (payload == v3).
             "category_values": (
                 json.loads(c.category_values)
                 if (d.share_category_values and c.share_values and c.values_eligible
                     and c.category_values) else None
             )}
            for c in cols
        ]
        # DQ-2: a metric left stale by a column drop is excluded from the provider payload.
        saved = [{"name": m.name, "sql": m.sql, "currency": m.currency} for m in mets if not m.stale]
        # ASK-UX-2: eligible categories for "next questions" (same rule as suggestions.build),
        # read straight from the catalog flags/distinct counts -- not the sharing opt-in, and
        # never added to the provider payload.
        categories = [
            c.name for c in cols
            if suggestions._is_category({
                "name": c.name, "confirmed": c.confirmed, "values_eligible": c.values_eligible,
                "category_values": json.loads(c.category_values) if c.category_values else []})
        ]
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
        retrieval=retrieval, bypass_cache=bypass, eval_fields=ev, categories=categories,
    )


# ---------- predictions (P5a) ----------
class PredictIn(BaseModel):
    task: str
    target: str
    features: list[str] | None = None


def _experiment_row(e: MlExperiment, current_content_version: str | None = None) -> dict:
    return {
        "id": e.id, "dataset_id": e.dataset_id, "task": e.task, "target": e.target,
        "features": json.loads(e.features or "[]"), "status": e.status,
        "verdict": e.verdict, "error": e.error, "created_at": e.created_at.isoformat(),
        # DQ-3: the dataset content_version this experiment trained on, and whether the
        # dataset has since changed (an edit, reset, or re-confirm).
        "content_version": e.content_version,
        "stale_data": bool(current_content_version and e.content_version
                          and e.content_version != current_content_version),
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
        if not d.confirmed:
            # Confirming is what creates the typed `data` view the ML worker reads
            # (export_current_csv runs `SELECT * FROM data`); only a raw table exists
            # before that, so training would otherwise fail with a raw CatalogException.
            raise HTTPException(400, "Confirm this dataset's column types first.")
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
                           features=json.dumps(body.features or []), status="running",
                           content_version=d.content_version)
        s.add(exp)
        s.flush()
        exp_id = exp.id
        job = {
            # DQ-3: the current `data` view is exported fresh at run time, not a static
            # copy of the original upload -- see ml.export_current_csv / ml._run.
            "duckdb_path": d.duckdb_path,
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
        d = s.get(Dataset, dataset_id)
        rows = s.execute(
            select(MlExperiment).where(MlExperiment.dataset_id == dataset_id)
            .order_by(MlExperiment.id.desc())
        ).scalars().all()
        cv = d.content_version if d else None
        return [_experiment_row(e, cv) for e in rows]


@router.get("/experiments/{experiment_id}")
def get_experiment(experiment_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        e = s.get(MlExperiment, experiment_id)
        if e is None:
            raise HTTPException(404, "Experiment not found.")
        d = s.get(Dataset, e.dataset_id)
        row = _experiment_row(e, d.content_version if d else None)
        proj = s.get(Project, d.project_id) if d else None
        display_currency = proj.display_currency if proj else None
    if row["status"] == "done":          # reopen reads the saved card -- no retraining
        result = ml.result_card(experiment_id)
        # CURRENCY-1: the one money value this card carries is typical_miss (and the
        # baseline error it's compared against, same units) -- converted here, once,
        # using the currency already attached to the trained target column.
        tm = result.get("typical_miss") if result else None
        if tm and tm.get("currency") and display_currency:
            value, currency = fx.convert(tm["value"], tm["currency"], display_currency)
            base_err, _ = fx.convert(result["metrics"]["baseline_test_err"], tm["currency"], display_currency)
            test_err, _ = fx.convert(result["metrics"]["test_err"], tm["currency"], display_currency)
            tm["value"], tm["currency"] = value, currency
            result["metrics"]["baseline_test_err"] = base_err
            result["metrics"]["test_err"] = test_err
        row["result"] = result
    return row


# ---------- forecast + anomaly (EXT-1; 0 provider calls) ----------
class SeriesIn(BaseModel):
    date_column: str
    value_column: str
    aggregation: str = "sum"
    period: str = "month"


def _prepare_series(dataset_id: int, body: SeriesIn) -> tuple[dict, str]:
    """Validate inputs, run the guarded aggregation in the read-only worker, and return the
    prepared series. Raises HTTPException(400) with a plain message on any refusal."""
    if body.aggregation not in timeseries.AGGS or body.period not in timeseries.PERIODS:
        raise HTTPException(400, "Unsupported aggregation or period.")
    Session = get_sessionmaker()
    with Session() as s:
        d = s.get(Dataset, dataset_id)
        if d is None:
            raise HTTPException(404, "Dataset not found.")
        by_name = {c.name: c for c in s.execute(
            select(Column).where(Column.dataset_id == d.id)).scalars().all()}
        dc, vc = by_name.get(body.date_column), by_name.get(body.value_column)
        duckdb_path = d.duckdb_path
    if dc is None or vc is None:
        raise HTTPException(400, "Unknown date or value column.")
    if not (dc.confirmed and dc.sql_type == "TIMESTAMP" and dc.date_format):
        raise HTTPException(400, "The date column must be confirmed as a date before forecasting.")
    if not (vc.confirmed and vc.sql_type in ("BIGINT", "DOUBLE")):
        raise HTTPException(400, "The value column must be a confirmed number.")
    sql = timeseries.build_sql(body.date_column, body.value_column, body.aggregation, body.period)
    ok, msg = is_valid(sql)
    if not ok:
        raise HTTPException(400, "The aggregation query is not allowed.")
    res = worker.run_sql(duckdb_path, sql)
    if "ok" not in res:
        raise HTTPException(400, "The aggregation could not run on this data.")
    try:
        prepared = timeseries.prepare(res["ok"]["rows"], body.period)
    except timeseries.Refused as e:
        raise HTTPException(400, str(e))
    return prepared, duckdb_path


def _partial_note(prepared: dict) -> list[str]:
    return ["The last period was incomplete and was excluded."] if prepared["dropped_partial"] else []


@router.post("/datasets/{dataset_id}/forecast")
def forecast_metric(dataset_id: int, body: SeriesIn):
    prepared, _ = _prepare_series(dataset_id, body)
    try:
        timeseries.check_forecast(prepared, body.period)
    except timeseries.Refused as e:
        raise HTTPException(400, str(e))
    r = ml.run_series_job({
        "kind": "forecast", "values": prepared["values"], "poy": prepared["poy"],
        "future_poy": prepared["future_poy"],
        "seasonal_period": timeseries.seasonal_period(body.period)})
    imp = round(r["improvement"] * 100, 1)
    meaning = {"Yes": f"The model beats a simple seasonal guess by {imp}%, so the forecast is "
                      "likely useful.",
               "Weakly": f"The model beats a seasonal guess only modestly ({imp}%); treat the "
                         "forecast with caution.",
               "No": "The model does not beat a simple seasonal guess, so the forecast may not "
                     "be reliable."}[r["verdict"]]
    notes = _partial_note(prepared) + [
        f"The next 6 periods are a refit on all {len(prepared['values'])} periods; the verdict "
        f"and error come from a holdout test on the last {r['holdout']} periods.",
        f"The shaded range is an approximate 80% interval (±{r['interval']}).",
    ]
    return {**r, "periods": prepared["periods"], "values": prepared["values"],
            "future_periods": prepared["future_periods"], "dropped_partial": prepared["dropped_partial"],
            "sentence": meaning + " Forecasts assume the past pattern continues.", "notes": notes}


@router.post("/datasets/{dataset_id}/anomaly")
def anomaly_metric(dataset_id: int, body: SeriesIn):
    prepared, _ = _prepare_series(dataset_id, body)
    try:
        timeseries.check_anomaly(prepared)
    except timeseries.Refused as e:
        raise HTTPException(400, str(e))
    r = ml.run_series_job({"kind": "anomaly", "values": prepared["values"]})
    periods = prepared["periods"]
    table = [{"period": periods[f["index"]], "value": f["value"], "expected": f["expected"],
              "pct_deviation": f["pct_dev"]} for f in r["flags"]]
    sentence = (f"{len(table)} period(s) look unusual compared with nearby periods."
                if table else "No periods look unusual compared with nearby periods.")
    return {"periods": periods, "values": prepared["values"], "flagged_periods": [t["period"] for t in table],
            "table": table, "dropped_partial": prepared["dropped_partial"],
            "sentence": sentence, "notes": _partial_note(prepared)}


# ---------- charts (P4) ----------
class ChartSaveIn(BaseModel):
    dataset_id: int
    title: str
    question: str
    sql: str
    chart_spec: dict = {}
    matched_metric: str | None = None
    explanation: str = ""
    currency: str | None = None
    prompt_version: str = ""
    workflow_version: str = ""


class ChartRenameIn(BaseModel):
    title: str


def _chart_summary(ch: Chart) -> dict:
    return {"id": ch.id, "dataset_id": ch.dataset_id, "project_id": ch.project_id,
            "title": ch.title, "question": ch.question, "created_at": ch.created_at.isoformat(),
            "stale": ch.stale}   # DQ-2: true once a column it references was dropped


def _default_dashboard(s, project_id: int) -> Dashboard:
    d = s.execute(
        select(Dashboard).where(Dashboard.project_id == project_id, Dashboard.is_default)
    ).scalars().first()
    if d is None:
        d = Dashboard(project_id=project_id, is_default=True)
        s.add(d)
        s.flush()
    return d


# ---------- auto-dashboard (AUTO-DASH-1; 0 provider calls) ----------
def _autodash_columns(cols: list[Column]) -> list[dict]:
    return [{"name": c.name, "sql_type": c.sql_type, "unit": c.unit, "currency": c.currency,
            "confirmed": c.confirmed, "date_format": c.date_format, "ordinal": c.ordinal}
            for c in cols]


@router.post("/datasets/{dataset_id}/dashboard/propose")
def dashboard_propose(dataset_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        d = s.get(Dataset, dataset_id)
        if d is None:
            raise HTTPException(404, "Dataset not found.")
        cols = s.execute(
            select(Column).where(Column.dataset_id == dataset_id).order_by(Column.ordinal)
        ).scalars().all()
        mets = s.execute(select(Metric).where(Metric.dataset_id == dataset_id)).scalars().all()
        col_dicts, met_dicts, duckdb_path = (
            _autodash_columns(cols), [_metric_dict(m) for m in mets], d.duckdb_path)
        proj = s.get(Project, d.project_id)
        display_currency = proj.display_currency if proj else None
    t0 = time.perf_counter()
    result = autodash.propose(col_dicts, duckdb_path, met_dicts, display_currency=display_currency)
    seconds = round(time.perf_counter() - t0, 3)
    return {**result, "seconds": seconds}


class TileCreateIn(BaseModel):
    spec: dict
    title: str = ""


class DashboardCreateIn(BaseModel):
    tiles: list[TileCreateIn] = Field(default_factory=list, max_length=autodash.MAX_TILES)


@router.post("/datasets/{dataset_id}/dashboard/create")
def dashboard_create(dataset_id: int, body: DashboardCreateIn):
    Session = get_sessionmaker()
    created: list[int] = []
    with Session() as s:
        d = s.get(Dataset, dataset_id)
        if d is None:
            raise HTTPException(404, "Dataset not found.")
        cols = s.execute(
            select(Column).where(Column.dataset_id == dataset_id).order_by(Column.ordinal)
        ).scalars().all()
        mets = s.execute(select(Metric).where(Metric.dataset_id == dataset_id)).scalars().all()
        col_dicts, met_dicts, duckdb_path, project_id = (
            _autodash_columns(cols), [_metric_dict(m) for m in mets], d.duckdb_path, d.project_id)
        proj = s.get(Project, project_id)
        display_currency = proj.display_currency if proj else None
        dash = _default_dashboard(s, project_id)
        existing = s.execute(
            select(DashboardItem).where(DashboardItem.dashboard_id == dash.id)
        ).scalars().all()
        position = len(existing)
        # Never trust client-supplied sql/chart_spec/currency: re-derive everything from
        # `spec` against the CURRENT catalog. Only the title is taken as given (length-
        # capped); an invalid/stale/tampered spec is silently dropped. UI-3a: also dedupe
        # the batch itself (same measure+aggregation, or identical SQL) before the
        # MAX_PINS cap, keeping the first -- the same rule propose() applies.
        rebuilt_tiles = []
        for tile_in in body.tiles:
            rebuilt = autodash.build_tile(tile_in.spec, col_dicts, duckdb_path, met_dicts,
                                           display_currency=display_currency)
            if rebuilt is None:
                continue
            rebuilt_tiles.append({**rebuilt, "spec": tile_in.spec, "title_in": tile_in.title})
        for rebuilt in autodash.dedupe_tiles(rebuilt_tiles):
            if position >= MAX_PINS:
                break
            title = (rebuilt["title_in"] or rebuilt["title"]).strip()[:200] or rebuilt["title"]
            ch = Chart(
                project_id=project_id, dataset_id=dataset_id, title=title,
                question=rebuilt["question"], sql=rebuilt["sql"],
                chart_spec=charts_mod.spec_json(rebuilt["chart"]), matched_metric=None,
                explanation="", currency=rebuilt["currency"], content_version=d.content_version,
                prompt_version=PROMPT_VERSION, workflow_version=WORKFLOW_VERSION,
            )
            s.add(ch)
            s.flush()
            s.add(DashboardItem(dashboard_id=dash.id, chart_id=ch.id, position=position))
            position += 1
            created.append(ch.id)
        s.commit()
    return {"created_chart_ids": created}


class TileSpecIn(BaseModel):
    spec: dict


@router.post("/datasets/{dataset_id}/dashboard/explain")
def dashboard_tile_explain(dataset_id: int, body: TileSpecIn):
    """INTERACT-1: "What changed" for an unsaved propose() tile. The spec is re-derived
    against the CURRENT catalog exactly like create() does -- the client's spec only names
    a column/kind, it never carries SQL."""
    Session = get_sessionmaker()
    with Session() as s:
        d = s.get(Dataset, dataset_id)
        if d is None:
            raise HTTPException(404, "Dataset not found.")
        cols = s.execute(
            select(Column).where(Column.dataset_id == dataset_id).order_by(Column.ordinal)
        ).scalars().all()
        col_dicts, duckdb_path = _autodash_columns(cols), d.duckdb_path
    rebuilt = autodash.build_tile(body.spec, col_dicts, duckdb_path)
    if rebuilt is None:
        raise HTTPException(400, "This tile's spec is no longer valid.")
    t0 = time.perf_counter()
    res = worker.run_sql(duckdb_path, rebuilt["sql"])
    if "ok" not in res:
        raise HTTPException(400, "This tile's query could not run on the current data.")
    result = explain_mod.explain_from_sql(rebuilt["sql"], col_dicts, duckdb_path, res["ok"])
    seconds = round(time.perf_counter() - t0, 3)
    if result is None:
        raise HTTPException(
            400, "This tile has no change to show (not a date-series tile, or fewer than 3 complete periods).")
    return {**result, "seconds": seconds}


@router.post("/charts")
def save_chart(body: ChartSaveIn):
    Session = get_sessionmaker()
    with Session() as s:
        d = s.get(Dataset, body.dataset_id)
        if d is None:
            raise HTTPException(404, "Dataset not found.")
        if not body.title.strip():
            raise HTTPException(400, "The chart needs a title.")
        ch = Chart(
            project_id=d.project_id, dataset_id=d.id, title=body.title.strip(),
            question=body.question, sql=body.sql,
            chart_spec=charts_mod.spec_json(body.chart_spec),
            matched_metric=body.matched_metric, explanation=body.explanation,
            currency=body.currency, content_version=d.content_version,
            prompt_version=body.prompt_version or PROMPT_VERSION,
            workflow_version=body.workflow_version or WORKFLOW_VERSION,
        )
        s.add(ch)
        s.flush()
        s.commit()
        return _chart_summary(ch)


@router.get("/charts")
def list_charts(project_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        rows = s.execute(
            select(Chart).where(Chart.project_id == project_id).order_by(Chart.id.desc())
        ).scalars().all()
        return [_chart_summary(c) for c in rows]


def _render_chart(s, ch: Chart, sql_override: str | None = None) -> dict:
    d = s.get(Dataset, ch.dataset_id)
    cols = s.execute(
        select(Column).where(Column.dataset_id == ch.dataset_id).order_by(Column.ordinal)
    ).scalars().all()
    mets = s.execute(select(Metric).where(Metric.dataset_id == ch.dataset_id)).scalars().all()
    # CURRENCY-1: every chart render (reopen, dashboard, dashboard PDF) respects the
    # chart's own project's display currency the same way /ask does.
    proj = s.get(Project, ch.project_id)
    display_currency = proj.display_currency if proj else None
    return charts_mod.render(ch, d, cols, mets, sql_override=sql_override,
                             display_currency=display_currency)


@router.get("/charts/{chart_id}")
def open_chart(chart_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        ch = s.get(Chart, chart_id)
        if ch is None:
            raise HTTPException(404, "Chart not found.")
        r = _render_chart(s, ch)
        pinned = s.execute(
            select(DashboardItem).join(Dashboard, DashboardItem.dashboard_id == Dashboard.id)
            .where(Dashboard.project_id == ch.project_id, DashboardItem.chart_id == ch.id)
        ).scalars().first() is not None
        return {"id": ch.id, "dataset_id": ch.dataset_id, "pinned": pinned, **r}


@router.put("/charts/{chart_id}")
def rename_chart(chart_id: int, body: ChartRenameIn):
    Session = get_sessionmaker()
    with Session() as s:
        ch = s.get(Chart, chart_id)
        if ch is None:
            raise HTTPException(404, "Chart not found.")
        if not body.title.strip():
            raise HTTPException(400, "The chart needs a title.")
        ch.title = body.title.strip()
        s.commit()
        return _chart_summary(ch)


@router.delete("/charts/{chart_id}")
def delete_chart(chart_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        ch = s.get(Chart, chart_id)
        if ch is None:
            raise HTTPException(404, "Chart not found.")
        s.execute(DashboardItem.__table__.delete().where(DashboardItem.chart_id == chart_id))
        s.delete(ch)
        s.commit()
        return {"deleted": chart_id}


# ---------- dashboard (P4) ----------
class PinIn(BaseModel):
    project_id: int
    chart_id: int


def _dashboard_items(s, project_id: int) -> list[DashboardItem]:
    dash = _default_dashboard(s, project_id)
    return s.execute(
        select(DashboardItem).where(DashboardItem.dashboard_id == dash.id)
        .order_by(DashboardItem.position, DashboardItem.id)
    ).scalars().all()


@router.get("/projects/{project_id}/dashboard")
def get_dashboard(project_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        items = _dashboard_items(s, project_id)
        out = []
        for it in items:
            ch = s.get(Chart, it.chart_id)
            if ch is not None:
                # Reuses the same render() as "Open" on a saved chart -- one query per item,
                # the badge (if any) comes from that same result, never a second query.
                out.append({"item_id": it.id, "chart_id": ch.id, "dataset_id": ch.dataset_id,
                           "position": it.position, **_render_chart(s, ch)})
        return {"project_id": project_id, "items": out}


class DashboardFilterIn(BaseModel):
    filters: list[dict]


@router.post("/projects/{project_id}/dashboard/filter")
def filter_dashboard(project_id: int, body: DashboardFilterIn):
    """PowerBI-style cross-filter: re-render every pinned item, applying only the
    filters whose dataset_id matches that item's dataset and whose column is an
    actual confirmed column of it -- never trust a client-supplied column name. A
    filter that fails to apply (bad column, guard rejects it, query errors) falls back
    to that one item's normal unfiltered render rather than breaking the dashboard."""
    Session = get_sessionmaker()
    with Session() as s:
        items = _dashboard_items(s, project_id)
        out = []
        for it in items:
            ch = s.get(Chart, it.chart_id)
            if ch is None:
                continue
            cols = s.execute(
                select(Column).where(Column.dataset_id == ch.dataset_id)
            ).scalars().all()
            confirmed_names = {c.name for c in cols if c.confirmed}
            conds = [
                {"column": f["column"], "op": f.get("op", "eq"), "value": f["value"]}
                for f in body.filters
                if f.get("dataset_id") == ch.dataset_id and f.get("column") in confirmed_names
            ]
            sql_override = None
            if conds:
                try:
                    sql_override = sql_validator.apply_filters(ch.sql, conds)
                except Exception:
                    sql_override = None
            # FILTER-FIX: "filtered" tells the UI whether the active filters actually
            # applied to this item (so it can show "Not filtered" rather than silently
            # mixing filtered and unfiltered tiles) -- never claim filtered if any
            # targeting filter failed to apply, and never claim it if none targeted
            # this item's dataset to begin with.
            targeted = any(f.get("dataset_id") == ch.dataset_id for f in body.filters)
            filtered = targeted and sql_override is not None
            out.append({"item_id": it.id, "chart_id": ch.id, "dataset_id": ch.dataset_id,
                       "position": it.position, "filtered": filtered,
                       **_render_chart(s, ch, sql_override)})
        return {"project_id": project_id, "items": out}


@router.post("/dashboard/pin")
def pin_chart(body: PinIn):
    Session = get_sessionmaker()
    with Session() as s:
        ch = s.get(Chart, body.chart_id)
        if ch is None:
            raise HTTPException(404, "Chart not found.")
        if ch.project_id != body.project_id:
            raise HTTPException(400, "That chart belongs to a different project.")
        dash = _default_dashboard(s, body.project_id)
        existing = s.execute(
            select(DashboardItem).where(DashboardItem.dashboard_id == dash.id,
                                        DashboardItem.chart_id == ch.id)
        ).scalars().first()
        if existing is not None:
            return {"pinned": True, "chart_id": ch.id}
        items = s.execute(
            select(DashboardItem).where(DashboardItem.dashboard_id == dash.id)
        ).scalars().all()
        if len(items) >= MAX_PINS:
            raise HTTPException(
                400, f"This dashboard already has {MAX_PINS} pinned items. Unpin one first.")
        s.add(DashboardItem(dashboard_id=dash.id, chart_id=ch.id, position=len(items)))
        s.commit()
        return {"pinned": True, "chart_id": ch.id}


@router.post("/dashboard/items/{item_id}/explain")
def dashboard_item_explain(item_id: int):
    """INTERACT-1: "What changed" for a pinned tile. Re-runs the chart's OWN saved SQL
    (the same guard + worker path as reopening it) -- stale-pin behaviour is unchanged."""
    Session = get_sessionmaker()
    with Session() as s:
        it = s.get(DashboardItem, item_id)
        if it is None:
            raise HTTPException(404, "Dashboard item not found.")
        ch = s.get(Chart, it.chart_id)
        if ch is None:
            raise HTTPException(404, "Chart not found.")
        d = s.get(Dataset, ch.dataset_id)
        cols = s.execute(
            select(Column).where(Column.dataset_id == ch.dataset_id).order_by(Column.ordinal)
        ).scalars().all()
        col_dicts, duckdb_path, sql = _autodash_columns(cols), d.duckdb_path, ch.sql
    ok, msg = is_valid(sql)
    if not ok:
        raise HTTPException(400, msg)
    t0 = time.perf_counter()
    res = worker.run_sql(duckdb_path, sql)
    if "ok" not in res:
        raise HTTPException(400, "This chart's saved query could not run on the current data.")
    result = explain_mod.explain_from_sql(sql, col_dicts, duckdb_path, res["ok"])
    seconds = round(time.perf_counter() - t0, 3)
    if result is None:
        raise HTTPException(
            400, "This tile has no change to show (not a date-series tile, or fewer than 3 complete periods).")
    return {**result, "seconds": seconds}


@router.post("/dashboard/unpin")
def unpin_chart(body: PinIn):
    Session = get_sessionmaker()
    with Session() as s:
        dash = _default_dashboard(s, body.project_id)
        s.execute(DashboardItem.__table__.delete().where(
            DashboardItem.dashboard_id == dash.id, DashboardItem.chart_id == body.chart_id))
        s.commit()
        return {"pinned": False, "chart_id": body.chart_id}


def _pdf_response(items: list[dict], filename: str) -> Response:
    data = pdf_mod.build_pdf(items)
    return Response(content=data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/projects/{project_id}/dashboard/pdf")
def dashboard_pdf(project_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        items = _dashboard_items(s, project_id)
        rendered = []
        for it in items:
            ch = s.get(Chart, it.chart_id)
            if ch is not None:
                rendered.append(_render_chart(s, ch))
    if not rendered:
        raise HTTPException(400, "Pin at least one chart before exporting a PDF.")
    return _pdf_response(rendered, "dashboard.pdf")


@router.get("/charts/{chart_id}/pdf")
def chart_pdf(chart_id: int):
    Session = get_sessionmaker()
    with Session() as s:
        ch = s.get(Chart, chart_id)
        if ch is None:
            raise HTTPException(404, "Chart not found.")
        rendered = [_render_chart(s, ch)]
    return _pdf_response(rendered, "chart.pdf")
