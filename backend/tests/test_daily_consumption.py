import os
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-characters")

from app.database import Base
from app.main import daily_consumption
from app.models import Device, MeasurementPoint, Reading, RentalObject, Site, Tenant, User


@pytest.fixture()
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def _make_admin(db):
    admin = User(username="daily-admin", password_hash="x", role="admin")
    db.add(admin)
    db.flush()
    return admin


def test_daily_consumption_aggregates_energy_points_with_baseline_and_reset(db):
    admin = _make_admin(db)
    tenant = Tenant(name="Daily-Test")
    rental_object = RentalObject(name="Wohnung 1")
    site = Site(tenant=tenant, rental_object=rental_object, name="Messstelle")
    device = Device(site=site, name="Hauptzähler", meter_number="D-1", reading_mode="modbus")
    energy = MeasurementPoint(device=device, name="Wirkenergie Bezug", unit="kWh")
    voltage = MeasurementPoint(device=device, name="Spannung L1-N", unit="V")
    db.add_all([tenant, rental_object, site, device, energy, voltage])
    db.flush()

    today = datetime.now(timezone.utc).date()
    start_day = today - timedelta(days=29)

    def at(day_offset, hour, value, point=energy):
        ts = datetime.combine(
            start_day + timedelta(days=day_offset),
            datetime.min.time(),
            tzinfo=timezone.utc,
        ) + timedelta(hours=hour)
        db.add(Reading(point_id=point.id, timestamp=ts.replace(tzinfo=None), value=value))

    # Baseline reading strictly before the 30-day window
    at(-1, 23, 100.0)
    # Day 0: multiple readings -> 112 - 100 = 12
    at(0, 8, 104.0)
    at(0, 20, 112.0)
    # Day 1: no readings -> None
    # Day 2: single reading -> 120 - 112 = 8
    at(2, 12, 120.0)
    # Day 3: meter reset -> value becomes last reading (5), reset=True
    at(3, 12, 5.0)
    # Day 29 (today): single reading -> 25 - 5 = 20
    at(29, 10, 25.0)
    # Non-energy reading must be excluded
    at(0, 12, 230.0, point=voltage)
    db.commit()

    result = daily_consumption(days=30, rental_object_id=rental_object.id, user=admin, db=db)

    assert result["days"] == 30
    assert result["start_date"] == start_day.isoformat()
    assert result["end_date"] == today.isoformat()
    assert len(result["points"]) == 1

    point = result["points"][0]
    assert point["point_id"] == energy.id
    assert point["device_id"] == device.id
    assert len(point["values"]) == 30

    assert point["values"][0] == {"date": start_day.isoformat(), "value": 12.0, "reset": False}
    assert point["values"][1]["value"] is None
    assert point["values"][2]["value"] == 8.0
    assert point["values"][2]["reset"] is False
    assert point["values"][3]["value"] == 5.0
    assert point["values"][3]["reset"] is True
    assert point["values"][29]["value"] == 20.0
    assert point["values"][29]["reset"] is False


def test_daily_consumption_not_truncated_beyond_3000_readings(db):
    admin = _make_admin(db)
    tenant = Tenant(name="Volume-Test")
    rental_object = RentalObject(name="Wohnung 2")
    site = Site(tenant=tenant, rental_object=rental_object, name="Messstelle")
    device = Device(site=site, name="SDM630", meter_number="D-2", reading_mode="modbus")
    energy = MeasurementPoint(device=device, name="Wirkenergie Bezug", unit="kWh")
    db.add_all([tenant, rental_object, site, device, energy])
    db.flush()

    today = datetime.now(timezone.utc).date()
    start_day = today - timedelta(days=29)

    # 30 days * 120 readings/day = 3600 energy readings (> old 3000 limit)
    total = 0.0
    readings = []
    for day_offset in range(30):
        day_base = datetime.combine(
            start_day + timedelta(days=day_offset),
            datetime.min.time(),
            tzinfo=timezone.utc,
        )
        for step in range(120):
            total += 0.1
            readings.append(Reading(
                point_id=energy.id,
                timestamp=(day_base + timedelta(minutes=step * 10)).replace(tzinfo=None),
                value=round(total, 3),
            ))
    db.add_all(readings)
    db.commit()

    result = daily_consumption(days=30, device_id=device.id, user=admin, db=db)

    values = result["points"][0]["values"]
    assert len(values) == 30
    assert all(entry["value"] is not None for entry in values)
    assert values[0]["value"] == pytest.approx(11.9)
    assert values[1]["value"] == pytest.approx(12.0)
    assert values[29]["value"] == pytest.approx(12.0)
