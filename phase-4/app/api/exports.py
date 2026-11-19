"""Data Export & Incremental Sync Endpoints (Task 19).

Provides:
  1. GET /api/v1/exports/employees   — Stream/download employees as CSV, Excel (.xlsx), or JSON with hire_date filters
  2. GET /api/v1/exports/payroll     — Stream/download payroll_items (7,340 rows) as CSV, Excel (.xlsx), or JSON with period/run filters
  3. GET /api/v1/exports/ledger      — Stream/download journal_lines + journal_entries as CSV, Excel (.xlsx), or JSON with entry_date filters
  4. GET /api/v1/exports/incremental — Return only records changed/created since `since` date across employees, payroll_runs, journal_entries, invoices, and expenses
"""
from __future__ import annotations

import csv
from datetime import date, datetime, time, timezone
import io

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import StreamingResponse
import pandas as pd
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError
from app.core.security import CurrentUser, require_role
from app.models.billing import Expense, Invoice
from app.models.hr import Employee
from app.models.ledger import JournalEntry, JournalLine
from app.models.payroll import PayrollItem, PayrollRun

router = APIRouter(prefix="/exports", tags=["Data Exports"])


def _stream_csv(rows: list[dict], columns: list[str], filename: str) -> StreamingResponse:
    def _gen():
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        yield buf.getvalue()
        buf.seek(0)
        buf.truncate(0)
        for i, r in enumerate(rows, start=1):
            writer.writerow(r)
            if i % 500 == 0:
                yield buf.getvalue()
                buf.seek(0)
                buf.truncate(0)
        if buf.tell() > 0:
            yield buf.getvalue()

    return StreamingResponse(
        _gen(),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Export-Row-Count": str(len(rows)),
        },
    )


def _build_xlsx(rows: list[dict], columns: list[str], sheet_name: str, filename: str) -> Response:
    df = pd.DataFrame(rows, columns=columns) if rows else pd.DataFrame(columns=columns)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name=sheet_name, index=False)
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Export-Row-Count": str(len(rows)),
        },
    )


def _format_response(rows: list[dict], columns: list[str], fmt: str, base_name: str, sheet_name: str):
    f = (fmt or "csv").strip().lower()
    if f == "csv":
        return _stream_csv(rows, columns, f"{base_name}.csv")
    if f in ("xlsx", "excel"):
        return _build_xlsx(rows, columns, sheet_name, f"{base_name}.xlsx")
    if f == "json":
        return {"count": len(rows), "columns": columns, "items": rows}
    raise AppError(422, "VALIDATION_ERROR", "format must be one of: csv, xlsx, json")


