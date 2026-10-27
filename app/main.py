import logging

from fastapi import APIRouter, FastAPI

from app.api import health, hr, salary, attendance, payroll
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
v1.include_router(hr.router)
v1.include_router(salary.router)
v1.include_router(attendance.router)
v1.include_router(payroll.router)
app.include_router(v1)
