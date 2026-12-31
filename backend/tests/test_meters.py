from datetime import date, datetime, timezone

import json
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from fastapi import HTTPException

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-characters")

from app.database import Base
from app.main import (
    create_manual_reading,
    create_meter,
    create_rental_object,
    create_tenant_reading,
    delete_reading,
    list_consumption_renters,
    list_meters,
    list_meter_values,
    list_readings,
    list_rental_objects,
    list_tenant_reading_meters,
    monthly_consumption,
    update_meter,
    update_reading,
    update_meter_status,
    update_rental_object,
)
from app.models import Device, MeterDefinition, MeasurementPoint, Reading, RentalObject, Renter, Site, Tenant, User
from app.schemas import (
    ManualReadingInput, MeterDefinitionInput, MeterInput, MeterStatusInput, PointInput,
    ReadingUpdateInput, RentalObjectCreateInput,
)


@pytest.fixture()
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def make_object(db, username="mieter1", name="Wohnung 1"):
    admin = db.scalar(select(User).where(User.username == "admin"))
    if admin is None:
        admin = User(username="admin", password_hash="not-used", role="admin")
        db.add(admin)
    user = User(username=username, password_hash="not-used", role="user")
    db.add(user)
    db.flush()
    renter = Renter(first_name="Max", last_name="Muster", user_id=user.id)
    db.add(renter)
    db.flush()
    user.renter_id = renter.id
    rental_object = RentalObject(name=name, renter_id=renter.id)
    db.add(rental_object)
    db.commit()
    return admin, user, rental_object


def meter_input(rental_object, **overrides):
    values = {
        "name": "Zähler 1",
        "meter_number": "SDM-001",
        "kind": "strom",
        "host": "192.168.1.50",
        "port": 502,
        "unit_id": 1,
        "meter_definition": "sdm",
        "rental_object_id": rental_object.id,
        "enabled": True,
        "comment": "",
    }
    values.update(overrides)
    return MeterInput.model_validate(values)


def test_meter_assignment_and_point_synchronization(db):
    admin, _user, rental_object = make_object(db)
    db.add(MeterDefinition(
        key="sdm",
        name="SDM",
        config={"points": [{
            "name": "Wirkenergie Bezug",
            "register": {"address": 72, "function": "input", "data_type": "float32"},
            "unit": "kWh",
        }]},
    ))
    db.commit()
    meter = create_meter(meter_input(rental_object), admin, db)
    assert meter["rental_object_id"] == rental_object.id
    assert meter["meter_number"] == "SDM-001"
    assert meter["kind"] == "strom"
    assert len(meter["points"]) == 1

    # An update without meter_ids must not remove the existing assignment.
    update_rental_object(rental_object.id, RentalObjectCreateInput.model_validate({
        "name": rental_object.name,
        "renter_id": rental_object.renter_id,
    }), admin, db)
    assert db.get(Device, meter["id"]).site.rental_object_id == rental_object.id

    update_rental_object(rental_object.id, RentalObjectCreateInput.model_validate({
        "name": rental_object.name,
        "renter_id": rental_object.renter_id,
        "meter_ids": [],
    }), admin, db)
    assert db.get(Device, meter["id"]).site.rental_object_id is None

    update_meter(meter["id"], meter_input(rental_object, points=[]), admin, db)
    assert db.get(Device, meter["id"]).points == []


def test_meter_list_is_limited_to_the_readers_object(db):
    admin, first_user, first_object = make_object(db)
    _second_admin, _second_user, second_object = make_object(db, username="mieter2", name="Wohnung 2")
    first_meter = create_meter(meter_input(first_object, meter_definition=None), admin, db)
    create_meter(meter_input(second_object, name="Zähler 2", meter_definition=None), admin, db)

    visible = list_meters(user=first_user, db=db)
    assert [item["id"] for item in visible] == [first_meter["id"]]
    assert len(list_meters(user=admin, db=db)) == 2


