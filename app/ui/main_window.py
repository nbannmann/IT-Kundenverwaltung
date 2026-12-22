"""Hauptfenster der Anwendung."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QLabel,
    QMainWindow,
    QMessageBox,
    QStatusBar,
    QTabWidget,
    QToolBar,
)

from app.config import APP_NAME, APP_VERSION, UPLOAD_DIR
from app.ui.customers.list_page import CustomerListPage
from app.ui.invoices.list_page import InvoiceListPage
from app.ui.overview.overview_page import OverviewPage
from app.ui.settings.settings_page import SettingsPage
from app.ui.window_geometry import restore_window, save_window


def _resolve_app_logo() -> Path | None:
    """Logo für Fenster/Ecke – Einstellungen oder Standard-Upload."""
    candidates: list[Path] = []
    try:
        from app.services.settings_service import SettingsService

        settings = SettingsService().get_settings()
        if settings.logo_path:
            candidates.append(Path(settings.logo_path))
    except Exception:  # noqa: BLE001
        pass
    candidates.extend(
        [
            UPLOAD_DIR / "logo.png",
            Path(__file__).resolve().parents[2] / "data" / "uploads" / "logo.png",
        ]
    )
    for path in candidates:
        if path.is_file():
            return path
    return None


class MainWindow(QMainWindow):
    """Shell mit Navigation für alle Module."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self._tabs: QTabWidget | None = None
        self._apply_logo()
        self._build_menu()
        self._build_central()
        self._build_status()
        restore_window(
            self,
            "main",
            default_size=(1180, 760),
            min_size=(900, 600),
        )

    def closeEvent(self, event) -> None:  # noqa: N802
        save_window(self, "main")
        super().closeEvent(event)

    def _apply_logo(self) -> None:
        logo_path = _resolve_app_logo()
        if logo_path is None:
            return
        icon = QIcon(str(logo_path))
        self.setWindowIcon(icon)

        # Links oben in der Toolbar (wie Briefkopf-Logo)
        pix = QPixmap(str(logo_path))
        if pix.isNull():
            return
        scaled = pix.scaled(
            36,
            36,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        logo_label = QLabel()
        logo_label.setPixmap(scaled)
        logo_label.setContentsMargins(6, 2, 10, 2)
        logo_label.setToolTip(APP_NAME)

        toolbar = QToolBar("Logo")
        toolbar.setObjectName("brandToolbar")
        toolbar.setMovable(False)
        toolbar.setFloatable(False)
        toolbar.setIconSize(QSize(36, 36))
        toolbar.addWidget(logo_label)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, toolbar)

    def _build_menu(self) -> None:
        menu = self.menuBar()
        file_menu = menu.addMenu("&Datei")

        refresh_action = QAction("Aktualisieren", self)
        refresh_action.setShortcut(QKeySequence.StandardKey.Refresh)
        refresh_action.triggered.connect(self._refresh_current)
        file_menu.addAction(refresh_action)

        file_menu.addSeparator()
        quit_action = QAction("Beenden", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        help_menu = menu.addMenu("&Hilfe")
        about_action = QAction("Über…", self)
        about_action.triggered.connect(self._show_about)
        help_menu.addAction(about_action)

    def _build_central(self) -> None:
        tabs = QTabWidget()
        self._tabs = tabs

        self.customer_page = CustomerListPage()
        self.customer_page.status_message.connect(self._set_status)
        tabs.addTab(self.customer_page, "Kunden")

        self.invoice_page = InvoiceListPage()
        self.invoice_page.status_message.connect(self._set_status)
        tabs.addTab(self.invoice_page, "Rechnungen")

        self.overview_page = OverviewPage()
        self.overview_page.status_message.connect(self._set_status)
        tabs.addTab(self.overview_page, "Übersichten")

        self.settings_page = SettingsPage()
        self.settings_page.status_message.connect(self._set_status)
        tabs.addTab(self.settings_page, "Einstellungen")

        tabs.currentChanged.connect(self._on_tab_changed)
        self.setCentralWidget(tabs)

    def _build_status(self) -> None:
        status = QStatusBar()
        self.setStatusBar(status)
        self._set_status("Bereit")

    def _set_status(self, message: str) -> None:
        self.statusBar().showMessage(message, 8000)

    def _refresh_current(self) -> None:
        if self._tabs is None:
            return
        widget = self._tabs.currentWidget()
        if hasattr(widget, "refresh"):
            widget.refresh()  # type: ignore[union-attr]

    def _on_tab_changed(self, index: int) -> None:
        if self._tabs is None:
            return
        widget = self._tabs.widget(index)
        if hasattr(widget, "refresh"):
            widget.refresh()  # type: ignore[union-attr]

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            f"Über {APP_NAME}",
            f"{APP_NAME} v{APP_VERSION}\n\n"
            "Lokale Kundenverwaltung und Rechnungserstellung\n"
            "für IT-Dienstleister\n"
            "(SQLite · PySide6 · Factur-X/ZUGFeRD · Outlook MAPI).",
        )
