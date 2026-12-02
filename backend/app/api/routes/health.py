from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.cache import JsonCache, create_json_cache
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import AppError

router = APIRouter(tags=["health"])


def get_cache(settings: Settings = Depends(get_settings)) -> JsonCache | None:
    return create_json_cache(settings)


@router.get("/health")
def health(db: Session = Depends(get_db), cache: JsonCache | None = Depends(get_cache)) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise AppError(
            "The API is running but PostgreSQL is not reachable. "
            "Start the database with `docker compose up -d` and confirm DATABASE_URL.",
            code="database_unreachable",
            status_code=503,
        ) from exc

    return {
        "status": "ok",
        "api": "reachable",
        "database": "reachable",
        # The cache is optional (Decision 015), so its state never fails the check.
        "cache": _cache_state(cache),
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def _cache_state(cache: JsonCache | None) -> str:
    if cache is None:
        return "disabled"
    return "reachable" if cache.is_reachable() else "unreachable"