def test_monthly_consumption_uses_previous_reading_and_handles_year_change(db):
    admin, _user, rental_object = make_object(db)
    meter = create_meter(meter_input(
        rental_object,
        meter_definition=None,
        points=[{
            "name": "Wirkenergie Bezug",
            "register": {"address": 72, "function": "input", "data_type": "float32"},
            "unit": "kWh",
        }],
    ), admin, db)
    point_id = meter["points"][0]["id"]
    for timestamp, value in [
        (datetime(2023, 12, 15, tzinfo=timezone.utc), 100),
        (datetime(2024, 1, 10, tzinfo=timezone.utc), 120),
        (datetime(2024, 1, 31, tzinfo=timezone.utc), 150),
        (datetime(2024, 2, 10, tzinfo=timezone.utc), 180),
    ]:
        db.add(Reading(point_id=point_id, timestamp=timestamp, value=value))
    db.commit()

    result = monthly_consumption(year=2024, rental_object_id=rental_object.id, user=admin, db=db)
    values = {row["month"]: row["value"] for row in result["months"]}
    assert values[1] == 50
    assert values[2] == 30
    assert values[3] is None
    january = next(row for row in result["months"] if row["month"] == 1)
    assert january["complete"] is True
    assert january["device"] == "Zähler 1"


def test_update_meter_preserves_assignment_when_field_is_omitted(db):
    admin, _user, rental_object = make_object(db)
    meter = create_meter(meter_input(rental_object, meter_definition=None), admin, db)
    payload = meter_input(rental_object, meter_definition=None).model_dump(
        exclude={"rental_object_id"}
    )

    update_meter(meter["id"], MeterInput.model_validate(payload), admin, db)
    assert db.get(Device, meter["id"]).site.rental_object_id == rental_object.id

    payload["rental_object_id"] = None
    update_meter(meter["id"], MeterInput.model_validate(payload), admin, db)
    assert db.get(Device, meter["id"]).site.rental_object_id is None


def test_monthly_consumption_does_not_attribute_multi_month_gap(db):
    admin, _user, rental_object = make_object(db)
    meter = create_meter(meter_input(
        rental_object,
        meter_definition=None,
        points=[{
            "name": "Wirkenergie Bezug",
            "register": {"address": 72, "function": "input", "data_type": "float32"},
            "unit": "kWh",
        }],
    ), admin, db)
    point_id = meter["points"][0]["id"]
    for timestamp, value in [
        (datetime(2023, 12, 15, tzinfo=timezone.utc), 100),
        (datetime(2024, 3, 10, tzinfo=timezone.utc), 130),
    ]:
        db.add(Reading(point_id=point_id, timestamp=timestamp, value=value))
    db.commit()

    result = monthly_consumption(year=2024, rental_object_id=rental_object.id, user=admin, db=db)
    march = next(row for row in result["months"] if row["month"] == 3)
    assert march["value"] is None
    assert march["complete"] is False


def test_meter_point_names_must_be_unique(db):
    admin, _user, rental_object = make_object(db)
    meter = create_meter(meter_input(rental_object, meter_definition=None), admin, db)
    point = {
        "name": "Wirkenergie",
        "register": {"address": 72, "function": "input", "data_type": "float32"},
        "unit": "kWh",
    }

    with pytest.raises(HTTPException, match="eindeutig"):
        update_meter(meter["id"], meter_input(
            rental_object,
            meter_definition=None,
            points=[point, {**point, "name": "wirkenergie"}],
        ), admin, db)


def test_additional_reader_sees_only_assigned_renter(db):
    admin, _first_user, first_object = make_object(db)
    _second_admin, _second_user, second_object = make_object(
        db, username="mieter2", name="Wohnung 2"
    )
    first_meter = create_meter(meter_input(first_object, meter_definition=None), admin, db)
    create_meter(meter_input(second_object, name="Zähler 2", meter_definition=None), admin, db)
    additional = User(
        username="additional-reader", password_hash="not-used", role="user",
        renter_id=first_object.renter_id,
    )
    unassigned = User(username="unassigned-reader", password_hash="not-used", role="user")
    db.add_all([additional, unassigned])
    db.commit()

    visible = list_meters(user=additional, db=db)
    assert [item["id"] for item in visible] == [first_meter["id"]]
    assert list_meters(user=unassigned, db=db) == []


