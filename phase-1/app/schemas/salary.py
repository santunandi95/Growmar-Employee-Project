from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ComponentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    component_id: str
    component_name: str
    component_type: str
    taxable: str | None = None
    calculation_rule: str | None = None
    is_fixed: str | None = None


class StructureRowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    structure_id: str
    employee_id: str
    component_id: str
    component_name: str
    component_type: str
    monthly_amount: Decimal
    effective_from: date
    effective_to: date | None = None
    revision_id: str


class SalaryOut(BaseModel):
    employee_id: str
    on_date: date
    revision_id: str | None
    effective_from: date | None
    effective_to: date | None
    monthly_fixed_gross: Decimal
    components: list[StructureRowOut]


class RevisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    revision_id: str
    employee_id: str
    effective_from: date
    revision_reason: str
    previous_annual_fixed: Decimal | None = None
    new_annual_fixed: Decimal
    pct_change: Decimal | None = None
    role_id_after: str | None = None
    approved_by: str | None = None


class RevisionCreate(BaseModel):
    effective_from: date
    new_annual_fixed: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    revision_reason: str
    approved_by: str | None = None

    @field_validator("revision_reason")
    @classmethod
    def _reason(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be empty")
        return v
