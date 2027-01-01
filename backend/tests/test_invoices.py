import os
from contextlib import contextmanager
from datetime import date, datetime, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from reportlab.platypus import Paragraph, Table
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-characters")

from app.database import Base
from app.invoicing import _yearly_meter_totals, build_invoice_pdf
from app.main import (
    UNRENTED_INVOICE_NAME,
    _create_automatic_invoices,
    _invoice_rows,
    create_invoice_pdf,
    delete_invoice,
    download_invoice_pdf,
    get_invoice_settings,
    list_invoices,
    run_automations,
    send_invoice_by_email,
    update_invoice_settings,
)
from app.models import Device, Invoice, InvoiceSettings, MeasurementPoint, Reading, RentalObject, Renter, Site, Tenant, User
from app.schemas import InvoiceGenerateInput, InvoiceSettingsInput


@pytest.fixture()
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def make_invoice_data(db):
    admin = User(username="admin", password_hash="x", role="admin")
    primary = User(username="primary", password_hash="x", role="user")
    db.add_all([admin, primary])
    db.flush()
    renter = Renter(
        first_name="Max", last_name="Muster", street="Hauptstr. 1",
        postal_code="10115", city="Berlin", user_id=primary.id,
        move_in_date=date(2024, 1, 1), move_out_date=date(2024, 12, 31),
    )
    db.add(renter)
    db.flush()
    primary.renter_id = renter.id
    rental_object = RentalObject(name="Wohnung 1", renter_id=renter.id)
    tenant = Tenant(name="Rechnungssystem")
    db.add_all([rental_object, tenant])
    db.flush()
    site = Site(tenant_id=tenant.id, rental_object_id=rental_object.id, name="Messstelle")
    db.add(site)
    db.flush()
    device = Device(site_id=site.id, name="SDM", meter_number="SDM-001", host="192.0.2.1")
    db.add(device)
    db.flush()
    point = MeasurementPoint(
        device_id=device.id, name="Wirkenergie", unit="kWh",
        register={"address": 72, "data_type": "float32"},
    )
    db.add(point)
    db.flush()
    for timestamp, value in [
        (datetime(2023, 12, 15, tzinfo=timezone.utc), 100),
        (datetime(2024, 1, 10, tzinfo=timezone.utc), 150),
        (datetime(2024, 2, 10, tzinfo=timezone.utc), 180),
    ]:
        db.add(Reading(point_id=point.id, timestamp=timestamp, value=value))
    db.commit()
    return admin, primary, renter, device


def add_unrented_object(db, name, start_value=200, end_value=260):
    rental_object = RentalObject(name=name, renter_id=None)
    tenant = Tenant(name=f"Tenant {name}")
    db.add_all([rental_object, tenant])
    db.flush()
    site = Site(tenant_id=tenant.id, rental_object_id=rental_object.id, name=f"Messstelle {name}")
    db.add(site)
    db.flush()
    device = Device(site_id=site.id, name=f"Zähler {name}", meter_number=name)
    db.add(device)
    db.flush()
    point = MeasurementPoint(device_id=device.id, name="Wirkenergie", unit="kWh")
    db.add(point)
    db.flush()
    db.add_all([
        Reading(point_id=point.id, timestamp=datetime(2023, 12, 15, tzinfo=timezone.utc), value=start_value),
        Reading(point_id=point.id, timestamp=datetime(2024, 1, 10, tzinfo=timezone.utc), value=end_value),
        Reading(point_id=point.id, timestamp=datetime(2024, 2, 10, tzinfo=timezone.utc), value=end_value + 40),
    ])
    db.commit()
    return rental_object, device


def test_settings_and_monthly_pdf_are_stored_and_downloadable(db):
    admin, _primary, renter, _device = make_invoice_data(db)
    settings = update_invoice_settings(InvoiceSettingsInput.model_validate({
        "issuer_name": "Hausverwaltung Müller",
        "issuer_street": "Verwaltungsweg 2",
        "issuer_postal_code": "10117",
        "issuer_city": "Berlin",
        "issuer_email": "rechnung@example.test",
    }), admin, db)
    assert settings["issuer_name"] == "Hausverwaltung Müller"

    response = create_invoice_pdf(InvoiceGenerateInput.model_validate({
        "renter_id": renter.id, "invoice_type": "monthly", "year": 2024, "month": 1,
        "header_text": "Header-Text", "footer_text": "Footer-Text",
    }), admin, db)

    assert response.media_type == "application/pdf"
    assert response.body.startswith(b"%PDF")
    invoices = list_invoices(user=admin, db=db)
    assert len(invoices) == 1
    assert invoices[0]["renter_name"] == "Max Muster"
    stored = db.get(Invoice, invoices[0]["id"])
    assert stored.header_text == "Header-Text"
    assert stored.footer_text == "Footer-Text"
    downloaded = download_invoice_pdf(stored.id, admin, db)
    assert downloaded.body == response.body


