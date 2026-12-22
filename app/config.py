"""Anwendungskonfiguration und Pfade."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

APP_NAME = "IT-Kundenverwaltung"
APP_VERSION = "1.0.0"


def _app_base_dir() -> Path:
    """Projekt- bzw. EXE-Verzeichnis (schreibbar für data/)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _bundle_dir() -> Path | None:
    """PyInstaller-Extraktverzeichnis (_MEIPASS) für gebündelte Ressourcen."""
    meipass = getattr(sys, "_MEIPASS", None)
    return Path(meipass) if meipass else None


BASE_DIR = _app_base_dir()

# Lokale Daten (DB, Logs, Uploads) – neben EXE bzw. im Projekt
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "app.db"
LOG_DIR = DATA_DIR / "logs"
UPLOAD_DIR = DATA_DIR / "uploads"
EXPORT_DIR = DATA_DIR / "exports"
TEMPLATE_DIR = DATA_DIR / "templates"

# MwSt. Standard (Deutschland)
DEFAULT_VAT_RATE = 19.0

# Rechnungsnummern: YYYYMM + laufende Nummer (max. 4 Stellen)
# Beispiel: next=827 → 202611827
INVOICE_NUMBER_SEQ_WIDTH = 4

BUSINESS_HOURS_HINT = "Mo–Fr Tagsüber = normal; Abends/Wochenende = außerhalb"


def ensure_data_dirs() -> None:
    """Legt benötigte Datenverzeichnisse an und kopiert Bundled-Assets bei Bedarf."""
    for path in (DATA_DIR, LOG_DIR, UPLOAD_DIR, EXPORT_DIR, TEMPLATE_DIR):
        path.mkdir(parents=True, exist_ok=True)

    bundle = _bundle_dir()
    if bundle is None:
        return

    for relative in (
        ("data/templates", TEMPLATE_DIR),
        ("data/uploads", UPLOAD_DIR),
    ):
        bundled = bundle / relative[0]
        dest_dir = relative[1]
        if not bundled.is_dir():
            continue
        for src in bundled.iterdir():
            if not src.is_file():
                continue
            # Nur Standard-Branding/Vorlagen – keine Nutzer-Uploads überschreiben
            if src.name.startswith("_"):
                continue
            dest = dest_dir / src.name
            if not dest.exists():
                shutil.copy2(src, dest)


def database_url() -> str:
    """SQLAlchemy-URL für die lokale SQLite-Datei."""
    ensure_data_dirs()
    return f"sqlite:///{DB_PATH.as_posix()}"
