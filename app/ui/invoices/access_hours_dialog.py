"""Formular: offene Access-Stunden wählen und als CSV / Rechnungspositionen übernehmen."""

from __future__ import annotations

import tempfile
from decimal import Decimal
from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.config import APP_NAME, EXPORT_DIR, ensure_data_dirs
from app.services.access_hours import (
    AccessCustomer,
    AccessHourRow,
    AccessHoursError,
    export_hours_csv,
    find_default_access_db,
    rows_to_imported_items,
)
from app.services.access_hours_worker import (
    dump_rows_to_access_hour_rows,
    load_dump,
    spawn_access_dump,
    spawn_access_mark,
)
from app.services.csv_import import ImportedItem


class AccessHoursDialog(QDialog):
    """Kunde aus Access wählen → Vorschau → CSV und/oder Import.

    Access wird in einem kurzen Hilfsprozess gelesen, damit die Hauptdatei
    nicht gesperrt bleibt (SharePoint-Verknüpfung).
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        rate_normal: Decimal = Decimal("0"),
        rate_after_hours: Decimal = Decimal("0"),
        prefer_import: bool = True,
    ) -> None:
        super().__init__(parent)
        self._rate_normal = rate_normal
        self._rate_after_hours = rate_after_hours
        self._prefer_import = prefer_import
        self._rows: list[AccessHourRow] = []
        self._imported: list[ImportedItem] = []
        self._csv_path: Path | None = None
        self._hours_by_customer: dict[int, list[AccessHourRow]] = {}
        self._qt = QSettings(APP_NAME, APP_NAME)
        self.setWindowTitle("Stunden aus Access / SharePoint")
        self._build_ui()
        from app.ui.window_geometry import restore_window

        restore_window(
            self,
            "access_hours",
            default_size=(900, 640),
            min_size=(720, 480),
        )
        self._init_db_path()
        self._reload_from_worker()

    def closeEvent(self, event) -> None:  # noqa: N802
        from app.ui.window_geometry import save_window

        save_window(self, "access_hours")
        super().closeEvent(event)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.addWidget(
            QLabel(
                "Offene Stunden (abger=0) aus ArbeitszeitenSP2013.accdb.\n"
                "Access wird nur kurz in einem Hilfsprozess geöffnet "
                "(keine Dauersperre der Datei)."
            )
        )

        form = QFormLayout()
        db_row = QHBoxLayout()
        self.db_path = QLabel("–")
        self.db_path.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        pick_db = QPushButton("Access-Datei…")
        pick_db.clicked.connect(self._pick_db)
        reload_btn = QPushButton("Neu laden")
        reload_btn.setToolTip("Access erneut kurz öffnen und Daten aktualisieren")
        reload_btn.clicked.connect(self._reload_from_worker)
        db_row.addWidget(self.db_path, stretch=1)
        db_row.addWidget(pick_db)
        db_row.addWidget(reload_btn)
        form.addRow("Datenbank", db_row)

        self.customer_combo = QComboBox()
        self.customer_combo.currentIndexChanged.connect(self._show_selected_hours)
        form.addRow("Kunde (Access)", self.customer_combo)

        self.mark_billed = QCheckBox(
            "Nach Übernahme in Access als abgerechnet markieren (abger=1)"
        )
        form.addRow("", self.mark_billed)
        root.addLayout(form)

        self.summary = QLabel("Keine Auswahl")
        root.addWidget(self.summary)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Datum", "Stunden", "Beschreibung"])
        self.table.setWordWrap(True)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        root.addWidget(self.table, stretch=1)

        buttons = QDialogButtonBox()
        self.btn_csv = buttons.addButton(
            "Nur CSV speichern…", QDialogButtonBox.ButtonRole.ActionRole
        )
        self.btn_import = buttons.addButton(
            "In Rechnung übernehmen", QDialogButtonBox.ButtonRole.AcceptRole
        )
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        self.btn_csv.clicked.connect(self._export_csv_only)
        self.btn_import.clicked.connect(self._accept_import)
        buttons.rejected.connect(self.reject)
        if not self._prefer_import:
            self.btn_import.setVisible(False)
        root.addWidget(buttons)

    def _init_db_path(self) -> None:
        stored = str(self._qt.value("access_db_path", "") or "")
        path = Path(stored) if stored else find_default_access_db()
        if path and path.is_file():
            self._set_db_path(path)
        else:
            self.db_path.setText("(bitte Access-Datei wählen)")

    def _set_db_path(self, path: Path) -> None:
        self.db_path.setText(str(path))
        self._qt.setValue("access_db_path", str(path))

    def _current_db(self) -> Path | None:
        text = self.db_path.text().strip()
        if not text or text.startswith("("):
            return None
        path = Path(text)
        return path if path.is_file() else None

    def _pick_db(self) -> None:
        start = self._current_db() or find_default_access_db() or Path.home()
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Access-Arbeitszeiten wählen",
            str(start if isinstance(start, Path) else Path.home()),
            "Access (*.accdb *.mdb)",
        )
        if not path:
            return
        self._set_db_path(Path(path))
        self._reload_from_worker()

    def _reload_from_worker(self) -> None:
        db = self._current_db()
        self.customer_combo.blockSignals(True)
        self.customer_combo.clear()
        self.customer_combo.blockSignals(False)
        self._hours_by_customer.clear()
        self._rows = []
        self._fill_table([])
        if db is None:
            self.summary.setText("Keine Access-Datei gewählt.")
            return

        self.summary.setText("Lade offene Stunden aus Access (Hilfsprozess)…")
        self.repaint()
        try:
            with tempfile.TemporaryDirectory(prefix="access_hours_") as tmp:
                out = Path(tmp) / "dump.json"
                spawn_access_dump(db, out)
                customers_raw, hours_raw = load_dump(out)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(
                self,
                "Access / SharePoint",
                f"{exc}\n\n"
                "Falls SharePoint hängt: Access kurz öffnen und schließen, "
                "dann hier „Neu laden“.",
            )
            self.summary.setText(str(exc))
            return

        if not customers_raw:
            self.summary.setText("Keine offenen (nicht abgerechneten) Stunden gefunden.")
            return

        self.customer_combo.blockSignals(True)
        for raw in customers_raw:
            cust = AccessCustomer(
                id=int(raw["id"]),
                title=str(raw.get("title") or ""),
                unbilled_count=int(raw.get("unbilled_count") or 0),
            )
            rows = dump_rows_to_access_hour_rows(hours_raw.get(str(cust.id), []))
            self._hours_by_customer[cust.id] = rows
            label = f"{cust.title}  ({len(rows)} offen)"
            self.customer_combo.addItem(label, cust)
        self.customer_combo.blockSignals(False)
        self.customer_combo.setCurrentIndex(0)
        self._show_selected_hours()

    def _selected_customer(self) -> AccessCustomer | None:
        data = self.customer_combo.currentData()
        return data if isinstance(data, AccessCustomer) else None

    def _show_selected_hours(self) -> None:
        cust = self._selected_customer()
        if cust is None:
            self._rows = []
            self._fill_table([])
            self.summary.setText("Keine Auswahl")
            return
        self._rows = list(self._hours_by_customer.get(cust.id, []))
        total = sum((r.hours for r in self._rows), Decimal("0"))
        self.summary.setText(
            f"{cust.title}: {len(self._rows)} Einträge · {total:g} Stunden offen"
        )
        self._fill_table(self._rows)

    def _fill_table(self, rows: list[AccessHourRow]) -> None:
        self.table.setRowCount(0)
        for row in rows:
            r = self.table.rowCount()
            self.table.insertRow(r)
            self.table.setItem(
                r, 0, QTableWidgetItem(row.work_date.strftime("%d.%m.%Y"))
            )
            self.table.setItem(
                r, 1, QTableWidgetItem(f"{row.hours:g}".replace(".", ","))
            )
            self.table.setItem(r, 2, QTableWidgetItem(row.description))
        self.table.resizeRowsToContents()

    def _ensure_rows(self) -> bool:
        if not self._rows:
            QMessageBox.information(
                self, "Access", "Keine offenen Stunden für diesen Kunden."
            )
            return False
        return True

    def _export_csv_only(self) -> None:
        if not self._ensure_rows():
            return
        cust = self._selected_customer()
        ensure_data_dirs()
        safe = "".join(
            c for c in (cust.title if cust else "kunde") if c.isalnum() or c in "-_"
        ) or "kunde"
        suggested = EXPORT_DIR / f"stunden_{safe}.csv"
        path, _ = QFileDialog.getSaveFileName(
            self, "CSV speichern", str(suggested), "CSV (*.csv)"
        )
        if not path:
            return
        target = Path(path)
        if target.suffix.lower() != ".csv":
            target = target.with_suffix(".csv")
        try:
            self._csv_path = export_hours_csv(self._rows, target)
        except OSError as exc:
            QMessageBox.warning(self, "CSV", str(exc))
            return
        if self.mark_billed.isChecked():
            self._try_mark_billed()
        QMessageBox.information(self, "CSV", f"Gespeichert:\n{self._csv_path}")

    def _accept_import(self) -> None:
        if not self._ensure_rows():
            return
        self._imported = rows_to_imported_items(
            self._rows,
            rate_normal=self._rate_normal,
            rate_after_hours=self._rate_after_hours,
        )
        cust = self._selected_customer()
        ensure_data_dirs()
        safe = "".join(
            c for c in (cust.title if cust else "kunde") if c.isalnum() or c in "-_"
        ) or "kunde"
        try:
            self._csv_path = export_hours_csv(
                self._rows, EXPORT_DIR / f"stunden_{safe}_import.csv"
            )
        except OSError:
            self._csv_path = None
        if self.mark_billed.isChecked():
            self._try_mark_billed()
        self.accept()

    def _try_mark_billed(self) -> None:
        db = self._current_db()
        if db is None:
            return
        ids = [r.access_id for r in self._rows]
        try:
            spawn_access_mark(db, ids)
            QMessageBox.information(
                self,
                "Access",
                f"{len(ids)} Zeile(n) in Access als abgerechnet markiert.",
            )
        except AccessHoursError as exc:
            QMessageBox.warning(self, "Access", str(exc))

    @property
    def imported_items(self) -> list[ImportedItem]:
        return list(self._imported)

    @property
    def csv_path(self) -> Path | None:
        return self._csv_path
