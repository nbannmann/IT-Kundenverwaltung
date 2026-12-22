"""Rechnungs-UI (Lazy-Exports)."""

from __future__ import annotations

__all__ = [
    "InvoiceCreateDialog",
    "InvoiceEditorDialog",
    "InvoiceEmailDialog",
    "InvoiceListPage",
]


def __getattr__(name: str):
    if name == "InvoiceCreateDialog":
        from app.ui.invoices.create_dialog import InvoiceCreateDialog

        return InvoiceCreateDialog
    if name == "InvoiceEditorDialog":
        from app.ui.invoices.editor_dialog import InvoiceEditorDialog

        return InvoiceEditorDialog
    if name == "InvoiceEmailDialog":
        from app.ui.invoices.email_dialog import InvoiceEmailDialog

        return InvoiceEmailDialog
    if name == "InvoiceListPage":
        from app.ui.invoices.list_page import InvoiceListPage

        return InvoiceListPage
    raise AttributeError(name)
