"""Clients, invoices and payments (Task 10)."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

INVOICE_STATUSES = ("DRAFT", "SENT", "PARTIALLY_PAID", "PAID", "OVERDUE", "CANCELLED")
OPEN_STATUSES = ("SENT", "PARTIALLY_PAID", "OVERDUE")  # these (and only these) sit in receivables (1100)
EXPENSE_STATUSES = ("SUBMITTED", "APPROVED", "UNPAID", "PAID", "REJECTED", "CANCELLED")
PAYABLE_EXPENSE_STATUSES = ("APPROVED", "UNPAID")  # approved bills awaiting payment sit in payables (2001)


class Client(Base):
    __tablename__ = "clients"

    client_id: Mapped[str] = mapped_column(String(10), primary_key=True)
    client_name: Mapped[str] = mapped_column(String(200), nullable=False)
    industry: Mapped[str | None] = mapped_column(String(100))
    city: Mapped[str | None] = mapped_column(String(100))
    state_or_region: Mapped[str | None] = mapped_column(String(100))
    country: Mapped[str | None] = mapped_column(String(10))
    client_type: Mapped[str] = mapped_column(String(20), nullable=False)  # DOMESTIC / EXPORT
    gst_registration: Mapped[str | None] = mapped_column(String(30))
    payment_terms_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    payment_behaviour: Mapped[str | None] = mapped_column(String(30))
    primary_service_line: Mapped[str | None] = mapped_column(String(10))
    contact_email: Mapped[str | None] = mapped_column(String(200))
    onboarded_on: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[str] = mapped_column(String(1), nullable=False, default="Y")


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("amount_paid >= 0 AND balance_due >= 0", name="ck_invoice_amounts"),
        Index("ix_invoices_client", "client_id"),
        Index("ix_invoices_status", "status"),
    )

    invoice_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    invoice_number: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"), nullable=False)
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    service_line_account: Mapped[str | None] = mapped_column(String(10))
    currency: Mapped[str] = mapped_column(String(5), nullable=False, default="INR")
    subtotal: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    gst_rate_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("0"))
    gst_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    amount_paid: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0"))
    balance_due: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="DRAFT")
    last_payment_date: Mapped[date | None] = mapped_column(Date)
    po_number: Mapped[str | None] = mapped_column(String(30))
    carried_in_from_prior_period: Mapped[str | None] = mapped_column(String(1))
    created_by: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime | None] = mapped_column(DateTime)
    ledger_entry_id: Mapped[str | None] = mapped_column(ForeignKey("journal_entries.entry_id"))

    client = relationship("Client")
    items = relationship("InvoiceItem", back_populates="invoice", order_by="InvoiceItem.line_no")
    payments = relationship("InvoicePayment", back_populates="invoice")


class InvoiceItem(Base):
    __tablename__ = "invoice_items"

    invoice_item_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.invoice_id"), nullable=False, index=True)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    revenue_account: Mapped[str] = mapped_column(ForeignKey("chart_of_accounts.account_code"), nullable=False)

    invoice = relationship("Invoice", back_populates="items")


class InvoicePayment(Base):
    __tablename__ = "invoice_payments"

    payment_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.invoice_id"), nullable=False, index=True)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    payment_mode: Mapped[str | None] = mapped_column(String(20))
    reference_no: Mapped[str | None] = mapped_column(String(40))
    received_by: Mapped[str | None] = mapped_column(String(20))
    ledger_entry_id: Mapped[str | None] = mapped_column(ForeignKey("journal_entries.entry_id"))

    invoice = relationship("Invoice", back_populates="payments")


class Vendor(Base):
    """Vendor master (Task 11, 30 rows)."""

    __tablename__ = "vendors"

    vendor_id: Mapped[str] = mapped_column(String(10), primary_key=True)
    vendor_name: Mapped[str] = mapped_column(String(200), nullable=False)
    primary_expense_account: Mapped[str | None] = mapped_column(
        String(10), ForeignKey("chart_of_accounts.account_code")
    )
    payment_terms_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    city: Mapped[str | None] = mapped_column(String(100))
    gst_registration: Mapped[str | None] = mapped_column(String(40))
    is_active: Mapped[str] = mapped_column(String(1), nullable=False, default="Y")


class Expense(Base):
    """Vendor expense bills with approval and payment tracking (Task 11, 501 rows)."""

    __tablename__ = "expenses"
    __table_args__ = (
        CheckConstraint("amount_excl_gst >= 0 AND gst_amount >= 0 AND total_amount >= 0", name="ck_expense_amounts"),
        Index("ix_expenses_vendor", "vendor_id"),
        Index("ix_expenses_status", "status"),
        Index("ix_expenses_date", "expense_date"),
    )

    expense_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    expense_date: Mapped[date] = mapped_column(Date, nullable=False)
    category_account: Mapped[str] = mapped_column(
        String(10), ForeignKey("chart_of_accounts.account_code"), nullable=False
    )
    vendor_id: Mapped[str] = mapped_column(String(10), ForeignKey("vendors.vendor_id"), nullable=False)
    bill_reference: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    department_id: Mapped[str] = mapped_column(String(10), ForeignKey("departments.department_id"), nullable=False)
    amount_excl_gst: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    gst_rate_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("18"))
    gst_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    paid_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="SUBMITTED")
    payment_mode: Mapped[str | None] = mapped_column(String(20))
    submitted_by: Mapped[str | None] = mapped_column(String(20))
    approved_by: Mapped[str | None] = mapped_column(String(20))
    ledger_entry_id: Mapped[str | None] = mapped_column(ForeignKey("journal_entries.entry_id"))
    payment_ledger_entry_id: Mapped[str | None] = mapped_column(ForeignKey("journal_entries.entry_id"))

    vendor = relationship("Vendor")

