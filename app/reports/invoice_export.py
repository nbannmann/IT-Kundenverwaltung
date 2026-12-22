"""Orchestrierung: visuelle PDF + Factur-X-XML → ZUGFeRD-PDF."""

from __future__ import annotations

import logging
import re
import tempfile
from pathlib import Path

from facturx import generate_from_file

from app.config import EXPORT_DIR, ensure_data_dirs
from app.reports.facturx_builder import FacturXBuildError, generate_facturx_xml
from app.reports.pdf_layout import build_invoice_pdf_bytes
from app.services.invoice_service import InvoiceData, InvoiceService, InvoiceServiceError
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)


class InvoiceExportError(Exception):
    """PDF-/ZUGFeRD-Export fehlgeschlagen."""


def invoice_pdf_filename(invoice_number: str, customer_name: str) -> str:
    """Dateiname: {Rechnungsnummer}_{Kunde}.pdf"""
    safe = re.sub(r'[<>:"/\\|?*]', "", (customer_name or "").strip()) or "Kunde"
    safe = re.sub(r"\s+", " ", safe).strip(" .")
    return f"{invoice_number}_{safe}.pdf"


class InvoiceExportService:
    """Erzeugt ZUGFeRD/Factur-X-PDFs und speichert den Pfad an der Rechnung."""

    def __init__(
        self,
        *,
        invoice_service: InvoiceService | None = None,
        settings_service: SettingsService | None = None,
    ) -> None:
        self._invoices = invoice_service or InvoiceService()
        self._settings = settings_service or SettingsService()

    def export_pdf(self, invoice_id: int, *, output_path: Path | None = None) -> Path:
        ensure_data_dirs()
        try:
            invoice = self._invoices.get_invoice(invoice_id)
        except InvoiceServiceError as exc:
            raise InvoiceExportError(str(exc)) from exc

        settings = self._settings.get_settings()
        if not settings.company_name.strip():
            raise InvoiceExportError(
                "Bitte zuerst Firmendaten unter Einstellungen speichern."
            )
        if not invoice.items:
            raise InvoiceExportError("Rechnung ohne Positionen – bitte zuerst erfassen.")

        due_days = 14
        try:
            due_days = self._invoices.get_customer_payment_terms(invoice.customer_id)
        except InvoiceServiceError:
            pass

        try:
            visual_pdf = build_invoice_pdf_bytes(
                invoice, settings, payment_terms_days=due_days
            )
            xml_bytes = generate_facturx_xml(invoice, settings, due_days=due_days)
        except FacturXBuildError as exc:
            raise InvoiceExportError(str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            logger.exception("PDF-Erzeugung fehlgeschlagen")
            raise InvoiceExportError(f"PDF-Erzeugung fehlgeschlagen: {exc}") from exc

        target = output_path or (
            EXPORT_DIR
            / invoice_pdf_filename(invoice.invoice_number, invoice.customer_name)
        )
        target.parent.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix="fx_") as tmp:
            tmp_dir = Path(tmp)
            base_pdf = tmp_dir / "base.pdf"
            xml_file = tmp_dir / "factur-x.xml"
            base_pdf.write_bytes(visual_pdf)
            xml_file.write_bytes(xml_bytes)
            try:
                generate_from_file(
                    str(base_pdf),
                    str(xml_file),
                    flavor="factur-x",
                    level="en16931",
                    check_xsd=True,
                    output_pdf_file=str(target),
                    pdf_metadata={
                        "author": settings.company_name,
                        "title": f"Rechnung {invoice.invoice_number}",
                        "subject": "Factur-X / ZUGFeRD EN 16931",
                    },
                )
            except Exception as exc:  # noqa: BLE001
                logger.exception("Factur-X-Einbettung fehlgeschlagen")
                raise InvoiceExportError(
                    f"ZUGFeRD-Einbettung fehlgeschlagen: {exc}"
                ) from exc

        self._invoices.mark_pdf_exported(invoice_id, str(target))
        logger.info("ZUGFeRD-PDF gespeichert: %s", target)
        return target
