"""Einfache SQLite-Spalten-Migrationen für bestehende Installationen."""

from __future__ import annotations

import logging

from sqlalchemy import text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

# table -> [(column, ddl_type_with_default)]
_REQUIRED_COLUMNS: dict[str, list[tuple[str, str]]] = {
    "contacts": [
        ("mobile", "VARCHAR(64) DEFAULT ''"),
    ],
    "customers": [
        ("payment_terms_days", "INTEGER NOT NULL DEFAULT 14"),
        ("billing_contact_name", "VARCHAR(255) DEFAULT ''"),
    ],
    "invoices": [
        ("bill_to_contact_name", "VARCHAR(255) DEFAULT ''"),
    ],
    "app_settings": [
        ("next_invoice_number", "INTEGER NOT NULL DEFAULT 1"),
        ("watermark_path", "VARCHAR(1024)"),
    ],
}


def _existing_columns(engine: Engine, table: str) -> set[str]:
    with engine.connect() as conn:
        rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
    return {row[1] for row in rows}


def migrate_schema(engine: Engine) -> None:
    """Fügt fehlende Spalten hinzu (idempotent)."""
    with engine.begin() as conn:
        tables = {
            r[0]
            for r in conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='table'")
            ).fetchall()
        }
        for table, columns in _REQUIRED_COLUMNS.items():
            if table not in tables:
                continue
            existing = {
                row[1]
                for row in conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
            }
            for col_name, col_ddl in columns:
                if col_name in existing:
                    continue
                sql = f"ALTER TABLE {table} ADD COLUMN {col_name} {col_ddl}"
                conn.execute(text(sql))
                logger.info("Migration: %s", sql)
