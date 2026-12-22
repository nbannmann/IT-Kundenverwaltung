"""Übersicht aller Rechnungen."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import os

from app.models.invoice import InvoiceStatus
from app.services.invoice_service import InvoiceService, InvoiceServiceError
from app.ui.invoices.create_dialog import InvoiceCreateDialog
from app.ui.invoices.editor_dialog import InvoiceEditorDialog

STATUS_LABELS = {
    InvoiceStatus.DRAFT: "Entwurf",
    InvoiceStatus.FINALIZED: "Finalisiert",
    InvoiceStatus.SENT: "Versendet",
}


class InvoiceListPage(QWidget):
    """Rechnungsübersicht mit Anlegen/Bearbeiten/Löschen."""

    status_message = Signal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        service: InvoiceService | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service or InvoiceService()
        self._export = None
        self._email = None
        self._build_ui()
        self.refresh()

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
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        title = QLabel("Rechnungen")
        title.setStyleSheet("font-size: 18px; font-weight: 600;")
        layout.addWidget(title)

        toolbar = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Suche Nummer oder Kunde…")
        self.search_edit.textChanged.connect(self.refresh)

        self.btn_new = QPushButton("Neue Rechnung")
        self.btn_edit = QPushButton("Bearbeiten")
        self.btn_pdf = QPushButton("PDF / ZUGFeRD")
        self.btn_email = QPushButton("E-Mail (Outlook)")
        self.btn_delete = QPushButton("Löschen")
        self.btn_refresh = QPushButton("Aktualisieren")

        self.btn_new.clicked.connect(self._new_invoice)
        self.btn_edit.clicked.connect(self._edit_invoice)
        self.btn_pdf.clicked.connect(self._export_pdf)
        self.btn_email.clicked.connect(self._send_email)
        self.btn_delete.clicked.connect(self._delete_invoice)
        self.btn_refresh.clicked.connect(self.refresh)

        toolbar.addWidget(self.search_edit, stretch=1)
        toolbar.addWidget(self.btn_new)
        toolbar.addWidget(self.btn_edit)
        toolbar.addWidget(self.btn_pdf)
        toolbar.addWidget(self.btn_email)
        toolbar.addWidget(self.btn_delete)
        toolbar.addWidget(self.btn_refresh)
        layout.addLayout(toolbar)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            [
                "ID",
                "Nummer",
                "Kunde",
                "Zeitraum",
                "Datum",
                "Status",
                "Netto",
                "Brutto",
            ]
        )
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setColumnHidden(0, True)
        self.table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        self.table.doubleClicked.connect(self._edit_invoice)
        layout.addWidget(self.table)

        hint = QLabel(
            "Neue Rechnung vergibt sofort eine Nummer (YYYYMM###). "
            "Positionen danach manuell oder per CSV ergänzen – Entwurf bleibt editierbar."
        )
        hint.setStyleSheet("color: #555;")
        layout.addWidget(hint)

    def refresh(self) -> None:
        search = self.search_edit.text().strip() or None
        try:
            rows = self._service.list_invoices(search=search)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(
                self, "Fehler", f"Rechnungen konnten nicht geladen werden:\n{exc}"
            )
            return

        self.table.setRowCount(0)
        for summary in rows:
            row = self.table.rowCount()
            self.table.insertRow(row)
            period = (
                f"{summary.period_start.strftime('%d.%m.%Y')} – "
                f"{summary.period_end.strftime('%d.%m.%Y')}"
            )
            values = [
                str(summary.id),
                summary.invoice_number,
                summary.customer_name,
                period,
                summary.invoice_date.strftime("%d.%m.%Y"),
                STATUS_LABELS.get(summary.status, summary.status.value),
                f"{summary.net_total:.2f} €",
                f"{summary.gross_total:.2f} €",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, summary.id)
                self.table.setItem(row, col, item)

        self.status_message.emit(f"{len(rows)} Rechnung(en)")

    def _selected_id(self) -> int | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        return int(value) if value is not None else None

    def _new_invoice(self) -> None:
        dialog = InvoiceCreateDialog(self, service=self._service)
        if not dialog.exec() or dialog.invoice_id is None:
            return
        editor = InvoiceEditorDialog(
            self, invoice_id=dialog.invoice_id, service=self._service
        )
        editor.exec()
        self.refresh()
        self.status_message.emit("Rechnung angelegt.")

    def _edit_invoice(self) -> None:
        invoice_id = self._selected_id()
        if invoice_id is None:
            QMessageBox.information(self, "Bearbeiten", "Bitte eine Rechnung wählen.")
            return
        editor = InvoiceEditorDialog(
            self, invoice_id=invoice_id, service=self._service
        )
        editor.exec()
        self.refresh()

    def _export_pdf(self) -> None:
        invoice_id = self._selected_id()
        if invoice_id is None:
            QMessageBox.information(self, "PDF", "Bitte eine Rechnung wählen.")
            return
        from app.reports.invoice_export import InvoiceExportError

        try:
            path = self._get_export().export_pdf(invoice_id)
        except InvoiceExportError as exc:
            QMessageBox.warning(self, "PDF / ZUGFeRD", str(exc))
            return
        self.refresh()
        self.status_message.emit(f"PDF erzeugt: {path.name}")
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

    def _send_email(self) -> None:
        invoice_id = self._selected_id()
        if invoice_id is None:
            QMessageBox.information(self, "E-Mail", "Bitte eine Rechnung wählen.")
            return
        from app.ui.invoices.email_dialog import InvoiceEmailDialog

        dialog = InvoiceEmailDialog(
            self, invoice_id=invoice_id, service=self._get_email()
        )
        if dialog.exec():
            self.refresh()
            self.status_message.emit("E-Mail-Versand abgeschlossen.")

    def _delete_invoice(self) -> None:
        invoice_id = self._selected_id()
        if invoice_id is None:
            QMessageBox.information(self, "Löschen", "Bitte eine Rechnung wählen.")
            return
        confirm = QMessageBox.question(
            self,
            "Rechnung löschen",
            "Rechnung wirklich löschen? (Versendete Rechnungen sind geschützt.)",
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        try:
            self._service.delete_invoice(invoice_id)
        except InvoiceServiceError as exc:
            QMessageBox.warning(self, "Löschen", str(exc))
            return
        self.refresh()
        self.status_message.emit("Rechnung gelöscht.")
