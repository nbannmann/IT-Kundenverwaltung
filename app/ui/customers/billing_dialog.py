"""Dialog für die Rechnungsanschrift eines Kunden."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)


@dataclass
class BillingAddressData:
    billing_name: str = ""
    billing_contact_name: str = ""
    billing_street: str = ""
    billing_zip_code: str = ""
    billing_city: str = ""
    billing_country: str = ""


class BillingAddressDialog(QDialog):
    """Firma und Name des Rechnungsempfängers."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        data: BillingAddressData | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Rechnungsanschrift")
        self.setMinimumWidth(480)
        self._build_ui()
        if data:
            self.set_data(data)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.addWidget(
            QLabel(
                "Leer lassen, wenn die Hauptadresse des Kunden "
                "auch als Rechnungsanschrift gelten soll."
            )
        )
        form = QFormLayout()
        self.billing_name = QLineEdit()
        self.billing_name.setPlaceholderText("Firma des Rechnungsempfängers")
        self.billing_contact_name = QLineEdit()
        self.billing_contact_name.setPlaceholderText("z. B. Max Mustermann")
        self.billing_street = QLineEdit()
        self.billing_zip = QLineEdit()
        self.billing_city = QLineEdit()
        self.billing_country = QLineEdit()
        form.addRow("Firma", self.billing_name)
        form.addRow("Name", self.billing_contact_name)
        form.addRow("Straße", self.billing_street)
        zip_city = QHBoxLayout()
        zip_city.addWidget(self.billing_zip, 1)
        zip_city.addWidget(self.billing_city, 3)
        form.addRow("PLZ / Ort", zip_city)
        form.addRow("Land", self.billing_country)
        root.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Übernehmen")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Abbrechen")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def set_data(self, data: BillingAddressData) -> None:
        self.billing_name.setText(data.billing_name)
        self.billing_contact_name.setText(data.billing_contact_name)
        self.billing_street.setText(data.billing_street)
        self.billing_zip.setText(data.billing_zip_code)
        self.billing_city.setText(data.billing_city)
        self.billing_country.setText(data.billing_country)

    def get_data(self) -> BillingAddressData:
        return BillingAddressData(
            billing_name=self.billing_name.text().strip(),
            billing_contact_name=self.billing_contact_name.text().strip(),
            billing_street=self.billing_street.text().strip(),
            billing_zip_code=self.billing_zip.text().strip(),
            billing_city=self.billing_city.text().strip(),
            billing_country=self.billing_country.text().strip(),
        )