def test_pdf_contains_creation_date_matching_stored_invoice(db):
    admin, _primary, renter, _device = make_invoice_data(db)
    with (
        patch("app.invoicing.Paragraph", wraps=Paragraph) as paragraph_mock,
        patch("app.main.build_invoice_pdf", wraps=build_invoice_pdf) as build_mock,
    ):
        response = create_invoice_pdf(InvoiceGenerateInput.model_validate({
            "renter_id": renter.id, "invoice_type": "monthly", "year": 2024, "month": 1,
        }), admin, db)

    assert response.body.startswith(b"%PDF")
    stored = db.get(Invoice, list_invoices(user=admin, db=db)[0]["id"])
    pdf_data = build_mock.call_args.args[0]
    assert pdf_data["created_at"].replace(tzinfo=None) == stored.created_at.replace(tzinfo=None)
    expected_label = pdf_data["created_at"].astimezone(ZoneInfo("Europe/Berlin")).strftime("%d.%m.%Y, %H:%M Uhr")
    assert any(
        "Erstellt am:" in str(call.args[0]) and expected_label in str(call.args[0])
        for call in paragraph_mock.call_args_list
    )


def test_invoice_text_blocks_have_defaults_and_can_be_updated(db):
    admin, _primary, _renter, _device = make_invoice_data(db)
    db.add(InvoiceSettings(id=1, invoice_text_blocks=None))
    db.commit()

    defaults = get_invoice_settings(admin, db)["invoice_text_blocks"]
    assert len(defaults) >= 3
    assert any(
        block["text"].startswith("Diese Verbrauchsinformation")
        for block in defaults
    )

    custom_blocks = [
        {"name": "Mein Kopf", "text": "Individueller Kopftext", "position": "header"},
        {"name": "Mein Fuß", "text": "Individueller Fußtext", "position": "footer"},
    ]
    saved = update_invoice_settings(
        InvoiceSettingsInput.model_validate({"invoice_text_blocks": custom_blocks}),
        admin,
        db,
    )
    assert saved["invoice_text_blocks"] == custom_blocks
    assert get_invoice_settings(admin, db)["invoice_text_blocks"] == custom_blocks

    cleared = update_invoice_settings(
        InvoiceSettingsInput.model_validate({"invoice_text_blocks": []}),
        admin,
        db,
    )
    assert cleared["invoice_text_blocks"] == []


def test_yearly_pdf_uses_rental_period_and_rejects_outside_month(db):
    admin, _primary, renter, _device = make_invoice_data(db)
    renter.move_in_date = date(2024, 2, 1)
    renter.move_out_date = date(2024, 11, 30)
    db.commit()

    response = create_invoice_pdf(InvoiceGenerateInput.model_validate({
        "renter_id": renter.id, "invoice_type": "yearly", "year": 2024,
    }), admin, db)

    assert response.body.startswith(b"%PDF")
    stored = list_invoices(user=admin, db=db)[0]
    assert stored["period_start"] == "2024-02-01"
    assert stored["period_end"] == "2024-11-30"
    with pytest.raises(HTTPException, match="nicht im Mietobjekt"):
        create_invoice_pdf(InvoiceGenerateInput.model_validate({
            "renter_id": renter.id, "invoice_type": "monthly", "year": 2024, "month": 1,
        }), admin, db)


def test_invoice_creation_is_admin_only_and_lists_are_scoped(db):
    admin, primary, renter, _device = make_invoice_data(db)
    other = User(username="other", password_hash="x", role="user", renter_id=renter.id + 100)
    db.add(other)
    db.commit()

    for actor in (primary, other):
        with pytest.raises(HTTPException, match="Adminrechte"):
            create_invoice_pdf(InvoiceGenerateInput.model_validate({
                "renter_id": renter.id, "invoice_type": "monthly", "year": 2024, "month": 1,
            }), actor, db)

    response = create_invoice_pdf(InvoiceGenerateInput.model_validate({
        "renter_id": renter.id, "invoice_type": "monthly", "year": 2024, "month": 1,
    }), admin, db)

    own = list_invoices(user=primary, db=db)
    assert len(own) == 1
    assert own[0]["renter_id"] == renter.id
    assert len(list_invoices(user=admin, db=db)) == 1
    assert list_invoices(user=other, db=db) == []
    downloaded = download_invoice_pdf(own[0]["id"], primary, db)
    assert downloaded.body == response.body


