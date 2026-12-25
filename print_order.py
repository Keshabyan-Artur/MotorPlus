"""Формирование заказ-наряда в PDF с поддержкой кириллицы."""

from html import escape
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from motorplus import ValidationError, money


def register_fonts():
    if "MotorPlus" in pdfmetrics.getRegisteredFontNames():
        return
    candidates = (
        ("/System/Library/Fonts/Supplemental/Arial.ttf",
         "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
         "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"),
    )
    for regular, bold in candidates:
        if Path(regular).is_file() and Path(bold).is_file():
            pdfmetrics.registerFont(TTFont("MotorPlus", regular))
            pdfmetrics.registerFont(TTFont("MotorPlusBold", bold))
            return
    raise ValidationError("Для PDF установите шрифт Arial или DejaVu Sans с поддержкой кириллицы.")


def render_order(order, items):
    """Вернуть готовые байты PDF. Данные в Paragraph экранируются."""
    register_fonts()
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=18 * mm, bottomMargin=20 * mm,
        title=f'Заказ-наряд № {order["id"]}', author="MotorPlus Auto Service",
    )
    body = ParagraphStyle("Body", fontName="MotorPlus", fontSize=10, leading=14)
    bold = ParagraphStyle("Bold", parent=body, fontName="MotorPlusBold")
    heading = ParagraphStyle("Heading", parent=bold, fontSize=21, leading=27, spaceAfter=12)
    right = ParagraphStyle("Right", parent=body, alignment=TA_RIGHT)
    def text(value, style=body):
        return Paragraph(escape(str(value)).replace("₽", "руб.").replace("\n", "<br/>"), style)

    flow = [text("MotorPlus Auto Service", bold),
            text(f'Заказ-наряд № {order["id"]}', heading)]
    metadata = (
        ("Дата приёма", order["received_on"]),
        ("Статус", order["status"]),
        ("Клиент", " ".join(filter(None, (order["last_name"], order["first_name"], order["middle_name"])))),
        ("Телефон", order["phone"]),
        ("Автомобиль", f'{order["make"]} {order["model"]}, {order["registration_number"]}'),
        ("Пробег", f'{order["mileage_km"]} км'),
        ("Механик", order["mechanic"] or "Не назначен"),
        ("Причина обращения", order["request_text"]),
    )
    details = Table([[text(label, bold), text(value)] for label, value in metadata],
                    colWidths=[38 * mm, 136 * mm], hAlign="LEFT")
    details.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    flow.extend([details, Spacer(1, 6 * mm)])
    rows = [[text(label, bold) for label in ("Работа", "Кол-во", "Цена", "Сумма")]]
    rows.extend([
        text(item["name"]), text(item["quantity"], right),
        text(money(item["unit_price_cents"]), right), text(money(item["amount_cents"]), right),
    ] for item in items)
    rows.append([text("Итого", bold), "", "", text(money(order["total_cents"]), bold)])
    works = Table(rows, colWidths=[84 * mm, 18 * mm, 36 * mm, 36 * mm],
                  repeatRows=1, hAlign="LEFT")
    works.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#bcc9d8")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#edf2f7")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("SPAN", (0, -1), (2, -1)),
    ]))
    flow.extend([works, Spacer(1, 15 * mm),
                 text("Мастер-приёмщик __________________    Клиент __________________")])

    def page_footer(canvas, document):
        canvas.setFont("MotorPlus", 9)
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Страница {document.page}")

    doc.build(flow, onFirstPage=page_footer, onLaterPages=page_footer)
    return buffer.getvalue()