def test_meter_input_rejects_blank_meter_number():
    with pytest.raises(ValueError, match="Zählernummer"):
        MeterInput.model_validate({
            "name": "Zähler",
            "meter_number": "   ",
            "host": "192.0.2.1",
        })


def test_rest_meter_uses_profile_kind(db):
    admin, _user, rental_object = make_object(db)
    db.add(MeterDefinition(
        key="water",
        name="Wasserzähler",
        kind="wasser",
        config={"kind": "wasser", "points": []},
    ))
    db.commit()

    meter = create_meter(meter_input(
        rental_object, meter_definition="water", kind="gas",
    ), admin, db)

    assert meter["kind"] == "wasser"


def test_renter_filter_combines_all_rental_objects(db):
    admin, _user, first_object = make_object(db)
    second_object = RentalObject(name="Wohnung 2", renter_id=first_object.renter_id)
    db.add(second_object)
    db.commit()
    point = {
        "name": "Wirkenergie",
        "register": {"address": 72, "function": "input", "data_type": "float32"},
        "unit": "kWh",
    }
    first_meter = create_meter(meter_input(
        first_object, meter_definition=None, points=[point],
    ), admin, db)
    second_meter = create_meter(meter_input(
        second_object, name="Zähler 2", meter_definition=None, points=[point],
    ), admin, db)
    for meter, value in ((first_meter, 100), (second_meter, 200)):
        db.add(Reading(
            point_id=meter["points"][0]["id"],
            timestamp=datetime(2024, 1, 10, tzinfo=timezone.utc),
            value=value,
        ))
    db.commit()

    visible_meters = list_meters(renter_id=first_object.renter_id, user=admin, db=db)
    assert {item["id"] for item in visible_meters} == {first_meter["id"], second_meter["id"]}
    visible_readings = list_readings(renter_id=first_object.renter_id, limit=500, user=admin, db=db)
    assert {item["device_id"] for item in visible_readings} == {first_meter["id"], second_meter["id"]}
    monthly = monthly_consumption(year=2024, renter_id=first_object.renter_id, user=admin, db=db)
    assert {item["device_id"] for item in monthly["months"]} == {first_meter["id"], second_meter["id"]}


def test_consumption_renter_endpoint_is_limited_to_assigned_renter(db):
    _admin, _first_user, first_object = make_object(db)
    _second_admin, _second_user, _second_object = make_object(
        db, username="mieter2", name="Wohnung 2"
    )
    additional = User(
        username="additional-reader", password_hash="not-used", role="user",
        renter_id=first_object.renter_id,
    )
    unassigned = User(username="unassigned-reader", password_hash="not-used", role="user")
    db.add_all([additional, unassigned])
    db.commit()

    visible = list_consumption_renters(user=additional, db=db)
    assert [item["id"] for item in visible] == [first_object.renter_id]
    assert list_consumption_renters(user=unassigned, db=db) == []


def test_meter_calibration_replacement_date_and_manual_reading(db):
    admin, _user, rental_object = make_object(db)
    meter = create_meter(meter_input(
        rental_object,
        meter_definition=None,
        reading_mode="manual",
        host="",
        installation_date=date(2024, 2, 29),
        calibration_years=5,
        points=[{
            "name": "Wirkenergie",
            "unit": "kWh",
        }],
    ), admin, db)

    assert meter["host"] == ""
    assert meter["reading_mode"] == "manual"
    assert meter["interval_minutes"] == 15
    assert meter["replacement_date"] == "2029-02-28"
    assert meter["is_expired"] is False

    reading = create_manual_reading(meter["id"], ManualReadingInput.model_validate({
        "point_id": meter["points"][0]["id"],
        "timestamp": "2024-03-01T10:30:00+01:00",
        "value": 123.45,
        "comment": "Manuell abgelesen",
    }), admin, db)

    assert reading["value"] == 123.45
    assert reading["timestamp"] == "2024-03-01T09:30:00+00:00"
    assert db.scalar(select(Reading)).comment == "Manuell abgelesen"
    assert list_readings(device_id=meter["id"], limit=500, user=admin, db=db)[0]["point_id"] == meter["points"][0]["id"]


