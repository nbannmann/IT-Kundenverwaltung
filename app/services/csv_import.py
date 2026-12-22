"""CSV-Import für Stunden- und Materialpositionen."""

from __future__ import annotations

import csv
import io
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Iterable, Optional

from app.models.invoice_item import InvoiceItemType

logger = logging.getLogger(__name__)


class CsvImportError(Exception):
    """Fehler beim Einlesen einer CSV-Datei."""


@dataclass
class ImportedItem:
    item_type: InvoiceItemType
    description: str
    quantity: Decimal
    unit_price: Decimal
    unit: str = "Stk"
    delivery_date: Optional[date] = None
    source: str = "csv"


def _normalize_header(name: str) -> str:
    return (
        name.strip()
        .lower()
        .replace(" ", "_")
        .replace("-", "_")
        .replace("ä", "ae")
        .replace("ö", "oe")
        .replace("ü", "ue")
        .replace("ß", "ss")
    )


def _normalize_newlines(value: str) -> str:
    """Access/CSV liefert oft \\r als Zeilenumbruch innerhalb von Feldern."""
    text = (value or "").replace("\r\n", "\n").replace("\r", "\n")
    # Mehrfach-Leerzeilen etwas glätten, Inhalt aber zeilenweise behalten
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _prettify_hour_description(value: str) -> str:
    """Macht Access-Kopfzeilen lesbarer und erhält Tätigkeitszeilen."""
    text = _normalize_newlines(value)
    # "02.11.2026-14:00Pause: 0" → eigene, klare Kopfzeile
    text = re.sub(
        r"(?m)^(\d{2}\.\d{2}\.\d{4})-(\d{1,2}:\d{2})\s*Pause:\s*([^\n]*)",
        r"\1, bis \2 Uhr, Pause: \3",
        text,
        count=1,
    )
    return text.strip()


def _open_dict_reader(path: Path) -> tuple[csv.DictReader, list[str]]:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise CsvImportError(f"Datei nicht lesbar: {path}") from exc
    except UnicodeDecodeError:
        try:
            text = path.read_text(encoding="cp1252")
        except UnicodeDecodeError as exc:
            raise CsvImportError(
                "Encoding unbekannt – bitte UTF-8 oder Windows-1252 verwenden."
            ) from exc

    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
    except csv.Error:
        dialect = csv.excel
        dialect.delimiter = ";" if sample.count(";") >= sample.count(",") else ","

    # StringIO statt splitlines(): mehrzeilige Anführungsfelder bleiben erhalten
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames:
        raise CsvImportError("CSV ohne Kopfzeile.")
    headers = [_normalize_header(h) for h in reader.fieldnames]
    reader.fieldnames = headers
    return reader, headers


def _parse_decimal(raw: str, field: str) -> Decimal:
    value = (raw or "").strip().replace("€", "").replace(" ", "").replace(",", ".")
    if not value:
        raise CsvImportError(f"Leerer Zahlenwert in Spalte '{field}'.")
    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise CsvImportError(f"Ungültige Zahl in Spalte '{field}': {raw!r}") from exc


def _parse_date(raw: str, field: str) -> Optional[date]:
    value = (raw or "").strip()
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise CsvImportError(
        f"Ungültiges Datum in Spalte '{field}': {raw!r} "
        "(erwartet YYYY-MM-DD oder TT.MM.JJJJ)"
    )


def _first(row: dict[str, str], *keys: str, keep_newlines: bool = False) -> str:
    for key in keys:
        if key in row and row[key] is not None and str(row[key]).strip() != "":
            raw = str(row[key])
            if keep_newlines:
                return _normalize_newlines(raw)
            return raw.strip()
    return ""


def _map_hour_type(raw: str) -> InvoiceItemType:
    key = _normalize_header(raw or "normal")
    after = {
        "after_hours",
        "afterhours",
        "ausserhalb",
        "ausserhalb_geschaeftszeiten",
        "abend",
        "wochenende",
        "nacht",
        "ah",
    }
    if key in after:
        return InvoiceItemType.HOUR_AFTER_HOURS
    return InvoiceItemType.HOUR_NORMAL


def _map_material_type(raw: str) -> InvoiceItemType:
    key = _normalize_header(raw or "other")
    if key in {"hardware", "hw", "geraet", "material"}:
        return InvoiceItemType.HARDWARE
    if key in {"software", "sw", "lizenz", "licence", "license"}:
        return InvoiceItemType.SOFTWARE
    return InvoiceItemType.OTHER


