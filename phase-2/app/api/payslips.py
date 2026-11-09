"""Payslip endpoints (Task 8). The owner, HR or an admin may fetch a payslip; everyone else is refused."""
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import invalid
from app.core.security import CurrentUser, get_current_user, require_hr, require_owner_or_hr
from app.models.hr import Employee
from app.services import payslip_service as svc

router = APIRouter(prefix="/payslips", tags=["Payslips"])


class BatchIn(BaseModel):
    run_id: str
    employee_ids: list[str] | None = None  # default: everybody employed in that month
    limit: int | None = None


@router.post("/batch", summary="ZIP of payslip PDFs for a run (HR only)")
def batch(body: BatchIn, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    require_hr(user)
    run = svc.get_run_or_404(db, body.run_id)
    ids = body.employee_ids
    if ids is None:
        q = select(Employee.employee_id).where(Employee.hire_date <= run.period_end).order_by(Employee.employee_id)
        ids = list(db.scalars(q))
    if body.limit is not None:
        if body.limit < 1:
            raise invalid("limit", "must be at least 1")
        ids = ids[: body.limit]
    data, skipped = svc.build_batch_zip(db, body.run_id, ids)
    return Response(
        content=data,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="payslips_{run.period_start:%Y-%m}.zip"',
            "X-Payslips-Skipped": str(len(skipped)),
            "X-Payslips-Count": str(len(ids) - len(skipped)),
        },
    )


@router.get("/{employee_id}/{run_id}", summary="Payslip as JSON (same field names as payroll_items)")
def payslip_json(employee_id: str, run_id: str, user: CurrentUser = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    require_owner_or_hr(user, employee_id)
    return svc.build_payslip(db, employee_id, run_id)


@router.get("/{employee_id}/{run_id}/pdf", summary="Payslip as a PDF document")
def payslip_pdf(employee_id: str, run_id: str, user: CurrentUser = Depends(get_current_user),
                db: Session = Depends(get_db)):
    require_owner_or_hr(user, employee_id)
    slip = svc.build_payslip(db, employee_id, run_id)
    return Response(
        content=svc.render_pdf(slip),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{svc.pdf_filename(slip)}"'},
    )
