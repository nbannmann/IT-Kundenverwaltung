"""Geschäftslogik (Kunden, Rechnungen, Import, E-Mail)."""

from app.services.csv_import import CsvImportError, ImportedItem, import_hours_csv, import_materials_csv
from app.services.customer_service import (
    ContactData,
    CustomerData,
    CustomerService,
    CustomerServiceError,
    CustomerSummary,
)
from app.services.invoice_service import (
    InvoiceData,
    InvoiceItemData,
    InvoiceService,
    InvoiceServiceError,
    InvoiceSummary,
)
from app.services.overview_service import (
    CustomerRevenueRow,
    OverviewService,
    YearRevenue,
)
from app.services.settings_service import SettingsData, SettingsService, SettingsServiceError

# E-Mail bewusst lazy – zieht sonst factur-x/iso4217 beim App-Start
__all__ = [
    "CustomerRevenueRow",
    "ContactData",
    "CsvImportError",
    "CustomerData",
    "CustomerService",
    "CustomerServiceError",
    "CustomerSummary",
    "EmailDraft",
    "EmailService",
    "EmailServiceError",
    "ImportedItem",
    "InvoiceData",
    "InvoiceItemData",
    "InvoiceService",
    "InvoiceServiceError",
    "InvoiceSummary",
    "OverviewService",
    "SettingsData",
    "SettingsService",
    "SettingsServiceError",
    "YearRevenue",
    "import_hours_csv",
    "import_materials_csv",
]


def __getattr__(name: str):
    if name in {"EmailDraft", "EmailService", "EmailServiceError"}:
        from app.services import email_service

        return getattr(email_service, name)
    raise AttributeError(name)
