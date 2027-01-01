import os
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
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
APP_TIMEZONE = ZoneInfo("Europe/Berlin")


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


def _deviation_text(current, previous) -> str:
    numeric = (int, float)
    if (
        not isinstance(current, numeric) or isinstance(current, bool)
        or not isinstance(previous, numeric) or isinstance(previous, bool)
        or previous == 0
    ):
        return "—"
    deviation = (current - previous) / abs(previous) * 100
    return f"{deviation:+.1f}".replace(".", ",") + " %"


def _comparison_text(current, previous) -> str:
    if previous is None:
        return "—"
    return f"{_value_text(previous)}\n{_deviation_text(current, previous)}"


def _meter_total_key(row: dict) -> tuple:
    return (
        row.get("device_id"),
        str(row.get("device") or ""),
        str(row.get("meter_number") or ""),
        str(row.get("point") or ""),
        str(row.get("unit") or "").strip().casefold(),
    )


def _yearly_meter_totals(rows: list[dict], value_key: str = "value") -> list[dict]:
    totals = {}
    for row in rows:
        unit = str(row.get("unit") or "")
        key = _meter_total_key(row)
        total = totals.setdefault(key, {
            "device_id": row.get("device_id"),
            "device": str(row.get("device") or ""),
            "meter_number": str(row.get("meter_number") or ""),
            "point": str(row.get("point") or ""),
            "unit": unit,
            "value": None,
        })
        value = row.get(value_key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            total["value"] = value if total["value"] is None else total["value"] + value
    return sorted(
        totals.values(),
        key=lambda item: (item["device"], item["point"], item["unit"]),
    )


def build_invoice_pdf(data: dict) -> bytes:
    yearly = data["invoice_type"] == "yearly"
    include_previous_year = bool(data.get("include_previous_year"))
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
        leftIndent=0, firstLineIndent=0, alignment=TA_LEFT,
    )
    creation_style = ParagraphStyle(
        "InvoiceCreation", parent=small, alignment=TA_CENTER,
    )
    cell_style = ParagraphStyle(
        "InvoiceCell", parent=small, fontSize=7, leading=9,
    )
    object_style = ParagraphStyle(
        "InvoiceObject", parent=small, fontSize=10, leading=12,
        textColor=colors.HexColor("#1d2b42"),
    )
    story = []

    settings = data.get("settings", {})
    created_at = data.get("created_at") or datetime.now(timezone.utc)
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    creation_label = created_at.astimezone(APP_TIMEZONE).strftime("%d.%m.%Y, %H:%M Uhr")
    story.append(Paragraph(_text(data.get("title", "Verbrauchsabrechnung")), styles["Title"]))
    story.append(Paragraph(f"<b>Erstellt am:</b> {_text(creation_label)}", creation_style))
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
    addresses.hAlign = "LEFT"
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
    headers.append("Verbrauch")
    if include_previous_year:
        headers.append("Vorjahr / +/- %")
    headers.extend(["Einheit", "Status"])
    if include_previous_year and yearly:
        widths = [30 * mm, 38 * mm, 15 * mm, 20 * mm, 25 * mm, 15 * mm, 37 * mm]
    elif include_previous_year:
        widths = [34 * mm, 43 * mm, 25 * mm, 25 * mm, 18 * mm, 35 * mm]
    elif yearly:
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
            details = (data.get("rental_object_details") or {}).get(object_name) or {}
            area = details.get("heated_area_sqm")
            heating_type = (details.get("heating_type") or "").strip()
            if area is not None:
                area_text = f"{float(area):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".").rstrip("0").rstrip(",") + " m²"
            else:
                area_text = "—"
            story.append(Paragraph(
                f"<b>Beheizte Fläche:</b> {_text(area_text)} &nbsp;&nbsp;&nbsp; <b>Heizart:</b> {_text(heating_type or '—')}",
                small,
            ))
        elif data.get("period_label"):
            story.append(Paragraph(f"<b>Zeitraum:</b> {_text(data['period_label'])}", small))
        story.append(Spacer(1, 2 * mm))

        table_data = [headers]
        for row in object_rows:
            values = [
                f"{row.get('device', '')} / {row.get('meter_number', '')}",
                row.get("point", ""),
            ]
            if yearly:
                values.append(MONTH_NAMES[row["month"] - 1])
            values.append(_value_text(row.get("value")))
            comparison_index = None
            if include_previous_year:
                comparison_index = len(values)
                values.append(_comparison_text(row.get("value"), row.get("previous_value")))
            values.extend([
                row.get("unit", ""),
                _status_text(row),
            ])
            table_data.append([
                Paragraph(_text(value), cell_style) if index < 2 or index == comparison_index else value
                for index, value in enumerate(values)
            ])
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
        table.setStyle(TableStyle(table_style))
        story.append(table)
        if yearly and object_rows:
            yearly_totals = _yearly_meter_totals(object_rows)
            if yearly_totals:
                previous_totals = (
                    _yearly_meter_totals(object_rows, value_key="previous_value")
                    if include_previous_year else []
                )
                previous_by_key = {_meter_total_key(total): total for total in previous_totals}
                story.append(Spacer(1, 3 * mm))
                story.append(Paragraph("<b>Jahressummen je Zähler</b>", object_style))
                summary_headers = ["Zähler / Nr.", "Messpunkt", "Jahressumme"]
                if include_previous_year:
                    summary_headers.append("Vorjahr / +/- %")
                summary_headers.append("Einheit")
                summary_data = [summary_headers]
                for total in yearly_totals:
                    row_values = [
                        Paragraph(_text(f"{total['device']} / {total['meter_number']}"), cell_style),
                        Paragraph(_text(total["point"]), cell_style),
                        _value_text(total["value"]),
                    ]
                    comparison_index = None
                    if include_previous_year:
                        previous = previous_by_key.get(_meter_total_key(total))
                        comparison_index = len(row_values)
                        row_values.append(_comparison_text(
                            total["value"], previous["value"] if previous else None,
                        ))
                    row_values.append(total["unit"])
                    summary_data.append([
                        Paragraph(_text(value), cell_style) if index == comparison_index else value
                        for index, value in enumerate(row_values)
                    ])
                summary_widths = (
                    [50 * mm, 55 * mm, 25 * mm, 30 * mm, 20 * mm]
                    if include_previous_year else [60 * mm, 65 * mm, 30 * mm, 25 * mm]
                )
                summary_table = Table(
                    summary_data,
                    colWidths=summary_widths,
                    repeatRows=1,
                )
                summary_table.setStyle(TableStyle(table_style))
                story.append(summary_table)
        story.append(Spacer(1, 5 * mm))

    def draw_footer(canvas, doc):
        canvas.saveState()
        width, _height = doc.pagesize
        canvas.setFont("Helvetica", 7)
        footer_x = 15 * mm
        footer_meta_y = 3 * mm
        version_text = f"VerbrauchsWerk Version {APP_VERSION} - "
        copyright_text = "© 2026 by BPW"
        canvas.drawString(footer_x, footer_meta_y, version_text)
        copyright_x = footer_x + canvas.stringWidth(version_text, "Helvetica", 7)
        canvas.drawString(copyright_x, footer_meta_y, copyright_text)
        canvas.linkURL(
            GITHUB_PROJECT_URL,
            (
                copyright_x,
                footer_meta_y,
                copyright_x + canvas.stringWidth(copyright_text, "Helvetica", 7),
                footer_meta_y + 7,
            ),
            relative=0,
        )
        canvas.drawRightString(width - 15 * mm, footer_meta_y, f"Seite {doc.page}")
        if data.get("footer_text"):
            footer = Paragraph(_text(data["footer_text"]), small)
            footer.wrap(width - 30 * mm, 18 * mm)
            footer.drawOn(canvas, 15 * mm, 13 * mm)
        status_legend = Paragraph(
            "<b>Status:</b> vollständig = alle Werte vorhanden · "
            "unvollständig = Werte fehlen · keine Daten = keine Messwerte · "
            "Rücksetzung = Zählerstand zurückgesetzt",
            ParagraphStyle(
                "InvoiceStatusLegend", parent=small, fontSize=5.5, leading=6,
                textColor=colors.HexColor("#65758a"),
            ),
        )
        status_legend.wrap(width - 30 * mm, 6 * mm)
        status_legend.drawOn(canvas, 15 * mm, 7 * mm)
        canvas.restoreState()

    document.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    return buffer.getvalue()