def test_invoice_list_is_sorted_by_year_and_month(db):
    _admin, primary, renter, _device = make_invoice_data(db)
    for year, month in [(2023, 12), (2024, 1), (2024, 2)]:
        db.add(Invoice(
            renter_id=renter.id,
            renter_name="Max Muster",
            invoice_type="monthly",
            year=year,
            month=month,
            period_start=date(year, month, 1),
            period_end=date(year, month, 28),
            filename=f"abrechnung-{year}-{month}.pdf",
            pdf_content=b"pdf",
        ))
    db.commit()

    listed = list_invoices(user=primary, db=db)

    assert [(item["year"], item["month"]) for item in listed] == [
        (2024, 2), (2024, 1), (2023, 12),
    ]


def test_pdf_supports_multiple_objects_and_github_link():
    pdf = build_invoice_pdf({
        "title": "Testabrechnung",
        "invoice_type": "monthly",
        "renter": {},
        "settings": {},
        "rental_objects": ["Wohnung 1", "Wohnung 2"],
        "period_label": "01.01.2024 – 31.12.2024",
        "rows": [
            {
                "rental_object": "Wohnung 1", "device": "Zähler 1",
                "meter_number": "1", "point": "Wirkenergie", "unit": "kWh", "value": 12.5,
            },
            {
                "rental_object": "Wohnung 2", "device": "Zähler 2",
                "meter_number": "2", "point": "Wirkenergie", "unit": "kWh", "value": 20,
            },
        ],
    })

    assert pdf.startswith(b"%PDF")
    assert b"https://github.com/bpw23/mieterstrom" in pdf


def test_pdf_creation_can_return_metadata_without_download(db):
    admin, _primary, renter, _device = make_invoice_data(db)
    result = create_invoice_pdf(InvoiceGenerateInput.model_validate({
        "renter_id": renter.id, "invoice_type": "monthly", "year": 2024, "month": 1,
    }), admin, db, download=False)

    assert result["renter_name"] == "Max Muster"
    assert result["email_sent_at"] is None
    stored = db.get(Invoice, result["id"])
    assert stored.pdf_content.startswith(b"%PDF")


def test_delete_invoice_removes_stored_pdf(db):
    admin, _primary, renter, _device = make_invoice_data(db)
    create_invoice_pdf(InvoiceGenerateInput.model_validate({
        "renter_id": renter.id, "invoice_type": "monthly", "year": 2024, "month": 1,
    }), admin, db)
    invoice_id = list_invoices(user=admin, db=db)[0]["id"]

    delete_invoice(invoice_id, admin, db)

    assert db.get(Invoice, invoice_id) is None
    assert list_invoices(user=admin, db=db) == []


def test_successful_email_marks_invoice_sent(db, monkeypatch):
    admin, _primary, renter, _device = make_invoice_data(db)
    renter.email = "max@example.test"
    db.commit()
    create_invoice_pdf(InvoiceGenerateInput.model_validate({
        "renter_id": renter.id, "invoice_type": "monthly", "year": 2024, "month": 1,
    }), admin, db)
    item = db.get(Invoice, list_invoices(user=admin, db=db)[0]["id"])
    monkeypatch.setattr("app.main.send_email", lambda *_args, **_kwargs: None)

    result = send_invoice_by_email(item.id, admin, db)

    assert result["status"] == "sent"
    db.refresh(item)
    assert item.email_sent_at is not None
    assert list_invoices(user=admin, db=db)[0]["email_sent_at"] is not None


def test_invoice_rows_contain_monthly_consumption(db):
    admin, _primary, renter, _device = make_invoice_data(db)

    rows, _start, _end, _objects = _invoice_rows(db, admin, renter, 2024, 1)

    assert len(rows) == 1
    assert rows[0]["value"] == 50
    assert rows[0]["complete"] is True
    assert rows[0]["unit"] == "kWh"


def test_invoice_rows_normalize_energy_unit_and_name(db):
    admin, _primary, renter, device = make_invoice_data(db)
    point = device.points[0]
    point.name = "Energy"
    point.unit = " KWh "
    db.commit()

    rows, _start, _end, _objects = _invoice_rows(db, admin, renter, 2024, 1)

    assert len(rows) == 1
    assert rows[0]["value"] == 50


