"""Background job queue and progress tracking for 18-month bulk payroll runs (Task 16).

Uses Celery + Redis when Redis is reachable (production & Docker Compose stack with `redis` and `worker` services),
and seamlessly falls back to an in-process background worker thread + memory state when running in lightweight
unit tests or single-container environments without Redis.
"""
from __future__ import annotations

import calendar
from datetime import date, datetime, timezone
from decimal import Decimal
import json
import logging
import threading
import time
import uuid

from celery import Celery
import redis
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.errors import not_found
from app.models.payroll import PayrollRun

logger = logging.getLogger("ledgerforge.jobs")

settings = get_settings()
_DISABLED_REDIS_VALUES = {"", "disabled", "none", "false", "0", "off", "memory"}
_LOCAL_COMPOSE_REDIS_URL = "redis://redis:6379/0"


def is_redis_enabled(s=None) -> bool:
    """Return True if Redis should be used, or False when explicitly disabled or unconfigured in production."""
    cfg = s or get_settings()
    raw_url = (cfg.redis_url or "").strip()
    if raw_url.lower() in _DISABLED_REDIS_VALUES:
        return False
    # In production cloud environments where Redis was not configured and still points to the
    # local Docker Compose service hostname `redis`, skip futile connection attempts to `redis:6379`.
    if str(cfg.env).strip().lower() in ("production", "prod") and raw_url == _LOCAL_COMPOSE_REDIS_URL:
        return False
    return True


_broker_url = settings.redis_url if is_redis_enabled(settings) else "memory://"
celery_app = Celery(
    "ledgerforge",
    broker=_broker_url,
    backend=_broker_url,
)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
)

# Default 18-month historical range (2025-04 to 2026-09)
DEFAULT_18_MONTHS = [
    "2025-04", "2025-05", "2025-06", "2025-07", "2025-08", "2025-09",
    "2025-10", "2025-11", "2025-12", "2026-01", "2026-02", "2026-03",
    "2026-04", "2026-05", "2026-06", "2026-07", "2026-08", "2026-09",
]

_MEM_JOBS: dict[str, dict] = {}
_MEM_LOCK = threading.Lock()
_JOB_PREFIX = "ledgerforge:payroll_job:"
_LATEST_KEY = "ledgerforge:payroll_job:latest"


def get_redis_client() -> redis.Redis | None:
    """Return a connected Redis client if enabled and reachable within 0.4s, otherwise None."""
    cfg = get_settings()
    if not is_redis_enabled(cfg):
        return None
    try:
        client = redis.Redis.from_url(
            cfg.redis_url,
            decode_responses=True,
            socket_connect_timeout=0.4,
            socket_timeout=0.4,
        )
        client.ping()
        return client
    except Exception:
        return None


def check_queue_health() -> dict[str, str]:
    """Check Redis broker and Celery worker status for /api/v1/health."""
    r = get_redis_client()
    if r is None:
        return {"redis": "not_configured", "worker": "in_process_fallback"}
    worker_status = "ok"
    try:
        # Store heartbeat or inspect ping quickly
        inspector = celery_app.control.inspect(timeout=0.4)
        active = inspector.ping()
        if not active:
            worker_status = "standby"
    except Exception:
        worker_status = "standby"
    return {"redis": "ok", "worker": worker_status}


def _save_job(job_data: dict) -> None:
    job_id = job_data["job_id"]
    with _MEM_LOCK:
        _MEM_JOBS[job_id] = dict(job_data)
        _MEM_JOBS["latest"] = dict(job_data)
    r = get_redis_client()
    if r is not None:
        try:
            payload = json.dumps(job_data)
            r.set(f"{_JOB_PREFIX}{job_id}", payload, ex=86400)
            r.set(_LATEST_KEY, payload, ex=86400)
        except Exception as exc:
            logger.warning("Redis save failed for job %s: %s", job_id, exc)


def get_job(job_id: str) -> dict:
    """Retrieve job progress by job_id (or 'latest'). Raises 404 AppError if not found."""
    r = get_redis_client()
    if r is not None:
        try:
            key = _LATEST_KEY if job_id == "latest" else f"{_JOB_PREFIX}{job_id}"
            raw = r.get(key)
            if raw:
                return json.loads(raw)
        except Exception:
            pass
    with _MEM_LOCK:
        if job_id in _MEM_JOBS:
            return dict(_MEM_JOBS[job_id])
    raise not_found(f"Payroll job {job_id}")


