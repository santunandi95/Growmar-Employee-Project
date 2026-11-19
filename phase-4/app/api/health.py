from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.services.job_service import check_queue_health

router = APIRouter()


@router.get("/health", tags=["Health"], summary="Service health")
def health(db: Session = Depends(get_db)):
    s = get_settings()
    try:
        db.execute(text("SELECT 1"))
        database = "ok"
    except Exception:
        database = "error"
    q_health = check_queue_health()
    return {
        "status": "ok" if database == "ok" else "degraded",
        "service": s.service_name,
        "version": s.version,
        "checks": {
            "database": database,
            "redis": q_health["redis"],
            "worker": q_health["worker"],
        },
    }
