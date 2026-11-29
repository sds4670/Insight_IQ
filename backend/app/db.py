from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from .settings import settings

_makers: dict[str, sessionmaker] = {}


def get_sessionmaker() -> sessionmaker:
    """Session factory bound to the catalog path in settings (cached per path)."""
    path = settings.catalog_path
    if path not in _makers:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(f"sqlite:///{path}")
        _makers[path] = sessionmaker(bind=engine, expire_on_commit=False)
    return _makers[path]
