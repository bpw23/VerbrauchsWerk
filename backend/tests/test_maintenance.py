import os
import sqlite3
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-characters")

from app.database import Base
from app.main import auth_status, download_database, get_database_statistics, setup_admin
from app.maintenance import backup_and_reset
from app.models import AppMetadata, User
from app.schemas import AdminSetupInput


def test_backup_contains_data_and_reset_leaves_empty_tables(tmp_path):
    database_path = tmp_path / "reset.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(User(username="admin", password_hash="hash", role="admin"))
        session.add(AppMetadata(key="test", value="wert"))
        session.commit()

    backup_path = backup_and_reset(database_url)

    assert backup_path.exists()
    assert backup_path.name.startswith("verbrauchswerk-backup-")
    with sqlite3.connect(str(backup_path)) as backup:
        assert backup.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
        assert backup.execute("SELECT COUNT(*) FROM app_metadata").fetchone()[0] == 1
    with Session(engine) as session:
        assert session.scalars(select(User)).all() == []
        assert session.scalars(select(AppMetadata)).all() == []
    engine.dispose()


def test_reset_rejects_in_memory_database():
    with pytest.raises(ValueError, match="In-Memory"):
        backup_and_reset("sqlite:///:memory:")


def test_first_admin_setup_is_only_available_for_empty_database():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        assert auth_status(session) == {"setup_required": True}
        result = setup_admin(AdminSetupInput.model_validate({
            "username": "new-admin",
            "password": "very-secret-password",
        }), session)
        assert result["user"]["role"] == "admin"
        assert result["access_token"]
        assert auth_status(session) == {"setup_required": False}
        with pytest.raises(HTTPException, match="leeren Datenbank"):
            setup_admin(AdminSetupInput.model_validate({
                "username": "other-admin",
                "password": "very-secret-password",
            }), session)
    engine.dispose()


def test_database_statistics_and_download(tmp_path, monkeypatch):
    database_path = tmp_path / "download.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        admin = User(username="admin", password_hash="hash", role="admin")
        session.add(admin)
        session.commit()
        monkeypatch.setattr("app.main.DATABASE_URL", database_url)

        statistics = get_database_statistics(admin, session)
        assert statistics["counts"]["users"] == 1
        assert statistics["last_download"] is None

        response = download_database(admin, session)
        assert response.media_type == "application/octet-stream"
        assert session.get(AppMetadata, "database_last_download") is not None
        assert get_database_statistics(admin, session)["last_download"] is not None
        Path(response.path).unlink(missing_ok=True)
    engine.dispose()