def import_hours_csv(
    path: Path | str,
    *,
    rate_normal: Decimal,
    rate_after_hours: Decimal,
) -> list[ImportedItem]:
    """
    Stunden-CSV.

    Erwartete Spalten (Aliase möglich):
      beschreibung|description, stunden|hours|menge|quantity,
      typ|type (normal|after_hours), optional einzelpreis|unit_price,
      optional datum|date (nur Beschreibungserweiterung)
    """
    file_path = Path(path)
    reader, headers = _open_dict_reader(file_path)
    required_any = {"beschreibung", "description", "text"}
    qty_any = {"stunden", "hours", "menge", "quantity", "anzahl"}
    if not required_any.intersection(headers):
        raise CsvImportError(
            "Stunden-CSV braucht eine Spalte 'beschreibung' (oder 'description')."
        )
    if not qty_any.intersection(headers):
        raise CsvImportError(
            "Stunden-CSV braucht eine Spalte 'stunden' (oder 'hours'/'menge')."
        )

    items: list[ImportedItem] = []
    for idx, row in enumerate(reader, start=2):
        if not any((v or "").strip() for v in row.values() if v is not None):
            continue
        description = _prettify_hour_description(
            _first(row, "beschreibung", "description", "text", keep_newlines=True)
        )
        work_date = _parse_date(_first(row, "datum", "date"), "datum")
        if not description:
            raise CsvImportError(f"Zeile {idx}: Beschreibung fehlt.")

        qty = _parse_decimal(_first(row, "stunden", "hours", "menge", "quantity", "anzahl"), "stunden")
        if qty <= 0:
            raise CsvImportError(f"Zeile {idx}: Stunden müssen > 0 sein.")

        item_type = _map_hour_type(_first(row, "typ", "type", "satz", "rate_type"))
        price_raw = _first(row, "einzelpreis", "unit_price", "preis", "stundensatz")
        if price_raw:
            unit_price = _parse_decimal(price_raw, "einzelpreis")
        else:
            unit_price = (
                rate_after_hours
                if item_type == InvoiceItemType.HOUR_AFTER_HOURS
                else rate_normal
            )

        items.append(
            ImportedItem(
                item_type=item_type,
                description=description,
                quantity=qty.quantize(Decimal("0.001")),
                unit_price=unit_price.quantize(Decimal("0.01")),
                unit="h",
                delivery_date=work_date,
            )
        )

    if not items:
        raise CsvImportError("Stunden-CSV enthält keine Datenzeilen.")
    logger.info("Stunden-CSV importiert: %s Positionen aus %s", len(items), file_path)
    return items


def import_materials_csv(path: Path | str) -> list[ImportedItem]:
    """
    Hardware/Software-CSV.

    Spalten: typ, beschreibung, menge, einzelpreis,
             optional lieferdatum, einheit
    """
    file_path = Path(path)
    reader, headers = _open_dict_reader(file_path)
    if not {"beschreibung", "description", "text"}.intersection(headers):
        raise CsvImportError("Material-CSV braucht 'beschreibung'.")
    if not {"einzelpreis", "unit_price", "preis", "price"}.intersection(headers):
        raise CsvImportError("Material-CSV braucht 'einzelpreis'.")

    items: list[ImportedItem] = []
    for idx, row in enumerate(reader, start=2):
        if not any((v or "").strip() for v in row.values() if v is not None):
            continue
        description = _first(
            row, "beschreibung", "description", "text", keep_newlines=True
        )
        if not description:
            raise CsvImportError(f"Zeile {idx}: Beschreibung fehlt.")

        qty_raw = _first(row, "menge", "quantity", "anzahl") or "1"
        qty = _parse_decimal(qty_raw, "menge")
        if qty <= 0:
            raise CsvImportError(f"Zeile {idx}: Menge muss > 0 sein.")

        unit_price = _parse_decimal(
            _first(row, "einzelpreis", "unit_price", "preis", "price"),
            "einzelpreis",
        )
        unit = _first(row, "einheit", "unit") or "Stk"
        delivery = _parse_date(
            _first(row, "lieferdatum", "delivery_date", "datum", "date"),
            "lieferdatum",
        )
        item_type = _map_material_type(_first(row, "typ", "type", "art"))

        items.append(
            ImportedItem(
                item_type=item_type,
                description=description,
                quantity=qty.quantize(Decimal("0.001")),
                unit_price=unit_price.quantize(Decimal("0.01")),
                unit=unit,
                delivery_date=delivery,
            )
        )

    if not items:
        raise CsvImportError("Material-CSV enthält keine Datenzeilen.")
    logger.info("Material-CSV importiert: %s Positionen aus %s", len(items), file_path)
    return items


def iter_sample_hour_rows() -> Iterable[dict[str, str]]:
    return [
        {
            "datum": "2026-12-01",
            "beschreibung": "Remote-Support Ticket #1001",
            "stunden": "2,5",
            "typ": "normal",
        },
        {
            "datum": "2026-12-02",
            "beschreibung": "Notfallabend Serverausfall",
            "stunden": "1,0",
            "typ": "after_hours",
        },
    ]


def iter_sample_material_rows() -> Iterable[dict[str, str]]:
    return [
        {
            "typ": "hardware",
            "beschreibung": "Netzwerk-Switch 24-Port",
            "menge": "1",
            "einzelpreis": "249,00",
            "lieferdatum": "05.12.2026",
            "einheit": "Stk",
        },
        {
            "typ": "software",
            "beschreibung": "Antivirus-Lizenz 12 Monate",
            "menge": "5",
            "einzelpreis": "18,50",
            "lieferdatum": "01.12.2026",
            "einheit": "Stk",
        },
    ]
