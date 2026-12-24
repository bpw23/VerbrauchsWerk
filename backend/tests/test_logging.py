import os
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-characters")

from app.database import Base
from app.logstore import LOG_CATEGORIES, LOG_LEVELS, MODBUS_NO_RESPONSE_MESSAGE, add_log, write_log
from app.main import (
    get_logging_settings_endpoint,
    list_logs,
    list_log_messages,
    test_meter_connection as meter_connection_endpoint,
    unread_log_count,
    update_logging_settings_endpoint,
)
from app.models import Device, LogEntry, MeasurementPoint, Site, Tenant, User
from app.modbus import poll_device, read_device_values
from app.schemas import LoggingSettingsInput, MeterInput, PointInput, RegisterConfig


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


def make_device(db):
    tenant = Tenant(name="Logging-Test")
    site = Site(tenant=tenant, name="Messstelle")
    device = Device(
        site=site,
        name="Testzähler",
        meter_number="LOG-1",
        reading_mode="modbus",
        host="192.0.2.1",
        port=502,
        unit_id=1,
    )
    point = MeasurementPoint(
        device=device,
        name="Wirkenergie",
        unit="kWh",
        register={"address": 0, "function": "input", "data_type": "uint16"},
    )
    db.add_all([tenant, site, device, point])
    db.commit()
    return device


def test_log_categories_and_levels_are_stored_and_filterable(db):
    admin = User(username="log-admin", password_hash="x", role="admin")
    db.add(admin)
    device = make_device(db)
    for category, level in [("user", "info"), ("data_source", "error"), ("meter", "warning")]:
        add_log(db, level, f"{category}-Meldung", "test", device, category=category)
    db.commit()

    result = list_logs(category=None, level=None, limit=500, _admin=admin, db=db)

    assert result["counts"] == {"user": 1, "data_source": 1, "meter": 1}
    assert {item["category"] for item in result["entries"]} == set(LOG_CATEGORIES)
    assert {item["level"] for item in result["entries"]} == set(LOG_LEVELS)
    assert result["entries"][0]["device_name"] == "Testzähler"
    errors = list_logs(category="data_source", level="error", limit=500, _admin=admin, db=db)
    assert len(errors["entries"]) == 1
    assert errors["entries"][0]["message"] == "data_source-Meldung"


def test_modbus_no_response_can_be_excluded_from_logging(db, session_factory):
    admin = User(username="logging-settings-admin", password_hash="x", role="admin")
    db.add(admin)
    db.commit()
    device = make_device(db)
    message = f"Messpunkt konnte nicht gelesen werden: {MODBUS_NO_RESPONSE_MESSAGE}"

    assert get_logging_settings_endpoint(_admin=admin, db=db) == {
        "exclude_modbus_no_response": True,
    }
    assert add_log(db, "error", message, "modbus", device) is None
    write_log(session_factory, "error", message, "modbus", device_id=device.id)
    db.commit()
    assert db.scalars(select(LogEntry)).all() == []

    result = update_logging_settings_endpoint(
        LoggingSettingsInput(exclude_modbus_no_response=False), admin, db,
    )
    assert result == {"exclude_modbus_no_response": False}
    assert add_log(db, "error", message, "modbus", device) is not None
    db.commit()
    since = datetime.now(timezone.utc) - timedelta(minutes=1)
    assert len(list_logs(category=None, level=None, limit=500, _admin=admin, db=db)["entries"]) == 1
    assert unread_log_count(since=since, _admin=admin, db=db) == {"count": 1}

    update_logging_settings_endpoint(
        LoggingSettingsInput(exclude_modbus_no_response=True), admin, db,
    )
    hidden = list_logs(category=None, level=None, limit=500, _admin=admin, db=db)
    assert hidden["entries"] == []
    assert hidden["counts"]["data_source"] == 0
    assert list_log_messages(category=None, _admin=admin, db=db) == {"messages": []}
    assert unread_log_count(since=since, _admin=admin, db=db) == {"count": 0}
    assert len(db.scalars(select(LogEntry)).all()) == 1


