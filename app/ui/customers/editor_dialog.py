"""Dialog zum Anlegen und Bearbeiten eines Kunden."""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QDoubleValidator, QIntValidator
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.models.invoice import InvoiceStatus
from app.services.customer_service import (
    ContactData,
    CustomerData,
    CustomerService,
    CustomerServiceError,
)
from app.services.overview_service import OverviewService
from app.ui.customers.billing_dialog import BillingAddressData, BillingAddressDialog
from app.ui.window_geometry import track_window_geometry

STATUS_LABELS = {
    InvoiceStatus.DRAFT: "Entwurf",
    InvoiceStatus.FINALIZED: "Finalisiert",
    InvoiceStatus.SENT: "Versendet",
}


class CustomerEditorDialog(QDialog):
    """Modaler Editor für Kundendaten und Ansprechpartner."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        customer_id: Optional[int] = None,
        service: CustomerService | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service or CustomerService()
        self._overview = OverviewService()
        self._customer_id = customer_id
        self._billing = BillingAddressData()
        self.setWindowTitle("Kunde bearbeiten" if customer_id else "Neuer Kunde")
        self._build_ui()
        track_window_geometry(
            self,
            "customer_editor",
            default_size=(1080, 1020),
            min_size=(900, 760),
        )
        if customer_id is not None:
            self._load(customer_id)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        body = QWidget()
        root = QVBoxLayout(body)

        master = QGroupBox("Stammdaten")
        form = QFormLayout(master)
        self.name_edit = QLineEdit()
        self.phone_edit = QLineEdit()
        self.email_edit = QLineEdit()
        self.street_edit = QLineEdit()
        self.zip_edit = QLineEdit()
        self.city_edit = QLineEdit()
        self.country_edit = QLineEdit("Deutschland")
        self.payment_days_edit = QLineEdit("14")
        self.payment_days_edit.setValidator(QIntValidator(0, 365, self))
        form.addRow("Name / Firma *", self.name_edit)
        form.addRow("Telefon", self.phone_edit)
        form.addRow("E-Mail", self.email_edit)
        form.addRow("Straße", self.street_edit)
        zip_city = QHBoxLayout()
        zip_city.addWidget(self.zip_edit, 1)
        zip_city.addWidget(self.city_edit, 3)
        form.addRow("PLZ / Ort", zip_city)
        form.addRow("Land", self.country_edit)
        form.addRow("Zahlungsziel (Tage)", self.payment_days_edit)

        billing_row = QHBoxLayout()
        self.billing_summary = QLabel("wie Hauptadresse")
        self.billing_summary.setStyleSheet("color: #444;")
        billing_btn = QPushButton("Rechnungsanschrift…")
        billing_btn.clicked.connect(self._edit_billing)
        billing_row.addWidget(self.billing_summary, stretch=1)
        billing_row.addWidget(billing_btn)
        form.addRow("Rechnungsempfänger", billing_row)
        root.addWidget(master)

        rates = QGroupBox("Stundensätze (netto) & Kundenordner")
        rgrid = QGridLayout(rates)
        self.rate_normal_edit = QLineEdit("0.00")
        self.rate_after_edit = QLineEdit("0.00")
        validator = QDoubleValidator(0.0, 99999.99, 2, self)
        validator.setNotation(QDoubleValidator.Notation.StandardNotation)
        self.rate_normal_edit.setValidator(validator)
        self.rate_after_edit.setValidator(validator)
        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText("Pfad zum Kundenordner…")
        browse_btn = QPushButton("Ordner wählen…")
        browse_btn.clicked.connect(self._browse_folder)
        open_btn = QPushButton("Öffnen")
        open_btn.clicked.connect(self._open_folder)
        self.active_check = QCheckBox("Kunde aktiv")
        self.active_check.setChecked(True)

        rgrid.addWidget(QLabel("Normal (€/h)"), 0, 0)
        rgrid.addWidget(self.rate_normal_edit, 0, 1)
        rgrid.addWidget(QLabel("Außerhalb Geschäftszeiten (€/h)"), 0, 2)
        rgrid.addWidget(self.rate_after_edit, 0, 3)
        rgrid.addWidget(QLabel("Kundenordner"), 1, 0)
        rgrid.addWidget(self.folder_edit, 1, 1, 1, 2)
        folder_btns = QHBoxLayout()
        folder_btns.addWidget(browse_btn)
        folder_btns.addWidget(open_btn)
        rgrid.addLayout(folder_btns, 1, 3)
        rgrid.addWidget(self.active_check, 2, 0, 1, 2)
        root.addWidget(rates)

        contacts_box = QGroupBox("Ansprechpartner")
        c_layout = QVBoxLayout(contacts_box)
        self.contacts_table = QTableWidget(0, 5)
        self.contacts_table.setHorizontalHeaderLabels(
            ["Name", "Rolle", "Telefon", "Handy", "E-Mail"]
        )
        self.contacts_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.contacts_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.contacts_table.setSelectionMode(
            QTableWidget.SelectionMode.SingleSelection
        )
        self.contacts_table.setMinimumHeight(220)
        c_layout.addWidget(self.contacts_table)
        c_btns = QHBoxLayout()
        add_c = QPushButton("Hinzufügen")
        rem_c = QPushButton("Entfernen")
        add_c.clicked.connect(self._add_contact_row)
        rem_c.clicked.connect(self._remove_contact_row)
        c_btns.addWidget(add_c)
        c_btns.addWidget(rem_c)
        c_btns.addStretch()
        c_layout.addLayout(c_btns)
        root.addWidget(contacts_box, stretch=1)

        notes_box = QGroupBox("Notizen")
        n_layout = QVBoxLayout(notes_box)
        self.notes_edit = QTextEdit()
        self.notes_edit.setMaximumHeight(70)
        n_layout.addWidget(self.notes_edit)
        root.addWidget(notes_box)

        inv_box = QGroupBox("Zugehörige Rechnungen")
        inv_layout = QVBoxLayout(inv_box)
        self.invoices_table = QTableWidget(0, 6)
        self.invoices_table.setHorizontalHeaderLabels(
            ["ID", "Nummer", "Datum", "Status", "Netto", "Brutto"]
        )
        self.invoices_table.setColumnHidden(0, True)
        self.invoices_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.invoices_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.invoices_table.verticalHeader().setVisible(False)
        self.invoices_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.invoices_table.setMaximumHeight(120)
        self.invoices_table.doubleClicked.connect(self._open_invoice)
        inv_layout.addWidget(self.invoices_table)
        open_inv = QPushButton("Rechnung öffnen")
        open_inv.clicked.connect(self._open_invoice)
        inv_layout.addWidget(open_inv)
        root.addWidget(inv_box)
        if self._customer_id is None:
            inv_box.setVisible(False)
        self._invoices_box = inv_box

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Speichern")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Abbrechen")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        scroll.setWidget(body)
        outer.addWidget(scroll, stretch=1)
        outer.addWidget(buttons)

    def _update_billing_summary(self) -> None:
        if (
            self._billing.billing_name
            or self._billing.billing_contact_name
            or self._billing.billing_street
        ):
            parts = [
                self._billing.billing_name,
                self._billing.billing_contact_name,
                self._billing.billing_street,
                f"{self._billing.billing_zip_code} {self._billing.billing_city}".strip(),
            ]
            self.billing_summary.setText(" · ".join(p for p in parts if p) or "gesetzt")
        else:
            self.billing_summary.setText("wie Hauptadresse")

    def _edit_billing(self) -> None:
        dialog = BillingAddressDialog(self, data=self._billing)
        if dialog.exec():
            self._billing = dialog.get_data()
            self._update_billing_summary()

    def _load(self, customer_id: int) -> None:
        try:
            data = self._service.get_customer(customer_id)
        except CustomerServiceError as exc:
            QMessageBox.critical(self, "Fehler", str(exc))
            self.reject()
            return

        self.name_edit.setText(data.name)
        self.phone_edit.setText(data.phone)
        self.email_edit.setText(data.email)
        self.street_edit.setText(data.street)
        self.zip_edit.setText(data.zip_code)
        self.city_edit.setText(data.city)
        self.country_edit.setText(data.country)
        self.payment_days_edit.setText(str(data.payment_terms_days))
        self._billing = BillingAddressData(
            billing_name=data.billing_name,
            billing_contact_name=data.billing_contact_name,
            billing_street=data.billing_street,
            billing_zip_code=data.billing_zip_code,
            billing_city=data.billing_city,
            billing_country=data.billing_country,
        )
        self._update_billing_summary()
        self.rate_normal_edit.setText(f"{data.hourly_rate_normal:.2f}")
        self.rate_after_edit.setText(f"{data.hourly_rate_after_hours:.2f}")
        self.folder_edit.setText(data.folder_path or "")
        self.active_check.setChecked(data.is_active)
        self.notes_edit.setPlainText(data.notes)

        self.contacts_table.setRowCount(0)
        for contact in data.contacts:
            self._add_contact_row(contact)

        self._load_invoices(customer_id)

    def _load_invoices(self, customer_id: int) -> None:
        self._invoices_box.setVisible(True)
        invoices = self._overview.invoices_for_customer(customer_id)
        self.invoices_table.setRowCount(0)
        for summary in invoices:
            row = self.invoices_table.rowCount()
            self.invoices_table.insertRow(row)
            values = [
                str(summary.id),
                summary.invoice_number,
                summary.invoice_date.strftime("%d.%m.%Y"),
                STATUS_LABELS.get(summary.status, summary.status.value),
                f"{summary.net_total:.2f} €",
                f"{summary.gross_total:.2f} €",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, summary.id)
                self.invoices_table.setItem(row, col, item)

    def _open_invoice(self) -> None:
        row = self.invoices_table.currentRow()
        if row < 0:
            return
        item = self.invoices_table.item(row, 0)
        if item is None:
            return
        invoice_id = item.data(Qt.ItemDataRole.UserRole)
        if invoice_id is None:
            return
        from app.ui.invoices.editor_dialog import InvoiceEditorDialog

        dialog = InvoiceEditorDialog(self, invoice_id=int(invoice_id))
        dialog.exec()
        if self._customer_id is not None:
            self._load_invoices(self._customer_id)

    def _add_contact_row(self, contact: ContactData | None = None) -> None:
        if not isinstance(contact, ContactData):
            contact = ContactData(name="")
        row = self.contacts_table.rowCount()
        self.contacts_table.insertRow(row)
        values = [
            contact.name,
            contact.role,
            contact.phone,
            contact.mobile,
            contact.email,
        ]
        for col, value in enumerate(values):
            self.contacts_table.setItem(row, col, QTableWidgetItem(value))

    def _remove_contact_row(self) -> None:
        row = self.contacts_table.currentRow()
        if row >= 0:
            self.contacts_table.removeRow(row)

    def _browse_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(
            self, "Kundenordner wählen", self.folder_edit.text() or ""
        )
        if path:
            self.folder_edit.setText(path)

    def _open_folder(self) -> None:
        try:
            self._service.open_customer_folder(self.folder_edit.text().strip() or None)
        except CustomerServiceError as exc:
            QMessageBox.warning(self, "Ordner", str(exc))

    def _collect_contacts(self) -> list[ContactData]:
        contacts: list[ContactData] = []
        for row in range(self.contacts_table.rowCount()):
            def cell(col: int) -> str:
                item = self.contacts_table.item(row, col)
                return item.text().strip() if item else ""

            name = cell(0)
            if not name and not any(cell(c) for c in (1, 2, 3, 4)):
                continue
            contacts.append(
                ContactData(
                    name=name,
                    role=cell(1),
                    phone=cell(2),
                    mobile=cell(3),
                    email=cell(4),
                )
            )
        return contacts

    def _collect_data(self) -> CustomerData:
        folder = self.folder_edit.text().strip()
        return CustomerData(
            name=self.name_edit.text(),
            street=self.street_edit.text().strip(),
            zip_code=self.zip_edit.text().strip(),
            city=self.city_edit.text().strip(),
            country=self.country_edit.text().strip() or "Deutschland",
            phone=self.phone_edit.text().strip(),
            email=self.email_edit.text().strip(),
            billing_name=self._billing.billing_name,
            billing_contact_name=self._billing.billing_contact_name,
            billing_street=self._billing.billing_street,
            billing_zip_code=self._billing.billing_zip_code,
            billing_city=self._billing.billing_city,
            billing_country=self._billing.billing_country,
            hourly_rate_normal=Decimal(
                self.rate_normal_edit.text().replace(",", ".") or "0"
            ),
            hourly_rate_after_hours=Decimal(
                self.rate_after_edit.text().replace(",", ".") or "0"
            ),
            payment_terms_days=int(self.payment_days_edit.text() or "14"),
            folder_path=folder or None,
            notes=self.notes_edit.toPlainText().strip(),
            is_active=self.active_check.isChecked(),
            contacts=self._collect_contacts(),
        )

    def _save(self) -> None:
        try:
            data = self._collect_data()
            if self._customer_id is None:
                self._customer_id = self._service.create_customer(data)
            else:
                self._service.update_customer(self._customer_id, data)
        except (CustomerServiceError, ValueError) as exc:
            QMessageBox.warning(self, "Speichern", str(exc))
            return
        self.accept()

    @property
    def customer_id(self) -> Optional[int]:
        return self._customer_id
