import logging

from fastapi import APIRouter, FastAPI

from app.api import attendance, auth, billing, health, hr, ledger, payroll, payslips, salary
from app.core import errors
from app.core.config import get_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

settings = get_settings()
app = FastAPI(
    title="LedgerForge API",
    description="Core payroll, accounting and employee data engine (Zenith Nova Technologies, fictional).",
    version=settings.version,
    debug=False,
)
errors.register(app)

v1 = APIRouter(prefix="/api/v1")
v1.include_router(health.router)
v1.include_router(auth.router)
v1.include_router(hr.router)
v1.include_router(salary.router)
v1.include_router(attendance.router)
v1.include_router(payroll.router)
v1.include_router(payslips.router)
v1.include_router(ledger.router)
v1.include_router(billing.router)
app.include_router(v1)
