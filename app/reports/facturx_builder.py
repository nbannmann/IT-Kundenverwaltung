"""Factur-X / ZUGFeRD (EN 16931) XML aus Rechnungsdaten."""

from __future__ import annotations

import logging
from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from facturx import generate_xml

from app.models.invoice_item import InvoiceItemType
from app.services.invoice_service import InvoiceData
from app.services.settings_service import SettingsData

logger = logging.getLogger(__name__)


class FacturXBuildError(Exception):
    """XML konnte nicht erzeugt/validiert werden."""


def _country_code(country: str) -> str:
    mapping = {
        "deutschland": "DE",
        "germany": "DE",
        "de": "DE",
        "österreich": "AT",
        "austria": "AT",
        "schweiz": "CH",
        "switzerland": "CH",
    }
    key = (country or "").strip().lower()
    if len(key) == 2:
        return key.upper()
    return mapping.get(key, "DE")


def _money(value: Decimal | str | float) -> str:
    return f"{Decimal(value).quantize(Decimal('0.01')):.2f}"


def _qty(value: Decimal) -> str:
    q = Decimal(value).normalize()
    text = format(q, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _unit_code(unit: str, item_type: InvoiceItemType) -> str:
    u = (unit or "").strip().lower()
    if item_type in (InvoiceItemType.HOUR_NORMAL, InvoiceItemType.HOUR_AFTER_HOURS):
        return "HUR"
    if u in {"h", "std", "stunde", "stunden", "hour", "hours"}:
        return "HUR"
    return "C62"  # Stück


def _vat_category(vat_rate: Decimal) -> str:
    if vat_rate == 0:
        return "Z"
    return "S"


def build_en16931_dict(
    invoice: InvoiceData,
    settings: SettingsData,
    *,
    due_days: int = 14,
) -> dict[str, Any]:
    """Erzeugt data_dict für facturx.generate_xml (Profil en16931)."""
    if not settings.company_name.strip():
        raise FacturXBuildError(
            "Firmendaten fehlen – bitte unter Einstellungen hinterlegen."
        )
    if not invoice.items:
        raise FacturXBuildError("Rechnung hat keine Positionen.")

    vat_rate = Decimal(invoice.vat_rate)
    cat = _vat_category(vat_rate)
    due = invoice.invoice_date + timedelta(days=due_days)

    seller: dict[str, Any] = {
        "name": settings.company_name,
        "addr_l1": settings.company_street or "–",
        "postcode": settings.company_zip_code or "00000",
        "city": settings.company_city or "–",
        "country_code": _country_code(settings.company_country),
    }
    if settings.vat_id:
        seller["vat_identifier"] = settings.vat_id.replace(" ", "")
    if settings.tax_id:
        seller["tax_identifier"] = settings.tax_id
    contacts = []
    if settings.company_email or settings.company_phone:
        contacts.append(
            {
                "name": settings.company_name,
                "phone": settings.company_phone or None,
                "email": settings.company_email or None,
            }
        )
    if contacts:
        seller["contacts"] = contacts

    buyer: dict[str, Any] = {
        "name": invoice.bill_to_name or invoice.customer_name or "Kunde",
        "addr_l1": invoice.bill_to_street or "–",
        "postcode": invoice.bill_to_zip_code or "00000",
        "city": invoice.bill_to_city or "–",
        "country_code": _country_code(invoice.bill_to_country or "Deutschland"),
    }
    contact_name = getattr(invoice, "bill_to_contact_name", "") or ""
    if contact_name:
        buyer["contacts"] = [{"name": contact_name}]

    lines: list[dict[str, Any]] = []
    for item in invoice.items:
        lines.append(
            {
                "BT-126": str(item.position),
                "BT-153": item.description[:500],
                "BT-129": _qty(item.quantity),
                "BT-130": _unit_code(item.unit, item.item_type),
                "BT-146": _money(item.unit_price),
                "BT-131": _money(item.line_net),
                "BT-151": cat,
                "BT-152": _money(vat_rate),
            }
        )

    data: dict[str, Any] = {
        "BT-1": invoice.invoice_number,
        "BT-2": invoice.invoice_date,
        "BT-3": "380",
        "BT-5": "EUR",
        "BT-9": due,
        "BT-20": f"{due_days} Tage netto",
        "BT-24": "urn:cen.eu:en16931:2017",
        "BT-72": invoice.period_end,  # Liefer-/Leistungsdatum (Header)
        "BT-73": invoice.period_start,
        "BT-74": invoice.period_end,
        "BG-4": seller,
        "BG-7": buyer,
        "BT-81": "30",  # Überweisung
        "BT-82": "Überweisung",
        "BG-23": [
            {
                "BT-116": _money(invoice.net_total),
                "BT-117": _money(invoice.vat_total),
                "BT-118": cat,
                "BT-119": _money(vat_rate),
            }
        ],
        "BT-106": _money(invoice.net_total),
        "BT-109": _money(invoice.net_total),
        "BT-110": _money(invoice.vat_total),
        "BT-112": _money(invoice.gross_total),
        "BT-115": _money(invoice.gross_total),
        "BG-25": lines,
    }

    if settings.bank_iban:
        data["BT-84"] = settings.bank_iban.replace(" ", "")
    if settings.company_name:
        data["BT-85"] = settings.company_name
    if settings.bank_bic:
        data["BT-86"] = settings.bank_bic.replace(" ", "")

    if invoice.notes:
        data["BG-1"] = [{"BT-22": invoice.notes[:1000]}]
    if settings.invoice_footer:
        data.setdefault("BG-1", []).append({"BT-22": settings.invoice_footer[:1000]})

    # 0 % MwSt.: Exemption Reason (vereinfacht)
    if cat == "Z":
        data["BG-23"][0]["BT-120"] = "Steuerbefreit / 0 % MwSt."
        for line in lines:
            line.pop("BT-152", None)

    return data


def generate_facturx_xml(
    invoice: InvoiceData,
    settings: SettingsData,
    *,
    due_days: int = 14,
) -> bytes:
    """Validiertes Factur-X CII-XML (EN 16931)."""
    data_dict = build_en16931_dict(invoice, settings, due_days=due_days)
    try:
        xml_bytes = generate_xml(
            deepcopy(data_dict),
            flavor="factur-x",
            level="en16931",
            check_xsd=True,
            check_schematron=False,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Factur-X-XML-Generierung fehlgeschlagen")
        raise FacturXBuildError(f"ZUGFeRD/Factur-X-XML ungültig: {exc}") from exc
    logger.info(
        "Factur-X-XML erzeugt für Rechnung %s (%s Bytes)",
        invoice.invoice_number,
        len(xml_bytes),
    )
    return xml_bytes
