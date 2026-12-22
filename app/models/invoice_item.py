"""Rechnungspositionen (Stunden, Hardware, Software, …)."""

from __future__ import annotations

import enum
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Date, Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.invoice import Invoice


class InvoiceItemType(str, enum.Enum):
    """Art der Position."""

    HOUR_NORMAL = "hour_normal"
    HOUR_AFTER_HOURS = "hour_after_hours"
    HARDWARE = "hardware"
    SOFTWARE = "software"
    OTHER = "other"


class InvoiceItem(Base):
    """Einzelne Position einer Rechnung."""

    __tablename__ = "invoice_items"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    position: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    item_type: Mapped[InvoiceItemType] = mapped_column(
        Enum(InvoiceItemType),
        nullable=False,
        default=InvoiceItemType.OTHER,
    )

    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3), nullable=False, default=Decimal("1.000")
    )
    unit: Mapped[str] = mapped_column(String(32), default="Stk")
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    # Zeilennetto = quantity * unit_price (wird von der Service-Schicht gesetzt)
    line_net: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )

    # Für Hardware/Software optional
    delivery_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    # Herkunft: "manual" | "csv"
    source: Mapped[str] = mapped_column(String(32), default="manual")

    invoice: Mapped[Invoice] = relationship("Invoice", back_populates="items")

    def recalculate_line_net(self) -> Decimal:
        """Berechnet und setzt den Zeilennettobetrag."""
        self.line_net = (self.quantity * self.unit_price).quantize(Decimal("0.01"))
        return self.line_net

    def __repr__(self) -> str:
        return (
            f"<InvoiceItem id={self.id} pos={self.position} "
            f"type={self.item_type.value}>"
        )
