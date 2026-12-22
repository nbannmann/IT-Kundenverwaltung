"""Editor für Entwurfsrechnungen inkl. Positionen und CSV-Import."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

import os

from pathlib import Path

from app.config import TEMPLATE_DIR
from app.models.invoice import InvoiceStatus
from app.models.invoice_item import InvoiceItemType
from app.reports.invoice_export import invoice_pdf_filename
from app.services.csv_import import CsvImportError, import_hours_csv, import_materials_csv
from app.services.invoice_service import (
    InvoiceData,
    InvoiceItemData,
    InvoiceService,
    InvoiceServiceError,
    compute_totals,
)
from app.ui.window_geometry import track_window_geometry

ITEM_TYPE_LABELS: dict[InvoiceItemType, str] = {
    InvoiceItemType.HOUR_NORMAL: "Stunden normal",
    InvoiceItemType.HOUR_AFTER_HOURS: "Stunden außerhalb",
    InvoiceItemType.HARDWARE: "Hardware",
    InvoiceItemType.SOFTWARE: "Software",
    InvoiceItemType.OTHER: "Sonstig",
}


class InvoiceEditorDialog(QDialog):
    """Manuelles Bearbeiten + CSV-Import nach Generierung der Nummer."""

    COL_TYPE = 0
    COL_DESC = 1
    COL_QTY = 2
    COL_UNIT = 3
    COL_PRICE = 4
    COL_NET = 5
    COL_DELIVERY = 6
    COL_SOURCE = 7

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        invoice_id: int,
        service: InvoiceService | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service or InvoiceService()
        self._export = None
        self._email = None
        self._invoice_id = invoice_id
        self._read_only = False
        self._rate_normal = Decimal("0.00")
        self._rate_after_hours = Decimal("0.00")
        self.setWindowTitle(f"Rechnung bearbeiten #{invoice_id}")
        self._build_ui()
        track_window_geometry(
            self,
            "invoice_editor",
            default_size=(1100, 780),
            min_size=(960, 680),
        )
        self._load()

    def _get_export(self):
        if self._export is None:
            from app.reports.invoice_export import InvoiceExportService

            self._export = InvoiceExportService(invoice_service=self._service)
        return self._export

    def _get_email(self):
        if self._email is None:
            from app.services.email_service import EmailService

            self._email = EmailService(
                invoice_service=self._service,
                export_service=self._get_export(),
            )
        return self._email

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)

        header = QGroupBox("Rechnungskopf")
        form = QFormLayout(header)
        self.number_label = QLabel("–")
        self.status_label = QLabel("–")
        self.customer_label = QLabel("–")
        self.period_start = QDateEdit()
        self.period_end = QDateEdit()
        self.invoice_date = QDateEdit()
        self.vat_edit = QComboBox()
        self.vat_edit.setEditable(True)
        self.vat_edit.addItems(["19.00", "7.00", "0.00"])
        for w in (self.period_start, self.period_end, self.invoice_date):
            w.setCalendarPopup(True)
            w.setDisplayFormat("dd.MM.yyyy")

        form.addRow("Nummer", self.number_label)
        form.addRow("Status", self.status_label)
        form.addRow("Kunde", self.customer_label)
        form.addRow("Zeitraum von", self.period_start)
        form.addRow("Zeitraum bis", self.period_end)
        form.addRow("Rechnungsdatum", self.invoice_date)
        form.addRow("MwSt. %", self.vat_edit)
        root.addWidget(header)

        items_box = QGroupBox("Positionen")
        items_layout = QVBoxLayout(items_box)
        self.items_table = QTableWidget(0, 8)
        self.items_table.setHorizontalHeaderLabels(
            [
                "Typ",
                "Beschreibung",
                "Menge",
                "Einheit",
                "Einzelpreis",
                "Netto",
                "Lieferdatum",
                "Quelle",
            ]
        )
        self.items_table.horizontalHeader().setSectionResizeMode(
            self.COL_DESC, QHeaderView.ResizeMode.Stretch
        )
        self.items_table.setAlternatingRowColors(True)
        self.items_table.setWordWrap(True)
        self.items_table.verticalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.items_table.itemChanged.connect(self._on_item_changed)
        items_layout.addWidget(self.items_table)

        btn_row = QHBoxLayout()
        self.btn_add = QPushButton("Position hinzufügen")
        self.btn_remove = QPushButton("Position entfernen")
        self.btn_hours = QPushButton("Stunden-CSV…")
        self.btn_access = QPushButton("Stunden aus Access…")
        self.btn_materials = QPushButton("Hardware/Software-CSV…")
        self.btn_pdf = QPushButton("PDF / ZUGFeRD")
        self.btn_email = QPushButton("E-Mail (Outlook)")
        self.btn_add.clicked.connect(self._add_empty_row)
        self.btn_remove.clicked.connect(self._remove_row)
        self.btn_hours.clicked.connect(self._import_hours)
        self.btn_access.clicked.connect(self._import_access_hours)
        self.btn_materials.clicked.connect(self._import_materials)
        self.btn_pdf.clicked.connect(self._export_pdf)
        self.btn_email.clicked.connect(self._send_email)
        for b in (
            self.btn_add,
            self.btn_remove,
            self.btn_hours,
            self.btn_access,
            self.btn_materials,
            self.btn_pdf,
            self.btn_email,
        ):
            btn_row.addWidget(b)
        btn_row.addStretch()
        items_layout.addLayout(btn_row)
        root.addWidget(items_box, stretch=1)

        notes_box = QGroupBox("Notizen / Zahlungsbedingungen")
        notes_layout = QVBoxLayout(notes_box)
        self.notes_edit = QTextEdit()
        self.notes_edit.setMaximumHeight(80)
        notes_layout.addWidget(self.notes_edit)
        root.addWidget(notes_box)

        totals = QHBoxLayout()
        self.net_label = QLabel("Netto: 0,00 €")
        self.vat_label = QLabel("MwSt.: 0,00 €")
        self.gross_label = QLabel("Brutto: 0,00 €")
        for lbl in (self.net_label, self.vat_label, self.gross_label):
            lbl.setStyleSheet("font-weight: 600; font-size: 14px;")
            totals.addWidget(lbl)
        totals.addStretch()
        root.addLayout(totals)

        hint = QLabel(
            f"CSV-Vorlagen: {TEMPLATE_DIR} · Entwürfe bleiben nach dem Anlegen editierbar."
        )
        hint.setStyleSheet("color: #555;")
        root.addWidget(hint)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Speichern")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Schließen")
        self._save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _load(self) -> None:
        try:
            data = self._service.get_invoice(self._invoice_id)
        except InvoiceServiceError as exc:
            QMessageBox.critical(self, "Fehler", str(exc))
            self.reject()
            return

        self.setWindowTitle(f"Rechnung {data.invoice_number}")
        self.number_label.setText(data.invoice_number)
        self.status_label.setText(data.status.value)
        self.customer_label.setText(data.customer_name)
        try:
            self._rate_normal, self._rate_after_hours = self._service.get_customer_rates(
                data.customer_id
            )
        except InvoiceServiceError:
            self._rate_normal = Decimal("0.00")
            self._rate_after_hours = Decimal("0.00")
        self.period_start.setDate(self._date_to_qdate(data.period_start))
        self.period_end.setDate(self._date_to_qdate(data.period_end))
        self.invoice_date.setDate(self._date_to_qdate(data.invoice_date))
        self.vat_edit.setCurrentText(f"{data.vat_rate:.2f}")
        self.notes_edit.setPlainText(data.notes)

        self._read_only = data.status == InvoiceStatus.SENT
        self._set_editable(not self._read_only)

        self.items_table.blockSignals(True)
        self.items_table.setRowCount(0)
        for item in data.items:
            self._append_item_row(item)
        self.items_table.blockSignals(False)
        self._recalc_totals()

    def _set_editable(self, enabled: bool) -> None:
        for w in (
            self.period_start,
            self.period_end,
            self.invoice_date,
            self.vat_edit,
            self.notes_edit,
            self.btn_add,
            self.btn_remove,
            self.btn_hours,
            self.btn_access,
            self.btn_materials,
            self._save_button,
        ):
            w.setEnabled(enabled)
        self.items_table.setEditTriggers(
            QTableWidget.EditTrigger.AllEditTriggers
            if enabled
            else QTableWidget.EditTrigger.NoEditTriggers
        )
        for row in range(self.items_table.rowCount()):
            type_widget = self.items_table.cellWidget(row, self.COL_TYPE)
            if isinstance(type_widget, QComboBox):
                type_widget.setEnabled(enabled)
        if not enabled:
            self.status_label.setText(
                f"{self.status_label.text()} (nur Lesen – bereits versendet)"
            )

    def _append_item_row(self, item: InvoiceItemData) -> None:
        row = self.items_table.rowCount()
        self.items_table.insertRow(row)

        type_combo = QComboBox()
        for itype, label in ITEM_TYPE_LABELS.items():
            type_combo.addItem(label, itype)
        type_combo.blockSignals(True)
        idx = type_combo.findData(item.item_type)
        if idx >= 0:
            type_combo.setCurrentIndex(idx)
        type_combo.blockSignals(False)
        type_combo.currentIndexChanged.connect(self._on_type_changed)
        type_combo.setEnabled(not self._read_only)
        self.items_table.setCellWidget(row, self.COL_TYPE, type_combo)

        self._set_text(row, self.COL_DESC, item.description)
        self._set_text(row, self.COL_QTY, f"{item.quantity:g}")
        self._set_text(row, self.COL_UNIT, item.unit)
        self._set_text(row, self.COL_PRICE, f"{item.unit_price:.2f}")
        net_item = QTableWidgetItem(f"{item.line_net:.2f}")
        net_item.setFlags(net_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.items_table.setItem(row, self.COL_NET, net_item)
        delivery = item.delivery_date.strftime("%d.%m.%Y") if item.delivery_date else ""
        self._set_text(row, self.COL_DELIVERY, delivery)
        source_item = QTableWidgetItem(item.source)
        source_item.setFlags(source_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.items_table.setItem(row, self.COL_SOURCE, source_item)

    def _set_text(self, row: int, col: int, text: str) -> None:
        self.items_table.setItem(row, col, QTableWidgetItem(text))

    def _add_empty_row(self) -> None:
        self.items_table.blockSignals(True)
        self._append_item_row(
            InvoiceItemData(
                item_type=InvoiceItemType.OTHER,
                description="",
                quantity=Decimal("1"),
                unit="Stk",
                unit_price=Decimal("0.00"),
                source="manual",
            )
        )
        self.items_table.blockSignals(False)
        self._recalc_totals()

    def _remove_row(self) -> None:
        row = self.items_table.currentRow()
        if row >= 0:
            self.items_table.removeRow(row)
            self._recalc_totals()

    def _on_item_changed(self, _item: QTableWidgetItem) -> None:
        self._recalc_totals()

    def _on_type_changed(self, _index: int) -> None:
        combo = self.sender()
        if not isinstance(combo, QComboBox) or self._read_only:
            self._recalc_totals()
            return
        for row in range(self.items_table.rowCount()):
            if self.items_table.cellWidget(row, self.COL_TYPE) is combo:
                self._apply_hour_rate(row, combo.currentData())
                break
        self._recalc_totals()

    def _apply_hour_rate(self, row: int, item_type: object) -> None:
        if item_type == InvoiceItemType.HOUR_NORMAL:
            rate = self._rate_normal
        elif item_type == InvoiceItemType.HOUR_AFTER_HOURS:
            rate = self._rate_after_hours
        else:
            return
        self.items_table.blockSignals(True)
        self._set_text(row, self.COL_PRICE, f"{Decimal(rate):.2f}")
        unit = self._cell(row, self.COL_UNIT)
        if not unit or unit.lower() in {"stk", "stück", "stueck", "std", "h"}:
            self._set_text(row, self.COL_UNIT, "h")
        self.items_table.blockSignals(False)

    def _cell(self, row: int, col: int) -> str:
        item = self.items_table.item(row, col)
        return item.text().strip() if item else ""

    def _collect_items(self) -> list[InvoiceItemData]:
        items: list[InvoiceItemData] = []
        for row in range(self.items_table.rowCount()):
            type_widget = self.items_table.cellWidget(row, self.COL_TYPE)
            item_type = (
                type_widget.currentData()
                if isinstance(type_widget, QComboBox)
                else InvoiceItemType.OTHER
            )
            description = self._cell(row, self.COL_DESC)
            if not description and not self._cell(row, self.COL_PRICE):
                continue
            try:
                qty = Decimal(self._cell(row, self.COL_QTY).replace(",", ".") or "0")
                price = Decimal(self._cell(row, self.COL_PRICE).replace(",", ".") or "0")
            except InvalidOperation as exc:
                raise InvoiceServiceError(
                    f"Zeile {row + 1}: ungültige Zahl für Menge/Preis."
                ) from exc

            delivery_raw = self._cell(row, self.COL_DELIVERY)
            delivery = self._parse_delivery(delivery_raw, row)
            items.append(
                InvoiceItemData(
                    item_type=item_type,
                    description=description,
                    quantity=qty,
                    unit=self._cell(row, self.COL_UNIT) or "Stk",
                    unit_price=price,
                    delivery_date=delivery,
                    source=self._cell(row, self.COL_SOURCE) or "manual",
                )
            )
        return items

    @staticmethod
    def _parse_delivery(raw: str, row: int) -> date | None:
        if not raw:
            return None
        for fmt in ("%d.%m.%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(raw, fmt).date()
            except ValueError:
                continue
        raise InvoiceServiceError(
            f"Zeile {row + 1}: Lieferdatum ungültig ({raw!r})."
        )

    def _vat_rate(self) -> Decimal:
        try:
            return Decimal(self.vat_edit.currentText().replace(",", ".")).quantize(
                Decimal("0.01")
            )
        except InvalidOperation as exc:
            raise InvoiceServiceError("Ungültiger MwSt.-Satz.") from exc

    def _recalc_totals(self) -> None:
        try:
            items = self._collect_items()
            vat = self._vat_rate()
        except InvoiceServiceError:
            return
        net, vat_total, gross = compute_totals(items, vat)
        self.net_label.setText(f"Netto: {net:.2f} €")
        self.vat_label.setText(f"MwSt.: {vat_total:.2f} €")
        self.gross_label.setText(f"Brutto: {gross:.2f} €")

        self.items_table.blockSignals(True)
        for row, item in enumerate(items):
            if row < self.items_table.rowCount():
                net_item = self.items_table.item(row, self.COL_NET)
                if net_item is None:
                    net_item = QTableWidgetItem()
                    net_item.setFlags(net_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    self.items_table.setItem(row, self.COL_NET, net_item)
                net_item.setText(f"{item.line_net:.2f}")
        self.items_table.blockSignals(False)

    def _import_hours(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Stunden-CSV importieren",
            str(TEMPLATE_DIR),
            "CSV (*.csv);;Alle Dateien (*.*)",
        )
        if not path:
            return
        try:
            rate_n, rate_a = self._service.get_customer_rates(
                self._service.get_invoice(self._invoice_id).customer_id
            )
            imported = import_hours_csv(path, rate_normal=rate_n, rate_after_hours=rate_a)
            # Zuerst aktuelle UI-Änderungen mergen: speichern + append via Service
            self._persist_current()
            data = self._service.append_imported_items(self._invoice_id, imported)
        except (CsvImportError, InvoiceServiceError) as exc:
            QMessageBox.warning(self, "Stunden-Import", str(exc))
            return
        self._reload_from_data(data)
        QMessageBox.information(
            self, "Stunden-Import", f"{len(imported)} Position(en) importiert."
        )

    def _import_access_hours(self) -> None:
        from app.ui.invoices.access_hours_dialog import AccessHoursDialog

        try:
            rate_n, rate_a = self._service.get_customer_rates(
                self._service.get_invoice(self._invoice_id).customer_id
            )
        except InvoiceServiceError as exc:
            QMessageBox.warning(self, "Access-Stunden", str(exc))
            return
        dialog = AccessHoursDialog(
            self,
            rate_normal=rate_n,
            rate_after_hours=rate_a,
            prefer_import=True,
        )
        if not dialog.exec():
            return
        imported = dialog.imported_items
        if not imported:
            return
        try:
            self._persist_current()
            data = self._service.append_imported_items(self._invoice_id, imported)
        except InvoiceServiceError as exc:
            QMessageBox.warning(self, "Access-Stunden", str(exc))
            return
        self._reload_from_data(data)
        extra = f"\nCSV-Kopie: {dialog.csv_path}" if dialog.csv_path else ""
        QMessageBox.information(
            self,
            "Access-Stunden",
            f"{len(imported)} Position(en) aus Access übernommen.{extra}",
        )

    def _import_materials(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Hardware/Software-CSV importieren",
            str(TEMPLATE_DIR),
            "CSV (*.csv);;Alle Dateien (*.*)",
        )
        if not path:
            return
        try:
            imported = import_materials_csv(path)
            self._persist_current()
            data = self._service.append_imported_items(self._invoice_id, imported)
        except (CsvImportError, InvoiceServiceError) as exc:
            QMessageBox.warning(self, "Material-Import", str(exc))
            return
        self._reload_from_data(data)
        QMessageBox.information(
            self, "Material-Import", f"{len(imported)} Position(en) importiert."
        )

    def _persist_current(self) -> None:
        data = self._build_invoice_data()
        self._service.update_invoice(self._invoice_id, data)

    def _reload_from_data(self, data: InvoiceData) -> None:
        self.items_table.blockSignals(True)
        self.items_table.setRowCount(0)
        for item in data.items:
            self._append_item_row(item)
        self.items_table.blockSignals(False)
        self.items_table.resizeRowsToContents()
        self._recalc_totals()

    def _build_invoice_data(self) -> InvoiceData:
        current = self._service.get_invoice(self._invoice_id)
        return InvoiceData(
            id=self._invoice_id,
            invoice_number=current.invoice_number,
            customer_id=current.customer_id,
            customer_name=current.customer_name,
            period_start=self._qdate_to_date(self.period_start.date()),
            period_end=self._qdate_to_date(self.period_end.date()),
            invoice_date=self._qdate_to_date(self.invoice_date.date()),
            vat_rate=self._vat_rate(),
            notes=self.notes_edit.toPlainText().strip(),
            status=current.status,
            items=self._collect_items(),
        )

    def _send_email(self) -> None:
        if not self._read_only:
            try:
                self._persist_current()
            except InvoiceServiceError as exc:
                QMessageBox.warning(self, "Speichern", str(exc))
                return
        from app.ui.invoices.email_dialog import InvoiceEmailDialog

        dialog = InvoiceEmailDialog(
            self, invoice_id=self._invoice_id, service=self._get_email()
        )
        if dialog.exec():
            self._load()

    def _export_pdf(self) -> None:
        from app.config import EXPORT_DIR
        from app.reports.invoice_export import InvoiceExportError

        if not self._read_only:
            try:
                self._persist_current()
            except InvoiceServiceError as exc:
                QMessageBox.warning(self, "Speichern", str(exc))
                return

        current = self._service.get_invoice(self._invoice_id)
        default_name = invoice_pdf_filename(
            current.invoice_number, current.customer_name
        )
        suggested = Path(current.pdf_path).parent if current.pdf_path else EXPORT_DIR
        if not suggested.is_dir():
            suggested = EXPORT_DIR
        target_str, _ = QFileDialog.getSaveFileName(
            self,
            "ZUGFeRD-PDF ablegen",
            str(suggested / default_name),
            "PDF (*.pdf)",
        )
        if not target_str:
            return
        target = Path(target_str)
        if target.suffix.lower() != ".pdf":
            target = target.with_suffix(".pdf")

        try:
            path = self._get_export().export_pdf(self._invoice_id, output_path=target)
        except (InvoiceExportError, InvoiceServiceError) as exc:
            QMessageBox.warning(self, "PDF / ZUGFeRD", str(exc))
            return
        self._load()
        open_now = QMessageBox.question(
            self,
            "PDF erzeugt",
            f"ZUGFeRD/Factur-X-PDF gespeichert:\n{path}\n\nDatei öffnen?",
        )
        if open_now == QMessageBox.StandardButton.Yes:
            try:
                os.startfile(path)  # type: ignore[attr-defined]
            except OSError as exc:
                QMessageBox.warning(self, "Öffnen", str(exc))

    def _save(self) -> None:
        if self._read_only:
            self.accept()
            return
        try:
            self._persist_current()
        except InvoiceServiceError as exc:
            QMessageBox.warning(self, "Speichern", str(exc))
            return
        self.accept()

    @staticmethod
    def _date_to_qdate(value: date) -> QDate:
        return QDate(value.year, value.month, value.day)

    @staticmethod
    def _qdate_to_date(value: QDate) -> date:
        return date(value.year(), value.month(), value.day())