def test_decommissioned_meter_is_kept_but_hidden_from_active_list(db):
    admin, _user, rental_object = make_object(db)
    meter = create_meter(meter_input(rental_object, meter_definition=None), admin, db)

    decommissioned = update_meter_status(
        meter["id"], MeterStatusInput(decommissioned=True), admin, db,
    )

    assert decommissioned["is_decommissioned"] is True
    assert decommissioned["decommissioned_at"] is not None
    assert db.get(Device, meter["id"]) is not None
    assert list_meters(user=admin, db=db) == []
    assert len(list_meters(include_decommissioned=True, user=admin, db=db)) == 1

    reactivated = update_meter_status(
        meter["id"], MeterStatusInput(decommissioned=False), admin, db,
    )
    assert reactivated["is_decommissioned"] is False
    assert len(list_meters(user=admin, db=db)) == 1


def test_rental_object_can_be_created_without_renter(db):
    admin, _user, _existing = make_object(db)
    created = create_rental_object(RentalObjectCreateInput.model_validate({
        "name": "Leerstand",
    }), admin, db)

    assert created["renter_id"] is None
    assert created["renter"] is None
    assert created["id"] in {item["id"] for item in list_rental_objects(user=admin, db=db)}


def test_modbus_interval_is_stored_on_the_meter(db):
    admin, _user, rental_object = make_object(db)
    meter = create_meter(meter_input(
        rental_object, meter_definition=None, interval_minutes=30,
    ), admin, db)

    assert meter["reading_mode"] == "modbus"
    assert meter["interval_minutes"] == 30
    assert db.get(Device, meter["id"]).interval_minutes == 30


def test_point_name_validation_has_a_clear_german_message():
    with pytest.raises(ValueError, match="Messpunktname darf nicht leer sein"):
        PointInput.model_validate({"name": " ", "unit": "kWh"})


def test_modbus_connection_requires_host_and_register():
    with pytest.raises(ValueError, match="Host/IP"):
        MeterInput.model_validate({
            "name": "Zähler", "meter_number": "M-1", "host": "",
            "reading_mode": "modbus", "points": [],
        })
    with pytest.raises(ValueError, match="Modbus-Register"):
        MeterInput.model_validate({
            "name": "Zähler", "meter_number": "M-1", "host": "192.0.2.1",
            "reading_mode": "modbus", "points": [{"name": "Punkt", "unit": "kWh"}],
        })


def test_meter_values_are_complete_ordered_and_renter_scoped(db):
    admin, _user, rental_object = make_object(db)
    meter = create_meter(meter_input(
        rental_object, meter_definition=None, reading_mode="manual", host="",
    ), admin, db)
    device = db.get(Device, meter["id"])
    point = MeasurementPoint(device_id=device.id, name="Wirkenergie", unit="kWh")
    db.add(point)
    db.flush()
    for timestamp, value in [
        (datetime(2024, 2, 1, tzinfo=timezone.utc), 20),
        (datetime(2024, 1, 1, tzinfo=timezone.utc), 10),
        (datetime(2024, 3, 1, tzinfo=timezone.utc), 30),
    ]:
        db.add(Reading(point_id=point.id, timestamp=timestamp, value=value))
    db.commit()

    payload = next(item for item in list_meters(user=admin, db=db) if item["id"] == meter["id"])
    assert payload["renter"] == "Max Muster"
    values = list_meter_values(device.id, admin, db)
    assert [row["value"] for row in values] == [10, 20, 30]
    assert values[0]["timestamp"] < values[1]["timestamp"] < values[2]["timestamp"]

    other = User(username="other", password_hash="x", role="user", renter_id=None)
    db.add(other)
    db.commit()
    assert list_meter_values(device.id, other, db) == []


