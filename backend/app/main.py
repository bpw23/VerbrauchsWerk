import asyncio
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from .auth import create_access_token, get_current_user, get_db, hash_password, require_admin, verify_password
from .database import Base, SessionLocal, engine
from .models import Device, MeasurementPoint, Reading, Site, Tenant, User
from .modbus import poll_tenant
from .schemas import ConfigurationInput, LoginInput, UserCreateInput

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _configuration(db: Session) -> dict:
    tenants = db.scalars(
        select(Tenant).options(
            joinedload(Tenant.user),
            joinedload(Tenant.sites).joinedload(Site.devices).joinedload(Device.points),
        ).order_by(Tenant.name)
    ).unique().all()
    result = []
    for tenant in tenants:
        result.append({
            "id": tenant.id,
            "name": tenant.name,
            "interval_minutes": tenant.interval_minutes,
            "user": tenant.user.username if tenant.user else None,
            "comment": tenant.comment,
            "sites": [{
                "id": site.id,
                "name": site.name,
                "address": site.address,
                "comment": site.comment,
                "devices": [{
                    "id": device.id,
                    "name": device.name,
                    "host": device.host,
                    "port": device.port,
                    "unit_id": device.unit_id,
                    "enabled": device.enabled,
                    "comment": device.comment,
                    "points": [{
                        "id": point.id,
                        "name": point.name,
                        "register": point.register,
                        "unit": point.unit,
                        "comment": point.comment,
                        "enabled": point.enabled,
                    } for point in sorted(device.points, key=lambda p: p.name)],
                } for device in sorted(site.devices, key=lambda d: d.name)],
            } for site in sorted(tenant.sites, key=lambda s: s.name)],
        })
    return {"tenants": result}


def _upsert(db: Session, model, item, parent_field: str | None = None, parent_id: int | None = None):
    instance = db.get(model, item.id) if item.id is not None else None
    if instance is not None and parent_field and getattr(instance, parent_field) != parent_id:
        raise HTTPException(status_code=400, detail=f"ID {item.id} gehört zu einem anderen übergeordneten Eintrag")
    if instance is None:
        filters = [model.name == item.name] if hasattr(model, "name") else []
        if parent_field:
            filters.append(getattr(model, parent_field) == parent_id)
        if filters:
            instance = db.scalar(select(model).where(*filters))
    if instance is None:
        instance = model()
        if item.id is not None:
            instance.id = item.id
        db.add(instance)
    values = item.model_dump(exclude={"id", "sites", "devices", "points", "register"})
    for key, value in values.items():
        if key == "user":
            continue
        setattr(instance, key, value)
    if parent_field:
        setattr(instance, parent_field, parent_id)
    if hasattr(item, "register"):
        instance.register = item.register.model_dump()
    return instance


def import_configuration(db: Session, config: ConfigurationInput) -> None:
    for tenant_data in config.tenants:
        user_id = None
        if tenant_data.user:
            user = db.scalar(select(User).where(User.username == tenant_data.user))
            if user is None:
                raise HTTPException(status_code=400, detail=f"Benutzer '{tenant_data.user}' existiert nicht")
            user_id = user.id
        tenant = _upsert(db, Tenant, tenant_data)
        tenant.user_id = user_id
        db.flush()
        for site_data in tenant_data.sites:
            site = _upsert(db, Site, site_data, "tenant_id", tenant.id)
            db.flush()
            for device_data in site_data.devices:
                device = _upsert(db, Device, device_data, "site_id", site.id)
                db.flush()
                for point_data in device_data.points:
                    _upsert(db, MeasurementPoint, point_data, "device_id", device.id)
    db.commit()


async def _poll_loop():
    while True:
        try:
            with SessionLocal() as db:
                tenants = db.scalars(select(Tenant)).all()
                now = datetime.now(timezone.utc)
                due_ids = [
                    tenant.id for tenant in tenants
                    if tenant.last_polled_at is None
                    or now >= _utc(tenant.last_polled_at) + timedelta(minutes=tenant.interval_minutes)
                ]
            for tenant_id in due_ids:
                await asyncio.to_thread(poll_tenant, tenant_id, SessionLocal)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Fehler in der Modbus-Polling-Schleife")
        await asyncio.sleep(10)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    task = asyncio.create_task(_poll_loop())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="Mieterstrom API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173").split(","),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/auth/login")
def login(data: LoginInput, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == data.username))
    if user is None or not user.is_active or not verify_password(data.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Benutzername oder Passwort ist falsch")
    return {
        "access_token": create_access_token(user),
        "token_type": "bearer",
        "user": {"id": user.id, "username": user.username, "role": user.role},
    }


@app.get("/api/auth/me")
def me(user: User = Depends(get_current_user)):
    return {"id": user.id, "username": user.username, "role": user.role}


@app.get("/api/tenants")
def list_tenants(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    query = select(Tenant).order_by(Tenant.name)
    if user.role != "admin":
        query = query.where(Tenant.user_id == user.id)
    return [{"id": t.id, "name": t.name, "interval_minutes": t.interval_minutes} for t in db.scalars(query)]


@app.get("/api/configuration")
def get_configuration(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return _configuration(db)


@app.put("/api/configuration")
def put_configuration(
    config: ConfigurationInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    import_configuration(db, config)
    return {"status": "ok", "configuration": _configuration(db)}


@app.get("/api/users")
def list_users(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [
        {"id": user.id, "username": user.username, "role": user.role, "is_active": user.is_active}
        for user in db.scalars(select(User).order_by(User.username))
    ]


@app.post("/api/users", status_code=201)
def create_user(
    data: UserCreateInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if db.scalar(select(User).where(User.username == data.username)):
        raise HTTPException(status_code=409, detail="Benutzername ist bereits vergeben")
    user = User(username=data.username, password_hash=hash_password(data.password), role="user")
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"id": user.id, "username": user.username, "role": user.role}


@app.get("/api/readings")
def list_readings(
    tenant_id: int | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
    since: datetime | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = (
        select(Reading, MeasurementPoint, Device, Site, Tenant)
        .join(MeasurementPoint, Reading.point_id == MeasurementPoint.id)
        .join(Device, MeasurementPoint.device_id == Device.id)
        .join(Site, Device.site_id == Site.id)
        .join(Tenant, Site.tenant_id == Tenant.id)
    )
    if user.role != "admin":
        query = query.where(Tenant.user_id == user.id)
    if tenant_id is not None:
        query = query.where(Tenant.id == tenant_id)
    if since is not None:
        query = query.where(Reading.timestamp >= since)
    rows = db.execute(query.order_by(Reading.timestamp.desc()).limit(limit)).all()
    return [{
        "id": reading.id,
        "timestamp": _utc(reading.timestamp).isoformat(),
        "value": reading.value,
        "unit": point.unit,
        "comment": reading.comment,
        "tenant_id": tenant.id,
        "tenant": tenant.name,
        "site": site.name,
        "device": device.name,
        "point_id": point.id,
        "point": point.name,
    } for reading, point, device, site, tenant in rows]
