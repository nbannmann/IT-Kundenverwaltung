"""Rechnungslogik: Nummernkreis, CRUD, Summen, CSV-Anbindung."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.config import DEFAULT_VAT_RATE, INVOICE_NUMBER_SEQ_WIDTH
from app.db.session import session_scope
from app.models.customer import Customer
from app.models.invoice import Invoice, InvoiceStatus
from app.models.invoice_item import InvoiceItem, InvoiceItemType
from app.models.settings import AppSettings
from app.services.csv_import import ImportedItem

logger = logging.getLogger(__name__)


class InvoiceServiceError(Exception):
    """Fachlicher Fehler bei Rechnungen."""


@dataclass
class InvoiceItemData:
    item_type: InvoiceItemType = InvoiceItemType.OTHER
    description: str = ""
    quantity: Decimal = field(default_factory=lambda: Decimal("1"))
    unit: str = "Stk"
    unit_price: Decimal = field(default_factory=lambda: Decimal("0.00"))
    delivery_date: Optional[date] = None
    source: str = "manual"
    position: int = 1
    id: Optional[int] = None

    @property
    def line_net(self) -> Decimal:
        return (self.quantity * self.unit_price).quantize(Decimal("0.01"))


@dataclass
class InvoiceData:
    customer_id: int
    period_start: date
    period_end: date
    invoice_date: date
    vat_rate: Decimal = field(
        default_factory=lambda: Decimal(str(DEFAULT_VAT_RATE))
    )
    notes: str = ""
    items: list[InvoiceItemData] = field(default_factory=list)
    status: InvoiceStatus = InvoiceStatus.DRAFT
    invoice_number: str = ""
    id: Optional[int] = None
    customer_name: str = ""
    bill_to_name: str = ""
    bill_to_contact_name: str = ""
    bill_to_street: str = ""
    bill_to_zip_code: str = ""
    bill_to_city: str = ""
    bill_to_country: str = ""
    net_total: Decimal = field(default_factory=lambda: Decimal("0.00"))
    vat_total: Decimal = field(default_factory=lambda: Decimal("0.00"))
    gross_total: Decimal = field(default_factory=lambda: Decimal("0.00"))
    pdf_path: Optional[str] = None


@dataclass
class InvoiceSummary:
    id: int
    invoice_number: str
    customer_id: int
    customer_name: str
    period_start: date
    period_end: date
    invoice_date: date
    status: InvoiceStatus
    net_total: Decimal
    gross_total: Decimal


def compute_totals(
    items: list[InvoiceItemData], vat_rate: Decimal
) -> tuple[Decimal, Decimal, Decimal]:
    net = sum((i.line_net for i in items), Decimal("0.00")).quantize(Decimal("0.01"))
    vat = (net * vat_rate / Decimal("100")).quantize(Decimal("0.01"))
    gross = (net + vat).quantize(Decimal("0.01"))
    return net, vat, gross


def allocate_invoice_number(session: Session, when: date) -> str:
    """
    Vergibt Nummer = YYYYMM + nächste laufende Nummer aus den Einstellungen.

    Beispiel: next_invoice_number=827, Datum 2026-11-15 → 202611827
    Danach wird next_invoice_number um 1 erhöht.
    """
    year_month = when.strftime("%Y%m")
    settings = session.get(AppSettings, 1)
    if settings is None:
        settings = AppSettings(id=1, next_invoice_number=1)
        session.add(settings)
        session.flush()

    next_no = int(getattr(settings, "next_invoice_number", 1) or 1)
    if next_no < 1 or next_no > 10**INVOICE_NUMBER_SEQ_WIDTH - 1:
        raise InvoiceServiceError(
            f"Nächste Rechnungsnummer ({next_no}) muss zwischen 1 und "
            f"{10**INVOICE_NUMBER_SEQ_WIDTH - 1} liegen. Bitte in den Einstellungen prüfen."
        )

    number = f"{year_month}{next_no}"
    # Eindeutigkeit absichern
    exists = session.scalar(
        select(Invoice.id).where(Invoice.invoice_number == number)
    )
    if exists is not None:
        raise InvoiceServiceError(
            f"Rechnungsnummer {number} existiert bereits. "
            "Bitte die nächste Nummer in den Einstellungen anpassen."
        )

    settings.next_invoice_number = next_no + 1
    logger.info(
        "Rechnungsnummer vergeben: %s (nächste wird %s)",
        number,
        settings.next_invoice_number,
    )
    return number


def _get_default_vat(session: Session) -> Decimal:
    settings = session.get(AppSettings, 1)
    if settings and settings.default_vat_rate:
        try:
            return Decimal(settings.default_vat_rate.replace(",", ".")).quantize(
                Decimal("0.01")
            )
        except Exception:  # noqa: BLE001
            pass
    return Decimal(str(DEFAULT_VAT_RATE)).quantize(Decimal("0.01"))


def _ensure_editable(invoice: Invoice) -> None:
    # Entwürfe und finalisierte PDFs bleiben editierbar; nur versendete sind gesperrt.
    if invoice.status == InvoiceStatus.SENT:
        raise InvoiceServiceError(
            f"Rechnung {invoice.invoice_number} wurde bereits versendet "
            "und ist nicht mehr editierbar."
        )


def _apply_billing_snapshot(invoice: Invoice, customer: Customer) -> None:
    parts = customer.billing_address_parts()
    invoice.bill_to_name = parts["name"]
    invoice.bill_to_contact_name = parts.get("contact_name", "") or ""
    invoice.bill_to_street = parts["street"]
    invoice.bill_to_zip_code = parts["zip_code"]
    invoice.bill_to_city = parts["city"]
    invoice.bill_to_country = parts["country"]


def _sync_items(invoice: Invoice, items: list[InvoiceItemData]) -> None:
    invoice.items.clear()
    for idx, data in enumerate(items, start=1):
        if not (data.description or "").strip():
            raise InvoiceServiceError(f"Position {idx}: Beschreibung fehlt.")
        if data.quantity <= 0:
            raise InvoiceServiceError(f"Position {idx}: Menge muss > 0 sein.")
        item = InvoiceItem(
            position=idx,
            item_type=data.item_type,
            description=data.description.strip(),
            quantity=Decimal(data.quantity).quantize(Decimal("0.001")),
            unit=data.unit or "Stk",
            unit_price=Decimal(data.unit_price).quantize(Decimal("0.01")),
            delivery_date=data.delivery_date,
            source=data.source or "manual",
        )
        item.recalculate_line_net()
        invoice.items.append(item)


def _recalculate_invoice(invoice: Invoice, vat_rate: Decimal) -> None:
    invoice.vat_rate = vat_rate
    net = sum((i.line_net for i in invoice.items), Decimal("0.00")).quantize(
        Decimal("0.01")
    )
    vat = (net * vat_rate / Decimal("100")).quantize(Decimal("0.01"))
    invoice.net_total = net
    invoice.vat_total = vat
    invoice.gross_total = (net + vat).quantize(Decimal("0.01"))


def _to_item_data(item: InvoiceItem) -> InvoiceItemData:
    return InvoiceItemData(
        id=item.id,
        position=item.position,
        item_type=item.item_type,
        description=item.description,
        quantity=Decimal(item.quantity),
        unit=item.unit,
        unit_price=Decimal(item.unit_price),
        delivery_date=item.delivery_date,
        source=item.source,
    )


def _to_invoice_data(invoice: Invoice) -> InvoiceData:
    return InvoiceData(
        id=invoice.id,
        invoice_number=invoice.invoice_number,
        customer_id=invoice.customer_id,
        customer_name=invoice.customer.name if invoice.customer else "",
        period_start=invoice.period_start,
        period_end=invoice.period_end,
        invoice_date=invoice.invoice_date,
        vat_rate=Decimal(invoice.vat_rate),
        notes=invoice.notes,
        status=invoice.status,
        bill_to_name=invoice.bill_to_name,
        bill_to_contact_name=getattr(invoice, "bill_to_contact_name", "") or "",
        bill_to_street=invoice.bill_to_street,
        bill_to_zip_code=invoice.bill_to_zip_code,
        bill_to_city=invoice.bill_to_city,
        bill_to_country=invoice.bill_to_country,
        net_total=Decimal(invoice.net_total),
        vat_total=Decimal(invoice.vat_total),
        gross_total=Decimal(invoice.gross_total),
        pdf_path=invoice.pdf_path,
        items=[_to_item_data(i) for i in invoice.items],
    )


class InvoiceService:
    """Zugriffsschicht für Rechnungen."""

    def list_invoices(
        self,
        *,
        customer_id: int | None = None,
        search: str | None = None,
    ) -> list[InvoiceSummary]:
        with session_scope() as session:
            stmt = (
                select(Invoice)
                .options(selectinload(Invoice.customer))
                .order_by(Invoice.invoice_number.desc())
            )
            if customer_id is not None:
                stmt = stmt.where(Invoice.customer_id == customer_id)
            rows = list(session.scalars(stmt).unique().all())
            summaries = [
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
            if search:
                term = search.strip().lower()
                summaries = [
                    s
                    for s in summaries
                    if term in s.invoice_number.lower()
                    or term in s.customer_name.lower()
                ]
            return summaries

    def get_invoice(self, invoice_id: int) -> InvoiceData:
        with session_scope() as session:
            invoice = session.scalar(
                select(Invoice)
                .options(
                    selectinload(Invoice.items),
                    selectinload(Invoice.customer),
                )
                .where(Invoice.id == invoice_id)
            )
            if invoice is None:
                raise InvoiceServiceError(f"Rechnung #{invoice_id} nicht gefunden.")
            return _to_invoice_data(invoice)

    def create_invoice(
        self,
        *,
        customer_id: int,
        period_start: date,
        period_end: date,
        invoice_date: date | None = None,
        notes: str = "",
        items: list[InvoiceItemData] | None = None,
    ) -> int:
        if period_end < period_start:
            raise InvoiceServiceError("Zeitraum-Ende liegt vor dem Beginn.")
        invoice_date = invoice_date or date.today()

        with session_scope() as session:
            customer = session.get(Customer, customer_id)
            if customer is None or not customer.is_active:
                raise InvoiceServiceError("Kunde nicht gefunden oder inaktiv.")

            number = allocate_invoice_number(session, invoice_date)
            vat_rate = _get_default_vat(session)
            invoice = Invoice(
                invoice_number=number,
                customer_id=customer_id,
                period_start=period_start,
                period_end=period_end,
                invoice_date=invoice_date,
                status=InvoiceStatus.DRAFT,
                vat_rate=vat_rate,
                notes=notes or "",
            )
            _apply_billing_snapshot(invoice, customer)
            _sync_items(invoice, items or [])
            _recalculate_invoice(invoice, vat_rate)
            session.add(invoice)
            session.flush()
            invoice_id = invoice.id
            logger.info(
                "Rechnung angelegt: id=%s number=%s customer=%s",
                invoice_id,
                number,
                customer_id,
            )
            return invoice_id

    def update_invoice(self, invoice_id: int, data: InvoiceData) -> None:
        if data.period_end < data.period_start:
            raise InvoiceServiceError("Zeitraum-Ende liegt vor dem Beginn.")

        with session_scope() as session:
            invoice = session.scalar(
                select(Invoice)
                .options(
                    selectinload(Invoice.items),
                    selectinload(Invoice.customer),
                )
                .where(Invoice.id == invoice_id)
            )
            if invoice is None:
                raise InvoiceServiceError(f"Rechnung #{invoice_id} nicht gefunden.")
            _ensure_editable(invoice)

            if data.customer_id != invoice.customer_id:
                customer = session.get(Customer, data.customer_id)
                if customer is None:
                    raise InvoiceServiceError("Neuer Kunde nicht gefunden.")
                invoice.customer_id = data.customer_id
                _apply_billing_snapshot(invoice, customer)

            invoice.period_start = data.period_start
            invoice.period_end = data.period_end
            invoice.invoice_date = data.invoice_date
            invoice.notes = data.notes or ""
            # Rechnungsnummer bleibt unverändert (bereits vergeben)
            _sync_items(invoice, data.items)
            _recalculate_invoice(invoice, Decimal(data.vat_rate))
            logger.info("Rechnung aktualisiert: id=%s", invoice_id)

    def append_imported_items(
        self, invoice_id: int, imported: list[ImportedItem]
    ) -> InvoiceData:
        """Hängt CSV-Positionen an eine Entwurfsrechnung an und speichert."""
        with session_scope() as session:
            invoice = session.scalar(
                select(Invoice)
                .options(
                    selectinload(Invoice.items),
                    selectinload(Invoice.customer),
                )
                .where(Invoice.id == invoice_id)
            )
            if invoice is None:
                raise InvoiceServiceError(f"Rechnung #{invoice_id} nicht gefunden.")
            _ensure_editable(invoice)

            existing = [_to_item_data(i) for i in invoice.items]
            for item in imported:
                existing.append(
                    InvoiceItemData(
                        item_type=item.item_type,
                        description=item.description,
                        quantity=item.quantity,
                        unit=item.unit,
                        unit_price=item.unit_price,
                        delivery_date=item.delivery_date,
                        source=item.source,
                    )
                )
            _sync_items(invoice, existing)
            _recalculate_invoice(invoice, Decimal(invoice.vat_rate))
            session.flush()
            return _to_invoice_data(invoice)

    def delete_invoice(self, invoice_id: int) -> None:
        with session_scope() as session:
            invoice = session.get(Invoice, invoice_id)
            if invoice is None:
                raise InvoiceServiceError(f"Rechnung #{invoice_id} nicht gefunden.")
            if invoice.status == InvoiceStatus.SENT:
                raise InvoiceServiceError(
                    "Versendete Rechnungen können nicht gelöscht werden."
                )
            number = invoice.invoice_number
            session.delete(invoice)
            logger.info("Rechnung gelöscht: %s", number)

    def get_customer_rates(
        self, customer_id: int
    ) -> tuple[Decimal, Decimal]:
        with session_scope() as session:
            customer = session.get(Customer, customer_id)
            if customer is None:
                raise InvoiceServiceError("Kunde nicht gefunden.")
            return (
                Decimal(customer.hourly_rate_normal),
                Decimal(customer.hourly_rate_after_hours),
            )

    def list_customer_choices(self) -> list[tuple[int, str]]:
        with session_scope() as session:
            rows = session.scalars(
                select(Customer)
                .where(Customer.is_active.is_(True))
                .order_by(func.lower(Customer.name).asc(), Customer.name.asc())
            ).all()
            return [(c.id, c.name) for c in rows]

    def get_customer_payment_terms(self, customer_id: int) -> int:
        with session_scope() as session:
            customer = session.get(Customer, customer_id)
            if customer is None:
                raise InvoiceServiceError("Kunde nicht gefunden.")
            return int(getattr(customer, "payment_terms_days", 14) or 14)

    def mark_pdf_exported(self, invoice_id: int, pdf_path: str) -> None:
        """Speichert den PDF-Pfad. Auch bei versendeten Rechnungen erlaubt (Ablage)."""
        with session_scope() as session:
            invoice = session.get(Invoice, invoice_id)
            if invoice is None:
                raise InvoiceServiceError(f"Rechnung #{invoice_id} nicht gefunden.")
            invoice.pdf_path = pdf_path
            # Status nur von Entwurf → finalisiert; „versendet“ bleibt unverändert
            if invoice.status == InvoiceStatus.DRAFT:
                invoice.status = InvoiceStatus.FINALIZED
            logger.info(
                "PDF hinterlegt: id=%s path=%s status=%s",
                invoice_id,
                pdf_path,
                invoice.status.value,
            )
