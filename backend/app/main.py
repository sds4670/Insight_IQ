from contextlib import asynccontextmanager

from fastapi import FastAPI

from sqlalchemy import select

from . import __version__, models  # noqa: F401  (register ORM tables on Base)
from .api import router
from .catalog import get_schema_version, init_catalog, migrate_catalog
from .db import get_sessionmaker
from .settings import settings


def _seed_default_project() -> None:
    Session = get_sessionmaker()
    with Session() as s:
        exists = s.execute(select(models.Project).where(models.Project.is_default)).scalars().first()
        if exists is None:
            s.add(models.Project(name="Default", is_default=True))
            s.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_catalog(settings.catalog_path, settings.schema_version)
    migrate_catalog(settings.catalog_path, settings.schema_version)
    _seed_default_project()
    yield


app = FastAPI(title="InsightIQ", version=__version__, lifespan=lifespan)
app.include_router(router)


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "version": __version__,
        "schema_version": get_schema_version(settings.catalog_path),
    }
