"""Draws a quotation in WiWi Phuong Photography's own layout, as an Excel workbook or a PDF."""
import io
import logging
import os
import unicodedata
from functools import lru_cache
from itertools import groupby
from pathlib import Path
from xml.sax.saxutils import escape

import xlsxwriter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Table

log = logging.getLogger("fastdocs.quotes")
ASSETS = Path(__file__).parent / "assets"
LOGO = ASSETS / "quote-logo.png"  # 855 x 193 px
MIME = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}
CONTACT = ["Phone : +84 362 112 982", "Email : wiwiphuong.contact@gmail.com", "Website : www.wiwiphuong.com"]
COLUMNS = ["No", "Description", "Unit", "Qty", "Unit Price", "Total"]
MIN_ROWS = 5  # the printed sheet always shows at least five lines
DARK, GREY = "#404040", "#E4E4E4"


def _day(d) -> str:
    return f"{d.day} {d:%B %Y}" if d else ""


def _num(n) -> str:
    return f"{n:,.2f}".rstrip("0").rstrip(".") if isinstance(n, float) else f"{n:,}"


def _rate(rate: float) -> str:
    return f"VAT ({rate:g}%)"


def _details(q: dict) -> list[tuple[str, str]]:
    return [
        ("CUSTOMER NAME", q["customer_name"]),
        ("CONTACT", q["contact"]),
        ("CUSTOMER ID", q["customer_id"]),
        ("QUOTE NUMBER", q["quote_number"]),
        ("QUOTE DATE", _day(q["quote_date"])),
        ("VALID DATE", _day(q["valid_date"])),
        ("PROJECT", q["project_name"]),
        ("ESTIMATED SHOOTING TIME", q["shooting_time"]),
    ]


# ---------- Excel ----------

