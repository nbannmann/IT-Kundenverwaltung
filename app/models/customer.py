"""Kundenmodell."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, Integer, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.contact import Contact
    from app.models.invoice import Invoice


class Customer(Base):
    """Kunde mit Adressen, Stundensätzen und optionalem Projektordner."""

    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)

    # Leistungs-/Hauptadresse
    street: Mapped[str] = mapped_column(String(255), default="")
    zip_code: Mapped[str] = mapped_column(String(32), default="")
    city: Mapped[str] = mapped_column(String(128), default="")
    country: Mapped[str] = mapped_column(String(64), default="Deutschland")

    phone: Mapped[str] = mapped_column(String(64), default="")
    email: Mapped[str] = mapped_column(String(255), default="")

    # Rechnungsanschrift (leer = Hauptadresse verwenden)
    billing_name: Mapped[str] = mapped_column(String(255), default="")  # Firma
    billing_contact_name: Mapped[str] = mapped_column(String(255), default="")  # Name / z.H.
    billing_street: Mapped[str] = mapped_column(String(255), default="")
    billing_zip_code: Mapped[str] = mapped_column(String(32), default="")
    billing_city: Mapped[str] = mapped_column(String(128), default="")
    billing_country: Mapped[str] = mapped_column(String(64), default="")

    # Zwei Nettostundensätze
    hourly_rate_normal: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )
    hourly_rate_after_hours: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )

    # Zahlungsziel in Tagen (kundenindividuell)
    payment_terms_days: Mapped[int] = mapped_column(Integer, nullable=False, default=14)

    # Kundenordner im Dateisystem
    folder_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)

    notes: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(default=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    contacts: Mapped[list[Contact]] = relationship(
        "Contact",
        back_populates="customer",
        cascade="all, delete-orphan",
        order_by="Contact.name",
    )
    invoices: Mapped[list[Invoice]] = relationship(
        "Invoice",
        back_populates="customer",
        cascade="all, delete-orphan",
        order_by="Invoice.invoice_number.desc()",
    )

    def billing_address_parts(self) -> dict[str, str]:
        """Rechnungsanschrift; fällt auf Hauptadresse zurück, wenn leer."""
        use_billing = bool(
            self.billing_name
            or self.billing_contact_name
            or self.billing_street
            or self.billing_zip_code
            or self.billing_city
        )
        if use_billing:
            return {
                "name": self.billing_name or self.name,
                "contact_name": self.billing_contact_name or "",
                "street": self.billing_street,
                "zip_code": self.billing_zip_code,
                "city": self.billing_city,
                "country": self.billing_country or self.country,
            }
        return {
            "name": self.name,
            "contact_name": "",
            "street": self.street,
            "zip_code": self.zip_code,
            "city": self.city,
            "country": self.country,
        }

    def __repr__(self) -> str:
        return f"<Customer id={self.id} name={self.name!r}>"
