import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-characters")

from app.database import Base
from app.main import (
    _configuration,
    create_rental_object,
    create_renter,
    delete_meter_definition,
    delete_rental_object,
    import_configuration,
    list_buildings,
    list_rental_objects,
    list_readings,
    save_meter_definition,
    update_renter,
)
from app.models import Building, Device, MeasurementPoint, MeterDefinition, Reading, RentalObject, Renter, Site, Tenant, User
from app.schemas import (
    ConfigurationInput,
    MeterDefinitionInput,
    RentalObjectCreateInput,
    RenterCreateInput,
    RenterUpdateInput,
)


@pytest.fixture()
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def make_admin(db):
    admin = User(username="admin", password_hash="not-used", role="admin")
    db.add(admin)
    db.commit()
    return admin


def make_renter(db, username="mieter1", first_name="Max"):
    user = User(username=username, password_hash="not-used", role="user")
    db.add(user)
    db.flush()
    renter = Renter(
        first_name=first_name,
        last_name="Muster",
        street="Hauptstr. 1",
        city="Berlin",
        postal_code="10115",
        email="max@example.test",
        phone="123",
        user_id=user.id,
    )
    db.add(renter)
    db.flush()
    user.renter_id = renter.id
    db.commit()
    return renter


def test_rental_object_configuration_copies_profile_points_without_ids(db):
    renter = make_renter(db)
    db.add(MeterDefinition(
        key="eastron_sdm72d_m",
        name="Eastron SDM-72D-M",
        config={"points": [{
            "id": 999,
            "name": "Spannung L1-N",
            "register": {"address": 0, "function": "input", "data_type": "float32"},
            "unit": "V",
        }]},
    ))
    db.commit()

    import_configuration(db, ConfigurationInput.model_validate({
        "rental_objects": [{
            "name": "Wohnung 1",
            "level": "Flur links",
            "floor": "2. OG",
            "renter_id": renter.id,
            "sites": [{
                "name": "Zähler",
                "devices": [{
                    "name": "SDM",
                    "host": "192.168.1.50",
                    "meter_number": "SDM-001",
                    "meter_definition": "eastron_sdm72d_m",
                }],
            }],
        }],
    }))

    rental_object = db.scalar(select(RentalObject))
    point = rental_object.sites[0].devices[0].points[0]
    assert rental_object.level == "Flur links"
    assert rental_object.floor == "2. OG"
    assert point.id != 999
    assert point.register["address"] == 0
    assert _configuration(db)["rental_objects"][0]["name"] == "Wohnung 1"


def test_building_and_unit_configuration_roundtrip(db):
    import_configuration(db, ConfigurationInput.model_validate({
        "buildings": [{
            "id": 1,
            "name": "Haus A",
            "postal_code": "10115",
            "location": "Berlin",
            "street": "Hauptstr. 1",
        }],
        "rental_objects": [{
            "name": "Wohnung 1",
            "unit_type": "Wohnung",
            "building_id": 1,
            "level": "Flur links",
            "floor": "2. OG",
            "heated_area_sqm": 85.5,
            "heating_type": "Wärmepumpe",
        }],
    }))

    config = _configuration(db)
    assert config["buildings"][0]["name"] == "Haus A"
    unit = config["rental_objects"][0]
    assert unit["building_id"] == 1
    assert unit["unit_type"] == "Wohnung"
    assert unit["heated_area_sqm"] == 85.5
    assert db.get(Building, 1).rental_objects[0].name == "Wohnung 1"

    with pytest.raises(HTTPException, match="Gebäude-ID"):
        import_configuration(db, ConfigurationInput.model_validate({
            "rental_objects": [{"name": "Unbekannt", "building_id": 999}],
        }))


def test_building_payload_sums_heated_areas(db):
    admin = make_admin(db)
    building = Building(name="Haus A", postal_code="10115", location="Berlin")
    db.add(building)
    db.flush()
    db.add_all([
        RentalObject(name="Einheit 1", building_id=building.id, heated_area_sqm=85.5),
        RentalObject(name="Einheit 2", building_id=building.id, heated_area_sqm=64.5),
        RentalObject(name="Einheit 3", building_id=building.id, heated_area_sqm=None),
    ])
    db.commit()

    payload = next(item for item in list_buildings(admin, db) if item["id"] == building.id)

    assert payload["unit_count"] == 3
    assert payload["heated_area_sqm"] == 150


