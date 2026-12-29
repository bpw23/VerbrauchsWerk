import os
from datetime import datetime, timedelta, timezone

import pytest
from jose import jwt
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-characters")

from app.auth import ALGORITHM, SECRET_KEY, create_access_token, get_token_expire_minutes
from app.database import Base
from app.main import get_login_settings_endpoint, update_login_settings_endpoint
from app.models import User
from app.schemas import LoginSettingsInput


@pytest.fixture()
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_login_token_expire_minutes_persisted_and_applied(db):
    admin = User(username="login-admin", password_hash="x", role="admin")
    db.add(admin)
    db.commit()

    default = get_login_settings_endpoint(_admin=admin, db=db)
    assert default == {"token_expire_minutes": get_token_expire_minutes(db)}
    assert 5 <= default["token_expire_minutes"] <= 43200

    updated = update_login_settings_endpoint(LoginSettingsInput(token_expire_minutes=90), _admin=admin, db=db)
    assert updated == {"token_expire_minutes": 90}
    assert get_login_settings_endpoint(_admin=admin, db=db) == {"token_expire_minutes": 90}

    before = datetime.now(timezone.utc)
    token = create_access_token(admin, expire_minutes=get_token_expire_minutes(db))
    payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    exp = datetime.fromtimestamp(payload["exp"], tz=timezone.utc)
    assert timedelta(minutes=89) <= (exp - before) <= timedelta(minutes=91)


def test_login_settings_rejects_out_of_range():
    with pytest.raises(ValidationError):
        LoginSettingsInput(token_expire_minutes=4)
    with pytest.raises(ValidationError):
        LoginSettingsInput(token_expire_minutes=43201)
