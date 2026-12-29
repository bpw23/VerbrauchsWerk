import os
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from .database import SessionLocal
from .models import AppMetadata, User


SECRET_KEY = os.getenv("SECRET_KEY", "")
if len(SECRET_KEY) < 32:
    raise RuntimeError("SECRET_KEY muss mindestens 32 Zeichen lang sein")

ALGORITHM = "HS256"
TOKEN_MINUTES = int(os.getenv("TOKEN_EXPIRE_MINUTES", "720"))
MIN_TOKEN_MINUTES = 5
MAX_TOKEN_MINUTES = 43200
LOGIN_TOKEN_MINUTES_KEY = "auth:token_expire_minutes"
password_hash = PasswordHash.recommended()
bearer = HTTPBearer(auto_error=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    return password_hash.verify(password, stored_hash)


def user_is_locked(user: User, now: datetime | None = None) -> bool:
    if user.permanently_locked:
        return True
    if user.locked_until is None:
        return False
    locked_until = user.locked_until
    if locked_until.tzinfo is None:
        locked_until = locked_until.replace(tzinfo=timezone.utc)
    return locked_until > (now or datetime.now(timezone.utc))


def get_token_expire_minutes(db: Session | None = None) -> int:
    if db is not None:
        item = db.get(AppMetadata, LOGIN_TOKEN_MINUTES_KEY)
        if item is not None:
            try:
                value = int(item.value)
            except (TypeError, ValueError):
                pass
            else:
                if MIN_TOKEN_MINUTES <= value <= MAX_TOKEN_MINUTES:
                    return value
    return min(max(TOKEN_MINUTES, MIN_TOKEN_MINUTES), MAX_TOKEN_MINUTES)


def update_token_expire_minutes(db: Session, minutes: int) -> int:
    if not (MIN_TOKEN_MINUTES <= minutes <= MAX_TOKEN_MINUTES):
        raise ValueError(f"Gültigkeit muss zwischen {MIN_TOKEN_MINUTES} und {MAX_TOKEN_MINUTES} Minuten liegen")
    item = db.get(AppMetadata, LOGIN_TOKEN_MINUTES_KEY)
    if item is None:
        db.add(AppMetadata(key=LOGIN_TOKEN_MINUTES_KEY, value=str(minutes)))
    else:
        item.value = str(minutes)
    db.flush()
    return minutes


def create_access_token(user: User, expire_minutes: int | None = None) -> str:
    minutes = expire_minutes if expire_minutes is not None else TOKEN_MINUTES
    expires = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    return jwt.encode({"sub": str(user.id), "role": user.role, "exp": expires}, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Anmeldung erforderlich",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = int(payload["sub"])
    except (JWTError, KeyError, TypeError, ValueError):
        raise unauthorized from None
    user = db.get(User, user_id)
    if user is None or not user.is_active or user_is_locked(user):
        raise unauthorized
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Adminrechte erforderlich")
    return user
