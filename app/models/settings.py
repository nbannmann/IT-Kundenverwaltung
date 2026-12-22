"""Firmeneinstellungen, Rechnungsvorlage und Nummernkreise."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AppSettings(Base):
    """
    Einzelne Einstellungszeile (Singleton-Pattern über id=1).

    Enthält Firmendaten und Anpassungen der Rechnungsvorlage
    (Logo, Hintergrundfarbe/-bild, Beispiel-Layout-Referenz).
    """

    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # Firmendaten (Absender auf der Rechnung)
    company_name: Mapped[str] = mapped_column(String(255), default="")
    company_street: Mapped[str] = mapped_column(String(255), default="")
    company_zip_code: Mapped[str] = mapped_column(String(32), default="")
    company_city: Mapped[str] = mapped_column(String(128), default="")
    company_country: Mapped[str] = mapped_column(String(64), default="Deutschland")
    company_phone: Mapped[str] = mapped_column(String(64), default="")
    company_email: Mapped[str] = mapped_column(String(255), default="")
    company_website: Mapped[str] = mapped_column(String(255), default="")

    tax_id: Mapped[str] = mapped_column(String(64), default="")  # Steuernummer
    vat_id: Mapped[str] = mapped_column(String(64), default="")  # USt-IdNr.

    bank_name: Mapped[str] = mapped_column(String(128), default="")
    bank_iban: Mapped[str] = mapped_column(String(64), default="")
    bank_bic: Mapped[str] = mapped_column(String(32), default="")

    # Vorlage / Branding
    logo_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    watermark_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    background_color: Mapped[str] = mapped_column(String(32), default="#FFFFFF")
    background_image_path: Mapped[Optional[str]] = mapped_column(
        String(1024), nullable=True
    )
    # Veraltet – bleibt in der DB, UI entfernt
    sample_invoice_path: Mapped[Optional[str]] = mapped_column(
        String(1024), nullable=True
    )

    # Nächste laufende Rechnungsnummer (1–9999), Format: YYYYMM + Nummer
    # Beispiel: next=827, Datum Nov 2026 → 202611827
    next_invoice_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    default_vat_rate: Mapped[str] = mapped_column(String(8), default="19.00")
    invoice_footer: Mapped[str] = mapped_column(Text, default="")
    email_subject_template: Mapped[str] = mapped_column(
        String(255), default="Rechnung {invoice_number}"
    )
    email_body_template: Mapped[str] = mapped_column(
        Text,
        default=(
            "Guten Tag,\n\n"
            "anbei erhalten Sie die Rechnung {invoice_number}.\n\n"
            "Mit freundlichen Grüßen"
        ),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class InvoiceSequence(Base):
    """
    Nummernkreis pro Jahr-Monat (YYYYMM).

    Rechnungsnummer = f\"{year_month}{last_value:0{width}d}\"
    z. B. year_month=202612, last_value=671 → 202612671
    """

    __tablename__ = "invoice_sequences"
    __table_args__ = (UniqueConstraint("year_month", name="uq_invoice_seq_ym"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    year_month: Mapped[str] = mapped_column(String(6), nullable=False)  # YYYYMM
    last_value: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    def __repr__(self) -> str:
        return (
            f"<InvoiceSequence year_month={self.year_month!r} "
            f"last_value={self.last_value}>"
        )
