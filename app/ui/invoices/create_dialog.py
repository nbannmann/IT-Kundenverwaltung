"""Dialog zum Anlegen einer neuen Entwurfsrechnung."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from app.services.invoice_service import InvoiceService, InvoiceServiceError


class InvoiceCreateDialog(QDialog):
    """Kunde + Abrechnungszeitraum wählen → Entwurf mit Nummer anlegen."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        service: InvoiceService | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service or InvoiceService()
        self._invoice_id: int | None = None
        self.setWindowTitle("Neue Rechnung")
        self._build_ui()
        from app.ui.window_geometry import restore_window

        restore_window(
            self,
            "invoice_create",
            default_size=(480, 280),
            min_size=(420, 240),
        )
        self._load_customers()

    def closeEvent(self, event) -> None:  # noqa: N802
        from app.ui.window_geometry import save_window

        save_window(self, "invoice_create")
        super().closeEvent(event)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.customer_combo = QComboBox()
        self.period_start = QDateEdit()
        self.period_end = QDateEdit()
        self.invoice_date = QDateEdit()
        for w in (self.period_start, self.period_end, self.invoice_date):
            w.setCalendarPopup(True)
            w.setDisplayFormat("dd.MM.yyyy")

        today = QDate.currentDate()
        first = QDate(today.year(), today.month(), 1)
        self.period_start.setDate(first)
        self.period_end.setDate(today)
        self.invoice_date.setDate(today)

        form.addRow("Kunde *", self.customer_combo)
        form.addRow("Zeitraum von *", self.period_start)
        form.addRow("Zeitraum bis *", self.period_end)
        form.addRow("Rechnungsdatum *", self.invoice_date)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Anlegen & bearbeiten")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Abbrechen")
        buttons.accepted.connect(self._create)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _load_customers(self) -> None:
        self.customer_combo.clear()
        for customer_id, name in self._service.list_customer_choices():
            self.customer_combo.addItem(name, customer_id)
        if self.customer_combo.count() == 0:
            self.customer_combo.addItem("(Keine aktiven Kunden)", None)

    def _create(self) -> None:
        customer_id = self.customer_combo.currentData()
        if customer_id is None:
            QMessageBox.warning(self, "Neue Rechnung", "Bitte zuerst einen Kunden anlegen.")
            return
        try:
            self._invoice_id = self._service.create_invoice(
                customer_id=int(customer_id),
                period_start=self._qdate_to_date(self.period_start.date()),
                period_end=self._qdate_to_date(self.period_end.date()),
                invoice_date=self._qdate_to_date(self.invoice_date.date()),
            )
        except InvoiceServiceError as exc:
            QMessageBox.warning(self, "Neue Rechnung", str(exc))
            return
        self.accept()

    @staticmethod
    def _qdate_to_date(value: QDate) -> date:
        return date(value.year(), value.month(), value.day())

    @property
    def invoice_id(self) -> int | None:
        return self._invoice_id