def test_replacing_modbus_meter_point_preserves_readings(db):
    admin, _user, rental_object = make_object(db)
    register = {
        "address": 72, "function": "input", "data_type": "float32",
    }
    meter = create_meter(meter_input(
        rental_object,
        meter_definition=None,
        points=[{"name": "Wirkenergie", "register": register, "unit": "kWh"}],
    ), admin, db)
    point_id = meter["points"][0]["id"]
    reading = Reading(
        point_id=point_id,
        timestamp=datetime(2024, 1, 10, tzinfo=timezone.utc),
        value=150,
    )
    db.add(reading)
    db.commit()
    reading_id = reading.id

    update_meter(meter["id"], meter_input(
        rental_object,
        meter_definition=None,
        points=[{
            "name": "Energy",
            "register": register,
            "unit": "kWh",
        }],
    ), admin, db)

    updated = db.get(Device, meter["id"])
    assert len(updated.points) == 1
    assert updated.points[0].id == point_id
    assert updated.points[0].name == "Energy"
    assert db.get(Reading, reading_id).point_id == point_id


def test_replacing_manual_meter_point_preserves_readings(db):
    admin, _user, rental_object = make_object(db)
    meter = create_meter(meter_input(
        rental_object,
        meter_definition=None,
        reading_mode="manual",
        host="",
        points=[{"name": "Wirkenergie", "unit": "kWh"}],
    ), admin, db)
    point_id = meter["points"][0]["id"]
    reading = Reading(
        point_id=point_id,
        timestamp=datetime(2024, 1, 10, tzinfo=timezone.utc),
        value=150,
    )
    db.add(reading)
    db.commit()
    reading_id = reading.id

    update_meter(meter["id"], meter_input(
        rental_object,
        meter_definition=None,
        reading_mode="manual",
        host="",
        points=[{"name": "Energy", "unit": "kWh"}],
    ), admin, db)

    updated = db.get(Device, meter["id"])
    assert updated.points[0].id == point_id
    assert db.get(Reading, reading_id).point_id == point_id


def test_manual_and_web_api_profiles_are_usable(db):
    admin, _user, rental_object = make_object(db)
    db.add_all([
        MeterDefinition(
            key="manual",
            name="Ablesezähler",
            config={"protocol": "manual", "points": [{"name": "Messwert", "register": None, "unit": "kWh"}]},
        ),
        MeterDefinition(
            key="web_api",
            name="Web API",
            config={"protocol": "web_api", "points": [{
                "name": "Messwert",
                "register": {"json_path": "value", "scale": 1, "offset": 0},
                "unit": "kWh",
            }]},
        ),
    ])
    db.commit()

    manual = create_meter(meter_input(
        rental_object,
        meter_definition="manual",
        reading_mode="manual",
        host="",
    ), admin, db)
    web_api = create_meter(meter_input(
        rental_object,
        name="Web-API-Zähler",
        meter_number="WEB-001",
        meter_definition="web_api",
        reading_mode="web_api",
        host="https://example.test/api",
    ), admin, db)

    assert manual["reading_mode"] == "manual"
    assert manual["meter_definition"] == "manual"
    assert manual["points"][0]["register"] is None
    assert web_api["reading_mode"] == "web_api"
    assert web_api["meter_definition"] == "web_api"
    assert web_api["points"][0]["register"]["json_path"] == "value"


def test_non_modbus_profile_files_are_valid():
    fixture_dir = Path(__file__).resolve().parents[2] / "config" / "meter-devices"
    for filename, protocol in (("manual.json", "manual"), ("web_api.json", "web_api")):
        definition = MeterDefinitionInput.model_validate(
            json.loads((fixture_dir / filename).read_text(encoding="utf-8"))
        )
        assert definition.config.protocol == protocol
