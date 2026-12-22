"""Stunden aus Access/SharePoint (ArbeitszeitenSP2013.accdb) lesen und als CSV exportieren."""

from __future__ import annotations

import csv
import logging
import time
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Callable, Optional, TypeVar

from app.config import BASE_DIR
from app.models.invoice_item import InvoiceItemType
from app.services.csv_import import ImportedItem

logger = logging.getLogger(__name__)

DEFAULT_ACCESS_CANDIDATES = [
    BASE_DIR / "ArbeitszeitenSP2013.accdb",
    Path.home() / "Documents" / "it-kundenverwaltung" / "ArbeitszeitenSP2013.accdb",
]

T = TypeVar("T")


class AccessHoursError(Exception):
    """Fehler beim Zugriff auf die Access-Arbeitszeiten."""


@dataclass
class AccessCustomer:
    id: int
    title: str
    unbilled_count: int = 0


@dataclass
class AccessHourRow:
    access_id: int
    work_date: date
    hours: Decimal
    description: str
    item_type: InvoiceItemType = InvoiceItemType.HOUR_NORMAL


def find_default_access_db() -> Optional[Path]:
    for path in DEFAULT_ACCESS_CANDIDATES:
        if path.is_file():
            return path
    return None


def _dao_engine():
    try:
        import win32timezone  # noqa: F401, WPS433
        import win32com.client  # noqa: WPS433
    except ImportError as exc:
        raise AccessHoursError(
            "pywin32 fehlt – Access-Anbindung nicht verfügbar "
            f"({exc})."
        ) from exc
    for prog_id in ("DAO.DBEngine.120", "DAO.DBEngine.36"):
        try:
            return win32com.client.Dispatch(prog_id)
        except Exception:  # noqa: BLE001
            continue
    raise AccessHoursError(
        "Microsoft Access Database Engine (DAO) nicht gefunden. "
        "Bitte Access oder Access Runtime installieren."
    )


def _sql_quote(value: str) -> str:
    return "'" + (value or "").replace("'", "''") + "'"


def _is_sharepoint_link_error(exc: BaseException) -> bool:
    text = str(exc).lower()
    return (
        "nicht finden" in text
        or "could not find" in text
        or "3011" in text
        or "kunden" in text
        and "objekt" in text
    )


def _as_datetime(value) -> datetime:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, date) and not isinstance(value, datetime):
        return datetime(value.year, value.month, value.day)
    try:
        return datetime(
            int(value.year),
            int(value.month),
            int(value.day),
            int(getattr(value, "hour", 0) or 0),
            int(getattr(value, "minute", 0) or 0),
            int(getattr(value, "second", 0) or 0),
        )
    except Exception:  # noqa: BLE001
        pass
    text = str(value).replace("+00:00", "").strip()
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%d.%m.%Y %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%d.%m.%Y %H:%M",
    ):
        try:
            return datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    raise AccessHoursError(f"Ungültiger Zeitstempel: {value!r}")