def test_invoice_rows_show_yearly_reading_in_december(db):
    admin, _primary, renter, device = make_invoice_data(db)
    renter.move_out_date = date(2025, 12, 31)
    point = device.points[0]
    db.add_all([
        Reading(
            point_id=point.id,
            timestamp=datetime(2024, 12, 31, tzinfo=timezone.utc),
            value=200,
        ),
        Reading(
            point_id=point.id,
            timestamp=datetime(2025, 12, 31, tzinfo=timezone.utc),
            value=260,
        ),
    ])
    db.commit()

    rows, _start, _end, _objects = _invoice_rows(db, admin, renter, 2025, 12)

    assert len(rows) == 1
    assert rows[0]["month"] == 12
    assert rows[0]["value"] == 60
    assert rows[0]["complete"] is False


def test_yearly_meter_totals_are_separate_and_do_not_mix_units():
    rows = [
        {
            "device_id": 1, "device": "Zähler 1", "meter_number": "1",
            "point": "Wirkenergie", "unit": "kWh", "value": 10,
        },
        {
            "device_id": 1, "device": "Zähler 1", "meter_number": "1",
            "point": "Wirkenergie", "unit": "kWh", "value": 20,
        },
        {
            "device_id": 1, "device": "Zähler 1", "meter_number": "1",
            "point": "Wirkenergie", "unit": "kWh", "value": None,
        },
        {
            "device_id": 2, "device": "Zähler 2", "meter_number": "2",
            "point": "Wirkenergie", "unit": "kWh", "value": 7,
        },
        {
            "device_id": 1, "device": "Zähler 1", "meter_number": "1",
            "point": "Blindenergie", "unit": "kvarh", "value": 4,
        },
    ]

    totals = _yearly_meter_totals(rows)

    assert {
        (item["device"], item["point"], item["unit"]): item["value"]
        for item in totals
    } == {
        ("Zähler 1", "Blindenergie", "kvarh"): 4,
        ("Zähler 1", "Wirkenergie", "kWh"): 30,
        ("Zähler 2", "Wirkenergie", "kWh"): 7,
    }


def test_yearly_pdf_renders_separate_meter_total_table():
    rows = [
        {
            "rental_object": "Wohnung 1", "device_id": 1, "device": "Zähler 1",
            "meter_number": "1", "point": "Wirkenergie", "unit": "kWh",
            "month": 1, "value": 10,
        },
        {
            "rental_object": "Wohnung 1", "device_id": 1, "device": "Zähler 1",
            "meter_number": "1", "point": "Wirkenergie", "unit": "kWh",
            "month": 2, "value": 20,
        },
        {
            "rental_object": "Wohnung 1", "device_id": 2, "device": "Zähler 2",
            "meter_number": "2", "point": "Wirkenergie", "unit": "kWh",
            "month": 1, "value": 7,
        },
    ]

    with patch("app.invoicing.Table", wraps=Table) as table_mock:
        pdf = build_invoice_pdf({
            "title": "Jahresabrechnung",
            "invoice_type": "yearly",
            "renter": {},
            "settings": {},
            "rental_objects": ["Wohnung 1"],
            "rows": rows,
        })

    assert pdf.startswith(b"%PDF")
    summary_tables = [
        call.args[0]
        for call in table_mock.call_args_list
        if call.args and call.args[0]
        and call.args[0][0] == ["Zähler / Nr.", "Messpunkt", "Jahressumme", "Einheit"]
    ]
    assert len(summary_tables) == 1
    assert [row[2] for row in summary_tables[0][1:]] == ["30", "7"]


def test_invoice_rows_include_previous_year_values(db):
    admin, _primary, renter, device = make_invoice_data(db)
    point = device.points[0]
    db.add_all([
        Reading(
            point_id=point.id,
            timestamp=datetime(2022, 12, 15, tzinfo=timezone.utc),
            value=40,
        ),
        Reading(
            point_id=point.id,
            timestamp=datetime(2023, 1, 10, tzinfo=timezone.utc),
            value=70,
        ),
    ])
    db.commit()

    rows, _start, _end, _objects = _invoice_rows(
        db, admin, renter, 2024, 1, include_previous_year=True,
    )

    assert rows[0]["value"] == 50
    assert rows[0]["previous_value"] == 30

    rows_without_comparison, _start, _end, _objects = _invoice_rows(
        db, admin, renter, 2024, 1,
    )
    assert rows_without_comparison[0]["previous_value"] is None


