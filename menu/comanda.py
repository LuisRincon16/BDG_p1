from io import BytesIO
from xml.sax.saxutils import escape

from django.conf import settings
from django.contrib.staticfiles import finders
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .templatetags.pesos import pesos


BUSINESS_NAME = "Burger Dog Grill"
BUSINESS_PLACE = "Calle 5 # 7 esquina, barrio Centro, Garzón, Huila"
BUSINESS_PHONE = "Domicilios 313 395 4463"
LOGO_PATH = "img/logo-burger-dog.jpg"

_base = getSampleStyleSheet()["Normal"]


def _style(name, **kw):
    return ParagraphStyle(name, parent=_base, fontName=kw.pop("fontName", "Helvetica"), **kw)


TITLE = _style("title", fontName="Helvetica-Bold", fontSize=18, leading=22)
TEXT = _style("text", fontSize=10, leading=13)
BOLD = _style("bold", fontName="Helvetica-Bold", fontSize=10, leading=13)
DATE = _style("date", fontName="Helvetica-Bold", fontSize=13, leading=17, alignment=2)
RIGHT = _style("right", fontName="Helvetica-Bold", fontSize=10, leading=13, alignment=2)
CENTER = _style("center", fontSize=9, leading=12, alignment=1, textColor=colors.HexColor("#555555"))
HEAD = _style("head", fontName="Helvetica-Bold", fontSize=18, leading=22, spaceAfter=6)
KITCHEN_QTY = _style("kqty", fontName="Helvetica-Bold", fontSize=22, leading=26)
KITCHEN_NAME = _style("kname", fontName="Helvetica-Bold", fontSize=16, leading=20)
KITCHEN_NOTE = _style("knote", fontName="Helvetica-Bold", fontSize=13, leading=17, textColor=colors.HexColor("#b3261e"))
KITCHEN_FLAG = _style("kflag", fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=colors.HexColor("#b3261e"))
WIDTH = A4[0] - 30 * mm
PAD = 10
INNER = WIDTH - 2 * PAD


def _p(text, style=TEXT):
    return Paragraph(escape(str(text)).replace("\n", "<br/>"), style)


def _local(value):
    return timezone.localtime(value).strftime("%d/%m/%Y %I:%M %p")


def _logo(size):
    path = finders.find(LOGO_PATH) or str(settings.BASE_DIR / "static" / LOGO_PATH)
    try:
        return Image(path, width=size, height=size)
    except OSError:
        return ""


def _document(buffer, title):
    return SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        title=title,
        author=BUSINESS_NAME,
    )


def _comanda_block(order):
    """Comanda para la cocina: solo el pedido y sus productos, sin precios ni datos del cliente."""
    head = [[_p(f"COMANDA · Pedido #{order.pk}", TITLE), _p(_local(order.created_at), DATE)]]
    if order.comanda_edited_at:
        head.append([_p("MODIFICADA: revisa los productos", KITCHEN_FLAG), ""])
    head_table = Table(head, colWidths=[INNER * 0.6, INNER * 0.4])
    head_table.setStyle(TableStyle([
        *[("SPAN", (0, i), (1, i)) for i in range(1, len(head))],
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))

    rows = []
    for item in order.items.all():
        detail = [_p(item.product_name, KITCHEN_NAME)]
        if item.notes:
            detail.append(_p(f"» {item.notes}", KITCHEN_NOTE))
        rows.append([_p(f"{item.quantity} ×", KITCHEN_QTY), detail])
    if order.notes:
        rows.append(["", [_p(f"Notas del pedido: {order.notes}", KITCHEN_NOTE)]])
    body = Table(rows, colWidths=[INNER * 0.16, INNER * 0.84])
    body.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -2), 0.4, colors.lightgrey),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))

    frame = Table([[head_table], [body]], colWidths=[WIDTH])
    frame.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 1.5, colors.black),
        ("LINEBELOW", (0, 0), (-1, 0), 1, colors.black),
        ("LEFTPADDING", (0, 0), (-1, -1), PAD),
        ("RIGHTPADDING", (0, 0), (-1, -1), PAD),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return KeepTogether([frame, Spacer(1, 8 * mm)])


