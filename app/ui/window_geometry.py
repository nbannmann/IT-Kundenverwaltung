"""Fenstergröße/-position merken (QSettings) und bildschirmgerecht öffnen."""

from __future__ import annotations

import logging

from PySide6.QtCore import QByteArray, QEvent, QObject, QSettings, QSize
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QWidget

from app.config import APP_NAME

logger = logging.getLogger(__name__)

# Starke Referenzen: PySide kann QObject-Wrapper sonst neu erzeugen und
# Python-Attribute des Event-Filters verlieren.
_TRACKERS: list["_GeometryTracker"] = []
_STATE: dict[int, dict] = {}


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

    if _restore_saved(widget, key):
        _ensure_on_screen(widget)
        return

    if default_size is None:
        return
    if isinstance(default_size, tuple):
        default_size = QSize(*default_size)

    screen = _screen_for(widget)
    if screen is not None:
        avail = screen.availableGeometry()
        w = max(default_size.width(), int(avail.width() * 0.42))
        h = max(default_size.height(), int(avail.height() * 0.72))
        w = min(w, int(avail.width() * 0.95))
        h = min(h, int(avail.height() * 0.92))
        widget.resize(max(w, widget.minimumWidth()), max(h, widget.minimumHeight()))
        widget.move(
            avail.x() + (avail.width() - widget.width()) // 2,
            avail.y() + (avail.height() - widget.height()) // 2,
        )
    else:
        widget.resize(default_size)


def save_window(widget: QWidget, key: str) -> None:
    if widget.width() < 50 or widget.height() < 50:
        return
    settings = _settings()
    settings.setValue(f"geometry/{key}", widget.saveGeometry())
    settings.setValue(f"geometry/{key}_x", int(widget.x()))
    settings.setValue(f"geometry/{key}_y", int(widget.y()))
    settings.setValue(f"geometry/{key}_w", int(widget.width()))
    settings.setValue(f"geometry/{key}_h", int(widget.height()))
    settings.sync()


def track_window_geometry(
    widget: QWidget,
    key: str,
    *,
    default_size: QSize | tuple[int, int] | None = None,
    min_size: QSize | tuple[int, int] | None = None,
) -> None:
    """Merkt Größe/Position; speichert auch bei QDialog.accept()/reject()."""
    widget_id = id(widget)
    _STATE[widget_id] = {
        "widget": widget,
        "key": key,
        "default_size": default_size,
        "min_size": min_size,
        "shown_once": False,
    }
    tracker = _GeometryTracker(widget)
    _TRACKERS.append(tracker)
    widget._geometry_tracker = tracker  # type: ignore[attr-defined]
    widget.destroyed.connect(lambda *_args, wid=widget_id: _STATE.pop(wid, None))
    restore_window(widget, key, default_size=default_size, min_size=min_size)


class _GeometryTracker(QObject):
    def __init__(self, widget: QWidget) -> None:
        super().__init__(widget)
        widget.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        try:
            state = _STATE.get(id(watched))
            if state is None:
                return False
            widget = state["widget"]
            et = event.type()
            if et == QEvent.Type.Show and not state["shown_once"]:
                state["shown_once"] = True
                restore_window(
                    widget,
                    state["key"],
                    default_size=state["default_size"],
                    min_size=state["min_size"],
                )
            elif et in (QEvent.Type.Hide, QEvent.Type.Close):
                save_window(widget, state["key"])
        except Exception:  # noqa: BLE001
            logger.exception("Fenstergeometrie konnte nicht verarbeitet werden")
        return False


def _restore_saved(widget: QWidget, key: str) -> bool:
    settings = _settings()
    raw = settings.value(f"geometry/{key}")
    blob_ok = False
    if isinstance(raw, QByteArray) and not raw.isEmpty():
        blob_ok = widget.restoreGeometry(raw)
    elif isinstance(raw, (bytes, bytearray)) and raw:
        blob_ok = widget.restoreGeometry(QByteArray(raw))

    width = _as_int(settings.value(f"geometry/{key}_w"))
    height = _as_int(settings.value(f"geometry/{key}_h"))
    pos_x = _as_int(settings.value(f"geometry/{key}_x"))
    pos_y = _as_int(settings.value(f"geometry/{key}_y"))
    if width is not None and height is not None and width >= 50 and height >= 50:
        widget.resize(
            max(width, widget.minimumWidth()),
            max(height, widget.minimumHeight()),
        )
        if pos_x is not None and pos_y is not None:
            widget.move(pos_x, pos_y)
        return True
    return blob_ok


def _as_int(value: object) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _screen_for(widget: QWidget):
    screen = widget.screen()
    if screen is not None:
        return screen
    parent = widget.parentWidget()
    if parent is not None and parent.screen() is not None:
        return parent.screen()
    return QGuiApplication.primaryScreen()


def _ensure_on_screen(widget: QWidget) -> None:
    """Falls Monitor gewechselt wurde: Fenster sichtbar halten."""
    geo = widget.frameGeometry()
    for screen in QGuiApplication.screens():
        if screen.availableGeometry().intersects(geo):
            return
    screen = _screen_for(widget)
    if screen is None:
        return
    avail = screen.availableGeometry()
    widget.move(
        avail.x() + max(0, (avail.width() - geo.width()) // 2),
        avail.y() + max(0, (avail.height() - geo.height()) // 2),
    )
