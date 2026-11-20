"""Production UX Portal (Task 17): Mobile-responsive dashboard for login, payroll run & background job progress, and payslip viewer."""
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.config import get_settings

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))

ui_router = APIRouter(tags=["UX Portal"])


@ui_router.get("/", response_class=HTMLResponse, include_in_schema=False)
@ui_router.get("/ui", response_class=HTMLResponse, summary="Task 17: Interactive Payroll & Payslip Portal")
def portal_ui(request: Request):
    s = get_settings()
    return templates.TemplateResponse(
        request,
        "portal.html",
        {
            "version": s.version,
            "service_name": s.service_name,
        },
    )
