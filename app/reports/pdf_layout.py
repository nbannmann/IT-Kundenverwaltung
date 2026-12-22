"""Visuelle Rechnungs-PDF im klassischen Briefkopf-Stil (Word-Vorlage)."""

from __future__ import annotations

import logging
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import (
    HRFlowable,
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.models.invoice_item import InvoiceItemType
from app.services.invoice_service import InvoiceData
from app.services.settings_service import SettingsData

logger = logging.getLogger(__name__)

TYPE_LABEL = {
    InvoiceItemType.HOUR_NORMAL: "Stunden",
    InvoiceItemType.HOUR_AFTER_HOURS: "Stunden (außerhalb)",
    InvoiceItemType.HARDWARE: "Hardware",
    InvoiceItemType.SOFTWARE: "Software",
    InvoiceItemType.OTHER: "",
}


def _parse_color(value: str) -> colors.Color:
    raw = (value or "#FFFFFF").strip()
    if not raw.startswith("#"):
        raw = f"#{raw}"
    try:
        return colors.HexColor(raw)
    except Exception:  # noqa: BLE001
        return colors.white


def _euro(value: Decimal) -> str:
    return f"{value:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def _qty(value: Decimal) -> str:
    text = f"{value:g}"
    return text.replace(".", ",")


def _rich_text(value: str) -> str:
    """Zeilenumbrüche für ReportLab-Paragraphen erhalten."""
    return escape(value or "").replace("\r\n", "\n").replace("\r", "\n").replace(
        "\n", "<br/>"
    )


class _InvoiceCanvas(pdfcanvas.Canvas):
    """Zwei-Durchlauf: Seitenzahl als x/y und Kopfzeile ab Seite 2."""

    def __init__(self, *args, invoice_number: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self._invoice_number = invoice_number or ""
        self._saved_page_states: list[dict] = []

    def showPage(self) -> None:  # noqa: N802
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        page_count = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_page_chrome(page_count)
            pdfcanvas.Canvas.showPage(self)
        pdfcanvas.Canvas.save(self)

    def _draw_page_chrome(self, page_count: int) -> None:
        page = self._pageNumber
        self.saveState()
        if page > 1:
            self.setFont("Helvetica", 9)
            self.setFillColor(colors.HexColor("#333333"))
            self.drawString(
                25 * mm,
                A4[1] - 12 * mm,
                f"Rechnung Nr. {self._invoice_number}, Seite {page}/{page_count}",
            )
            self.setStrokeColor(colors.HexColor("#AAAAAA"))
            self.setLineWidth(0.4)
            self.line(25 * mm, A4[1] - 14 * mm, A4[0] - 21 * mm, A4[1] - 14 * mm)
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#666666"))
        self.drawRightString(
            A4[0] - 21 * mm, 10 * mm, f"Seite {page}/{page_count}"
        )
        self.restoreState()


class _InvoiceDocTemplate(SimpleDocTemplate):
    def __init__(
        self,
        *args,
        bg_color=colors.white,
        bg_image: str | None = None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self._bg_color = bg_color
        self._bg_image = bg_image

    def beforePage(self) -> None:
        canv = self.canv
        canv.saveState()
        canv.setFillColor(self._bg_color)
        canv.rect(0, 0, A4[0], A4[1], fill=1, stroke=0)
        # Seitenfüllender Hintergrund (auf A4 gestreckt)
        if self._bg_image and Path(self._bg_image).is_file():
            try:
                canv.drawImage(
                    self._bg_image,
                    0,
                    0,
                    width=A4[0],
                    height=A4[1],
                    preserveAspectRatio=False,
                    mask="auto",
                )
            except Exception:  # noqa: BLE001
                logger.warning("Hintergrundbild nicht nutzbar: %s", self._bg_image)
        canv.restoreState()


def build_invoice_pdf_bytes(
    invoice: InvoiceData,
    settings: SettingsData,
    *,
    payment_terms_days: int | None = None,
) -> bytes:
    """Klassischer Briefkopf analog zur Word-Rechnung."""
    buffer = BytesIO()
    bg = _parse_color(settings.background_color)

    doc = _InvoiceDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=25 * mm,
        rightMargin=21 * mm,
        topMargin=20 * mm,
        bottomMargin=18 * mm,
        title=f"Rechnung {invoice.invoice_number}",
        author=settings.company_name or "IT-Kundenverwaltung",
        bg_color=bg,
        bg_image=settings.background_image_path,
    )
    invoice_number = invoice.invoice_number or ""

    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            name="Brand",
            fontName="Helvetica-Bold",
            fontSize=16,
            leading=19,
            textColor=colors.black,
            spaceAfter=1,
        )
    )
    styles.add(
        ParagraphStyle(
            name="BrandSub",
            fontName="Helvetica",
            fontSize=12,
            leading=14,
            textColor=colors.black,
            spaceAfter=6,
        )
    )
    styles.add(
        ParagraphStyle(
            name="RightBlock",
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            alignment=TA_RIGHT,
        )
    )
    styles.add(
        ParagraphStyle(
            name="SenderLine",
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            textColor=colors.HexColor("#333333"),
            spaceBefore=10,
            spaceAfter=6,
        )
    )
    styles.add(
        ParagraphStyle(
            name="Recipient",
            fontName="Helvetica",
            fontSize=10,
            leading=13,
            spaceAfter=10,
        )
    )
    styles.add(
        ParagraphStyle(
            name="InvoiceTitle",
            fontName="Helvetica-Bold",
            fontSize=14,
            leading=18,
            spaceBefore=8,
            spaceAfter=8,
        )
    )
    styles.add(
        ParagraphStyle(
            name="InvoiceBody",
            fontName="Helvetica",
            fontSize=9,
            leading=12,
        )
    )
    styles.add(
        ParagraphStyle(
            name="Desc",
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            textColor=colors.HexColor("#222222"),
        )
    )
    styles.add(
        ParagraphStyle(
            name="Footer",
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            textColor=colors.HexColor("#444444"),
        )
    )

    story: list = []

    # Kopf: links Name/Logo, rechts Kontaktdaten + Re-Nr./Datum
    left_bits: list = []
    if settings.logo_path and Path(settings.logo_path).is_file():
        try:
            left_bits.append(
                # +10 % gegenüber 32×16 mm; kind=bound hält das Seitenverhältnis
                Image(settings.logo_path, width=35.2 * mm, height=17.6 * mm, kind="bound")
            )
        except Exception:  # noqa: BLE001
            logger.warning("Logo konnte nicht geladen werden: %s", settings.logo_path)
    left_bits.append(Paragraph(settings.company_name or "Ihre Firma", styles["Brand"]))
    if settings.company_website:
        left_bits.append(Paragraph(settings.company_website, styles["BrandSub"]))

    right_lines = [
        settings.company_name,
        settings.company_street,
        f"{settings.company_zip_code} {settings.company_city}".strip(),
    ]
    if settings.company_phone:
        right_lines.append(f"Mobil: {settings.company_phone}")
    if settings.company_email:
        right_lines.append(f"E-Mail: {settings.company_email}")
    if settings.vat_id:
        right_lines.append(f"USt ID Nr.: {settings.vat_id}")
    if settings.tax_id:
        right_lines.append(f"Steuernr.: {settings.tax_id}")
    right_lines.extend(
        [
            "",
            f"<b>Re Nr.</b>  {invoice.invoice_number}",
            f"<b>Datum</b>  {invoice.invoice_date.strftime('%d.%m.%Y')}",
        ]
    )
    right = Paragraph(
        "<br/>".join(x for x in right_lines if x is not None),
        styles["RightBlock"],
    )

    header = Table([[left_bits, right]], colWidths=[95 * mm, 65 * mm])
    header.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    story.append(header)

    sender = " • ".join(
        p
        for p in [
            settings.company_name,
            settings.company_street,
            f"{settings.company_zip_code} {settings.company_city}".strip(),
        ]
        if p
    )
    story.append(Paragraph(sender, styles["SenderLine"]))
    story.append(HRFlowable(width="100%", thickness=0.6, color=colors.black, spaceAfter=8))

    recipient_lines = [
        invoice.bill_to_name or invoice.customer_name,
        getattr(invoice, "bill_to_contact_name", "") or "",
        invoice.bill_to_street,
        f"{invoice.bill_to_zip_code} {invoice.bill_to_city}".strip(),
        invoice.bill_to_country if invoice.bill_to_country not in ("", "Deutschland") else "",
    ]
    story.append(
        Paragraph("<br/>".join(x for x in recipient_lines if x), styles["Recipient"])
    )

    story.append(Paragraph("Rechnung", styles["InvoiceTitle"]))
    story.append(
        Paragraph(
            f"Abrechnungszeitraum: {invoice.period_start.strftime('%d.%m.%Y')} – "
            f"{invoice.period_end.strftime('%d.%m.%Y')}",
            styles["InvoiceBody"],
        )
    )
    story.append(Spacer(1, 4 * mm))

    table_data = [["Pos", "Beschreibung", "Menge", "Einheit", "Preis", "Betrag"]]
    for item in invoice.items:
        type_prefix = TYPE_LABEL.get(item.item_type, "")
        desc = item.description or ""
        # Stunden: Typ-Präfix weglassen, wenn Beschreibung schon Datum/Tätigkeiten hat
        if (
            type_prefix
            and item.item_type
            not in (InvoiceItemType.HOUR_NORMAL, InvoiceItemType.HOUR_AFTER_HOURS)
            and type_prefix.lower() not in desc.lower()
        ):
            desc = f"{type_prefix}: {desc}"
        elif (
            type_prefix
            and item.item_type
            in (InvoiceItemType.HOUR_NORMAL, InvoiceItemType.HOUR_AFTER_HOURS)
            and item.item_type == InvoiceItemType.HOUR_AFTER_HOURS
            and "außerhalb" not in desc.lower()
        ):
            desc = f"{type_prefix}\n{desc}"
        if item.delivery_date and item.item_type not in (
            InvoiceItemType.HOUR_NORMAL,
            InvoiceItemType.HOUR_AFTER_HOURS,
        ):
            desc = f"{desc}\n(Lieferung {item.delivery_date.strftime('%d.%m.%Y')})"
        table_data.append(
            [
                str(item.position),
                Paragraph(_rich_text(desc), styles["Desc"]),
                _qty(item.quantity),
                item.unit,
                _euro(item.unit_price),
                _euro(item.line_net),
            ]
        )

    items = Table(
        table_data,
        colWidths=[10 * mm, 82 * mm, 16 * mm, 16 * mm, 22 * mm, 22 * mm],
        repeatRows=1,
    )
    items.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")),
                ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.black),
                ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#CCCCCC")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    story.append(items)
    story.append(Spacer(1, 6 * mm))

    totals = Table(
        [
            ["Summe Netto:", _euro(invoice.net_total)],
            [f"Zzgl. {invoice.vat_rate:.0f}% Umsatzsteuer:", _euro(invoice.vat_total)],
            ["Rechnungsbetrag:", _euro(invoice.gross_total)],
        ],
        colWidths=[55 * mm, 30 * mm],
        hAlign="RIGHT",
    )
    totals.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -2), "Helvetica"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 10),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("LINEABOVE", (0, -1), (-1, -1), 0.8, colors.black),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    story.append(totals)

    if payment_terms_days is not None:
        story.append(Spacer(1, 4 * mm))
        story.append(
            Paragraph(
                f"Zahlungsziel: {payment_terms_days} Tage netto.",
                styles["InvoiceBody"],
            )
        )

    if invoice.notes:
        story.append(Spacer(1, 6 * mm))
        story.append(
            Paragraph(_rich_text(invoice.notes), styles["InvoiceBody"])
        )

    footer_bits = []
    if settings.bank_iban or settings.bank_bic or settings.bank_name:
        footer_bits.append(
            " · ".join(
                p
                for p in [
                    f"Bank: {settings.bank_name}" if settings.bank_name else "",
                    f"IBAN {settings.bank_iban}" if settings.bank_iban else "",
                    f"BIC {settings.bank_bic}" if settings.bank_bic else "",
                ]
                if p
            )
        )
    if settings.invoice_footer:
        footer_bits.append(_rich_text(settings.invoice_footer))
    if footer_bits:
        story.append(Spacer(1, 10 * mm))
        story.append(HRFlowable(width="100%", thickness=0.4, color=colors.grey))
        story.append(Spacer(1, 2 * mm))
        story.append(Paragraph("<br/>".join(footer_bits), styles["Footer"]))

    def _canvas_maker(*args, **kwargs):  # noqa: ANN002, ANN003
        return _InvoiceCanvas(*args, invoice_number=invoice_number, **kwargs)

    doc.build(story, canvasmaker=_canvas_maker)
    pdf = buffer.getvalue()
    buffer.close()
    logger.info("Visuelle PDF erzeugt (%s Bytes)", len(pdf))
    return pdf
