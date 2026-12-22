"""Einstiegspunkt der Desktop-Anwendung."""

from __future__ import annotations

import logging
import sys
import traceback

from app.config import APP_NAME, APP_VERSION, ensure_data_dirs
from app.db import init_db
from app.logging_setup import setup_logging


def _install_excepthook(logger: logging.Logger) -> None:
    def handle(exc_type, exc, tb) -> None:  # noqa: ANN001
        logger.critical(
            "Unbehandelter Fehler:\n%s",
            "".join(traceback.format_exception(exc_type, exc, tb)),
        )
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            if QApplication.instance() is not None:
                QMessageBox.critical(
                    None,
                    APP_NAME,
                    f"Unerwarteter Fehler:\n{exc}\n\nDetails stehen in data/logs/app.log.",
                )
        except Exception:  # noqa: BLE001
            pass
        sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = handle


def main() -> int:
    # Hilfsprozess für Access/SharePoint (eigene Prozesslebensdauer = keine Dateisperre)
    if len(sys.argv) >= 2 and sys.argv[1] == "--access-worker":
        from app.services.access_hours_worker import worker_main

        return worker_main(sys.argv[2:])

    logger = setup_logging()
    _install_excepthook(logger)
    ensure_data_dirs()
    logger.info("%s v%s startet", APP_NAME, APP_VERSION)

    try:
        init_db()
    except Exception:
        logger.exception("Datenbankinitialisierung fehlgeschlagen")
        return 1

    try:
        from PySide6.QtWidgets import QApplication

        from app.ui import MainWindow
    except ImportError:
        logger.exception("PySide6 fehlt – bitte: pip install -r requirements.txt")
        print("PySide6 ist nicht installiert. Bitte: pip install -r requirements.txt")
        return 1

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(APP_NAME)

    window = MainWindow()
    window.show()
    logger.info("Hauptfenster geöffnet")
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