def test_renter_and_rental_object_payloads_contain_editable_fields(db):
    admin = make_admin(db)
    renter = create_renter(RenterCreateInput.model_validate({
        "first_name": "Max",
        "last_name": "Muster",
        "street": "Hauptstr. 1",
        "city": "Berlin",
        "postal_code": "10115",
        "email": "max@example.test",
        "phone": "123",
        "username": "mieter1",
        "password": "very-secret-password",
    }), admin, db)

    updated = update_renter(renter["id"], RenterUpdateInput.model_validate({
        "first_name": "Max",
        "last_name": "Muster",
        "street": "Neue Str. 2",
        "city": "Berlin",
        "postal_code": "10115",
        "email": "max@example.test",
        "phone": "123",
        "username": "mieter1",
    }), admin, db)
    assert updated["street"] == "Neue Str. 2"

    rental_object = create_rental_object(RentalObjectCreateInput.model_validate({
        "name": "Wohnung 1",
        "level": "Flur links",
        "floor": "2. OG",
        "renter_id": renter["id"],
    }), admin, db)
    listed = list_rental_objects(admin, db)[0]
    assert "location" not in listed
    assert "street" not in listed
    assert listed["level"] == "Flur links"
    assert listed["floor"] == "2. OG"
    assert rental_object["renter"] == "Max Muster"


def test_save_meter_definition_creates_and_updates_db_entry(db):
    admin = make_admin(db)
    entry = MeterDefinitionInput.model_validate({
        "key": "test_meter",
        "name": "Testzähler",
        "config": {"points": []},
    })
    created = save_meter_definition("test_meter", entry, admin, db)
    assert created["key"] == "test_meter"

    entry.name = "Testzähler aktualisiert"
    updated = save_meter_definition("test_meter", entry, admin, db)
    assert updated["name"] == "Testzähler aktualisiert"
    assert db.scalar(select(MeterDefinition)).name == "Testzähler aktualisiert"

    delete_meter_definition("test_meter", admin, db)
    assert db.scalar(select(MeterDefinition)) is None


def test_equal_names_stay_separate_across_rental_objects(db):
    first_renter = make_renter(db)
    second_renter = make_renter(db, username="mieter2", first_name="Erika")
    import_configuration(db, ConfigurationInput.model_validate({
        "rental_objects": [
            {
                "name": "Wohnung 1",
                "renter_id": first_renter.id,
                "sites": [{"name": "Zähler", "devices": [{"name": "Gerät A", "host": "host-a", "meter_number": "TEST-A"}]}],
            },
            {
                "name": "Wohnung 1",
                "renter_id": second_renter.id,
                "sites": [{"name": "Zähler", "devices": [{"name": "Gerät B", "host": "host-b", "meter_number": "TEST-B"}]}],
            },
        ],
    }))

    objects = db.scalars(select(RentalObject).order_by(RentalObject.renter_id)).all()
    assert len(objects) == 2
    assert len(db.scalars(select(Site)).all()) == 2
    assert {device.host for device in db.scalars(select(Device)).all()} == {"host-a", "host-b"}


def test_site_can_be_explicitly_detached_to_a_tenant(db):
    renter = make_renter(db)
    import_configuration(db, ConfigurationInput.model_validate({
        "rental_objects": [{
            "name": "Objekt",
            "renter_id": renter.id,
            "sites": [{"name": "Zähler", "devices": [{"name": "Gerät", "host": "alt", "meter_number": "TEST-ALT"}]}],
        }],
    }))
    site_id = db.scalar(select(Site)).id

    import_configuration(db, ConfigurationInput.model_validate({
        "tenants": [{
            "name": "Altmieter",
            "sites": [{
                "id": site_id,
                "name": "Zähler",
                "rental_object_id": None,
                "devices": [{"name": "Gerät", "host": "neu", "meter_number": "TEST-NEU"}],
            }],
        }],
    }))

    site = db.get(Site, site_id)
    assert site.rental_object_id is None
    assert site.tenant.name == "Altmieter"
    assert site.devices[0].host == "neu"


def test_deleting_rental_object_preserves_meters_and_readings(db):
    renter = make_renter(db)
    import_configuration(db, ConfigurationInput.model_validate({
        "rental_objects": [{
            "name": "Objekt",
            "renter_id": renter.id,
            "sites": [{
                "name": "Zähler",
                "devices": [{
                    "name": "Gerät",
                    "host": "host",
                    "meter_number": "TEST-001",
                    "points": [{
                        "name": "Punkt",
                        "register": {"address": 0, "data_type": "uint16"},
                    }],
                }],
            }],
        }],
    }))
    point = db.scalar(select(MeasurementPoint))
    db.add(Reading(point_id=point.id, value=42))
    db.commit()
    rental_object = db.scalar(select(RentalObject))
    site_id = db.scalar(select(Site)).id
    device_id = db.scalar(select(Device)).id
    point_id = point.id

    delete_rental_object(rental_object.id, None, db)

    assert db.get(Site, site_id) is None
    device = db.get(Device, device_id)
    assert device is not None
    assert device.site.rental_object_id is None
    assert db.get(MeasurementPoint, point_id) is not None
    assert db.scalar(select(Reading).where(Reading.point_id == point_id)) is not None


