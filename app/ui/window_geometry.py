"""Fenstergröße/-position merken (QSettings) und bildschirmgerecht öffnen."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QSettings, QSize
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QWidget

from app.config import APP_NAME


def _settings() -> QSettings:
    return QSettings(APP_NAME, APP_NAME)


def restore_window(
    widget: QWidget,
    key: str,
    *,
    default_size: QSize | tuple[int, int] | None = None,
    min_size: QSize | tuple[int, int] | None = None,
) -> None:
    """Stellt gespeicherte Geometrie wieder her oder setzt eine sinnvolle Startgröße."""
    if min_size is not None:
        if isinstance(min_size, tuple):
            min_size = QSize(*min_size)
        widget.setMinimumSize(min_size)

    raw = _settings().value(f"geometry/{key}")
    restored = False
    if isinstance(raw, QByteArray) and not raw.isEmpty():
        restored = widget.restoreGeometry(raw)
    elif isinstance(raw, (bytes, bytearray)) and raw:
        restored = widget.restoreGeometry(QByteArray(raw))

    if restored:
        _ensure_on_screen(widget)
        return

    if default_size is None:
        return
    if isinstance(default_size, tuple):
        default_size = QSize(*default_size)

    screen = widget.screen() or QGuiApplication.primaryScreen()
    if screen is not None:
        avail = screen.availableGeometry()
        # Auf großen/skalierten Displays nicht winzig starten
        w = max(default_size.width(), int(avail.width() * 0.45))
        h = max(default_size.height(), int(avail.height() * 0.55))
        w = min(w, int(avail.width() * 0.95))
        h = min(h, int(avail.height() * 0.92))
        widget.resize(w, h)
        widget.move(
            avail.x() + (avail.width() - w) // 2,
            avail.y() + (avail.height() - h) // 2,
        )
    else:
        widget.resize(default_size)


def save_window(widget: QWidget, key: str) -> None:
    _settings().setValue(f"geometry/{key}", widget.saveGeometry())


def _ensure_on_screen(widget: QWidget) -> None:
    """Falls Monitor gewechselt wurde: Fenster sichtbar halten."""
    screen = widget.screen() or QGuiApplication.primaryScreen()
    if screen is None:
        return
    avail = screen.availableGeometry()
    geo = widget.frameGeometry()
    if not avail.intersects(geo):
        widget.move(
            avail.x() + max(0, (avail.width() - geo.width()) // 2),
            avail.y() + max(0, (avail.height() - geo.height()) // 2),
        )
    # Zu klein auf HiDPI? Mindestens ~40% der verfügbaren Fläche
    if geo.width() < avail.width() * 0.35 or geo.height() < avail.height() * 0.35:
        w = max(geo.width(), int(avail.width() * 0.45))
        h = max(geo.height(), int(avail.height() * 0.55))
        w = min(w, int(avail.width() * 0.95))
        h = min(h, int(avail.height() * 0.92))
        widget.resize(w, h)