@router.get(
    "/employees",
    summary="Task 19: Export employees (CSV, Excel .xlsx, or JSON) with date & department filters",
    responses={
        200: {
            "description": "CSV stream, Excel workbook, or JSON object of employees",
            "content": {
                "application/json": {
                    "example": {
                        "count": 745,
                        "columns": ["employee_id", "full_name", "work_email", "department_id", "role_id", "hire_date", "employment_status"],
                        "items": [
                            {
                                "employee_id": "EMP-0002",
                                "full_name": "Jatin Jayaraman",
                                "work_email": "jatin.jayaraman@znova-demo.example",
                                "department_id": "D08",
                                "role_id": "R047",
                                "hire_date": "2012-01-31",
                                "employment_status": "Active",
                            }
                        ],
                    }
                }
            },
        }
    },
)
def export_employees(
    format: str = Query("csv", description="Export format: csv, xlsx, or json", examples=["csv"]),
    date_from: date | None = Query(None, alias="from", description="Filter hire_date >= YYYY-MM-DD", examples=["2025-04-01"]),
    date_to: date | None = Query(None, alias="to", description="Filter hire_date <= YYYY-MM-DD", examples=["2026-09-30"]),
    department_id: str | None = Query(None, description="Optional department filter", examples=["D01"]),
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    q = select(Employee).order_by(Employee.employee_id)
    if date_from:
        q = q.where(Employee.hire_date >= date_from)
    if date_to:
        q = q.where(Employee.hire_date <= date_to)
    if department_id:
        q = q.where(Employee.department_id == department_id)

    columns = [
        "employee_id", "first_name", "last_name", "full_name", "work_email",
        "department_id", "role_id", "manager_id", "hire_date", "exit_date",
        "employment_status", "employment_type", "work_location", "work_mode",
        "pf_applicable", "esi_applicable", "is_active",
    ]
    rows = [
        {
            "employee_id": e.employee_id,
            "first_name": e.first_name,
            "last_name": e.last_name,
            "full_name": e.full_name,
            "work_email": e.work_email,
            "department_id": e.department_id,
            "role_id": e.role_id,
            "manager_id": e.manager_id,
            "hire_date": e.hire_date.isoformat() if e.hire_date else None,
            "exit_date": e.exit_date.isoformat() if e.exit_date else None,
            "employment_status": e.employment_status,
            "employment_type": e.employment_type,
            "work_location": e.work_location,
            "work_mode": e.work_mode,
            "pf_applicable": e.pf_applicable,
            "esi_applicable": e.esi_applicable,
            "is_active": e.is_active,
        }
        for e in db.scalars(q)
    ]
    return _format_response(rows, columns, format, "employees_export", "employees")


@router.get(
    "/payroll",
    summary="Task 19: Export payroll items (7,340 rows across 18 runs) as CSV, Excel .xlsx, or JSON with date filters",
    responses={
        200: {
            "description": "Exported payroll items matching official payroll_items columns",
            "content": {
                "application/json": {
                    "example": {
                        "count": 7340,
                        "columns": ["payroll_item_id", "run_id", "employee_id", "period_start", "period_end", "gross_pay", "total_deductions", "net_pay"],
                        "items": [
                            {
                                "payroll_item_id": "PI-000001",
                                "run_id": "PR-2025-04",
                                "employee_id": "EMP-0002",
                                "period_start": "2025-04-01",
                                "period_end": "2025-04-30",
                                "gross_pay": "144590.00",
                                "total_deductions": "14011.20",
                                "net_pay": "130578.80",
                            }
                        ],
                    }
                }
            },
        }
    },
)
def export_payroll(
    format: str = Query("csv", description="Export format: csv, xlsx, or json", examples=["csv"]),
    date_from: date | None = Query(None, alias="from", description="Filter period_start >= YYYY-MM-DD", examples=["2025-04-01"]),
    date_to: date | None = Query(None, alias="to", description="Filter period_end <= YYYY-MM-DD", examples=["2026-09-30"]),
    run_id: str | None = Query(None, description="Optional payroll run ID filter", examples=["PR-2026-09"]),
    department_id: str | None = Query(None, description="Optional department ID filter", examples=["D08"]),
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    q = select(PayrollItem).order_by(PayrollItem.payroll_item_id)
    if date_from:
        q = q.where(PayrollItem.period_start >= date_from)
    if date_to:
        q = q.where(PayrollItem.period_end <= date_to)
    if run_id:
        q = q.where(PayrollItem.run_id == run_id)
    if department_id:
        q = q.where(PayrollItem.department_id == department_id)

    columns = [
        "payroll_item_id", "run_id", "employee_id", "period_start", "period_end",
        "department_id", "role_id", "calendar_days", "days_employed", "lop_days",
        "payable_days", "monthly_fixed_gross", "basic", "hra", "conveyance",
        "medical", "special_allowance", "earned_fixed_pay", "overtime_hours_paid",
        "overtime_pay", "variable_pay", "variable_pay_type", "gross_pay",
        "pf_employee", "esi_employee", "professional_tax", "tds", "other_deductions",
        "total_deductions", "net_pay", "pf_employer", "esi_employer", "employer_cost",
        "calculation_note",
    ]

    def _s(v):
        return f"{v:.2f}" if v is not None and hasattr(v, "quantize") else v

    rows = [
        {
            "payroll_item_id": i.payroll_item_id,
            "run_id": i.run_id,
            "employee_id": i.employee_id,
            "period_start": i.period_start.isoformat() if i.period_start else None,
            "period_end": i.period_end.isoformat() if i.period_end else None,
            "department_id": i.department_id,
            "role_id": i.role_id,
            "calendar_days": i.calendar_days,
            "days_employed": i.days_employed,
            "lop_days": _s(i.lop_days),
            "payable_days": _s(i.payable_days),
            "monthly_fixed_gross": _s(i.monthly_fixed_gross),
            "basic": _s(i.basic),
            "hra": _s(i.hra),
            "conveyance": _s(i.conveyance),
            "medical": _s(i.medical),
            "special_allowance": _s(i.special_allowance),
            "earned_fixed_pay": _s(i.earned_fixed_pay),
            "overtime_hours_paid": _s(i.overtime_hours_paid),
            "overtime_pay": _s(i.overtime_pay),
            "variable_pay": _s(i.variable_pay),
            "variable_pay_type": i.variable_pay_type,
            "gross_pay": _s(i.gross_pay),
            "pf_employee": _s(i.pf_employee),
            "esi_employee": _s(i.esi_employee),
            "professional_tax": _s(i.professional_tax),
            "tds": _s(i.tds),
            "other_deductions": _s(i.other_deductions),
            "total_deductions": _s(i.total_deductions),
            "net_pay": _s(i.net_pay),
            "pf_employer": _s(i.pf_employer),
            "esi_employer": _s(i.esi_employer),
            "employer_cost": _s(i.employer_cost),
            "calculation_note": i.calculation_note,
        }
        for i in db.scalars(q)
    ]
    return _format_response(rows, columns, format, "payroll_items_export", "payroll_items")


@router.get(
    "/ledger",
    summary="Task 19: Export general ledger journal lines (6,784 lines) as CSV, Excel .xlsx, or JSON with date filters",
    responses={
        200: {
            "description": "Exported journal lines joined with journal entry header metadata",
            "content": {
                "application/json": {
                    "example": {
                        "count": 6784,
                        "columns": ["line_id", "entry_id", "entry_date", "posting_period", "source_type", "source_id", "account_code", "debit", "credit"],
                        "items": [
                            {
                                "line_id": "JL-000001",
                                "entry_id": "JE-000001",
                                "entry_date": "2025-04-01",
                                "posting_period": "2025-04",
                                "source_type": "OPENING",
                                "source_id": "OB-2025",
                                "account_code": "1001",
                                "debit": "125000000.00",
                                "credit": "0.00",
                            }
                        ],
                    }
                }
            },
        }
    },
)
def export_ledger(
    format: str = Query("csv", description="Export format: csv, xlsx, or json", examples=["csv"]),
    date_from: date | None = Query(None, alias="from", description="Filter entry_date >= YYYY-MM-DD", examples=["2025-04-01"]),
    date_to: date | None = Query(None, alias="to", description="Filter entry_date <= YYYY-MM-DD", examples=["2026-09-30"]),
    account_code: str | None = Query(None, description="Optional account code filter", examples=["2100"]),
    source_type: str | None = Query(None, description="Optional source_type filter", examples=["PAYROLL_RUN"]),
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    q = (
        select(JournalLine, JournalEntry)
        .join(JournalEntry, JournalEntry.entry_id == JournalLine.entry_id)
        .order_by(JournalLine.line_id)
    )
    if date_from:
        q = q.where(JournalEntry.entry_date >= date_from)
    if date_to:
        q = q.where(JournalEntry.entry_date <= date_to)
    if account_code:
        q = q.where(JournalLine.account_code == account_code)
    if source_type:
        q = q.where(JournalEntry.source_type == source_type)

    columns = [
        "line_id", "entry_id", "line_no", "entry_date", "posting_period",
        "financial_year", "source_type", "source_id", "account_code",
        "debit", "credit", "cost_center_department_id", "line_description",
    ]
    rows = [
        {
            "line_id": jl.line_id,
            "entry_id": jl.entry_id,
            "line_no": jl.line_no,
            "entry_date": je.entry_date.isoformat(),
            "posting_period": je.posting_period,
            "financial_year": je.financial_year,
            "source_type": je.source_type,
            "source_id": je.source_id,
            "account_code": jl.account_code,
            "debit": f"{jl.debit:.2f}",
            "credit": f"{jl.credit:.2f}",
            "cost_center_department_id": jl.cost_center_department_id,
            "line_description": jl.line_description,
        }
        for jl, je in db.execute(q)
    ]
    return _format_response(rows, columns, format, "ledger_export", "journal_lines")


@router.get(
    "/incremental",
    summary="Task 19: Incremental export returning only records created or modified since a given date",
    responses={
        200: {
            "description": "Delta payload of employees, payroll_runs, journal_entries, invoices, and expenses changed since `since`",
            "content": {
                "application/json": {
                    "example": {
                        "since": "2026-09-01",
                        "counts": {
                            "employees": 12,
                            "payroll_runs": 1,
                            "journal_entries": 136,
                            "invoices": 42,
                            "expenses": 24,
                        },
                        "total_changes": 215,
                    }
                }
            },
        }
    },
)
def export_incremental(
    since: date = Query(..., description="Return only records created or updated on/after YYYY-MM-DD", examples=["2026-09-01"]),
    _user: CurrentUser = Depends(require_role("ADMIN", "HR")),
    db: Session = Depends(get_db),
):
    since_dt = datetime.combine(since, time.min, tzinfo=timezone.utc)
    since_naive = datetime.combine(since, time.min)

    emps = db.scalars(
        select(Employee)
        .where(or_(Employee.hire_date >= since, Employee.exit_date >= since, Employee.updated_at >= since_dt))
        .order_by(Employee.employee_id)
    ).all()

    runs = db.scalars(
        select(PayrollRun)
        .where(or_(PayrollRun.period_start >= since, PayrollRun.period_end >= since, PayrollRun.created_at >= since_dt))
        .order_by(PayrollRun.period_start)
    ).all()

    entries = db.scalars(
        select(JournalEntry)
        .where(or_(JournalEntry.entry_date >= since, JournalEntry.created_at >= since_naive))
        .order_by(JournalEntry.entry_id)
    ).all()

    invoices = db.scalars(
        select(Invoice)
        .where(or_(Invoice.invoice_date >= since, Invoice.last_payment_date >= since))
        .order_by(Invoice.invoice_id)
    ).all()

    expenses = db.scalars(
        select(Expense)
        .where(or_(Expense.expense_date >= since, Expense.paid_date >= since))
        .order_by(Expense.expense_id)
    ).all()

    emp_list = [
        {
            "employee_id": e.employee_id,
            "full_name": e.full_name,
            "department_id": e.department_id,
            "role_id": e.role_id,
            "hire_date": e.hire_date.isoformat() if e.hire_date else None,
            "exit_date": e.exit_date.isoformat() if e.exit_date else None,
            "employment_status": e.employment_status,
        }
        for e in emps
    ]
    run_list = [
        {
            "run_id": r.run_id,
            "period_start": r.period_start.isoformat(),
            "period_end": r.period_end.isoformat(),
            "status": r.status,
            "employees_paid": r.employees_paid,
            "total_net": f"{r.total_net:.2f}" if r.total_net is not None else None,
            "journal_entry_id": r.journal_entry_id,
        }
        for r in runs
    ]
    entry_list = [
        {
            "entry_id": je.entry_id,
            "entry_date": je.entry_date.isoformat(),
            "source_type": je.source_type,
            "source_id": je.source_id,
            "total_debit": f"{je.total_debit:.2f}",
            "total_credit": f"{je.total_credit:.2f}",
        }
        for je in entries
    ]
    inv_list = [
        {
            "invoice_id": inv.invoice_id,
            "invoice_number": inv.invoice_number,
            "client_id": inv.client_id,
            "invoice_date": inv.invoice_date.isoformat(),
            "status": inv.status,
            "total_amount": f"{inv.total_amount:.2f}",
            "balance_due": f"{inv.balance_due:.2f}",
        }
        for inv in invoices
    ]
    exp_list = [
        {
            "expense_id": ex.expense_id,
            "vendor_id": ex.vendor_id,
            "expense_date": ex.expense_date.isoformat(),
            "status": ex.status,
            "total_amount": f"{ex.total_amount:.2f}",
        }
        for ex in expenses
    ]

    counts = {
        "employees": len(emp_list),
        "payroll_runs": len(run_list),
        "journal_entries": len(entry_list),
        "invoices": len(inv_list),
        "expenses": len(exp_list),
    }
    return {
        "since": since.isoformat(),
        "counts": counts,
        "total_changes": sum(counts.values()),
        "changes": {
            "employees": emp_list,
            "payroll_runs": run_list,
            "journal_entries": entry_list,
            "invoices": inv_list,
            "expenses": exp_list,
        },
    }