def test_create_invoice_pdf_passes_previous_year_option(db):
    admin, _primary, renter, device = make_invoice_data(db)
    point = device.points[0]
    db.add_all([
        Reading(
            point_id=point.id,
            timestamp=datetime(2022, 12, 15, tzinfo=timezone.utc),
            value=40,
        ),
        Reading(
            point_id=point.id,
            timestamp=datetime(2023, 1, 10, tzinfo=timezone.utc),
            value=70,
        ),
    ])
    db.commit()

    with patch("app.main.build_invoice_pdf", wraps=build_invoice_pdf) as build_mock:
        response = create_invoice_pdf(InvoiceGenerateInput.model_validate({
            "renter_id": renter.id, "invoice_type": "monthly", "year": 2024, "month": 1,
            "include_previous_year": True,
        }), admin, db)

    assert response.body.startswith(b"%PDF")
    pdf_data = build_mock.call_args.args[0]
    assert pdf_data["include_previous_year"] is True
    assert pdf_data["rows"][0]["previous_value"] == 30


def test_pdf_monthly_comparison_contains_previous_value_and_deviation():
    with patch("app.invoicing.Table", wraps=Table) as table_mock:
        pdf = build_invoice_pdf({
            "title": "Monatsabrechnung",
            "invoice_type": "monthly",
            "include_previous_year": True,
            "renter": {},
            "settings": {},
            "rental_objects": ["Wohnung 1"],
            "rows": [
                {
                    "rental_object": "Wohnung 1", "device_id": 1, "device": "Zähler 1",
                    "meter_number": "1", "point": "Wirkenergie", "unit": "kWh",
                    "month": 1, "value": 50, "previous_value": 40, "complete": True,
                },
            ],
        })

    assert pdf.startswith(b"%PDF")
    comparison_tables = [
        call.args[0]
        for call in table_mock.call_args_list
        if call.args and call.args[0]
        and "Vorjahr / +/- %" in call.args[0][0]
    ]
    assert len(comparison_tables) == 1
    comparison_table = comparison_tables[0]
    comparison_index = comparison_table[0].index("Vorjahr / +/- %")
    comparison_cell = comparison_table[1][comparison_index]
    assert isinstance(comparison_cell, Paragraph)
    assert "40" in comparison_cell.getPlainText()
    assert "+25,0 %" in comparison_cell.getPlainText()


def test_pdf_yearly_summary_compares_previous_year_totals():
    rows = [
        {
            "rental_object": "Wohnung 1", "device_id": 1, "device": "Zähler 1",
            "meter_number": "1", "point": "Wirkenergie", "unit": "kWh",
            "month": 1, "value": 10, "previous_value": 5, "complete": True,
        },
        {
            "rental_object": "Wohnung 1", "device_id": 1, "device": "Zähler 1",
            "meter_number": "1", "point": "Wirkenergie", "unit": "kWh",
            "month": 2, "value": 20, "previous_value": 10, "complete": True,
        },
    ]

    with patch("app.invoicing.Table", wraps=Table) as table_mock:
        pdf = build_invoice_pdf({
            "title": "Jahresabrechnung",
            "invoice_type": "yearly",
            "include_previous_year": True,
            "renter": {},
            "settings": {},
            "rental_objects": ["Wohnung 1"],
            "rows": rows,
        })

    assert pdf.startswith(b"%PDF")
    summary_tables = [
        call.args[0]
        for call in table_mock.call_args_list
        if call.args and call.args[0]
        and call.args[0][0] == ["Zähler / Nr.", "Messpunkt", "Jahressumme", "Vorjahr / +/- %", "Einheit"]
    ]
    assert len(summary_tables) == 1
    summary_table = summary_tables[0]
    comparison_cell = summary_table[1][3]
    assert isinstance(comparison_cell, Paragraph)
    assert "15" in comparison_cell.getPlainText()
    assert "+100,0 %" in comparison_cell.getPlainText()


