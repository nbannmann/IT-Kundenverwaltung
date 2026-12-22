"""
Access-Stunden in einem eigenen Prozess lesen.

SharePoint-Verknüpfungen in Access sperren die Datei im Prozess – ein zweiter
Zugriff in derselben EXE schlägt fehl. Deshalb: kurzer Hilfsprozess, der die
Daten holt und sich beendet (Sperre fällt weg).
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

from app.services.access_hours import (
    AccessHoursError,
    AccessHoursSession,
    AccessHourRow,
)


def _row_to_dict(row: AccessHourRow) -> dict:
    return {
        "access_id": row.access_id,
        "work_date": row.work_date.isoformat(),
        "hours": str(row.hours),
        "description": row.description,
        "item_type": row.item_type.value,
    }


def run_dump(db_path: Path, out_path: Path) -> int:
    """Kunden + alle offenen Stunden in eine JSON-Datei schreiben."""
    with AccessHoursSession(db_path, auto_refresh=False, read_only=True) as session:
        customers = session.list_customers_with_unbilled()
        hours_by_customer: dict[str, list[dict]] = {}
        for cust in customers:
            rows = session.fetch_unbilled_hours(customer_id=cust.id)
            hours_by_customer[str(cust.id)] = [_row_to_dict(r) for r in rows]
        payload = {
            "customers": [
                {
                    "id": c.id,
                    "title": c.title,
                    "unbilled_count": c.unbilled_count,
                }
                for c in customers
            ],
            "hours": hours_by_customer,
        }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


def run_mark(db_path: Path, ids: list[int]) -> int:
    with AccessHoursSession(db_path, auto_refresh=False, read_only=False) as session:
        session.mark_hours_billed(ids)
    return 0


def worker_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="access-worker")
    sub = parser.add_subparsers(dest="cmd", required=True)

    dump = sub.add_parser("dump")
    dump.add_argument("--db", required=True)
    dump.add_argument("--out", required=True)

    mark = sub.add_parser("mark")
    mark.add_argument("--db", required=True)
    mark.add_argument("--ids", required=True, help="Kommagetrennte Access-IDs")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "dump":
            return run_dump(Path(args.db), Path(args.out))
        if args.cmd == "mark":
            ids = [int(x) for x in str(args.ids).split(",") if x.strip()]
            return run_mark(Path(args.db), ids)
    except AccessHoursError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        print(f"Access-Worker-Fehler: {exc}", file=sys.stderr)
        return 3
    return 1


def spawn_access_dump(db_path: Path, out_path: Path, *, timeout: int = 120) -> None:
    """Startet Hilfsprozess und wartet auf JSON-Dump."""
    import subprocess

    cmd = [
        sys.executable,
        "--access-worker",
        "dump",
        "--db",
        str(db_path),
        "--out",
        str(out_path),
    ]
    # Dev-Modus: python main.py --access-worker ...
    if not getattr(sys, "frozen", False):
        main_py = Path(__file__).resolve().parents[2] / "main.py"
        cmd = [sys.executable, str(main_py), "--access-worker", "dump", "--db", str(db_path), "--out", str(out_path)]

    creationflags = 0
    if sys.platform == "win32":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        creationflags=creationflags,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip() or f"Exit {result.returncode}"
        raise AccessHoursError(detail)


def spawn_access_mark(db_path: Path, access_ids: list[int], *, timeout: int = 60) -> None:
    import subprocess

    if not access_ids:
        return
    ids = ",".join(str(i) for i in access_ids)
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--access-worker", "mark", "--db", str(db_path), "--ids", ids]
    else:
        main_py = Path(__file__).resolve().parents[2] / "main.py"
        cmd = [
            sys.executable,
            str(main_py),
            "--access-worker",
            "mark",
            "--db",
            str(db_path),
            "--ids",
            ids,
        ]

    creationflags = 0
    if sys.platform == "win32":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        creationflags=creationflags,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip() or f"Exit {result.returncode}"
        raise AccessHoursError(detail)


def load_dump(out_path: Path) -> tuple[list[dict], dict[str, list[dict]]]:
    data = json.loads(out_path.read_text(encoding="utf-8"))
    return data.get("customers") or [], data.get("hours") or {}


def dump_rows_to_access_hour_rows(raw_rows: list[dict]) -> list:
    from datetime import date

    from app.models.invoice_item import InvoiceItemType
    from app.services.access_hours import AccessHourRow

    rows: list[AccessHourRow] = []
    for raw in raw_rows:
        try:
            item_type = InvoiceItemType(raw.get("item_type") or "hour_normal")
        except ValueError:
            item_type = InvoiceItemType.HOUR_NORMAL
        rows.append(
            AccessHourRow(
                access_id=int(raw["access_id"]),
                work_date=date.fromisoformat(raw["work_date"]),
                hours=Decimal(str(raw["hours"])),
                description=str(raw.get("description") or ""),
                item_type=item_type,
            )
        )
    return rows
