import os
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _load_app_version() -> str:
    configured = os.getenv("APP_VERSION", "").strip()
    if configured:
        return configured
    version_file = Path(__file__).resolve().parents[2] / "version.txt"
    try:
        return version_file.read_text(encoding="utf-8").splitlines()[0].strip() or "0.1.0"
    except (OSError, IndexError):
        return "0.1.0"


APP_VERSION = _load_app_version()
GITHUB_PROJECT_URL = "https://github.com/bpw23/mieterstrom"


MONTH_NAMES = [
    "Januar", "Februar", "März", "April", "Mai", "Juni",
    "Juli", "August", "September", "Oktober", "November", "Dezember",
]


def _text(value) -> str:
    return escape(str(value or "")).replace("\n", "<br/>")


def _value_text(value) -> str:
    if value is None:
        return "—"
    return f"{value:.3f}".rstrip("0").rstrip(".").replace(".", ",")


def _status_text(row: dict) -> str:
    if row.get("value") is None:
        return "keine Daten"
    if row.get("reset"):
        return "Rücksetzung"
    if row.get("complete"):
        return "vollständig"
    return "unvollständig"


def _invoice_totals(rows: list[dict]) -> list[dict]:
    totals = {}
    for row in rows:
        value = row.get("value")
        if value is None or row.get("reset"):
            continue
        unit = (row.get("unit") or "").strip()
        key = unit.casefold()
        total = totals.setdefault(key, {
            "unit": unit,
            "value": 0.0,
            "complete": True,
        })
        total["value"] += value
        total["complete"] = total["complete"] and bool(row.get("complete"))
    return list(totals.values())


