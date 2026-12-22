"""Auswertungen: Umsatz pro Jahr, Rechnungen je Kunde."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import extract, func, select
from sqlalchemy.orm import selectinload

from app.db.session import session_scope
from app.models.customer import Customer
from app.models.invoice import Invoice, InvoiceStatus
from app.services.invoice_service import InvoiceSummary

logger = logging.getLogger(__name__)


@dataclass
class YearRevenue:
    year: int
    invoice_count: int
    net_total: Decimal
    vat_total: Decimal
    gross_total: Decimal


@dataclass
class CustomerRevenueRow:
    customer_id: int
    customer_name: str
    invoice_count: int
    net_total: Decimal
    gross_total: Decimal


class OverviewService:
    """Lese-Auswertungen über Rechnungen."""

    def list_years(self) -> list[int]:
        with session_scope() as session:
            years = session.scalars(
                select(extract("year", Invoice.invoice_date))
                .distinct()
                .order_by(extract("year", Invoice.invoice_date).desc())
            ).all()
            result = sorted({int(y) for y in years if y is not None}, reverse=True)
            if not result:
                result = [date.today().year]
            return result

    def revenue_by_year(self) -> list[YearRevenue]:
        with session_scope() as session:
            year_col = extract("year", Invoice.invoice_date).label("yr")
            rows = session.execute(
                select(
                    year_col,
                    func.count(Invoice.id),
                    func.coalesce(func.sum(Invoice.net_total), 0),
                    func.coalesce(func.sum(Invoice.vat_total), 0),
                    func.coalesce(func.sum(Invoice.gross_total), 0),
                )
                .group_by(year_col)
                .order_by(year_col.desc())
            ).all()
            return [
                YearRevenue(
                    year=int(year),
                    invoice_count=int(count),
                    net_total=Decimal(net).quantize(Decimal("0.01")),
                    vat_total=Decimal(vat).quantize(Decimal("0.01")),
                    gross_total=Decimal(gross).quantize(Decimal("0.01")),
                )
                for year, count, net, vat, gross in rows
            ]

    def revenue_by_customer(self, year: int | None = None) -> list[CustomerRevenueRow]:
        with session_scope() as session:
            stmt = (
                select(
                    Customer.id,
                    Customer.name,
                    func.count(Invoice.id),
                    func.coalesce(func.sum(Invoice.net_total), 0),
                    func.coalesce(func.sum(Invoice.gross_total), 0),
                )
                .join(Invoice, Invoice.customer_id == Customer.id)
                .group_by(Customer.id, Customer.name)
                .order_by(func.lower(Customer.name).asc(), Customer.name.asc())
            )
            if year is not None:
                stmt = stmt.where(extract("year", Invoice.invoice_date) == year)
            rows = session.execute(stmt).all()
            return [
                CustomerRevenueRow(
                    customer_id=int(cid),
                    customer_name=name,
                    invoice_count=int(count),
                    net_total=Decimal(net).quantize(Decimal("0.01")),
                    gross_total=Decimal(gross).quantize(Decimal("0.01")),
                )
                for cid, name, count, net, gross in rows
            ]

    def invoices_for_customer(self, customer_id: int) -> list[InvoiceSummary]:
        with session_scope() as session:
            rows = session.scalars(
                select(Invoice)
                .options(selectinload(Invoice.customer))
                .where(Invoice.customer_id == customer_id)
                .order_by(Invoice.invoice_number.desc())
            ).unique().all()
            return [
                InvoiceSummary(
                    id=inv.id,
                    invoice_number=inv.invoice_number,
                    customer_id=inv.customer_id,
                    customer_name=inv.customer.name if inv.customer else "",
                    period_start=inv.period_start,
                    period_end=inv.period_end,
                    invoice_date=inv.invoice_date,
                    status=inv.status,
                    net_total=Decimal(inv.net_total),
                    gross_total=Decimal(inv.gross_total),
                )
                for inv in rows
            ]

    def status_counts(self, year: int | None = None) -> dict[str, int]:
        with session_scope() as session:
            stmt = select(Invoice.status, func.count(Invoice.id)).group_by(Invoice.status)
            if year is not None:
                stmt = stmt.where(extract("year", Invoice.invoice_date) == year)
            rows = session.execute(stmt).all()
            counts = {status.value: 0 for status in InvoiceStatus}
            for status, count in rows:
                key = status.value if isinstance(status, InvoiceStatus) else str(status)
                counts[key] = int(count)
            return counts
