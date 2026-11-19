import logging

from fastapi import APIRouter, Depends, FastAPI
from sqlalchemy.orm import Session

from app.api import (
    attendance,
    auth,
    billing,
    challenge_and_docs,
    expenses,
    exports,
    health,
    hr,
    ledger,
    payroll,
    payslips,
    salary,
    tax,
    ui,
    users,
)
from app.core import errors
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import require_role
from app.services import ledger_service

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
v1.include_router(users.router)
v1.include_router(hr.router)
v1.include_router(salary.router)
v1.include_router(attendance.router)
v1.include_router(payroll.router)
v1.include_router(payslips.router)
v1.include_router(ledger.router)
v1.include_router(billing.router)
v1.include_router(expenses.router)
v1.include_router(tax.router)
v1.include_router(exports.router)
v1.include_router(challenge_and_docs.router)


@v1.get(
    "/reports/payroll-ledger-reconciliation",
    tags=["Reports"],
    summary="Check 2: Reconcile all 18 payroll runs against PAYROLL_RUN ledger entries",
    dependencies=[Depends(require_role("ADMIN"))],
)
def payroll_ledger_reconciliation(month: str | None = None, db: Session = Depends(get_db)):
    return ledger_service.reconcile_payroll_ledger(db, month=month)


app.include_router(v1)
app.include_router(ui.ui_router)
challenge_and_docs.install_openapi_examples(app)
