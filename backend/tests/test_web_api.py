import os
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-characters")

from app.database import Base
from app.main import count_readings, test_meter_connection as meter_connection_endpoint
from app.models import Device, MeasurementPoint, Reading, RentalObject, Site, Tenant, User
from app.schemas import JsonPathConfig, MeterInput, PointInput
from app.web_api import extract_json_value, poll_web_api_device, read_web_api_values


SAMPLE_PAYLOAD = {
    "StatusSNS": {
        "Time": "2026-12-27T22:57:51",
        "WAERME": {
            "Zählernummer": 12345,
            "Energie": 42.5,
            "Volumen": "18,25",
            "Leistung": 1500,
            "Max. Leistung": 3200,
            "Flag": True,
        },
        "Items": [{"Wert": 7}],
    }
}


@pytest.fixture()
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture()
def session_factory(db):
    return sessionmaker(bind=db.get_bind(), expire_on_commit=False)


def test_extract_json_value_supports_nested_dots_lists_and_scaling():
    assert extract_json_value(SAMPLE_PAYLOAD, JsonPathConfig(json_path="StatusSNS.WAERME.Energie")) == 42.5
    assert extract_json_value(SAMPLE_PAYLOAD, JsonPathConfig(json_path="StatusSNS.WAERME.Max. Leistung")) == 3200.0
    assert extract_json_value(SAMPLE_PAYLOAD, JsonPathConfig(json_path="StatusSNS.WAERME.Volumen")) == 18.25
    assert extract_json_value(SAMPLE_PAYLOAD, JsonPathConfig(json_path="StatusSNS.Items.0.Wert")) == 7.0
    assert extract_json_value(
        SAMPLE_PAYLOAD,
        JsonPathConfig(json_path="StatusSNS.WAERME.Leistung", scale=0.001, offset=0.5),
    ) == pytest.approx(2.0)

    with pytest.raises(ValueError, match="Boolescher"):
        extract_json_value(SAMPLE_PAYLOAD, JsonPathConfig(json_path="StatusSNS.WAERME.Flag"))
    with pytest.raises(KeyError):
        extract_json_value(SAMPLE_PAYLOAD, JsonPathConfig(json_path="StatusSNS.WAERME.Unbekannt"))


def test_web_api_meter_validation():
    meter = MeterInput(
        name="Wärmezähler",
        meter_number="WZ-1",
        kind="heizung",
        reading_mode="web_api",
        host="http://192.168.1.50/cm?cmnd=Status%2010",
        points=[
            PointInput(
                name="Energie",
                unit="kWh",
                register=JsonPathConfig(json_path="StatusSNS.WAERME.Energie"),
            )
        ],
    )
    assert meter.reading_mode == "web_api"

    with pytest.raises(ValidationError, match="http://"):
        MeterInput(
            name="Ungültig",
            meter_number="WZ-2",
            reading_mode="web_api",
            host="file:///etc/passwd",
            points=[],
        )

    with pytest.raises(ValidationError, match="JSON-Pfad"):
        MeterInput(
            name="Ohne Pfad",
            meter_number="WZ-3",
            reading_mode="web_api",
            host="http://192.168.1.50/status",
            points=[PointInput(name="Energie", unit="kWh")],
        )


def test_web_api_poll_and_connection_test(db, session_factory, monkeypatch):
    admin = User(username="webapi-admin", password_hash="x", role="admin")
    tenant = Tenant(name="WebAPI-Test")
    rental_object = RentalObject(name="Heizraum")
    site = Site(tenant=tenant, rental_object=rental_object, name="Messstelle")
    device = Device(
        site=site,
        name="Wärmezähler",
        meter_number="WZ-10",
        kind="heizung",
        reading_mode="web_api",
        host="http://192.168.1.50/cm?cmnd=Status%2010",
    )
    point = MeasurementPoint(
        device=device,
        name="Energie",
        unit="kWh",
        register={"json_path": "StatusSNS.WAERME.Energie", "scale": 1, "offset": 0},
    )
    db.add_all([admin, tenant, rental_object, site, device, point])
    db.commit()

    monkeypatch.setattr("app.web_api.fetch_json", lambda _url: SAMPLE_PAYLOAD)

    values = read_web_api_values(device, [point])
    assert values == [{"point": "Energie", "unit": "kWh", "value": 42.5}]

    poll_web_api_device(device.id, session_factory)
    readings = db.scalars(select(Reading).where(Reading.point_id == point.id)).all()
    assert len(readings) == 1
    assert readings[0].value == 42.5

    response = meter_connection_endpoint(
        MeterInput(
            name="Wärmezähler",
            meter_number="WZ-10",
            kind="heizung",
            reading_mode="web_api",
            host="http://192.168.1.50/cm?cmnd=Status%2010",
            points=[
                PointInput(
                    name="Energie",
                    unit="kWh",
                    register=JsonPathConfig(json_path="StatusSNS.WAERME.Energie"),
                )
            ],
        ),
        _admin=admin,
        db=db,
    )
    assert response["results"] == [{"point": "Energie", "unit": "kWh", "value": 42.5}]


def test_count_readings_returns_full_count_beyond_3000(db):
    admin = User(username="count-admin", password_hash="x", role="admin")
    tenant = Tenant(name="Count-Test")
    rental_object = RentalObject(name="Objekt 1")
    site = Site(tenant=tenant, rental_object=rental_object, name="Messstelle")
    device = Device(site=site, name="Zähler 1", meter_number="C-1", reading_mode="modbus")
    point = MeasurementPoint(device=device, name="Energie", unit="kWh")
    db.add_all([admin, tenant, rental_object, site, device, point])
    db.flush()

    now = datetime.now(timezone.utc)
    db.add_all([
        Reading(
            point_id=point.id,
            timestamp=(now - timedelta(minutes=offset)).replace(tzinfo=None),
            value=float(offset),
        )
        for offset in range(3200)
    ])
    db.commit()

    since = now - timedelta(days=30)
    assert count_readings(rental_object_id=rental_object.id, since=since, user=admin, db=db) == {"count": 3200}
    assert count_readings(device_id=device.id, since=since, user=admin, db=db) == {"count": 3200}
