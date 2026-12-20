from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from fastapi import HTTPException

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-characters")

from app.database import Base
from app.main import (
    create_meter,
    list_meters,
    monthly_consumption,
    update_meter,
    update_rental_object,
)
from app.models import Device, MeterDefinition, Reading, RentalObject, Renter, User
from app.schemas import MeterInput, RentalObjectCreateInput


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
    rental_object = RentalObject(name=name, renter_id=renter.id)
    db.add(rental_object)
    db.commit()
    return admin, user, rental_object


def meter_input(rental_object, **overrides):
    values = {
        "name": "Zähler 1",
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
