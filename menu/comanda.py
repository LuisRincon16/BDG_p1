from io import BytesIO
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .templatetags.pesos import pesos


_base = getSampleStyleSheet()["Normal"]
TITLE = ParagraphStyle("title", parent=_base, fontName="Helvetica-Bold", fontSize=15, leading=18)
TEXT = ParagraphStyle("text", parent=_base, fontName="Helvetica", fontSize=10, leading=13)
BOLD = ParagraphStyle("bold", parent=TEXT, fontName="Helvetica-Bold")
NOTE = ParagraphStyle("note", parent=TEXT, fontSize=9, textColor=colors.HexColor("#555555"))
RIGHT = ParagraphStyle("right", parent=BOLD, alignment=2)
HEAD = ParagraphStyle("head", parent=TITLE, fontSize=18, leading=22, spaceAfter=6)
WIDTH = A4[0] - 30 * mm


def _p(text, style=TEXT):
    return Paragraph(escape(str(text)).replace("\n", "<br/>"), style)


def _local(value):
    return timezone.localtime(value).strftime("%d/%m/%Y %I:%M %p")


def _block(order):
    rows = [
        [_p(f"COMANDA · Pedido #{order.pk}", TITLE), _p(order.get_status_display(), RIGHT)],
        [_p(f"Hecho: {_local(order.created_at)}", TEXT), ""],
    ]
    if order.comanda_edited_at:
        rows.append([_p(f"Modificada por el cajero: {_local(order.comanda_edited_at)}", BOLD), ""])
    elif order.edited_at:
        rows.append([_p(f"Editada por el cliente: {_local(order.edited_at)}", BOLD), ""])
    customer = order.customer.get_full_name() or order.customer.email
    rows += [
        [_p(f"Cliente: {customer}"), _p(f"Celular: {order.contact_phone}")],
        [_p(f"Dirección: {order.delivery_address}"), ""],
        [_p(f"Pago: {order.get_payment_method_display()} · {order.get_payment_status_display()}"), ""],
    ]
    items = [[_p("Cant.", BOLD), _p("Producto", BOLD), _p("Subtotal", RIGHT)]]
    for item in order.items.all():
        name = item.product_name + (f"\n   » {item.notes}" if item.notes else "")
        items.append([_p(f"{item.quantity} ×", BOLD), _p(name), _p(pesos(item.subtotal), RIGHT)])
    items.append(["", _p("Total", RIGHT), _p(pesos(order.total), RIGHT)])
    if order.notes:
        items.append(["", _p(f"Especificaciones: {order.notes}", NOTE), ""])

    head = Table(rows, colWidths=[WIDTH * 0.62, WIDTH * 0.38])
    head.setStyle(TableStyle([
        ("SPAN", (0, 1), (1, 1)),
        *[("SPAN", (0, i), (1, i)) for i in range(2, len(rows)) if rows[i][1] == ""],
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
    ]))
    body = Table(items, colWidths=[WIDTH * 0.12, WIDTH * 0.66, WIDTH * 0.22], repeatRows=1)
    body.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.black),
        ("LINEABOVE", (0, -2 if order.notes else -1), (-1, -2 if order.notes else -1), 0.5, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
    ]))
    frame = Table([[head], [body]], colWidths=[WIDTH])
    frame.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 1, colors.black),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return KeepTogether([frame, Spacer(1, 8 * mm)])


def build_pdf(orders, title):
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        title=title,
        author="Burger Dog Grill",
    )
    story = [_p(title, HEAD)]
    count = 0
    for order in orders:
        story.append(_block(order))
        count += 1
    if not count:
        story.append(_p("No hay comandas."))
    document.build(story)
    return buffer.getvalue()
