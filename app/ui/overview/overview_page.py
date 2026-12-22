"""Umsatzübersicht und Rechnungen je Kunde."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.models.invoice import InvoiceStatus
from app.services.overview_service import OverviewService
from app.ui.invoices.editor_dialog import InvoiceEditorDialog

STATUS_LABELS = {
    InvoiceStatus.DRAFT: "Entwurf",
    InvoiceStatus.FINALIZED: "Finalisiert",
    InvoiceStatus.SENT: "Versendet",
}


class OverviewPage(QWidget):
    """Jahresumsatz + Kundenaufschlüsselung + Rechnungen eines Kunden."""

    status_message = Signal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        service: OverviewService | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service or OverviewService()
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)

        title_row = QHBoxLayout()
        title = QLabel("Übersichten")
        title.setStyleSheet("font-size: 18px; font-weight: 600;")
        title_row.addWidget(title)
        title_row.addStretch()
        title_row.addWidget(QLabel("Jahr:"))
        self.year_combo = QComboBox()
        self.year_combo.currentIndexChanged.connect(self._on_year_changed)
        title_row.addWidget(self.year_combo)
        refresh_btn = QPushButton("Aktualisieren")
        refresh_btn.clicked.connect(self.refresh)
        title_row.addWidget(refresh_btn)
        root.addLayout(title_row)

        self.summary_label = QLabel("–")
        self.summary_label.setStyleSheet("font-size: 13px;")
        root.addWidget(self.summary_label)

        # Jahresumsatz
        year_box = QGroupBox("Umsatz pro Jahr (alle Jahre)")
        year_layout = QVBoxLayout(year_box)
        self.year_table = QTableWidget(0, 5)
        self.year_table.setHorizontalHeaderLabels(
            ["Jahr", "Rechnungen", "Netto", "MwSt.", "Brutto"]
        )
        self.year_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.year_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.year_table.setAlternatingRowColors(True)
        self.year_table.verticalHeader().setVisible(False)
        self.year_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.year_table.setMaximumHeight(180)
        year_layout.addWidget(self.year_table)
        root.addWidget(year_box)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Umsatz je Kunde
        cust_box = QGroupBox("Umsatz je Kunde (gewähltes Jahr)")
        cust_layout = QVBoxLayout(cust_box)
        self.customer_table = QTableWidget(0, 5)
        self.customer_table.setHorizontalHeaderLabels(
            ["ID", "Kunde", "Rechnungen", "Netto", "Brutto"]
        )
        self.customer_table.setColumnHidden(0, True)
        self.customer_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.customer_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.customer_table.setAlternatingRowColors(True)
        self.customer_table.verticalHeader().setVisible(False)
        self.customer_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.customer_table.itemSelectionChanged.connect(self._load_customer_invoices)
        cust_layout.addWidget(self.customer_table)
        splitter.addWidget(cust_box)

        # Rechnungen des Kunden
        inv_box = QGroupBox("Rechnungen des ausgewählten Kunden")
        inv_layout = QVBoxLayout(inv_box)
        self.invoice_table = QTableWidget(0, 7)
        self.invoice_table.setHorizontalHeaderLabels(
            ["ID", "Nummer", "Datum", "Zeitraum", "Status", "Netto", "Brutto"]
        )
        self.invoice_table.setColumnHidden(0, True)
        self.invoice_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.invoice_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.invoice_table.setAlternatingRowColors(True)
        self.invoice_table.verticalHeader().setVisible(False)
        self.invoice_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.invoice_table.doubleClicked.connect(self._open_invoice)
        inv_layout.addWidget(self.invoice_table)
        open_btn = QPushButton("Rechnung öffnen")
        open_btn.clicked.connect(self._open_invoice)
        inv_layout.addWidget(open_btn)
        splitter.addWidget(inv_box)

        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        root.addWidget(splitter, stretch=1)

    def refresh(self) -> None:
        years = self._service.list_years()
        current = self.year_combo.currentData()
        self.year_combo.blockSignals(True)
        self.year_combo.clear()
        self.year_combo.addItem("Alle Jahre", None)
        for year in years:
            self.year_combo.addItem(str(year), year)
        # Auswahl wiederherstellen
        idx = 0
        if current is not None:
            found = self.year_combo.findData(current)
            if found >= 0:
                idx = found
        elif date.today().year in years:
            found = self.year_combo.findData(date.today().year)
            if found >= 0:
                idx = found
        self.year_combo.setCurrentIndex(idx)
        self.year_combo.blockSignals(False)

        self._fill_year_table()
        self._fill_customer_table()
        self.status_message.emit("Übersicht aktualisiert")

    def _selected_year(self) -> int | None:
        return self.year_combo.currentData()

    def _on_year_changed(self) -> None:
        self._fill_customer_table()
        self.invoice_table.setRowCount(0)

    def _fill_year_table(self) -> None:
        rows = self._service.revenue_by_year()
        self.year_table.setRowCount(0)
        for entry in rows:
            row = self.year_table.rowCount()
            self.year_table.insertRow(row)
            values = [
                str(entry.year),
                str(entry.invoice_count),
                f"{entry.net_total:.2f} €",
                f"{entry.vat_total:.2f} €",
                f"{entry.gross_total:.2f} €",
            ]
            for col, value in enumerate(values):
                self.year_table.setItem(row, col, QTableWidgetItem(value))

        from decimal import Decimal

        year = self._selected_year()
        counts = self._service.status_counts(year)
        if year is not None:
            match = next((r for r in rows if r.year == year), None)
            total_net = match.net_total if match else Decimal("0.00")
            total_gross = match.gross_total if match else Decimal("0.00")
        else:
            total_net = sum((r.net_total for r in rows), Decimal("0.00"))
            total_gross = sum((r.gross_total for r in rows), Decimal("0.00"))

        label_year = str(year) if year else "alle Jahre"
        self.summary_label.setText(
            f"{label_year}: Netto {total_net:.2f} € · Brutto {total_gross:.2f} € · "
            f"Entwurf {counts.get('draft', 0)} · Finalisiert {counts.get('finalized', 0)} · "
            f"Versendet {counts.get('sent', 0)}"
        )

    def _fill_customer_table(self) -> None:
        year = self._selected_year()
        rows = self._service.revenue_by_customer(year)
        self.customer_table.setRowCount(0)
        for entry in rows:
            row = self.customer_table.rowCount()
            self.customer_table.insertRow(row)
            values = [
                str(entry.customer_id),
                entry.customer_name,
                str(entry.invoice_count),
                f"{entry.net_total:.2f} €",
                f"{entry.gross_total:.2f} €",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, entry.customer_id)
                self.customer_table.setItem(row, col, item)

    def _selected_customer_id(self) -> int | None:
        row = self.customer_table.currentRow()
        if row < 0:
            return None
        item = self.customer_table.item(row, 0)
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        return int(value) if value is not None else None

    def _load_customer_invoices(self) -> None:
        customer_id = self._selected_customer_id()
        self.invoice_table.setRowCount(0)
        if customer_id is None:
            return
        invoices = self._service.invoices_for_customer(customer_id)
        year = self._selected_year()
        if year is not None:
            invoices = [i for i in invoices if i.invoice_date.year == year]
        for summary in invoices:
            row = self.invoice_table.rowCount()
            self.invoice_table.insertRow(row)
            period = (
                f"{summary.period_start.strftime('%d.%m.%Y')} – "
                f"{summary.period_end.strftime('%d.%m.%Y')}"
            )
            values = [
                str(summary.id),
                summary.invoice_number,
                summary.invoice_date.strftime("%d.%m.%Y"),
                period,
                STATUS_LABELS.get(summary.status, summary.status.value),
                f"{summary.net_total:.2f} €",
                f"{summary.gross_total:.2f} €",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, summary.id)
                self.invoice_table.setItem(row, col, item)

    def _open_invoice(self) -> None:
        row = self.invoice_table.currentRow()
        if row < 0:
            return
        item = self.invoice_table.item(row, 0)
        if item is None:
            return
        invoice_id = item.data(Qt.ItemDataRole.UserRole)
        if invoice_id is None:
            return
        dialog = InvoiceEditorDialog(self, invoice_id=int(invoice_id))
        dialog.exec()
        self.refresh()
        # Auswahl Kundenzeile behalten und Rechnungen neu laden
        self._load_customer_invoices()
