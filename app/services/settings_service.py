"""Firmeneinstellungen und Rechnungsvorlage."""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from app.config import BASE_DIR, INVOICE_NUMBER_SEQ_WIDTH, UPLOAD_DIR, ensure_data_dirs
from app.db.session import session_scope
from app.models.settings import AppSettings

logger = logging.getLogger(__name__)

DEFAULT_LOGO = UPLOAD_DIR / "logo.png"
DEFAULT_WATERMARK = UPLOAD_DIR / "wasserzeichen.jpg"
DEFAULT_BACKGROUND = UPLOAD_DIR / "re-hintergrund.png"


class SettingsServiceError(Exception):
    """Fehler bei Einstellungen."""


@dataclass
class SettingsData:
    company_name: str = ""
    company_street: str = ""
    company_zip_code: str = ""
    company_city: str = ""
    company_country: str = "Deutschland"
    company_phone: str = ""
    company_email: str = ""
    company_website: str = ""
    tax_id: str = ""
    vat_id: str = ""
    bank_name: str = ""
    bank_iban: str = ""
    bank_bic: str = ""
    logo_path: Optional[str] = None
    watermark_path: Optional[str] = None
    background_color: str = "#FFFFFF"
    background_image_path: Optional[str] = None
    sample_invoice_path: Optional[str] = None
    next_invoice_number: int = 1
    default_vat_rate: str = "19.00"
    invoice_footer: str = ""
    email_subject_template: str = "Rechnung {invoice_number}"
    email_body_template: str = (
        "Guten Tag,\n\n"
        "anbei erhalten Sie die Rechnung {invoice_number}.\n\n"
        "Mit freundlichen Grüßen"
    )


def ensure_branding_assets() -> None:
    """Kopiert Logo/Hintergrund nach data/uploads, falls fehlend."""
    ensure_data_dirs()
    mapping = {
        DEFAULT_LOGO: [
            BASE_DIR / "data" / "uploads" / "logo.png",
            BASE_DIR / "data" / "uploads" / "word_header_0_image2.png",
        ],
        DEFAULT_BACKGROUND: [
            BASE_DIR / "data" / "uploads" / "re-hintergrund.png",
            BASE_DIR / "re-hintergrund.jpg",
            BASE_DIR / "data" / "uploads" / "re-hintergrund.jpg",
        ],
    }
    for dest, candidates in mapping.items():
        if dest.exists():
            continue
        for src in candidates:
            if src.exists() and src.resolve() != dest.resolve():
                shutil.copy2(src, dest)
                logger.info("Branding-Asset kopiert: %s -> %s", src, dest)
                break


def _to_data(row: AppSettings) -> SettingsData:
    return SettingsData(
        company_name=row.company_name or "",
        company_street=row.company_street or "",
        company_zip_code=row.company_zip_code or "",
        company_city=row.company_city or "",
        company_country=row.company_country or "Deutschland",
        company_phone=row.company_phone or "",
        company_email=row.company_email or "",
        company_website=row.company_website or "",
        tax_id=row.tax_id or "",
        vat_id=row.vat_id or "",
        bank_name=row.bank_name or "",
        bank_iban=row.bank_iban or "",
        bank_bic=row.bank_bic or "",
        logo_path=row.logo_path,
        watermark_path=getattr(row, "watermark_path", None),
        background_color=row.background_color or "#FFFFFF",
        background_image_path=row.background_image_path,
        sample_invoice_path=row.sample_invoice_path,
        next_invoice_number=int(getattr(row, "next_invoice_number", 1) or 1),
        default_vat_rate=row.default_vat_rate or "19.00",
        invoice_footer=row.invoice_footer or "",
        email_subject_template=row.email_subject_template
        or "Rechnung {invoice_number}",
        email_body_template=row.email_body_template
        or (
            "Guten Tag,\n\n"
            "anbei erhalten Sie die Rechnung {invoice_number}.\n\n"
            "Mit freundlichen Grüßen"
        ),
    )