def build_pdf(orders, title):
    """Comandas de cocina: una o varias en el mismo PDF."""
    buffer = BytesIO()
    story = [_p(title, HEAD)]
    count = 0
    for order in orders:
        story.append(_comanda_block(order))
        count += 1
    if not count:
        story.append(_p("No hay comandas."))
    _document(buffer, title).build(story)
    return buffer.getvalue()


def _invoice_story(order):
    customer = order.customer.get_full_name() or order.customer.email

    header = Table(
        [[
            _logo(24 * mm),
            [_p(BUSINESS_NAME, TITLE), _p(BUSINESS_PLACE), _p(BUSINESS_PHONE)],
            [_p(f"FACTURA N.º {order.pk}", RIGHT), _p(_local(order.created_at), RIGHT)],
        ]],
        colWidths=[28 * mm, WIDTH * 0.5, WIDTH - 28 * mm - WIDTH * 0.5],
    )
    header.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, 0), 1, colors.black),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))

    data = Table(
        [
            [_p("Cliente", BOLD), _p(customer), _p("Celular", BOLD), _p(order.contact_phone)],
            [_p("Dirección", BOLD), _p(order.delivery_address), "", ""],
            [
                _p("Pago", BOLD),
                _p(f"{order.get_payment_method_display()} · {order.get_payment_status_display()}"),
                "",
                "",
            ],
        ],
        colWidths=[WIDTH * 0.14, WIDTH * 0.46, WIDTH * 0.14, WIDTH * 0.26],
    )
    data.setStyle(TableStyle([
        ("SPAN", (1, 1), (3, 1)),
        ("SPAN", (1, 2), (3, 2)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))

    rows = [[_p("Cant.", BOLD), _p("Producto", BOLD), _p("Precio", RIGHT), _p("Subtotal", RIGHT)]]
    for item in order.items.all():
        name = item.product_name + (f"\n   » {item.notes}" if item.notes else "")
        rows.append([
            _p(f"{item.quantity}", BOLD),
            _p(name),
            _p(pesos(item.unit_price), RIGHT),
            _p(pesos(item.subtotal), RIGHT),
        ])
    rows.append(["", "", _p("TOTAL", RIGHT), _p(pesos(order.total), RIGHT)])
    items = Table(rows, colWidths=[WIDTH * 0.1, WIDTH * 0.5, WIDTH * 0.2, WIDTH * 0.2], repeatRows=1)
    items.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.black),
        ("LINEABOVE", (0, -1), (-1, -1), 0.8, colors.black),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))

    story = [header, Spacer(1, 6 * mm), data, Spacer(1, 6 * mm), items]
    if order.notes:
        story += [Spacer(1, 4 * mm), _p(f"Especificaciones: {order.notes}")]
    story += [Spacer(1, 10 * mm), _p("¡Gracias por tu pedido! Burger Dog Grill, burgers y dogs con mucho queso.", CENTER)]
    return story


def build_invoice(order):
    """Factura del pedido, con el logo, para ir con el domicilio."""
    buffer = BytesIO()
    _document(buffer, f"Factura del pedido #{order.pk}").build(_invoice_story(order))
    return buffer.getvalue()


def build_invoices(orders, title):
    """Todas las facturas en un solo PDF (una por página) y un resumen al final, para el cierre de caja."""
    buffer = BytesIO()
    story = []
    count = 0
    total = 0
    for order in orders:
        story += _invoice_story(order)
        story.append(PageBreak())
        count += 1
        total += order.total
    summary = Table(
        [
            [_p(title, TITLE), ""],
            [_p("Facturas", BOLD), _p(str(count), RIGHT)],
            [_p("Total vendido", BOLD), _p(pesos(total), RIGHT)],
        ],
        colWidths=[WIDTH * 0.6, WIDTH * 0.4],
    )
    summary.setStyle(TableStyle([
        ("SPAN", (0, 0), (1, 0)),
        ("LINEBELOW", (0, 0), (-1, 0), 1, colors.black),
        ("LINEABOVE", (0, 2), (-1, 2), 0.8, colors.black),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(summary)
    _document(buffer, title).build(story)
    return buffer.getvalue()
