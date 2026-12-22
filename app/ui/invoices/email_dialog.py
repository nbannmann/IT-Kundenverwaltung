"""Dialog zum Versand einer Rechnung über Outlook (MAPI)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.services.email_service import EmailDraft, EmailService, EmailServiceError


class InvoiceEmailDialog(QDialog):
    """Empfänger/Betreff/Text prüfen, dann Outlook öffnen oder senden."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        invoice_id: int,
        service: EmailService | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service or EmailService()
        self._invoice_id = invoice_id
        self._draft: EmailDraft | None = None
        self.setWindowTitle("Rechnung per E-Mail (Outlook)")
        self._build_ui()
        from app.ui.window_geometry import restore_window

        restore_window(
            self,
            "invoice_email",
            default_size=(640, 520),
            min_size=(560, 420),
        )
        self._load()

    def closeEvent(self, event) -> None:  # noqa: N802
        from app.ui.window_geometry import save_window

        save_window(self, "invoice_email")
        super().closeEvent(event)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Versand über Windows MAPI (Microsoft Outlook). "
                "Anhang ist die Factur-X/ZUGFeRD-PDF."
            )
        )

        form = QFormLayout()
        self.info_label = QLabel("–")
        self.to_edit = QLineEdit()
        self.subject_edit = QLineEdit()
        self.body_edit = QTextEdit()
        self.attachment_label = QLabel("–")
        self.attachment_label.setWordWrap(True)
        self.send_immediately = QCheckBox(
            "Sofort senden (ohne Entwurf in Outlook zu öffnen)"
        )
        form.addRow("Rechnung", self.info_label)
        form.addRow("An *", self.to_edit)
        form.addRow("Betreff", self.subject_edit)
        form.addRow("Text", self.body_edit)
        form.addRow("Anhang", self.attachment_label)
        form.addRow("", self.send_immediately)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Outlook starten")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Abbrechen")
        buttons.accepted.connect(self._send)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _load(self) -> None:
        try:
            self._draft = self._service.prepare_draft(self._invoice_id)
        except EmailServiceError as exc:
            QMessageBox.warning(self, "E-Mail", str(exc))
            self.reject()
            return

        self.info_label.setText(
            f"{self._draft.invoice_number} · {self._draft.customer_name}"
        )
        self.to_edit.setText(self._draft.to_address)
        self.subject_edit.setText(self._draft.subject)
        self.body_edit.setPlainText(self._draft.body)
        self.attachment_label.setText(self._draft.attachment_path)

    def _send(self) -> None:
        if self._draft is None:
            self.reject()
            return

        to_address = self.to_edit.text().strip()
        if not to_address or "@" not in to_address:
            QMessageBox.warning(self, "E-Mail", "Bitte eine gültige Empfänger-Adresse angeben.")
            return

        draft = EmailDraft(
            invoice_id=self._draft.invoice_id,
            invoice_number=self._draft.invoice_number,
            to_address=to_address,
            subject=self.subject_edit.text().strip(),
            body=self.body_edit.toPlainText(),
            attachment_path=self._draft.attachment_path,
            customer_name=self._draft.customer_name,
        )
        display = not self.send_immediately.isChecked()
        try:
            self._service.send_via_outlook(draft, display=display)
        except EmailServiceError as exc:
            QMessageBox.critical(self, "Outlook / MAPI", str(exc))
            return

        mark = QMessageBox.question(
            self,
            "Als versendet markieren?",
            "Rechnung in der Anwendung als „versendet“ markieren?\n"
            "(Danach ist sie nicht mehr editierbar.)",
        )
        if mark == QMessageBox.StandardButton.Yes:
            try:
                self._service.mark_sent(self._invoice_id)
            except EmailServiceError as exc:
                QMessageBox.warning(self, "Status", str(exc))
                return

        self.accept()
