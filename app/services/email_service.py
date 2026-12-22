"""E-Mail-Versand über Windows MAPI (Outlook / win32com)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.db.session import session_scope
from app.models.customer import Customer
from app.models.invoice import Invoice, InvoiceStatus
from app.services.invoice_service import InvoiceService, InvoiceServiceError
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)


class EmailServiceError(Exception):
    """Fehler beim E-Mail-Versand."""


@dataclass
class EmailDraft:
    invoice_id: int
    invoice_number: str
    to_address: str
    subject: str
    body: str
    attachment_path: str
    customer_name: str = ""


class EmailService:
    """Bereitet Outlook-Mails vor und markiert Rechnungen als versendet."""

    def __init__(
        self,
        *,
        invoice_service: InvoiceService | None = None,
        settings_service: SettingsService | None = None,
        export_service=None,
    ) -> None:
        self._invoices = invoice_service or InvoiceService()
        self._settings = settings_service or SettingsService()
        self._export = export_service

    def _get_export(self):
        if self._export is None:
            from app.reports.invoice_export import InvoiceExportService

            self._export = InvoiceExportService(
                invoice_service=self._invoices,
                settings_service=self._settings,
            )
        return self._export

    def prepare_draft(self, invoice_id: int) -> EmailDraft:
        """Stellt Empfänger, Betreff, Text und Anhang zusammen (PDF bei Bedarf erzeugen)."""
        try:
            invoice = self._invoices.get_invoice(invoice_id)
        except InvoiceServiceError as exc:
            raise EmailServiceError(str(exc)) from exc

        to_address = self._resolve_recipient(invoice.customer_id)
        if not to_address:
            raise EmailServiceError(
                "Keine Empfänger-E-Mail beim Kunden hinterlegt. "
                "Bitte in der Kundenverwaltung ergänzen."
            )

        pdf_path = invoice.pdf_path
        if not pdf_path or not Path(pdf_path).is_file():
            from app.reports.invoice_export import InvoiceExportError

            try:
                generated = self._get_export().export_pdf(invoice_id)
                pdf_path = str(generated)
                invoice = self._invoices.get_invoice(invoice_id)
            except InvoiceExportError as exc:
                raise EmailServiceError(
                    f"PDF für den Versand konnte nicht erzeugt werden: {exc}"
                ) from exc

        settings = self._settings.get_settings()
        context = {
            "invoice_number": invoice.invoice_number,
            "customer_name": invoice.customer_name,
            "company_name": settings.company_name,
            "net_total": f"{invoice.net_total:.2f}",
            "gross_total": f"{invoice.gross_total:.2f}",
            "invoice_date": invoice.invoice_date.strftime("%d.%m.%Y"),
        }
        subject = self._format_template(
            settings.email_subject_template or "Rechnung {invoice_number}",
            context,
        )
        body = self._format_template(
            settings.email_body_template
            or (
                "Guten Tag,\n\n"
                "anbei erhalten Sie die Rechnung {invoice_number}.\n\n"
                "Mit freundlichen Grüßen"
            ),
            context,
        )
        if settings.company_name and settings.company_name not in body:
            body = f"{body}\n{settings.company_name}"

        return EmailDraft(
            invoice_id=invoice_id,
            invoice_number=invoice.invoice_number,
            to_address=to_address,
            subject=subject,
            body=body,
            attachment_path=pdf_path or "",
            customer_name=invoice.customer_name,
        )

    def send_via_outlook(
        self,
        draft: EmailDraft,
        *,
        display: bool = True,
    ) -> None:
        """
        Erstellt eine Outlook-Mail per MAPI.

        display=True  → Entwurf in Outlook öffnen (empfohlen)
        display=False → sofort senden (Outlook muss konfiguriert sein)
        """
        if not draft.to_address.strip():
            raise EmailServiceError("Empfänger fehlt.")
        attachment = Path(draft.attachment_path)
        if not attachment.is_file():
            raise EmailServiceError(f"Anhang nicht gefunden:\n{attachment}")

        try:
            import win32com.client  # type: ignore
        except ImportError as exc:
            raise EmailServiceError(
                "pywin32 ist nicht installiert. Bitte: pip install pywin32"
            ) from exc

        try:
            outlook = win32com.client.Dispatch("Outlook.Application")
            mail = outlook.CreateItem(0)  # olMailItem
            mail.To = draft.to_address.strip()
            mail.Subject = draft.subject
            mail.Body = draft.body
            mail.Attachments.Add(str(attachment.resolve()))
            if display:
                mail.Display(True)
                logger.info(
                    "Outlook-Entwurf geöffnet: invoice=%s to=%s",
                    draft.invoice_number,
                    draft.to_address,
                )
            else:
                mail.Send()
                logger.info(
                    "Outlook-Mail gesendet: invoice=%s to=%s",
                    draft.invoice_number,
                    draft.to_address,
                )
        except Exception as exc:  # noqa: BLE001
            logger.exception("MAPI/Outlook-Versand fehlgeschlagen")
            raise EmailServiceError(
                "Outlook/MAPI-Fehler. Ist Microsoft Outlook installiert und "
                f"eingerichtet?\n\nDetails: {exc}"
            ) from exc

    def mark_sent(self, invoice_id: int) -> None:
        with session_scope() as session:
            invoice = session.get(Invoice, invoice_id)
            if invoice is None:
                raise EmailServiceError(f"Rechnung #{invoice_id} nicht gefunden.")
            invoice.status = InvoiceStatus.SENT
            logger.info(
                "Rechnung als versendet markiert: %s", invoice.invoice_number
            )

    def _resolve_recipient(self, customer_id: int) -> str:
        with session_scope() as session:
            customer = session.scalar(
                select(Customer)
                .options(selectinload(Customer.contacts))
                .where(Customer.id == customer_id)
            )
            if customer is None:
                return ""
            if customer.email and customer.email.strip():
                return customer.email.strip()
            for contact in customer.contacts:
                if contact.email and contact.email.strip():
                    return contact.email.strip()
            return ""

    @staticmethod
    def _format_template(template: str, context: dict[str, str]) -> str:
        try:
            return template.format(**context)
        except (KeyError, ValueError, IndexError):
            # Unbekannte Platzhalter nicht hart abbrechen
            result = template
            for key, value in context.items():
                result = result.replace("{" + key + "}", value)
            return result
