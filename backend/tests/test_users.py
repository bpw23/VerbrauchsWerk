import os
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-characters")

from app.database import Base
from app.main import create_user, delete_user, list_users, update_renter, update_user
from app.models import Renter, User
from app.schemas import RenterUpdateInput, UserCreateInput, UserUpdateInput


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
