from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db

router = APIRouter()


@router.get("/health", tags=["Health"], summary="Service health")
def health(db: Session = Depends(get_db)):
    s = get_settings()
    try:
        db.execute(text("SELECT 1"))
        database = "ok"
    except Exception:
        database = "error"
    return {
        "status": "ok" if database == "ok" else "degraded",
        "service": s.service_name,
        "version": s.version,
        "checks": {"database": database, "redis": "not_configured", "worker": "not_configured"},
    }
