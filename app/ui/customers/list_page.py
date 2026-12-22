"""Kundenliste mit Suche und Aktionen."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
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

from app.services.customer_service import CustomerService, CustomerServiceError
from app.ui.customers.editor_dialog import CustomerEditorDialog


class CustomerListPage(QWidget):
    """Hauptseite Kundenverwaltung."""

    status_message = Signal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        service: CustomerService | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service or CustomerService()
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        title = QLabel("Kundenverwaltung")
        title.setStyleSheet("font-size: 18px; font-weight: 600;")
        layout.addWidget(title)

        toolbar = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Suche nach Name, Ort, E-Mail, Telefon…")
        self.search_edit.textChanged.connect(self.refresh)
        self.include_inactive = QCheckBox("Inaktive anzeigen")
        self.include_inactive.toggled.connect(self.refresh)

        self.btn_new = QPushButton("Neuer Kunde")
        self.btn_edit = QPushButton("Bearbeiten")
        self.btn_delete = QPushButton("Deaktivieren / Löschen")
        self.btn_folder = QPushButton("Ordner öffnen")
        self.btn_refresh = QPushButton("Aktualisieren")

        self.btn_new.clicked.connect(self._new_customer)
        self.btn_edit.clicked.connect(self._edit_customer)
        self.btn_delete.clicked.connect(self._delete_customer)
        self.btn_folder.clicked.connect(self._open_folder)
        self.btn_refresh.clicked.connect(self.refresh)

        toolbar.addWidget(self.search_edit, stretch=1)
        toolbar.addWidget(self.include_inactive)
        toolbar.addWidget(self.btn_new)
        toolbar.addWidget(self.btn_edit)
        toolbar.addWidget(self.btn_delete)
        toolbar.addWidget(self.btn_folder)
        toolbar.addWidget(self.btn_refresh)
        layout.addLayout(toolbar)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            [
                "ID",
                "Name",
                "Ort",
                "Telefon",
                "E-Mail",
                "Satz normal",
                "Satz außerh.",
                "Status",
            ]
        )
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.table.horizontalHeader().setSectionResizeMode(
            4, QHeaderView.ResizeMode.Stretch
        )
        self.table.doubleClicked.connect(self._edit_customer)
        self.table.setColumnHidden(0, True)
        layout.addWidget(self.table)

        self.hint = QLabel(
            "Doppelklick zum Bearbeiten · Pro Kunde: Ansprechpartner, "
            "zwei Stundensätze, Rechnungsanschrift und Kundenordner."
        )
        self.hint.setStyleSheet("color: #555;")
        layout.addWidget(self.hint)

    def refresh(self) -> None:
        search = self.search_edit.text().strip() or None
        try:
            rows = self._service.list_customers(
                search=search,
                include_inactive=self.include_inactive.isChecked(),
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Fehler", f"Kunden konnten nicht geladen werden:\n{exc}")
            return

        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        for summary in rows:
            row = self.table.rowCount()
            self.table.insertRow(row)
            values = [
                str(summary.id),
                summary.name,
                summary.city,
                summary.phone,
                summary.email,
                f"{summary.hourly_rate_normal:.2f} €",
                f"{summary.hourly_rate_after_hours:.2f} €",
                "Aktiv" if summary.is_active else "Inaktiv",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, summary.id)
                    item.setData(Qt.ItemDataRole.UserRole + 1, summary.folder_path)
                if not summary.is_active:
                    item.setForeground(Qt.GlobalColor.gray)
                self.table.setItem(row, col, item)
        self.table.setSortingEnabled(True)
        self.table.sortItems(1, Qt.SortOrder.AscendingOrder)

        self.status_message.emit(f"{len(rows)} Kunde(n)")

    def _selected_customer_id(self) -> int | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        return int(value) if value is not None else None

    def _selected_folder(self) -> str | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        if item is None:
            return None
        return item.data(Qt.ItemDataRole.UserRole + 1)

    def _new_customer(self) -> None:
        dialog = CustomerEditorDialog(self, service=self._service)
        if dialog.exec():
            self.refresh()
            self.status_message.emit("Kunde angelegt.")

    def _edit_customer(self) -> None:
        customer_id = self._selected_customer_id()
        if customer_id is None:
            QMessageBox.information(self, "Bearbeiten", "Bitte zuerst einen Kunden wählen.")
            return
        dialog = CustomerEditorDialog(
            self, customer_id=customer_id, service=self._service
        )
        if dialog.exec():
            self.refresh()
            self.status_message.emit("Kunde gespeichert.")

    def _delete_customer(self) -> None:
        customer_id = self._selected_customer_id()
        if customer_id is None:
            QMessageBox.information(self, "Löschen", "Bitte zuerst einen Kunden wählen.")
            return

        box = QMessageBox(self)
        box.setWindowTitle("Kunde entfernen")
        box.setText(
            "Kunde deaktivieren (empfohlen) oder endgültig löschen?\n\n"
            "Endgültiges Löschen ist nur ohne vorhandene Rechnungen möglich."
        )
        deactivate = box.addButton("Deaktivieren", QMessageBox.ButtonRole.AcceptRole)
        hard = box.addButton("Endgültig löschen", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()

        try:
            if clicked == deactivate:
                self._service.delete_customer(customer_id, hard=False)
                self.status_message.emit("Kunde deaktiviert.")
            elif clicked == hard:
                confirm = QMessageBox.question(
                    self,
                    "Bestätigen",
                    "Kunde wirklich endgültig löschen?",
                )
                if confirm != QMessageBox.StandardButton.Yes:
                    return
                self._service.delete_customer(customer_id, hard=True)
                self.status_message.emit("Kunde gelöscht.")
            else:
                return
        except CustomerServiceError as exc:
            QMessageBox.warning(self, "Löschen", str(exc))
            return

        self.refresh()

    def _open_folder(self) -> None:
        folder = self._selected_folder()
        try:
            self._service.open_customer_folder(folder)
        except CustomerServiceError as exc:
            QMessageBox.warning(self, "Ordner", str(exc))
