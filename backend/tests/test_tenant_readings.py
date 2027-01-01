from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-characters")

from app.database import Base
from app.main import (
    create_manual_reading,
    create_meter,
    create_tenant_reading,
    delete_reading,
    get_tenant_reading_meter,
    list_tenant_reading_meters,
    update_reading,
)
from app.models import MeasurementPoint, Reading, RentalObject, Renter, Site, Tenant, User
from app.schemas import ManualReadingInput, MeterInput, ReadingUpdateInput


@pytest.fixture()
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def make_meter(db, *, enabled_for_tenant=True, reading_mode="manual"):
    admin = User(username="admin", password_hash="x", role="admin")
    tenant_user = User(username="mieter", password_hash="x", role="user")
    db.add_all([admin, tenant_user])
    db.flush()
    renter = Renter(first_name="Max", last_name="Muster", user_id=tenant_user.id)
    db.add(renter)
    db.flush()
    tenant_user.renter_id = renter.id
    rental_object = RentalObject(name="Wohnung 1", renter_id=renter.id)
    tenant = Tenant(name="Test")
    db.add_all([rental_object, tenant])
    db.flush()
    site = Site(tenant_id=tenant.id, rental_object_id=rental_object.id, name="Messstelle")
    db.add(site)
    db.flush()
    if reading_mode == "web_api":
        host = "https://example.test/meter"
        points = [{
            "name": "Wirkenergie", "unit": "kWh",
            "register": {"json_path": "StatusSNS.WAERME.Energie"},
        }]
    elif reading_mode == "modbus":
        host = "192.0.2.1"
        points = [{
            "name": "Wirkenergie", "unit": "kWh",
            "register": {"address": 72, "data_type": "float32"},
        }]
    else:
        host = ""
        points = [{"name": "Wirkenergie", "unit": "kWh"}]
    meter = create_meter(MeterInput.model_validate({
        "name": "Ablesezähler",
        "meter_number": "M-001",
        "reading_mode": reading_mode,
        "host": host,
        "rental_object_id": rental_object.id,
        "tenant_reading_enabled": enabled_for_tenant,
        "points": points,
    }), admin, db)
    return admin, tenant_user, renter, meter


def test_tenant_can_list_and_create_reading_for_enabled_manual_meter(db):
    _admin, tenant_user, _renter, meter = make_meter(db)

    visible = list_tenant_reading_meters(user=tenant_user, db=db)

    assert [item["id"] for item in visible] == [meter["id"]]
    assert visible[0]["points"][0]["name"] == "Wirkenergie"
    result = create_tenant_reading(
        meter["id"],
        ManualReadingInput.model_validate({
            "point_id": meter["points"][0]["id"],
            "timestamp": "2026-01-15T10:30:00+01:00",
            "value": 123.45,
            "comment": "Vom Mieter übermittelter Text",
        }),
        tenant_user,
        db,
    )
    assert result["value"] == 123.45
    assert result["timestamp"] == "2026-01-15T09:30:00+00:00"
    assert result["comment"] == "Mieterablesung"


@pytest.mark.parametrize("reading_mode", ["modbus", "web_api"])
def test_tenant_can_read_enabled_connected_meter(db, reading_mode):
    _admin, tenant_user, _renter, meter = make_meter(db, reading_mode=reading_mode)

    visible = list_tenant_reading_meters(user=tenant_user, db=db)
    assert [item["id"] for item in visible] == [meter["id"]]

    result = create_tenant_reading(
        meter["id"],
        ManualReadingInput.model_validate({
            "point_id": meter["points"][0]["id"],
            "timestamp": "2026-01-15T10:30:00+01:00",
            "value": 123.45,
        }),
        tenant_user,
        db,
    )
    assert result["value"] == 123.45
    assert result["comment"] == "Mieterablesung"


@pytest.mark.parametrize("reading_mode", ["modbus", "web_api"])
def test_admin_can_create_manual_reading_for_connected_meter(db, reading_mode):
    admin, _tenant_user, _renter, meter = make_meter(db, reading_mode=reading_mode)

    result = create_manual_reading(
        meter["id"],
        ManualReadingInput.model_validate({
            "point_id": meter["points"][0]["id"],
            "timestamp": "2026-01-15T10:30:00+01:00",
            "value": 123.45,
            "comment": "Manuell nachgetragen",
        }),
        admin,
        db,
    )

    assert result["value"] == 123.45
    assert result["comment"] == "Manuell nachgetragen"


def test_tenant_sees_latest_reading_for_each_point(db):
    admin, tenant_user, _renter, meter = make_meter(db)
    first_point_id = meter["points"][0]["id"]
    second_point = MeasurementPoint(
        device_id=meter["id"], name="Volumen", unit="m³", enabled=True,
    )
    db.add(second_point)
    db.commit()
    for point_id, timestamp, value in [
        (first_point_id, "2026-01-15T10:30:00+00:00", 100),
        (second_point.id, "2026-02-01T10:30:00+00:00", 50),
        (first_point_id, "2026-01-20T10:30:00+00:00", 110),
    ]:
        create_manual_reading(
            meter["id"],
            ManualReadingInput.model_validate({
                "point_id": point_id, "timestamp": timestamp, "value": value,
            }),
            admin,
            db,
        )

    visible = list_tenant_reading_meters(user=tenant_user, db=db)
    assert all("last_reading" not in point for point in visible[0]["points"])

    detail = get_tenant_reading_meter(meter["id"], tenant_user, db)
    points = {point["name"]: point for point in detail["points"]}

    assert points["Wirkenergie"]["last_reading"] == {
        "timestamp": "2026-01-20T10:30:00+00:00", "value": 110.0,
    }
    assert points["Volumen"]["last_reading"] == {
        "timestamp": "2026-02-01T10:30:00+00:00", "value": 50.0,
    }


def test_tenant_cannot_read_disabled_or_foreign_meter(db):
    _admin, tenant_user, _renter, meter = make_meter(db, enabled_for_tenant=False)
    other_user = User(username="other", password_hash="x", role="user")
    db.add(other_user)
    db.flush()
    other_renter = Renter(first_name="Other", last_name="Renter", user_id=other_user.id)
    db.add(other_renter)
    db.flush()
    other_user.renter_id = other_renter.id
    db.commit()

    assert list_tenant_reading_meters(user=tenant_user, db=db) == []
    with pytest.raises(HTTPException, match="nicht freigegeben"):
        create_tenant_reading(
            meter["id"],
            ManualReadingInput.model_validate({
                "point_id": meter["points"][0]["id"],
                "timestamp": "2026-01-15T10:30:00+00:00",
                "value": 1,
            }),
            other_user,
            db,
        )


def test_admin_can_update_and_delete_reading(db):
    admin, _tenant_user, _renter, meter = make_meter(db)
    created = create_manual_reading(
        meter["id"],
        ManualReadingInput.model_validate({
            "point_id": meter["points"][0]["id"],
            "timestamp": "2026-01-15T10:30:00+00:00",
            "value": 100,
            "comment": "alt",
        }),
        admin,
        db,
    )

    updated = update_reading(
        created["id"],
        ReadingUpdateInput.model_validate({
            "timestamp": "2026-01-16T11:00:00+00:00",
            "value": 125.5,
            "comment": "korrigiert",
        }),
        admin,
        db,
    )

    assert updated["value"] == 125.5
    assert updated["comment"] == "korrigiert"
    assert updated["timestamp"] == "2026-01-16T11:00:00+00:00"
    delete_reading(created["id"], admin, db)
    assert db.get(Reading, created["id"]) is None
