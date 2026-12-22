"""Unterfenster für Logo / Hintergrund der Rechnungsvorlage."""

from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.services.settings_service import SettingsService, SettingsServiceError


class BrandingDialog(QDialog):
    """Logo, seitenfüllendes Hintergrundbild und Fußtext."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        logo_path: str = "",
        background_color: str = "#FFFFFF",
        background_image_path: str = "",
        invoice_footer: str = "",
        service: SettingsService | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service or SettingsService()
        self.setWindowTitle("Rechnungsvorlage / Branding")
        self._build_ui()
        from app.ui.window_geometry import restore_window

        restore_window(
            self,
            "branding",
            default_size=(560, 480),
            min_size=(520, 400),
        )
        self.logo_path.setText(logo_path)
        self.bg_color.setText(background_color or "#FFFFFF")
        self.bg_image_path.setText(background_image_path)
        self.footer.setPlainText(invoice_footer)

    def closeEvent(self, event) -> None:  # noqa: N802
        from app.ui.window_geometry import save_window

        save_window(self, "branding")
        super().closeEvent(event)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.addWidget(
            QLabel(
                "Briefkopf wie in der Word-Rechnung. Das Hintergrundbild "
                "(Tastenränder) wird seitenfüllend und dezent auf A4 gelegt."
            )
        )
        form = QFormLayout()

        self.logo_path = QLineEdit()
        logo_row = QHBoxLayout()
        logo_row.addWidget(self.logo_path)
        logo_btn = QPushButton("Logo…")
        logo_btn.clicked.connect(lambda: self._pick_file("logo", self.logo_path))
        logo_row.addWidget(logo_btn)
        form.addRow("Logo", logo_row)

        self.bg_color = QLineEdit("#FFFFFF")
        color_row = QHBoxLayout()
        color_row.addWidget(self.bg_color)
        pick_color = QPushButton("Farbe…")
        pick_color.clicked.connect(self._pick_color)
        color_row.addWidget(pick_color)
        form.addRow("Seitenhintergrund", color_row)

        self.bg_image_path = QLineEdit()
        bg_row = QHBoxLayout()
        bg_row.addWidget(self.bg_image_path)
        bg_btn = QPushButton("Bild…")
        bg_btn.clicked.connect(lambda: self._pick_file("background", self.bg_image_path))
        bg_row.addWidget(bg_btn)
        form.addRow("Hintergrundbild (seitenfüllend)", bg_row)

        self.footer = QTextEdit()
        self.footer.setMaximumHeight(100)
        form.addRow("Fußtext", self.footer)
        root.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Übernehmen")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Abbrechen")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def values(self) -> tuple[str | None, str, str | None, str]:
        return (
            self.logo_path.text().strip() or None,
            self.bg_color.text().strip() or "#FFFFFF",
            self.bg_image_path.text().strip() or None,
            self.footer.toPlainText().strip(),
        )

    def _pick_color(self) -> None:
        current = QColor(self.bg_color.text() or "#FFFFFF")
        color = QColorDialog.getColor(current, self, "Hintergrundfarbe")
        if color.isValid():
            self.bg_color.setText(color.name().upper())

    def _pick_file(self, kind: str, target: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Datei wählen", "", "Bilder (*.png *.jpg *.jpeg *.bmp *.gif)"
        )
        if not path:
            return
        try:
            stored = self._service.store_upload(path, kind=kind)
        except SettingsServiceError as exc:
            QMessageBox.warning(self, "Upload", str(exc))
            return
        target.setText(stored)