def _apply(row: AppSettings, data: SettingsData) -> None:
    row.company_name = data.company_name.strip()
    row.company_street = data.company_street.strip()
    row.company_zip_code = data.company_zip_code.strip()
    row.company_city = data.company_city.strip()
    row.company_country = data.company_country.strip() or "Deutschland"
    row.company_phone = data.company_phone.strip()
    row.company_email = data.company_email.strip()
    row.company_website = data.company_website.strip()
    row.tax_id = data.tax_id.strip()
    row.vat_id = data.vat_id.strip()
    row.bank_name = data.bank_name.strip()
    row.bank_iban = data.bank_iban.strip().replace(" ", "")
    row.bank_bic = data.bank_bic.strip()
    row.logo_path = data.logo_path
    row.watermark_path = data.watermark_path
    row.background_color = data.background_color or "#FFFFFF"
    row.background_image_path = data.background_image_path
    row.default_vat_rate = data.default_vat_rate or "19.00"
    row.invoice_footer = data.invoice_footer
    row.email_subject_template = data.email_subject_template
    row.email_body_template = data.email_body_template
    next_no = int(data.next_invoice_number)
    max_no = 10**INVOICE_NUMBER_SEQ_WIDTH - 1
    if next_no < 1 or next_no > max_no:
        raise SettingsServiceError(
            f"Nächste Rechnungsnummer muss zwischen 1 und {max_no} liegen."
        )
    row.next_invoice_number = next_no


def _seed_branding_if_empty(row: AppSettings) -> bool:
    """Setzt Logo/Wasserzeichen/Hintergrund einmalig, wenn leer."""
    ensure_branding_assets()
    changed = False
    if not row.logo_path and DEFAULT_LOGO.exists():
        row.logo_path = str(DEFAULT_LOGO)
        changed = True
    if not row.background_image_path and DEFAULT_BACKGROUND.exists():
        row.background_image_path = str(DEFAULT_BACKGROUND)
        changed = True
    # Tastatur-/Word-Wasserzeichen nicht automatisch setzen
    if getattr(row, "watermark_path", None):
        wm = str(row.watermark_path)
        if "wasserzeichen" in wm.lower() or wm.endswith("word_header_0_image1.jpeg"):
            row.watermark_path = None
            changed = True
    return changed


class SettingsService:
    """Singleton-Einstellungen (app_settings.id = 1)."""

    def get_settings(self) -> SettingsData:
        with session_scope() as session:
            row = session.get(AppSettings, 1)
            if row is None:
                row = AppSettings(id=1)
                session.add(row)
                session.flush()
                logger.info("Standardeinstellungen angelegt")
            changed = _seed_branding_if_empty(row)
            if changed:
                logger.info("Branding-Assets aktualisiert")
            return _to_data(row)

    def save_settings(self, data: SettingsData) -> None:
        if not data.company_name.strip():
            raise SettingsServiceError("Firmenname ist Pflicht für die Rechnung.")
        with session_scope() as session:
            row = session.get(AppSettings, 1)
            if row is None:
                row = AppSettings(id=1)
                session.add(row)
            _apply(row, data)
            logger.info("Einstellungen gespeichert")

    def store_upload(self, source: Path | str, *, kind: str) -> str:
        """Kopiert Logo/Hintergrund/Wasserzeichen in data/uploads."""
        ensure_data_dirs()
        src = Path(source)
        if not src.is_file():
            raise SettingsServiceError(f"Datei nicht gefunden: {src}")
        safe_kind = "".join(c for c in kind if c.isalnum() or c in ("_", "-")) or "file"
        dest = UPLOAD_DIR / f"{safe_kind}{src.suffix.lower()}"
        shutil.copy2(src, dest)
        logger.info("Upload gespeichert: %s", dest)
        return str(dest)
