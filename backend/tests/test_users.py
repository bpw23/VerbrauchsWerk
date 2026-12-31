import os
import threading
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-characters")

from app.auth import hash_password, verify_password
from app.database import Base
import app.database as database
from app.main import (
    account,
    change_password,
    create_user,
    delete_user,
    list_users,
    login,
    unlock_user,
    me,
    update_renter,
    update_user,
)
from app.models import Building, Device, RentalObject, Renter, Site, Tenant, User
from app.schemas import LoginInput, PasswordChangeInput, RenterUpdateInput, UserCreateInput, UserUpdateInput


@pytest.fixture()
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def make_users(db):
    admin = User(username="admin", password_hash="not-used", role="admin")
    primary = User(username="primary", password_hash="not-used", role="user")
    db.add_all([admin, primary])
    db.flush()
    renter = Renter(first_name="Max", last_name="Muster", user_id=primary.id)
    db.add(renter)
    db.flush()
    primary.renter_id = renter.id
    db.commit()
    return admin, primary, renter


def reader_input(username="reader2", **overrides):
    values = {
        "username": username,
        "password": "very-secret-password",
        "is_admin": False,
        "renter_id": None,
        "is_active": True,
    }
    values.update(overrides)
    return values


def test_reader_crud_uses_renter_assignment(db):
    admin, _primary, renter = make_users(db)
    created = create_user(UserCreateInput.model_validate(reader_input(renter_id=renter.id)), admin, db)
    assert created["role"] == "user"
    assert created["is_admin"] is False
    assert created["renter_id"] == renter.id
    assert created["renter"] == "Max Muster"

    updated = update_user(created["id"], UserUpdateInput.model_validate({
        "username": "reader2-neu",
        "password": None,
        "is_admin": False,
        "renter_id": renter.id,
        "is_active": False,
    }), admin, db)
    assert updated["username"] == "reader2-neu"
    assert updated["is_active"] is False
    assert any(item["id"] == created["id"] for item in list_users(admin, db))

    delete_user(created["id"], admin, db)
    assert db.get(User, created["id"]) is None


def test_admin_and_reader_assignment_validation(db):
    _admin, _primary, renter = make_users(db)
    with pytest.raises(ValidationError, match="Administratoren"):
        UserCreateInput.model_validate(reader_input(is_admin=True, renter_id=renter.id))
    with pytest.raises(ValidationError, match="müssen einem Mieter"):
        UserCreateInput.model_validate(reader_input())

    admin = create_user(UserCreateInput.model_validate(reader_input(
        username="second-admin", is_admin=True, renter_id=None,
    )), _admin, db)
    assert admin["role"] == "admin"
    assert admin["renter_id"] is None


def test_last_admin_cannot_be_deleted_or_demoted(db):
    admin, _primary, renter = make_users(db)
    with pytest.raises(HTTPException, match="letzte Admin"):
        delete_user(admin.id, admin, db)
    with pytest.raises(HTTPException, match="letzte aktive Admin"):
        update_user(admin.id, UserUpdateInput.model_validate({
            "username": "admin",
            "password": None,
            "is_admin": False,
            "renter_id": renter.id,
            "is_active": True,
        }), admin, db)


def test_deleting_primary_reader_keeps_renter_and_other_readers(db):
    admin, primary, renter = make_users(db)
    additional = create_user(UserCreateInput.model_validate(reader_input(renter_id=renter.id)), admin, db)

    delete_user(primary.id, admin, db)

    assert db.get(User, primary.id) is None
    assert db.get(Renter, renter.id).user_id is None
    assert db.get(User, additional["id"]).renter_id == renter.id


def test_deleting_only_primary_reader_keeps_renter(db):
    admin, primary, renter = make_users(db)

    delete_user(primary.id, admin, db)

    assert db.get(User, primary.id) is None
    assert db.get(Renter, renter.id).user_id is None


def test_renter_without_primary_can_receive_a_new_login(db):
    admin, primary, renter = make_users(db)
    delete_user(primary.id, admin, db)

    without_login = update_renter(renter.id, RenterUpdateInput.model_validate({
        "first_name": "Max", "last_name": "Muster", "username": None, "password": None,
    }), admin, db)
    assert without_login["username"] == ""

    with_login = update_renter(renter.id, RenterUpdateInput.model_validate({
        "first_name": "Max", "last_name": "Muster",
        "username": "new-primary", "password": "new-primary-password-123",
    }), admin, db)
    assert with_login["username"] == "new-primary"
    assert db.get(Renter, renter.id).user.renter_id == renter.id


def test_sqlite_serializes_last_admin_checks(tmp_path):
    database_path = (tmp_path / "admins.db").as_posix()
    engine = create_engine(
        f"sqlite:///{database_path}",
        connect_args={"check_same_thread": False, "timeout": 10},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        first = User(username="first-admin", password_hash="x", role="admin")
        second = User(username="second-admin", password_hash="x", role="admin")
        session.add_all([first, second])
        session.commit()
        first_id, second_id = first.id, second.id

    barrier = threading.Barrier(2)

    def delete(actor_id, target_id):
        with Session(engine) as session:
            actor = session.get(User, actor_id)
            barrier.wait(timeout=10)
            try:
                delete_user(target_id, actor, session)
                return 200
            except HTTPException as error:
                return error.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(
            lambda ids: delete(*ids),
            [(first_id, second_id), (second_id, first_id)],
        ))

    assert sorted(results) == [200, 409]
    with Session(engine) as session:
        assert len(session.scalars(select(User).where(User.role == "admin")).all()) == 1
    engine.dispose()