def build_invoice_pdf(data: dict) -> bytes:
    yearly = data["invoice_type"] == "yearly"
    pagesize = A4
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=pagesize,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=18 * mm,
        bottomMargin=32 * mm,
        title=data.get("title", "Abrechnung"),
        author=data.get("settings", {}).get("issuer_name", ""),
    )
    styles = getSampleStyleSheet()
    small = ParagraphStyle(
        "InvoiceSmall", parent=styles["BodyText"], fontName="Helvetica",
        fontSize=8, leading=10, textColor=colors.HexColor("#45546a"),
    )
    cell_style = ParagraphStyle(
        "InvoiceCell", parent=small, fontSize=7, leading=9,
    )
    total_cell_style = ParagraphStyle(
        "InvoiceTotalCell", parent=cell_style, fontName="Helvetica-Bold",
    )
    object_style = ParagraphStyle(
        "InvoiceObject", parent=small, fontSize=10, leading=12,
        textColor=colors.HexColor("#1d2b42"),
    )
    story = []

    settings = data.get("settings", {})
    story.append(Paragraph(_text(data.get("title", "Energieabrechnung")), styles["Title"]))
    story.append(Spacer(1, 6 * mm))

    renter = data.get("renter", {})
    renter_lines = [
        renter.get("name", ""),
        renter.get("street", ""),
        " ".join(part for part in [renter.get("postal_code", ""), renter.get("city", "")] if part),
    ]
    issuer_lines = [
        settings.get("issuer_name", ""),
        settings.get("issuer_street", ""),
        " ".join(part for part in [settings.get("issuer_postal_code", ""), settings.get("issuer_city", "")] if part),
        settings.get("issuer_email", ""),
        settings.get("issuer_phone", ""),
    ]

    def address_block(label, lines):
        content = "<br/>".join(_text(line) for line in lines if line)
        return Paragraph(f"<b>{_text(label)}</b><br/>{content}", small)

    addresses = Table(
        [[
            address_block("Abrechnungsempfänger", renter_lines),
            address_block("Rechnungssteller", issuer_lines),
        ]],
        colWidths=[document.width / 2, document.width / 2],
    )
    addresses.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6 * mm),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(addresses)
    story.append(Spacer(1, 4 * mm))

    if data.get("header_text"):
        story.append(Paragraph(_text(data['header_text']), small))
        story.append(Spacer(1, 4 * mm))

    rows = data.get("rows", [])
    object_names = list(data.get("rental_objects") or [])
    for row in rows:
        object_name = row.get("rental_object", "")
        if object_name and object_name not in object_names:
            object_names.append(object_name)
    if not object_names:
        object_names = [""]

    headers = ["Zähler / Nr.", "Messpunkt"]
    if yearly:
        headers.append("Monat")
    headers.extend(["Verbrauch", "Einheit", "Status"])
    if yearly:
        widths = [35 * mm, 45 * mm, 18 * mm, 22 * mm, 18 * mm, 42 * mm]
    else:
        widths = [38 * mm, 48 * mm, 30 * mm, 22 * mm, 42 * mm]

    for object_name in object_names:
        object_rows = [
            row for row in rows
            if not object_name or row.get("rental_object", "") == object_name
        ]
        if object_name:
            story.append(Paragraph(f"<b>{_text(object_name)}</b>", object_style))
            if data.get("period_label"):
                story.append(Paragraph(f"<b>Mietzeitraum:</b> {_text(data['period_label'])}", small))
        elif data.get("period_label"):
            story.append(Paragraph(f"<b>Zeitraum:</b> {_text(data['period_label'])}", small))
        story.append(Spacer(1, 2 * mm))

        table_data = [headers]
        total_row_indexes = []
        for row in object_rows:
            values = [
                f"{row.get('device', '')} / {row.get('meter_number', '')}",
                row.get("point", ""),
            ]
            if yearly:
                values.append(MONTH_NAMES[row["month"] - 1])
            values.extend([
                _value_text(row.get("value")),
                row.get("unit", ""),
                _status_text(row),
            ])
            table_data.append([
                Paragraph(_text(value), cell_style) if index < 2 else value
                for index, value in enumerate(values)
            ])
        for total in _invoice_totals(object_rows):
            values = ["Summe", "alle Zähler / Messpunkte"]
            if yearly:
                values.append("Gesamt")
            values.extend([
                _value_text(total["value"]),
                total["unit"],
                "vollständig" if total["complete"] else "vorläufig",
            ])
            table_data.append([
                Paragraph(_text(value), total_cell_style) if index < 2 else value
                for index, value in enumerate(values)
            ])
            total_row_indexes.append(len(table_data) - 1)
        if not object_rows:
            empty_row = ["Keine Verbrauchsdaten für den ausgewählten Zeitraum."] + [""] * (len(headers) - 1)
            table_data.append(empty_row)

        table = Table(table_data, colWidths=widths, repeatRows=1)
        table_style = [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eaf4f0")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#187347")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("LEADING", (0, 0), (-1, -1), 9),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#dfe5ec")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]
        for row_index in total_row_indexes:
            table_style.extend([
                ("FONTNAME", (0, row_index), (-1, row_index), "Helvetica-Bold"),
                ("BACKGROUND", (0, row_index), (-1, row_index), colors.HexColor("#f3f7f5")),
            ])
        table.setStyle(TableStyle(table_style))
        story.append(table)
        story.append(Spacer(1, 5 * mm))

    def draw_footer(canvas, doc):
        canvas.saveState()
        width, _height = doc.pagesize
        canvas.setFont("Helvetica", 7)
        footer_x = 15 * mm
        version_text = f"VerbrauchsWerk Version {APP_VERSION} - "
        copyright_text = "© 2026 by BPW"
        canvas.drawString(footer_x, 7 * mm, version_text)
        copyright_x = footer_x + canvas.stringWidth(version_text, "Helvetica", 7)
        canvas.drawString(copyright_x, 7 * mm, copyright_text)
        canvas.linkURL(
            GITHUB_PROJECT_URL,
            (
                copyright_x,
                7 * mm,
                copyright_x + canvas.stringWidth(copyright_text, "Helvetica", 7),
                7 * mm + 7,
            ),
            relative=0,
        )
        canvas.drawRightString(width - 15 * mm, 7 * mm, f"Seite {doc.page}")
        if data.get("footer_text"):
            footer = Paragraph(_text(data["footer_text"]), small)
            footer.wrap(width - 30 * mm, 18 * mm)
            footer.drawOn(canvas, 15 * mm, 13 * mm)
        canvas.restoreState()

    document.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    return buffer.getvalue()
