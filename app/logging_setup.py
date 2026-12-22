"""Zentrales Logging für die Desktop-Anwendung."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from app.config import APP_NAME, LOG_DIR, ensure_data_dirs


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """Konfiguriert Konsolen- und Datei-Logging und liefert den App-Logger."""
    ensure_data_dirs()

    logger = logging.getLogger(APP_NAME)
    if logger.handlers:
        return logger

    logger.setLevel(level)
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console = logging.StreamHandler()
    console.setLevel(level)
    console.setFormatter(formatter)
    logger.addHandler(console)

    file_handler = RotatingFileHandler(
        LOG_DIR / "app.log",
        maxBytes=2_000_000,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    # Weniger Rauschen von Drittbibliotheken
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

    logger.debug("Logging initialisiert (Datei: %s)", LOG_DIR / "app.log")
    return logger