def _minutes_to_hours(minutes: Decimal) -> Decimal:
    """Wandelt Minuten in Dezimalstunden: 15 min = 0,25 h."""
    return (minutes / Decimal("60")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _pause_hours(raw) -> Decimal:
    if raw is None:
        return Decimal("0")
    minutes = Decimal(str(raw).replace(",", "."))
    return _minutes_to_hours(minutes)


def refresh_sharepoint_links(db_path: Path | str) -> None:
    """
    Entspricht Access schließen/öffnen: SharePoint-Verknüpfungen neu aufbauen.

    Öffnet die DB kurz über Access.Application und liest eine Testzeile.
    """
    path = Path(db_path)
    if not path.is_file():
        raise AccessHoursError(f"Access-Datei nicht gefunden:\n{path}")
    try:
        import pythoncom  # noqa: WPS433
        import win32com.client  # noqa: WPS433
    except ImportError as exc:
        raise AccessHoursError(f"pywin32 fehlt ({exc})") from exc

    pythoncom.CoInitialize()
    app = None
    try:
        logger.info("SharePoint-Verknüpfungen neu aufbauen: %s", path)
        app = win32com.client.DispatchEx("Access.Application")
        try:
            app.Visible = False
        except Exception:  # noqa: BLE001
            pass
        app.OpenCurrentDatabase(str(path))
        db = app.CurrentDb()
        try:
            db.TableDefs.Refresh()
        except Exception:  # noqa: BLE001
            pass
        # Verknüpfung anstoßen
        rs = db.OpenRecordset("SELECT TOP 1 [ID] FROM [Kunden]")
        rs.Close()
        app.CloseCurrentDatabase()
        logger.info("SharePoint-Refresh abgeschlossen")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Access.Application-Refresh fehlgeschlagen: %s", exc)
        raise AccessHoursError(
            "SharePoint-Verknüpfung konnte nicht neu aufgebaut werden.\n"
            "Bitte Access einmal manuell öffnen und wieder schließen, "
            f"dann erneut versuchen.\n\nDetails: {exc}"
        ) from exc
    finally:
        if app is not None:
            try:
                app.Quit()
            except Exception:  # noqa: BLE001
                pass
            try:
                del app
            except Exception:  # noqa: BLE001
                pass
        time.sleep(0.4)


class AccessHoursSession:
    """
    Kurze DAO-Sitzung. Bevorzugt read-only, damit Access parallel öffnen kann.

    Für wiederholte Zugriffe in der GUI bitte den Hilfsprozess
    ``access_hours_worker`` nutzen – sonst bleibt die SharePoint-Verknüpfung
    im Hauptprozess hängen.
    """

    def __init__(
        self,
        db_path: Path | str,
        *,
        auto_refresh: bool = True,
        read_only: bool = True,
    ) -> None:
        self.path = Path(db_path)
        self._read_only = read_only
        if not self.path.is_file():
            raise AccessHoursError(f"Access-Datei nicht gefunden:\n{self.path}")
        self._engine = _dao_engine()
        self._db = None
        self._open_db()
        if auto_refresh:
            try:
                _ = self._db.TableDefs.Count
                self._db.TableDefs.Refresh()
            except Exception:  # noqa: BLE001
                pass

    def _open_db(self) -> None:
        try:
            # OpenDatabase(name, exclusive=False, read_only=…)
            self._db = self._engine.OpenDatabase(
                str(self.path), False, bool(self._read_only)
            )
        except Exception as exc:  # noqa: BLE001
            raise AccessHoursError(
                f"Access-Datei konnte nicht geöffnet werden:\n{self.path}\n{exc}"
            ) from exc

    def reconnect(self, *, use_access_app: bool = False) -> None:
        """DB schließen und neu öffnen – optional mit Access.Application-Refresh."""
        self.close()
        if use_access_app:
            refresh_sharepoint_links(self.path)
        time.sleep(0.3)
        self._engine = _dao_engine()
        self._open_db()
        try:
            self._db.TableDefs.Refresh()
        except Exception:  # noqa: BLE001
            pass
        logger.info("Access-Sitzung neu geöffnet (%s)", self.path.name)

    def close(self) -> None:
        if self._db is not None:
            try:
                self._db.Close()
            except Exception:  # noqa: BLE001
                pass
            self._db = None
        try:
            del self._engine
        except Exception:  # noqa: BLE001
            pass
        self._engine = None
        try:
            import gc

            gc.collect()
        except Exception:  # noqa: BLE001
            pass

    def __enter__(self) -> AccessHoursSession:
        return self

    def __exit__(self, *args) -> None:  # noqa: ANN002
        self.close()

    def _with_retry(self, action: Callable[[], T], *, label: str) -> T:
        last_exc: BaseException | None = None
        for attempt in range(1, 4):
            try:
                return action()
            except AccessHoursError:
                raise
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if not _is_sharepoint_link_error(exc) or attempt >= 3:
                    break
                logger.warning(
                    "Access/SharePoint-Fehler bei %s (Versuch %s): %s – öffne neu",
                    label,
                    attempt,
                    exc,
                )
                # 1: nur DAO neu, 2: Access.Application-Refresh (wie manuell)
                try:
                    self.reconnect(use_access_app=(attempt >= 2))
                except AccessHoursError as refresh_exc:
                    last_exc = refresh_exc
                    break
        raise AccessHoursError(
            "SharePoint-Verknüpfung in Access ist hängengeblieben "
            "(Objekt 'Kunden'/'Arbeitszeiten' nicht gefunden).\n\n"
            "Wie in Access: Verbindung neu aufbauen – bitte nochmals "
            "„Stunden aus Access…“ öffnen.\n"
            "Falls es weiter scheitert: Access einmal öffnen und schließen.\n\n"
            f"Details: {last_exc}"
        ) from last_exc

    def list_customers_with_unbilled(self) -> list[AccessCustomer]:
        def _run() -> list[AccessCustomer]:
            sql = (
                "SELECT Kunden.ID, Kunden.Titel, Count(Arbeitszeiten.ID) AS n "
                "FROM Kunden INNER JOIN Arbeitszeiten "
                "ON Kunden.ID = Arbeitszeiten.Kunde "
                "WHERE Arbeitszeiten.abger=0 "
                "GROUP BY Kunden.ID, Kunden.Titel "
                "ORDER BY Kunden.Titel"
            )
            rs = self._db.OpenRecordset(sql)
            rows: list[AccessCustomer] = []
            try:
                while not rs.EOF:
                    title = rs.Fields("Titel").Value or ""
                    rows.append(
                        AccessCustomer(
                            id=int(rs.Fields("ID").Value),
                            title=str(title),
                            unbilled_count=int(rs.Fields("n").Value or 0),
                        )
                    )
                    rs.MoveNext()
            finally:
                rs.Close()
            return rows

        return self._with_retry(_run, label="Kundenliste")

    def fetch_unbilled_hours(
        self,
        *,
        customer_title: str | None = None,
        customer_id: int | None = None,
    ) -> list[AccessHourRow]:
        if customer_id is None and not customer_title:
            raise AccessHoursError("Kunde fehlt.")

        def _run() -> list[AccessHourRow]:
            kid = customer_id
            if kid is None:
                rs_k = self._db.OpenRecordset(
                    "SELECT ID FROM Kunden "
                    f"WHERE Titel={_sql_quote(customer_title or '')}"
                )
                try:
                    if rs_k.EOF:
                        raise AccessHoursError(
                            f"Kunde nicht gefunden: {customer_title!r}"
                        )
                    kid = int(rs_k.Fields("ID").Value)
                finally:
                    rs_k.Close()

            sql = (
                "SELECT Arbeitszeiten.ID, Arbeitszeiten.Von, Arbeitszeiten.Bis, "
                "Arbeitszeiten.Pause, Arbeitszeiten.[Tätigkeiten] "
                "FROM Kunden INNER JOIN Arbeitszeiten "
                "ON Kunden.ID = Arbeitszeiten.Kunde "
                f"WHERE Arbeitszeiten.abger=0 AND Kunden.ID={int(kid)} "
                "ORDER BY Arbeitszeiten.Von"
            )
            rs = self._db.OpenRecordset(sql)
            rows: list[AccessHourRow] = []
            try:
                while not rs.EOF:
                    von = _as_datetime(rs.Fields("Von").Value)
                    bis = _as_datetime(rs.Fields("Bis").Value)
                    pause_h = _pause_hours(rs.Fields("Pause").Value)
                    minutes = Decimal(str((bis - von).total_seconds() / 60.0))
                    hours = (_minutes_to_hours(minutes) - pause_h).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                    if hours <= 0:
                        rs.MoveNext()
                        continue
                    taet = rs.Fields("Tätigkeiten").Value or ""
                    taet_text = (
                        str(taet).replace("\r\n", "\n").replace("\r", "\n").strip()
                    )
                    head = (
                        f"{von.strftime('%H:%M')}-{bis.strftime('%H:%M')} "
                        f"Pause: {pause_h:g}"
                    )
                    description = (
                        f"{head}\n{taet_text}".strip() if taet_text else head
                    )
                    rows.append(
                        AccessHourRow(
                            access_id=int(rs.Fields("ID").Value),
                            work_date=von.date(),
                            hours=hours,
                            description=description,
                        )
                    )
                    rs.MoveNext()
            finally:
                rs.Close()
            return rows

        return self._with_retry(_run, label="Stunden laden")

    def mark_hours_billed(self, access_ids: list[int]) -> int:
        if not access_ids:
            return 0

        def _run() -> int:
            updated = 0
            for access_id in access_ids:
                sql = (
                    f"UPDATE Arbeitszeiten SET abger=1 "
                    f"WHERE ID={int(access_id)} AND abger=0"
                )
                self._db.Execute(sql)
                updated += 1
            return updated

        try:
            return self._with_retry(_run, label="abgerechnet markieren")
        except AccessHoursError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise AccessHoursError(
                f"Abgerechnet-Markierung fehlgeschlagen: {exc}"
            ) from exc


def list_customers_with_unbilled(db_path: Path | str) -> list[AccessCustomer]:
    with AccessHoursSession(db_path) as session:
        return session.list_customers_with_unbilled()


def fetch_unbilled_hours(
    db_path: Path | str,
    *,
    customer_title: str | None = None,
    customer_id: int | None = None,
) -> list[AccessHourRow]:
    with AccessHoursSession(db_path) as session:
        return session.fetch_unbilled_hours(
            customer_title=customer_title, customer_id=customer_id
        )


def mark_hours_billed(db_path: Path | str, access_ids: list[int]) -> int:
    with AccessHoursSession(db_path) as session:
        return session.mark_hours_billed(access_ids)


def rows_to_imported_items(
    rows: list[AccessHourRow],
    *,
    rate_normal: Decimal,
    rate_after_hours: Decimal,
) -> list[ImportedItem]:
    items: list[ImportedItem] = []
    for row in rows:
        unit_price = (
            rate_after_hours
            if row.item_type == InvoiceItemType.HOUR_AFTER_HOURS
            else rate_normal
        )
        desc = f"{row.work_date.strftime('%d.%m.%Y')}, {row.description}"
        items.append(
            ImportedItem(
                item_type=row.item_type,
                description=desc,
                quantity=row.hours,
                unit_price=unit_price.quantize(Decimal("0.01")),
                unit="h",
                delivery_date=row.work_date,
                source="access",
            )
        )
    return items


def export_hours_csv(rows: list[AccessHourRow], target: Path | str) -> Path:
    """Schreibt CSV im Import-Format Datum;stunden;Beschreibung;Typ."""
    path = Path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(["Datum", "stunden", "Beschreibung", "Typ"])
        for row in rows:
            typ = (
                "after_hours"
                if row.item_type == InvoiceItemType.HOUR_AFTER_HOURS
                else "normal"
            )
            writer.writerow(
                [
                    row.work_date.strftime("%d.%m.%Y"),
                    f"{row.hours:g}".replace(".", ","),
                    row.description,
                    typ,
                ]
            )
    logger.info("Access-Stunden als CSV exportiert: %s (%s Zeilen)", path, len(rows))
    return path