def build_xlsx(q: dict) -> bytes:
    """The amounts are live formulas, so changing a price or quantity in Excel updates the totals.

    Each formula is saved together with its result: previews and Excel's Protected View show that
    result without calculating.
    """
    out = io.BytesIO()
    wb = xlsxwriter.Workbook(out, {"in_memory": True})
    ws = wb.add_worksheet("Quotation")
    ws.hide_gridlines(2)
    ws.set_paper(9)  # A4
    ws.fit_to_pages(1, 0)
    ws.set_margins(left=0.5, right=0.5, top=0.6, bottom=0.6)
    ws.center_horizontally()
    for col, width in enumerate([26, 40, 11, 9, 17, 22]):
        ws.set_column(col, col, width)

    LAST = len(COLUMNS) - 1

    def fmt(col: int | None = None, **extra):
        """A cell style; the first and last columns also carry the sheet's outer border."""
        style = {"font_name": "Times New Roman", "font_size": 11, "valign": "vcenter", **extra}
        if col == 0:
            style["left"] = 2
        if col == LAST:
            style["right"] = 2
        return wb.add_format(style)

    def blank(row: int, height: float, **extra):
        ws.set_row(row, height)
        for col in range(LAST + 1):
            ws.write_blank(row, col, None, fmt(col, **extra))

    def wide(row: int, text: str, height: float, **extra):
        ws.set_row(row, height)
        ws.merge_range(row, 0, row, LAST, "", wb.add_format({"font_name": "Times New Roman", "valign": "vcenter", "left": 2, "right": 2, **extra}))
        ws.write_string(row, 0, text, wb.add_format({"font_name": "Times New Roman", "valign": "vcenter", "left": 2, "right": 2, **extra}))

    def value_row(row: int, label: str, height: float = 21, bold=False, text: str | None = None, formula=None):
        """LABEL | value across the remaining columns, on a dotted line."""
        ws.set_row(row, height)
        ws.write_string(row, 0, label, fmt(0, bold=bold, text_wrap=True))
        style = {"bold": bold, "bottom": 4, "text_wrap": True, "align": "left"}
        if formula:
            style["num_format"] = '"VND" #,##0'
        box = wb.add_format({"font_name": "Times New Roman", "font_size": 11, "valign": "vcenter", "right": 2, **style})
        ws.merge_range(row, 1, row, LAST, "", box)
        if formula:
            ws.write_formula(row, 1, formula[0], box, formula[1])
        else:
            ws.write_string(row, 1, text or "", box)

    r = 0
    for i, line in enumerate(CONTACT):
        blank(r, 24, **({"top": 2} if i == 0 else {}))
        ws.write_string(r, 2, line, fmt(font_size=10, **({"top": 2} if i == 0 else {})))
        r += 1
    ws.insert_image(0, 0, str(LOGO), {"x_offset": 22, "y_offset": 20, "x_scale": 0.29, "y_scale": 0.29, "description": "WiWi Phuong Photography"})
    wide(r, "PRICE QUOTATION", 38, font_size=22, bold=True, align="center", font_color="white", bg_color=DARK)
    r += 1
    blank(r, 10)
    r += 1
    for label, text in _details(q):
        value_row(r, label, 32 if len(label) > 20 else 21, label == "PROJECT", text)
        r += 1
    blank(r, 18)
    r += 1

    ws.set_row(r, 22)
    for col, name in enumerate(COLUMNS):
        ws.write_string(r, col, name, fmt(col, bold=True, font_size=12, align="center", font_color="white", bg_color=DARK))
    r += 1
    first = r
    for n in range(max(MIN_ROWS, len(q["items"]))):
        item = q["items"][n] if n < len(q["items"]) else None
        ws.set_row(r, max(22, 15 * (1 + len(item["description"]) // 40)) if item else 22)
        dotted = {"bottom": 4, "align": "center"}
        ws.write_string(r, 0, f"{n + 1}/", fmt(0, bold=True, align="center"))
        ws.write_string(r, 1, item["description"] if item else "", fmt(1, **dotted, text_wrap=True))
        ws.write_string(r, 2, item["unit"] if item else "", fmt(2, **dotted))
        qty = fmt(3, **dotted, num_format="#,##0.##" if item and item["qty"] % 1 else "#,##0")
        price = fmt(4, bottom=4, align="right", num_format="#,##0_)")
        if item:
            ws.write_number(r, 3, item["qty"], qty)
            ws.write_number(r, 4, item["unit_price"], price)
        else:
            ws.write_blank(r, 3, None, qty)
            ws.write_blank(r, 4, None, price)
        # accounting style: "VND" on the left, the amount on the right, "-" for zero
        total = fmt(5, bottom=4, num_format='_("VND"* #,##0_);_("VND"* -#,##0_);_("VND"* "-"_)')
        ws.write_formula(r, 5, f"=ROUND(D{r + 1}*E{r + 1},0)", total, item["total"] if item else 0)
        r += 1
    last = r - 1
    blank(r, 18)
    r += 1

    amount_row = r
    value_row(r, "TOTAL AMOUNT", formula=(f"=SUM(F{first + 1}:F{last + 1})", q["amount"]))
    value_row(r + 1, _rate(q["vat_rate"]), formula=(f"=ROUND(B{amount_row + 1}*{q['vat_rate']:g}/100,0)", q["vat"]))
    value_row(r + 2, "GRAND TOTAL", bold=True, formula=(f"=B{amount_row + 1}+B{amount_row + 2}", q["grand"]))
    value_row(r + 3, "IN WORDS", 34 if len(q["words"]) > 85 else 21, text=q["words"])
    r += 4
    blank(r, 30)
    r += 1
    value_row(r, "PREPARED BY", bold=True, text=q["prepared_by"])
    r += 1
    blank(r, 24)
    r += 1
    wide(r, "Important Note:", 20, bold=True, font_size=11, font_color="white", bg_color=DARK)
    r += 1
    notes = [f"{i}. {text}" for i, text in enumerate(q["notes"], start=1)] or [""]
    for i, text in enumerate(notes):
        end = {"bottom": 2} if i == len(notes) - 1 else {}
        wide(r, text, 20 * (1 + len(text) // 120), italic=True, font_size=10, font_color="#606060", bg_color=GREY, text_wrap=True, **end)
        r += 1
    ws.print_area(0, 0, r - 1, LAST)
    wb.close()
    return out.getvalue()


# ---------- PDF ----------

def _fonts() -> None:
    if "Quote" not in pdfmetrics.getRegisteredFontNames():
        for name, file in (("Quote", "Regular"), ("Quote-Bold", "Bold"), ("Quote-Italic", "Italic")):
            pdfmetrics.registerFont(TTFont(name, ASSETS / f"LiberationSerif-{file}.ttf"))


# Our own font has Vietnamese, Greek and Cyrillic letters. For any other (a Korean or Japanese customer's name, a
# star in the notes) the computer's fonts are used. Windows and macOS always have these; the first one with the
# letter is taken.
_WINDOWS_FONTS = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
OTHER_FONTS = [
    *(_WINDOWS_FONTS / name for name in ("malgun.ttf", "msgothic.ttc", "msyh.ttc", "simsun.ttc", "LeelawUI.ttf", "seguisym.ttf")),
    Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
    Path("/Library/Fonts/Arial Unicode.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
]


@lru_cache(maxsize=None)
def _other_font(path: Path) -> str | None:
    """Make a font of the computer available; its name, or None when it is not there or not of a usable kind."""
    if not path.is_file():
        return None
    name = f"Other-{path.stem}"
    try:
        pdfmetrics.registerFont(TTFont(name, str(path)))
    except Exception:  # noqa: BLE001 - an odd font file must not stop the quotation
        log.warning("The font %s cannot be used", path, exc_info=True)
        return None
    return name


def _font_for(letter: str, own: str) -> str | None:
    """The font to print a letter with; None when no font has it."""
    if ord(letter) in pdfmetrics.getFont(own).face.charToGlyph:
        return own
    for path in OTHER_FONTS:
        name = _other_font(path)
        if name and ord(letter) in pdfmetrics.getFont(name).face.charToGlyph:
            return name
    return None


def _markup(value: str, own: str) -> str:
    """The text as reportlab wants it, with the font named wherever another one is needed."""
    letters = []
    for ch in unicodedata.normalize("NFC", value):
        font = own if ch.isspace() else _font_for(ch, own)
        if font:
            letters.append((font, ch))
        elif unicodedata.category(ch)[0] in "LN":  # a letter nobody can print must not vanish without a trace
            letters.append((own, "?"))
    parts = []
    for font, group in groupby(letters, key=lambda pair: pair[0]):
        piece = escape("".join(ch for _, ch in group))
        parts.append(piece if font == own else f'<font name="{font}">{piece}</font>')
    return "".join(parts)


def build_pdf(q: dict) -> bytes:
    _fonts()
    width = 496
    dark, ink, soft = colors.HexColor(DARK), colors.HexColor("#333333"), colors.HexColor("#606060")
    dotted = (0.7, ink, "butt", (1, 1.4))

    def text(value, font="Quote", size=9, align=0, color=ink):
        # splitLongWords keeps an unbroken string (a link, say) inside its cell
        style = ParagraphStyle("x", fontName=font, fontSize=size, leading=size * 1.25, alignment=align, textColor=color, splitLongWords=1)
        return Paragraph(_markup(str(value), font), style)

    def block(rows, widths, extra=(), heights=None, **kw):
        """Every part of the sheet is a full-width table whose sides together make the outer frame."""
        t = Table(rows, colWidths=widths, rowHeights=heights, **kw)
        t.setStyle(
            [
                ("LINEBEFORE", (0, 0), (0, -1), 1.3, colors.black),
                ("LINEAFTER", (-1, 0), (-1, -1), 1.3, colors.black),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                *extra,
            ]
        )
        return t

    def gap(height):
        return block([[""]], [width], heights=[height])

    def labelled(rows):
        cells = [
            [text(label, "Quote-Bold" if bold else "Quote"), text(":", "Quote-Bold" if bold else "Quote"), text(value, "Quote-Bold" if strong else "Quote")]
            for label, value, bold, strong in rows
        ]
        return block(cells, [98, 12, width - 110], [("LINEBELOW", (2, 0), (2, -1), *dotted)])

    contact = [[text(line, size=8)] for line in CONTACT]
    head = block(
        [[Image(str(LOGO), width=104, height=104 * 193 / 855), Table(contact, colWidths=[300], rowHeights=[12] * 3)]],
        [160, width - 160],
        [("LINEABOVE", (0, 0), (-1, 0), 1.3, colors.black), ("LEFTPADDING", (0, 0), (0, 0), 20)],
        [54],
    )
    title = block([[text("PRICE QUOTATION", "Quote-Bold", 19, TA_CENTER, colors.white)]], [width], [("BACKGROUND", (0, 0), (-1, -1), dark), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)])

    details = labelled([(label, value, label == "PROJECT", False) for label, value in _details(q)])

    rows = [[text(c, "Quote-Bold", 9.5, TA_CENTER, colors.white) for c in COLUMNS]]
    for n in range(max(MIN_ROWS, len(q["items"]))):
        item = q["items"][n] if n < len(q["items"]) else None
        rows.append(
            [
                text(f"{n + 1}/", "Quote-Bold", align=TA_CENTER),
                text(item["description"] if item else "", align=TA_CENTER),
                text(item["unit"] if item else "", align=TA_CENTER),
                text(_num(item["qty"]) if item else "", align=TA_CENTER),
                text(_num(item["unit_price"]) if item else "", align=TA_RIGHT),
                text(f"VND {_num(item['total'])}" if item and item["total"] else "VND  -", align=TA_RIGHT),
            ]
        )
    lines = block(
        rows,
        [46, 186, 54, 44, 76, 90],
        [("BACKGROUND", (0, 0), (-1, 0), dark), ("LINEBELOW", (1, 1), (-1, -1), *dotted)],
        repeatRows=1,
    )

    sums = labelled(
        [
            ("TOTAL AMOUNT", f"VND {_num(q['amount'])}", False, False),
            (_rate(q["vat_rate"]), f"VND {_num(q['vat'])}", False, False),
            ("GRAND TOTAL", f"VND {_num(q['grand'])}", False, True),
            ("IN WORDS", q["words"], False, False),
        ]
    )
    prepared = labelled([("PREPARED BY", q["prepared_by"], True, True)])

    note_rows = [[text("Important Note:", "Quote-Bold", 9.5, color=colors.white)]]
    note_rows += [[text(f"{i}. {line}", "Quote-Italic", 8.5, color=soft)] for i, line in enumerate(q["notes"], start=1)]
    notes = block(
        note_rows,
        [width],
        [
            ("BACKGROUND", (0, 0), (-1, 0), dark),
            ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor(GREY)),
            ("LINEBELOW", (0, -1), (-1, -1), 1.3, colors.black),
        ],
    )

    out = io.BytesIO()
    SimpleDocTemplate(
        out, pagesize=A4, leftMargin=43.5, rightMargin=43.5, topMargin=44, bottomMargin=36,
        title=f"Quotation {q['quote_number']}".strip(), author="WiWi Phuong Photography",
    ).build([head, title, gap(8), details, gap(16), lines, gap(16), sums, gap(26), prepared, gap(26), notes])
    return out.getvalue()