def test_account_returns_only_own_rental_objects_and_meter_lists(db):
    admin, primary, renter = make_users(db)
    other_user = User(username="other", password_hash="not-used", role="user")
    db.add(other_user)
    db.flush()
    other_renter = Renter(first_name="Erika", last_name="Fremd", user_id=other_user.id)
    db.add(other_renter)
    db.flush()
    other_user.renter_id = other_renter.id
    tenant = Tenant(name="Kontotest")
    building = Building(name="Haus A", postal_code="10115", location="Berlin", street="Hauptstr. 1")
    own_object = RentalObject(name="Eigene Wohnung", renter_id=renter.id, building=building)
    other_object = RentalObject(name="Fremde Wohnung", renter_id=other_renter.id)
    db.add_all([tenant, building, own_object, other_object])
    db.flush()
    own_site = Site(tenant_id=tenant.id, rental_object_id=own_object.id, name="Eigener Zählerplatz")
    other_site = Site(tenant_id=tenant.id, rental_object_id=other_object.id, name="Fremder Zählerplatz")
    db.add_all([own_site, other_site])
    db.flush()
    db.add_all([
        Device(site_id=own_site.id, name="Eigener Zähler", meter_number="Eigen-1"),
        Device(site_id=other_site.id, name="Fremder Zähler", meter_number="Fremd-1"),
    ])
    db.commit()

    payload = account(primary, db)

    assert payload["user"]["created_at"] is not None
    assert [item["name"] for item in payload["rental_objects"]] == ["Eigene Wohnung"]
    assert payload["rental_objects"][0]["building_name"] == "Haus A"
    assert payload["rental_objects"][0]["building_address"] == "10115 Berlin, Hauptstr. 1"
    assert [item["meter_number"] for item in payload["meters"]] == ["Eigen-1"]
    assert payload["meters"][0]["rental_object"] == "Eigene Wohnung"
    assert "points" not in payload["meters"][0]
    assert "readings" not in payload["meters"][0]
    assert account(admin, db)["rental_objects"] == []
    assert account(admin, db)["meters"] == []


def test_own_password_change_requires_current_password(db):
    _admin, primary, _renter = make_users(db)
    primary.password_hash = hash_password("old-password-123")
    db.commit()

    with pytest.raises(HTTPException, match="aktuelle Passwort"):
        change_password(PasswordChangeInput.model_validate({
            "current_password": "wrong",
            "new_password": "new-password-123",
        }), primary, db)

    change_password(PasswordChangeInput.model_validate({
        "current_password": "old-password-123",
        "new_password": "new-password-123",
    }), primary, db)

    assert verify_password("new-password-123", primary.password_hash)
    assert me(primary)["username"] == primary.username
    assert me(primary)["created_at"] is not None


def test_sqlite_migration_adds_user_created_at(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(64), "
            "password_hash VARCHAR(255), role VARCHAR(16), is_active BOOLEAN, renter_id INTEGER)"
        )
        connection.exec_driver_sql(
            "INSERT INTO users (username, password_hash, role, is_active) "
            "VALUES ('legacy', 'hash', 'admin', 1)"
        )
    monkeypatch.setattr(database, "engine", engine)

    database.initialize_database()

    with engine.connect() as connection:
        columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(users)")}
        created_at = connection.exec_driver_sql("SELECT created_at FROM users").scalar_one()
    assert "created_at" in columns
    assert created_at is not None
    engine.dispose()


def test_login_lockout_and_admin_unlock(db):
    admin = User(username="admin", password_hash="not-used", role="admin")
    user = User(
        username="reader",
        password_hash=hash_password("correct-password"),
        role="user",
        is_active=True,
    )
    db.add_all([admin, user])
    db.commit()

    statuses = []
    for _ in range(3):
        with pytest.raises(HTTPException) as error:
            login(LoginInput(username="reader", password="wrong-password"), db)
        statuses.append(error.value.status_code)
    assert statuses == [401, 401, 423]
    assert user.locked_until is not None

    with pytest.raises(HTTPException) as error:
        login(LoginInput(username="reader", password="correct-password"), db)
    assert error.value.status_code == 423

    user.locked_until = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    for _ in range(3):
        with pytest.raises(HTTPException):
            login(LoginInput(username="reader", password="wrong-password"), db)
    assert user.permanently_locked is True

    with pytest.raises(HTTPException) as error:
        login(LoginInput(username="reader", password="correct-password"), db)
    assert error.value.status_code == 403

    unlocked = unlock_user(user.id, admin, db)
    assert unlocked["is_locked"] is False
    assert unlocked["permanently_locked"] is False
    result = login(LoginInput(username="reader", password="correct-password"), db)
    assert result["access_token"]