def test_unrented_objects_are_combined_in_one_invoice(db):
    admin, _primary, _renter, _device = make_invoice_data(db)
    add_unrented_object(db, "Leerwohnung A")
    add_unrented_object(db, "Leerwohnung B")

    with patch("app.main.build_invoice_pdf", wraps=build_invoice_pdf) as build_mock:
        result = create_invoice_pdf(InvoiceGenerateInput.model_validate({
            "renter_id": None, "invoice_type": "monthly", "year": 2024, "month": 1,
        }), admin, db, download=False)

    assert result["renter_id"] is None
    assert result["renter_name"] == UNRENTED_INVOICE_NAME
    assert result["rental_object_names"] == "Leerwohnung A, Leerwohnung B"
    pdf_data = build_mock.call_args.args[0]
    assert pdf_data["rental_objects"] == ["Leerwohnung A", "Leerwohnung B"]
    assert {row["rental_object"] for row in pdf_data["rows"]} == {"Leerwohnung A", "Leerwohnung B"}
    stored = db.get(Invoice, result["id"])
    assert stored.renter_id is None
    assert stored.period_start == date(2024, 1, 1)
    assert stored.period_end == date(2024, 1, 31)


def test_unrented_invoice_requires_unrented_objects(db):
    admin, _primary, _renter, _device = make_invoice_data(db)

    with pytest.raises(HTTPException, match="Keine unvermieteten Mietobjekte"):
        create_invoice_pdf(InvoiceGenerateInput.model_validate({
            "renter_id": None, "invoice_type": "monthly", "year": 2024, "month": 1,
        }), admin, db)


def test_automatic_creation_supports_both_intervals_and_unrented_group(db):
    admin, _primary, renter, _device = make_invoice_data(db)
    renter.move_in_date = date(2023, 1, 1)
    renter.move_out_date = date(2025, 12, 31)
    db.add(InvoiceSettings(id=1, auto_monthly_invoices=True, auto_yearly_invoices=True))
    db.commit()
    add_unrented_object(db, "Leerwohnung A")

    monthly = _create_automatic_invoices(db, admin, "monthly", 2024, 1)
    yearly = _create_automatic_invoices(db, admin, "yearly", 2024, None)

    assert monthly[0] == 2
    assert yearly[0] == 2
    assert {
        (item.invoice_type, item.year, item.month, item.renter_id)
        for item in db.scalars(select(Invoice)).all()
    } == {
        ("monthly", 2024, 1, renter.id),
        ("monthly", 2024, 1, None),
        ("yearly", 2024, None, renter.id),
        ("yearly", 2024, None, None),
    }


def test_run_automations_runs_monthly_and_yearly(db, monkeypatch):
    admin, _primary, renter, _device = make_invoice_data(db)
    renter.move_in_date = date(2023, 1, 1)
    renter.move_out_date = date(2025, 12, 31)
    db.add(InvoiceSettings(id=1, auto_monthly_invoices=True, auto_yearly_invoices=True))
    db.commit()

    @contextmanager
    def session_override():
        yield db

    monkeypatch.setattr("app.main.SessionLocal", session_override)
    monkeypatch.setattr("app.main.utc_now", lambda: datetime(2025, 1, 15, tzinfo=timezone.utc))
    monkeypatch.setattr("app.main.send_annual_backup_reminder", lambda *_args, **_kwargs: False)

    run_automations()

    assert {
        (item.invoice_type, item.year, item.month)
        for item in db.scalars(select(Invoice)).all()
    } == {
        ("monthly", 2024, 12),
        ("yearly", 2024, None),
    }


def test_saving_settings_runs_enabled_invoice_automations(db, monkeypatch):
    admin, _primary, renter, _device = make_invoice_data(db)
    renter.move_in_date = date(2023, 1, 1)
    renter.move_out_date = date(2025, 12, 31)
    db.commit()
    monkeypatch.setattr("app.main.utc_now", lambda: datetime(2025, 1, 15, tzinfo=timezone.utc))

    saved = update_invoice_settings(InvoiceSettingsInput.model_validate({
        "auto_monthly_invoices": True,
        "auto_yearly_invoices": True,
    }), admin, db)

    assert saved["auto_monthly_invoices"] is True
    assert saved["auto_yearly_invoices"] is True
    assert {
        (item.invoice_type, item.year, item.month)
        for item in db.scalars(select(Invoice)).all()
    } == {
        ("monthly", 2024, 12),
        ("yearly", 2024, None),
    }


def test_pdf_footer_contains_status_legend():
    with patch("app.invoicing.Paragraph", wraps=Paragraph) as paragraph_mock:
        pdf = build_invoice_pdf({
            "title": "Testabrechnung",
            "invoice_type": "monthly",
            "renter": {},
            "settings": {},
            "footer_text": "Freitext",
            "rows": [],
        })

    assert pdf.startswith(b"%PDF")
    assert any(
        "Status:" in str(call.args[0])
        and "unvollständig" in str(call.args[0])
        and "Rücksetzung" in str(call.args[0])
        for call in paragraph_mock.call_args_list
    )