def list_jobs(limit: int = 20) -> list[dict]:
    """List recent background payroll jobs."""
    jobs_by_id: dict[str, dict] = {}
    with _MEM_LOCK:
        for k, v in _MEM_JOBS.items():
            if k != "latest":
                jobs_by_id[k] = dict(v)
    r = get_redis_client()
    if r is not None:
        try:
            for key in r.keys(f"{_JOB_PREFIX}*"):
                if key == _LATEST_KEY:
                    continue
                raw = r.get(key)
                if raw:
                    data = json.loads(raw)
                    jobs_by_id[data["job_id"]] = data
        except Exception:
            pass
    items = sorted(jobs_by_id.values(), key=lambda x: x.get("created_at", ""), reverse=True)
    return items[:limit]


def execute_18_month_payroll_job(job_id: str, months: list[str] | None = None, requested_by: str = "U-0001") -> dict:
    """Run the 18-month payroll calculation across all requested months and update progress after each month."""
    from app.api.payroll import _process_run_items

    target_months = months or list(DEFAULT_18_MONTHS)
    total_months = len(target_months)
    started_at = datetime.now(timezone.utc).isoformat()
    t0 = time.time()

    try:
        state = get_job(job_id)
    except Exception:
        state = {
            "job_id": job_id,
            "job_type": "bulk_18_month_payroll",
            "created_at": started_at,
            "requested_by": requested_by,
        }

    state.update({
        "status": "RUNNING",
        "started_at": started_at,
        "total_months": total_months,
        "completed_months": 0,
        "percent_complete": 0.0,
        "current_month": target_months[0] if target_months else None,
        "employees_processed": 0,
        "total_gross": "0.00",
        "total_deductions": "0.00",
        "total_net": "0.00",
        "total_employer_cost": "0.00",
        "runs": [],
        "error": None,
    })
    _save_job(state)

    cum_employees = 0
    cum_gross = Decimal("0.00")
    cum_ded = Decimal("0.00")
    cum_net = Decimal("0.00")
    cum_cost = Decimal("0.00")
    run_summaries: list[dict] = []

    try:
        with SessionLocal() as db:
            for idx, month_str in enumerate(target_months, start=1):
                state["current_month"] = month_str
                _save_job(state)

                yr, mo = (int(x) for x in month_str.split("-")[:2])
                period_start = date(yr, mo, 1)
                period_end = date(yr, mo, calendar.monthrange(yr, mo)[1])
                run_id = f"PR-{yr:04d}-{mo:02d}"
                idem_key = f"payroll:{yr:04d}-{mo:02d}:ZNT"

                run = db.scalars(
                    select(PayrollRun).where(
                        (PayrollRun.run_id == run_id) | (PayrollRun.idempotency_key == idem_key)
                    )
                ).first()

                if run is None:
                    run = PayrollRun(
                        run_id=run_id,
                        period_start=period_start,
                        period_end=period_end,
                        status="DRAFT",
                        run_by=requested_by,
                        created_at=datetime.now(timezone.utc),
                        idempotency_key=idem_key,
                        calculation_version="payroll-engine-1.0",
                    )
                    db.add(run)
                    db.flush()

                # Always ensure payroll items and totals are populated for the run
                if run.employees_paid is None or run.total_gross is None or run.status in ("DRAFT", "PROCESSED"):
                    _process_run_items(db, run)
                    db.commit()
                else:
                    # Approved/Paid historical runs already have verified totals and 7,340 items;
                    # verify or recalculate if items missing
                    from sqlalchemy import func
                    from app.models.payroll import PayrollItem
                    item_cnt = db.scalar(
                        select(func.count(PayrollItem.payroll_item_id)).where(PayrollItem.run_id == run.run_id)
                    ) or 0
                    if item_cnt == 0:
                        _process_run_items(db, run)
                        db.commit()

                paid = int(run.employees_paid or 0)
                gross = Decimal(str(run.total_gross or "0.00"))
                ded = Decimal(str(run.total_deductions or "0.00"))
                net = Decimal(str(run.total_net or "0.00"))
                cost = Decimal(str(run.total_employer_cost or "0.00"))

                cum_employees += paid
                cum_gross += gross
                cum_ded += ded
                cum_net += net
                cum_cost += cost

                run_summaries.append({
                    "run_id": run.run_id,
                    "month": month_str,
                    "status": run.status,
                    "employees_paid": paid,
                    "total_gross": f"{gross:.2f}",
                    "total_deductions": f"{ded:.2f}",
                    "total_net": f"{net:.2f}",
                    "total_employer_cost": f"{cost:.2f}",
                    "journal_entry_id": run.journal_entry_id,
                })

                pct = round((idx / total_months) * 100.0, 2) if total_months else 100.0
                state.update({
                    "completed_months": idx,
                    "percent_complete": pct,
                    "employees_processed": cum_employees,
                    "total_gross": f"{cum_gross:.2f}",
                    "total_deductions": f"{cum_ded:.2f}",
                    "total_net": f"{cum_net:.2f}",
                    "total_employer_cost": f"{cum_cost:.2f}",
                    "runs": run_summaries,
                })
                _save_job(state)

        finished_at = datetime.now(timezone.utc).isoformat()
        state.update({
            "status": "COMPLETED",
            "current_month": None,
            "percent_complete": 100.0,
            "finished_at": finished_at,
            "duration_seconds": round(time.time() - t0, 2),
        })
        _save_job(state)
        return state

    except Exception as exc:
        logger.exception("Background 18-month payroll job %s failed", job_id)
        state.update({
            "status": "FAILED",
            "error": str(exc),
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "duration_seconds": round(time.time() - t0, 2),
        })
        _save_job(state)
        raise


