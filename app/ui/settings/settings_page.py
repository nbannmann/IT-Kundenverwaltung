"""Firmendaten, Nummernkreis und Vorlagen."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Signal
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.config import INVOICE_NUMBER_SEQ_WIDTH
from app.services.settings_service import (
    SettingsData,
    SettingsService,
    SettingsServiceError,
)
from app.ui.settings.branding_dialog import BrandingDialog


class SettingsPage(QWidget):
    """Einstellungen – Branding in Unterfenster."""

    status_message = Signal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        service: SettingsService | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service or SettingsService()
        self._logo_path: str | None = None
        self._bg_color = "#FFFFFF"
        self._bg_image_path: str | None = None
        self._invoice_footer = ""
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)

        title = QLabel("Einstellungen")
        title.setStyleSheet("font-size: 18px; font-weight: 600;")
        root.addWidget(title)

        company = QGroupBox("Firmendaten (Absender)")
        company_row = QHBoxLayout(company)
        left_form = QFormLayout()
        right_form = QFormLayout()
        self.company_name = QLineEdit()
        self.company_street = QLineEdit()
        self.company_zip = QLineEdit()
        self.company_city = QLineEdit()
        self.company_country = QLineEdit("Deutschland")
        self.company_phone = QLineEdit()
        self.company_email = QLineEdit()
        self.company_website = QLineEdit()
        self.tax_id = QLineEdit()
        self.vat_id = QLineEdit()
        left_form.addRow("Firmenname *", self.company_name)
        left_form.addRow("Straße", self.company_street)
        zip_city = QHBoxLayout()
        zip_city.addWidget(self.company_zip, 1)
        zip_city.addWidget(self.company_city, 3)
        left_form.addRow("PLZ / Ort", zip_city)
        left_form.addRow("Land", self.company_country)
        right_form.addRow("Telefon / Mobil", self.company_phone)
        right_form.addRow("E-Mail", self.company_email)
        right_form.addRow("Zusatzzeile (z. B. IT Service)", self.company_website)
        right_form.addRow("Steuernummer", self.tax_id)
        right_form.addRow("USt-IdNr.", self.vat_id)
        company_row.addLayout(left_form, 1)
        company_row.addLayout(right_form, 1)
        root.addWidget(company)

        bank = QGroupBox("Bankverbindung")
        bform = QFormLayout(bank)
        self.bank_name = QLineEdit()
        self.bank_iban = QLineEdit()
        self.bank_bic = QLineEdit()
        bform.addRow("Bank", self.bank_name)
        bform.addRow("IBAN", self.bank_iban)
        bform.addRow("BIC", self.bank_bic)
        root.addWidget(bank)

        numbers = QGroupBox("Rechnungsnummern")
        nform = QFormLayout(numbers)
        self.next_invoice_number = QLineEdit()
        self.next_invoice_number.setValidator(
            QIntValidator(1, 10**INVOICE_NUMBER_SEQ_WIDTH - 1, self)
        )
        self.next_preview = QLabel("–")
        self.next_invoice_number.textChanged.connect(self._update_number_preview)
        nform.addRow("Nächste laufende Nummer", self.next_invoice_number)
        nform.addRow("Vorschau nächste Rechnung", self.next_preview)
        hint = QLabel(
            "Format: YYYYMM + Nummer, z. B. 827 → 202611827. "
            "Nach dem Anlegen einer Rechnung zählt die Nummer automatisch hoch."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #555;")
        nform.addRow(hint)
        self.default_vat = QLineEdit("19.00")
        nform.addRow("Standard-MwSt. %", self.default_vat)
        root.addWidget(numbers)

        branding = QGroupBox("Rechnungsvorlage")
        blayout = QHBoxLayout(branding)
        self.branding_summary = QLabel("Logo / Fußtext…")
        branding_btn = QPushButton("Vorlage / Branding…")
        branding_btn.clicked.connect(self._open_branding)
        blayout.addWidget(self.branding_summary, stretch=1)
        blayout.addWidget(branding_btn)
        root.addWidget(branding)

        email_box = QGroupBox("E-Mail-Vorlagen (Outlook / MAPI)")
        eform = QFormLayout(email_box)
        self.email_subject = QLineEdit()
        self.email_body = QTextEdit()
        self.email_body.setMaximumHeight(90)
        eform.addRow("Betreff", self.email_subject)
        eform.addRow("Text", self.email_body)
        root.addWidget(email_box)

        buttons = QHBoxLayout()
        save_btn = QPushButton("Speichern")
        save_btn.clicked.connect(self._save)
        reload_btn = QPushButton("Neu laden")
        reload_btn.clicked.connect(self.refresh)
        buttons.addWidget(save_btn)
        buttons.addWidget(reload_btn)
        buttons.addStretch()
        root.addLayout(buttons)
        root.addStretch()

    def _update_number_preview(self) -> None:
        raw = self.next_invoice_number.text().strip()
        if not raw.isdigit():
            self.next_preview.setText("–")
            return
        ym = date.today().strftime("%Y%m")
        self.next_preview.setText(f"{ym}{int(raw)}")

    def _update_branding_summary(self) -> None:
        bits = []
        if self._logo_path:
            bits.append("Logo")
        if self._bg_image_path:
            bits.append("Hintergrund seitenfüllend")
        if self._invoice_footer:
            bits.append("Fußtext")
        if self._bg_color and self._bg_color.upper() not in {"#FFFFFF", "WHITE"}:
            bits.append(f"Farbe {self._bg_color}")
        self.branding_summary.setText(" · ".join(bits) if bits else "Standard (Briefkopf)")

    def _open_branding(self) -> None:
        dialog = BrandingDialog(
            self,
            logo_path=self._logo_path or "",
            background_color=self._bg_color,
            background_image_path=self._bg_image_path or "",
            invoice_footer=self._invoice_footer,
            service=self._service,
        )
        if dialog.exec():
            (
                self._logo_path,
                self._bg_color,
                self._bg_image_path,
                self._invoice_footer,
            ) = dialog.values()
            self._update_branding_summary()

    def refresh(self) -> None:
        data = self._service.get_settings()
        self.company_name.setText(data.company_name)
        self.company_street.setText(data.company_street)
        self.company_zip.setText(data.company_zip_code)
        self.company_city.setText(data.company_city)
        self.company_country.setText(data.company_country)
        self.company_phone.setText(data.company_phone)
        self.company_email.setText(data.company_email)
        self.company_website.setText(data.company_website)
        self.tax_id.setText(data.tax_id)
        self.vat_id.setText(data.vat_id)
        self.bank_name.setText(data.bank_name)
        self.bank_iban.setText(data.bank_iban)
        self.bank_bic.setText(data.bank_bic)
        self.next_invoice_number.setText(str(data.next_invoice_number))
        self.default_vat.setText(data.default_vat_rate)
        self._logo_path = data.logo_path
        self._bg_color = data.background_color or "#FFFFFF"
        self._bg_image_path = data.background_image_path
        self._invoice_footer = data.invoice_footer
        self._update_branding_summary()
        self._update_number_preview()
        self.email_subject.setText(data.email_subject_template)
        self.email_body.setPlainText(data.email_body_template)

    def _collect(self) -> SettingsData:
        return SettingsData(
            company_name=self.company_name.text(),
            company_street=self.company_street.text(),
            company_zip_code=self.company_zip.text(),
            company_city=self.company_city.text(),
            company_country=self.company_country.text(),
            company_phone=self.company_phone.text(),
            company_email=self.company_email.text(),
            company_website=self.company_website.text(),
            tax_id=self.tax_id.text(),
            vat_id=self.vat_id.text(),
            bank_name=self.bank_name.text(),
            bank_iban=self.bank_iban.text(),
            bank_bic=self.bank_bic.text(),
            logo_path=self._logo_path,
            watermark_path=None,
            background_color=self._bg_color,
            background_image_path=self._bg_image_path,
            next_invoice_number=int(self.next_invoice_number.text() or "1"),
            default_vat_rate=self.default_vat.text().strip() or "19.00",
            invoice_footer=self._invoice_footer,
            email_subject_template=self.email_subject.text().strip()
            or "Rechnung {invoice_number}",
            email_body_template=self.email_body.toPlainText().strip(),
        )

    def _save(self) -> None:
        try:
            self._service.save_settings(self._collect())
        except SettingsServiceError as exc:
            QMessageBox.warning(self, "Einstellungen", str(exc))
            return
        self.status_message.emit("Einstellungen gespeichert.")
        QMessageBox.information(self, "Einstellungen", "Gespeichert.")
        self.refresh()
