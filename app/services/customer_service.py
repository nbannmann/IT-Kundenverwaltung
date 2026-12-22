"""CRUD und Hilfsfunktionen für Kunden und Ansprechpartner."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.db.session import session_scope
from app.models.contact import Contact
from app.models.customer import Customer

logger = logging.getLogger(__name__)


class CustomerServiceError(Exception):
    """Fachlicher Fehler in der Kundenverwaltung."""


@dataclass
class ContactData:
    name: str
    role: str = ""
    phone: str = ""
    mobile: str = ""
    email: str = ""
    id: Optional[int] = None


@dataclass
class CustomerSummary:
    id: int
    name: str
    city: str
    phone: str
    email: str
    hourly_rate_normal: Decimal
    hourly_rate_after_hours: Decimal
    folder_path: Optional[str]
    is_active: bool
    contact_count: int


@dataclass
class CustomerData:
    name: str
    street: str = ""
    zip_code: str = ""
    city: str = ""
    country: str = "Deutschland"
    phone: str = ""
    email: str = ""
    billing_name: str = ""
    billing_contact_name: str = ""
    billing_street: str = ""
    billing_zip_code: str = ""
    billing_city: str = ""
    billing_country: str = ""
    hourly_rate_normal: Decimal = field(default_factory=lambda: Decimal("0.00"))
    hourly_rate_after_hours: Decimal = field(default_factory=lambda: Decimal("0.00"))
    payment_terms_days: int = 14
    folder_path: Optional[str] = None
    notes: str = ""
    is_active: bool = True
    contacts: list[ContactData] = field(default_factory=list)


def _to_decimal(value: Any, field_name: str) -> Decimal:
    try:
        if isinstance(value, Decimal):
            return value.quantize(Decimal("0.01"))
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise CustomerServiceError(
            f"Ungültiger Betrag für '{field_name}': {value!r}"
        ) from exc


def _validate_customer(data: CustomerData) -> None:
    name = (data.name or "").strip()
    if not name:
        raise CustomerServiceError("Kundenname ist Pflicht.")
    data.name = name
    data.hourly_rate_normal = _to_decimal(data.hourly_rate_normal, "Stundensatz normal")
    data.hourly_rate_after_hours = _to_decimal(
        data.hourly_rate_after_hours, "Stundensatz außerhalb"
    )
    if data.hourly_rate_normal < 0 or data.hourly_rate_after_hours < 0:
        raise CustomerServiceError("Stundensätze dürfen nicht negativ sein.")
    try:
        days = int(data.payment_terms_days)
    except (TypeError, ValueError) as exc:
        raise CustomerServiceError("Zahlungsziel muss eine ganze Zahl sein.") from exc
    if days < 0 or days > 365:
        raise CustomerServiceError("Zahlungsziel muss zwischen 0 und 365 Tagen liegen.")
    data.payment_terms_days = days
    if data.folder_path:
        data.folder_path = data.folder_path.strip() or None
    for contact in data.contacts:
        contact.name = (contact.name or "").strip()
        if not contact.name:
            raise CustomerServiceError("Ansprechpartner: Name ist Pflicht.")


def _apply_customer_fields(customer: Customer, data: CustomerData) -> None:
    customer.name = data.name
    customer.street = data.street or ""
    customer.zip_code = data.zip_code or ""
    customer.city = data.city or ""
    customer.country = data.country or "Deutschland"
    customer.phone = data.phone or ""
    customer.email = data.email or ""
    customer.billing_name = data.billing_name or ""
    customer.billing_contact_name = data.billing_contact_name or ""
    customer.billing_street = data.billing_street or ""
    customer.billing_zip_code = data.billing_zip_code or ""
    customer.billing_city = data.billing_city or ""
    customer.billing_country = data.billing_country or ""
    customer.hourly_rate_normal = data.hourly_rate_normal
    customer.hourly_rate_after_hours = data.hourly_rate_after_hours
    customer.payment_terms_days = data.payment_terms_days
    customer.folder_path = data.folder_path
    customer.notes = data.notes or ""
    customer.is_active = data.is_active


def _sync_contacts(customer: Customer, contacts: list[ContactData]) -> None:
    customer.contacts.clear()
    for item in contacts:
        customer.contacts.append(
            Contact(
                name=item.name,
                role=item.role or "",
                phone=item.phone or "",
                mobile=item.mobile or "",
                email=item.email or "",
            )
        )


def _customer_to_data(customer: Customer) -> CustomerData:
    return CustomerData(
        name=customer.name,
        street=customer.street,
        zip_code=customer.zip_code,
        city=customer.city,
        country=customer.country,
        phone=customer.phone,
        email=customer.email,
        billing_name=customer.billing_name,
        billing_contact_name=getattr(customer, "billing_contact_name", "") or "",
        billing_street=customer.billing_street,
        billing_zip_code=customer.billing_zip_code,
        billing_city=customer.billing_city,
        billing_country=customer.billing_country,
        hourly_rate_normal=Decimal(customer.hourly_rate_normal),
        hourly_rate_after_hours=Decimal(customer.hourly_rate_after_hours),
        payment_terms_days=int(getattr(customer, "payment_terms_days", 14) or 14),
        folder_path=customer.folder_path,
        notes=customer.notes,
        is_active=customer.is_active,
        contacts=[
            ContactData(
                id=c.id,
                name=c.name,
                role=c.role,
                phone=c.phone,
                mobile=getattr(c, "mobile", "") or "",
                email=c.email,
            )
            for c in customer.contacts
        ],
    )


class CustomerService:
    """Zugriffsschicht für Kundenverwaltung."""

    def list_customers(
        self,
        search: str | None = None,
        include_inactive: bool = False,
    ) -> list[CustomerSummary]:
        with session_scope() as session:
            stmt = (
                select(Customer)
                .options(selectinload(Customer.contacts))
                .order_by(func.lower(Customer.name).asc(), Customer.name.asc())
            )
            if not include_inactive:
                stmt = stmt.where(Customer.is_active.is_(True))
            if search:
                term = f"%{search.strip()}%"
                stmt = stmt.where(
                    or_(
                        Customer.name.ilike(term),
                        Customer.city.ilike(term),
                        Customer.email.ilike(term),
                        Customer.phone.ilike(term),
                    )
                )
            rows = list(session.scalars(stmt).unique().all())
            return [
                CustomerSummary(
                    id=c.id,
                    name=c.name,
                    city=c.city,
                    phone=c.phone,
                    email=c.email,
                    hourly_rate_normal=Decimal(c.hourly_rate_normal),
                    hourly_rate_after_hours=Decimal(c.hourly_rate_after_hours),
                    folder_path=c.folder_path,
                    is_active=c.is_active,
                    contact_count=len(c.contacts),
                )
                for c in rows
            ]

    def get_customer(self, customer_id: int) -> CustomerData:
        with session_scope() as session:
            customer = session.scalar(
                select(Customer)
                .options(selectinload(Customer.contacts))
                .where(Customer.id == customer_id)
            )
            if customer is None:
                raise CustomerServiceError(f"Kunde #{customer_id} nicht gefunden.")
            return _customer_to_data(customer)

    def create_customer(self, data: CustomerData) -> int:
        _validate_customer(data)
        with session_scope() as session:
            customer = Customer()
            _apply_customer_fields(customer, data)
            _sync_contacts(customer, data.contacts)
            session.add(customer)
            session.flush()
            customer_id = customer.id
            logger.info("Kunde angelegt: id=%s name=%r", customer_id, customer.name)
            return customer_id

    def update_customer(self, customer_id: int, data: CustomerData) -> None:
        _validate_customer(data)
        with session_scope() as session:
            customer = session.scalar(
                select(Customer)
                .options(selectinload(Customer.contacts))
                .where(Customer.id == customer_id)
            )
            if customer is None:
                raise CustomerServiceError(f"Kunde #{customer_id} nicht gefunden.")
            _apply_customer_fields(customer, data)
            _sync_contacts(customer, data.contacts)
            logger.info("Kunde aktualisiert: id=%s name=%r", customer_id, customer.name)

    def delete_customer(self, customer_id: int, *, hard: bool = False) -> None:
        with session_scope() as session:
            customer = session.scalar(
                select(Customer)
                .options(selectinload(Customer.invoices))
                .where(Customer.id == customer_id)
            )
            if customer is None:
                raise CustomerServiceError(f"Kunde #{customer_id} nicht gefunden.")

            if hard:
                if customer.invoices:
                    raise CustomerServiceError(
                        "Kunde hat Rechnungen und kann nicht endgültig gelöscht werden. "
                        "Bitte zuerst deaktivieren."
                    )
                session.delete(customer)
                logger.info("Kunde gelöscht: id=%s", customer_id)
            else:
                customer.is_active = False
                logger.info("Kunde deaktiviert: id=%s", customer_id)

    def set_active(self, customer_id: int, active: bool) -> None:
        with session_scope() as session:
            customer = session.get(Customer, customer_id)
            if customer is None:
                raise CustomerServiceError(f"Kunde #{customer_id} nicht gefunden.")
            customer.is_active = active
            logger.info(
                "Kunde aktiv=%s: id=%s", active, customer_id
            )

    @staticmethod
    def open_customer_folder(folder_path: str | None) -> None:
        if not folder_path:
            raise CustomerServiceError("Für diesen Kunden ist kein Ordner hinterlegt.")
        path = Path(folder_path)
        if not path.exists() or not path.is_dir():
            raise CustomerServiceError(f"Ordner existiert nicht:\n{folder_path}")
        try:
            os.startfile(path)  # type: ignore[attr-defined]
        except OSError as exc:
            raise CustomerServiceError(f"Ordner konnte nicht geöffnet werden: {exc}") from exc