def test_readings_since_filter_normalizes_utc_offsets(db):
    admin = make_admin(db)
    renter = make_renter(db)
    import_configuration(db, ConfigurationInput.model_validate({
        "rental_objects": [{
            "name": "Objekt",
            "renter_id": renter.id,
            "sites": [{
                "name": "Zähler",
                "devices": [{
                    "name": "Gerät",
                    "host": "host",
                    "meter_number": "TEST-001",
                    "points": [{
                        "name": "Punkt",
                        "register": {"address": 0, "data_type": "uint16"},
                    }],
                }],
            }],
        }],
    }))
    point = db.scalar(select(MeasurementPoint))
    db.add(Reading(
        point_id=point.id,
        timestamp=datetime(2024, 5, 1, 10, 0, tzinfo=timezone.utc),
        value=1,
    ))
    db.commit()
    rental_object = db.scalar(select(RentalObject))
    since = datetime(2024, 5, 1, 12, 0, tzinfo=timezone(timedelta(hours=2)))

    rows = list_readings(
        tenant_id=None,
        rental_object_id=rental_object.id,
        limit=500,
        since=since,
        user=admin,
        db=db,
    )

    assert len(rows) == 1


def test_configuration_rejects_blank_meter_number():
    with pytest.raises(ValueError, match="Zählernummer"):
        ConfigurationInput.model_validate({
            "tenants": [{
                "name": "Mieter",
                "sites": [{
                    "name": "Messstelle",
                    "devices": [{"name": "Zähler", "host": "host", "meter_number": "   "}],
                }],
            }],
        })


def test_configuration_requires_meter_number():
    with pytest.raises(ValueError):
        ConfigurationInput.model_validate({
            "tenants": [{
                "name": "Mieter",
                "sites": [{
                    "name": "Messstelle",
                    "devices": [{"name": "Zähler", "host": "host"}],
                }],
            }],
        })


def test_configuration_uses_profile_kind_for_device(db):
    renter = make_renter(db)
    db.add(MeterDefinition(
        key="water",
        name="Wasserzähler",
        kind="wasser",
        config={"kind": "wasser", "points": []},
    ))
    db.commit()

    import_configuration(db, ConfigurationInput.model_validate({
        "rental_objects": [{
            "name": "Objekt",
            "renter_id": renter.id,
            "sites": [{
                "name": "Messstelle",
                "devices": [{
                    "name": "Zähler",
                    "host": "host",
                    "meter_number": "W-1",
                    "kind": "gas",
                    "meter_definition": "water",
                }],
            }],
        }],
    }))

    assert db.scalar(select(Device)).kind == "wasser"


def test_renter_move_dates_are_saved_and_preserved(db):
    admin = make_admin(db)
    created = create_renter(RenterCreateInput.model_validate({
        "first_name": "Max", "last_name": "Muster", "username": "mieter1",
        "password": "very-secret-password", "move_in_date": "2020-01-01",
    }), admin, db)
    assert created["move_in_date"] == "2020-01-01"
    assert created["move_out_date"] is None
    assert created["is_former"] is False

    updated = update_renter(created["id"], RenterUpdateInput.model_validate({
        "first_name": "Max", "last_name": "Muster", "username": "mieter1",
        "move_out_date": "2020-12-31",
    }), admin, db)
    assert updated["move_out_date"] == "2020-12-31"
    assert updated["is_former"] is True

    preserved = update_renter(created["id"], RenterUpdateInput.model_validate({
        "first_name": "Max", "last_name": "Muster", "username": "mieter1",
    }), admin, db)
    assert preserved["move_in_date"] == "2020-01-01"
    assert preserved["move_out_date"] == "2020-12-31"

    with pytest.raises(HTTPException, match="Auszugsdatum"):
        update_renter(created["id"], RenterUpdateInput.model_validate({
            "first_name": "Max", "last_name": "Muster", "username": "mieter1",
            "move_out_date": "2019-01-01",
        }), admin, db)


def test_renter_create_defaults_move_in_date():
    data = RenterCreateInput.model_validate({
        "first_name": "Max", "last_name": "Muster", "username": "mieter1",
        "password": "very-secret-password",
    })
    assert data.move_in_date is not None


def test_renter_move_out_cannot_precede_move_in():
    with pytest.raises(ValueError, match="Auszugsdatum"):
        RenterUpdateInput.model_validate({
            "first_name": "Max", "last_name": "Muster", "username": "mieter1",
            "move_in_date": "2024-01-01", "move_out_date": "2023-01-01",
        })