def test_modbus_connection_error_is_persisted(db, session_factory, monkeypatch):
    device = make_device(db)
    device_id = device.id

    class FailingClient:
        def __init__(self, *_args, **_kwargs):
            pass

        def connect(self):
            return False

        def close(self):
            pass

    monkeypatch.setattr("app.modbus.ModbusTcpClient", FailingClient)

    poll_device(device_id, session_factory)

    entries = db.scalars(select(LogEntry)).all()
    assert len(entries) == 1
    assert entries[0].level == "error"
    assert entries[0].device_id == device_id
    assert entries[0].device_name == "Testzähler"
    assert "Verbindung" in entries[0].message


def test_missing_host_is_saved_as_warning(db, session_factory):
    device = make_device(db)
    device.host = ""
    db.commit()

    poll_device(device.id, session_factory)

    entries = db.scalars(select(LogEntry)).all()
    assert len(entries) == 1
    assert entries[0].level == "warning"
    assert "Host/IP" in entries[0].message


def test_unread_count_only_includes_new_data_source_errors(db):
    admin = User(username="unread-admin", password_hash="x", role="admin")
    db.add(admin)
    device = make_device(db)
    since = datetime.now(timezone.utc) - timedelta(minutes=10)

    old_error = add_log(db, "error", "alter Fehler", "modbus", device)
    old_error.timestamp = since - timedelta(minutes=1)
    new_error = add_log(db, "error", "neuer Fehler", "modbus", device)
    new_error.timestamp = since + timedelta(minutes=1)
    other_category = add_log(db, "error", "Benutzerfehler", "auth", category="user")
    other_category.timestamp = since + timedelta(minutes=1)
    other_level = add_log(db, "info", "Information", "modbus", device)
    other_level.timestamp = since + timedelta(minutes=1)
    db.commit()

    assert unread_log_count(since=since, _admin=admin, db=db) == {"count": 1}


def test_successful_poll_is_not_logged(db, session_factory, monkeypatch):
    device = make_device(db)

    class FakeResponse:
        registers = [42]

        def isError(self):
            return False

    class FakeClient:
        def __init__(self, *_args, **_kwargs):
            pass

        def connect(self):
            return True

        def read_input_registers(self, *_args, **_kwargs):
            return FakeResponse()

        def close(self):
            pass

    monkeypatch.setattr("app.modbus.ModbusTcpClient", FakeClient)

    poll_device(device.id, session_factory)

    assert db.scalars(select(LogEntry)).all() == []


def test_meter_connection_test_uses_transient_configuration(db, monkeypatch):
    admin = User(username="test-admin", password_hash="x", role="admin")
    db.add(admin)
    data = MeterInput(
        name="Testzähler",
        meter_number="TEST-1",
        reading_mode="modbus",
        host="192.0.2.1",
        points=[PointInput(
            name="Wirkenergie",
            unit="kWh",
            register=RegisterConfig(address=40, function="input", data_type="uint16"),
        )],
    )

    def fake_read(device, points):
        assert device.id is None
        assert points[0].register["address"] == 40
        return [{"point": "Wirkenergie", "unit": "kWh", "value": 12.5}]

    monkeypatch.setattr("app.main.read_device_values", fake_read)

    result = meter_connection_endpoint(data=data, _admin=admin, db=db)

    assert result["results"][0]["value"] == 12.5
    assert db.scalars(select(LogEntry)).all() == []


def test_read_device_values_decodes_without_persisting(monkeypatch):
    class FakeResponse:
        registers = [42]

        def isError(self):
            return False

    class FakeClient:
        def __init__(self, *_args, **_kwargs):
            pass

        def connect(self):
            return True

        def read_input_registers(self, address, count, device_id):
            assert (address, count, device_id) == (0, 1, 7)
            return FakeResponse()

        def close(self):
            pass

    monkeypatch.setattr("app.modbus.ModbusTcpClient", FakeClient)
    device = Device(name="Testzähler", reading_mode="modbus", host="192.0.2.1", port=502, unit_id=7)
    point = MeasurementPoint(
        name="Wirkenergie",
        unit="kWh",
        enabled=True,
        register={"address": 0, "function": "input", "data_type": "uint16"},
    )

    assert read_device_values(device, [point]) == [
        {"point": "Wirkenergie", "unit": "kWh", "value": 42.0}
    ]
