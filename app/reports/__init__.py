"""PDF- und ZUGFeRD-/Factur-X-Erzeugung (Lazy-Imports für schnellen Start)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.reports.invoice_export import InvoiceExportError, InvoiceExportService

__all__ = ["InvoiceExportError", "InvoiceExportService"]


def __getattr__(name: str):
    if name in {"InvoiceExportError", "InvoiceExportService"}:
        from app.reports import invoice_export

        return getattr(invoice_export, name)
    raise AttributeError(name)