@celery_app.task(name="ledgerforge.run_18_month_payroll")
def celery_run_18_month_payroll(job_id: str, months: list[str] | None = None, requested_by: str = "U-0001") -> dict:
    """Celery task wrapper for the 18-month bulk payroll run."""
    return execute_18_month_payroll_job(job_id=job_id, months=months, requested_by=requested_by)


def enqueue_18_month_payroll_job(
    months: list[str] | None = None,
    requested_by: str = "U-0001",
    sync: bool = False,
) -> dict:
    """Create a new background job record and dispatch it to Celery (if Redis worker is online) or a background thread."""
    target_months = months or list(DEFAULT_18_MONTHS)
    job_id = f"JOB-{uuid.uuid4().hex[:10].upper()}"
    now_iso = datetime.now(timezone.utc).isoformat()

    initial_state = {
        "job_id": job_id,
        "job_type": "bulk_18_month_payroll",
        "status": "QUEUED",
        "created_at": now_iso,
        "started_at": None,
        "finished_at": None,
        "requested_by": requested_by,
        "total_months": len(target_months),
        "completed_months": 0,
        "percent_complete": 0.0,
        "current_month": None,
        "employees_processed": 0,
        "total_gross": "0.00",
        "total_deductions": "0.00",
        "total_net": "0.00",
        "total_employer_cost": "0.00",
        "runs": [],
        "error": None,
        "progress_url": f"/api/v1/payroll/jobs/{job_id}",
    }
    _save_job(initial_state)

    if sync:
        return execute_18_month_payroll_job(job_id, target_months, requested_by)

    # Check if a live Celery worker is listening on Redis; if so, dispatch via Celery queue
    # (Skip remote Celery worker when running against the test database so the worker does not query a different DB)
    dispatched_to_celery = False
    is_test_db = "ledgerforge_test" in get_settings().database_url
    r = get_redis_client()
    if r is not None and not is_test_db:
        try:
            inspector = celery_app.control.inspect(timeout=0.35)
            if inspector.ping():
                celery_run_18_month_payroll.delay(job_id, target_months, requested_by)
                dispatched_to_celery = True
        except Exception:
            dispatched_to_celery = False

    if not dispatched_to_celery:
        thread = threading.Thread(
            target=execute_18_month_payroll_job,
            kwargs={"job_id": job_id, "months": target_months, "requested_by": requested_by},
            daemon=True,
        )
        thread.start()

    return initial_state
