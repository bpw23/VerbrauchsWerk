import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from .auth import create_access_token, get_current_user, get_db, hash_password, require_admin, verify_password
from .database import SessionLocal, initialize_database
from .models import AppMetadata, Device, MeterDefinition, MeasurementPoint, Reading, RentalObject, Renter, Site, Tenant, User
from .modbus import poll_rental_object, poll_tenant
from .schemas import (
    ConfigurationInput,
    LoginInput,
    MeterDefinitionCollection,
    MeterDefinitionInput,
    PointInput,
    RentalObjectCreateInput,
    RenterCreateInput,
    RenterUpdateInput,
    SiteInput,
    UserCreateInput,
)

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)
INTERNAL_TENANT_PREFIX = "__rental_object__:"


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
        if tenant.name.startswith(INTERNAL_TENANT_PREFIX):
            continue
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
                "rental_object_id": site.rental_object_id,
                "comment": site.comment,
                "devices": [{
                    "id": device.id,
                    "name": device.name,
                    "host": device.host,
                    "port": device.port,
                    "unit_id": device.unit_id,
                    "meter_definition": device.meter_definition.key if device.meter_definition else None,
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
    rental_objects = db.scalars(
        select(RentalObject).options(
            joinedload(RentalObject.renter),
            joinedload(RentalObject.sites).joinedload(Site.devices).joinedload(Device.points),
        ).order_by(RentalObject.name)
    ).unique().all()
    return {
        "tenants": result,
        "rental_objects": [{
            "id": item.id,
            "name": item.name,
            "location": item.location,
            "street": item.street,
            "floor": item.floor,
            "level": item.level,
            "renter_id": item.renter_id,
            "interval_minutes": item.interval_minutes,
            "sites": [{
                "id": site.id,
                "name": site.name,
                "address": site.address,
                "rental_object_id": site.rental_object_id,
                "comment": site.comment,
                "devices": [{
                    "id": device.id,
                    "name": device.name,
                    "host": device.host,
                    "port": device.port,
                    "unit_id": device.unit_id,
                    "meter_definition": device.meter_definition.key if device.meter_definition else None,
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
            } for site in sorted(item.sites, key=lambda s: s.name)],
        } for item in rental_objects],
    }


def _ensure_internal_tenant(db: Session) -> Tenant:
    tenant = db.scalar(select(Tenant).where(Tenant.name == f"{INTERNAL_TENANT_PREFIX}system"))
    if tenant is None:
        tenant = Tenant(name=f"{INTERNAL_TENANT_PREFIX}system", interval_minutes=15)
        db.add(tenant)
        db.flush()
    return tenant


def _upsert(
    db: Session,
    model,
    item,
    parent_field: str | None = None,
    parent_id: int | None = None,
    scope: dict | None = None,
    allow_parent_move: bool = False,
):
    scope = scope or {}
    instance = db.get(model, item.id) if item.id is not None else None
    if instance is not None and not allow_parent_move:
        expected = {**scope}
        if parent_field:
            expected[parent_field] = parent_id
        for field, value in expected.items():
            if getattr(instance, field) != value:
                raise HTTPException(status_code=400, detail=f"ID {item.id} gehört zu einem anderen übergeordneten Eintrag")
    if instance is None:
        filters = [model.name == item.name] if hasattr(model, "name") else []
        if parent_field:
            filters.append(getattr(model, parent_field) == parent_id)
        filters.extend(getattr(model, field) == value for field, value in scope.items())
        if filters:
            instance = db.scalar(select(model).where(*filters))
    if instance is None:
        instance = model()
        if item.id is not None:
            instance.id = item.id
        db.add(instance)
    values = item.model_dump(exclude={
        "id", "sites", "devices", "points", "register", "meter_definition", "renter_id",
        "rental_object_id",
    })
    for key, value in values.items():
        if key == "user":
            continue
        setattr(instance, key, value)
    if parent_field:
        setattr(instance, parent_field, parent_id)
    if hasattr(item, "register"):
        instance.register = item.register.model_dump()
    return instance


def _profile_points(db: Session, key: str | None) -> list[PointInput]:
    if not key:
        return []
    definition = db.scalar(select(MeterDefinition).where(MeterDefinition.key == key))
    if definition is None:
        return []
    return [
        PointInput.model_validate({**point, "id": None})
        for point in definition.config.get("points", [])
    ]


def _allow_site_move(site_data: SiteInput, rental_object_id: int | None) -> bool:
    if "rental_object_id" not in site_data.model_fields_set:
        return False
    if site_data.rental_object_id != rental_object_id:
        raise HTTPException(status_code=400, detail="Die Mietobjekt-Zuordnung einer Messstelle ist widersprüchlich")
    return True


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
            allow_move = _allow_site_move(site_data, None)
            site = _upsert(
                db, Site, site_data, "tenant_id", tenant.id,
                scope={"rental_object_id": None}, allow_parent_move=allow_move,
            )
            site.rental_object_id = None
            db.flush()
            for device_data in site_data.devices:
                device = _upsert(db, Device, device_data, "site_id", site.id)
                device.meter_definition_id = _meter_definition_id(db, device_data.meter_definition)
                db.flush()
                point_data_list = device_data.points or _profile_points(db, device_data.meter_definition)
                for point_data in point_data_list:
                    _upsert(db, MeasurementPoint, point_data, "device_id", device.id)
    internal_tenant = None
    for object_data in config.rental_objects:
        if db.get(Renter, object_data.renter_id) is None:
            raise HTTPException(status_code=400, detail=f"Mieter-ID {object_data.renter_id} existiert nicht")
        rental_object = _upsert(db, RentalObject, object_data, scope={"renter_id": object_data.renter_id})
        rental_object.renter_id = object_data.renter_id
        db.flush()
        if object_data.sites:
            if internal_tenant is None:
                internal_tenant = _ensure_internal_tenant(db)
            for site_data in object_data.sites:
                allow_move = _allow_site_move(site_data, rental_object.id)
                site = _upsert(
                    db, Site, site_data, "tenant_id", internal_tenant.id,
                    scope={"rental_object_id": rental_object.id}, allow_parent_move=allow_move,
                )
                site.rental_object_id = rental_object.id
                db.flush()
                for device_data in site_data.devices:
                    device = _upsert(db, Device, device_data, "site_id", site.id)
                    device.meter_definition_id = _meter_definition_id(db, device_data.meter_definition)
                    db.flush()
                    point_data_list = device_data.points or _profile_points(db, device_data.meter_definition)
                    for point_data in point_data_list:
                        _upsert(db, MeasurementPoint, point_data, "device_id", device.id)
    db.commit()


def _meter_definition_id(db: Session, key: str | None) -> int | None:
    if key is None:
        return None
    definition = db.scalar(select(MeterDefinition).where(MeterDefinition.key == key))
    if definition is None:
        raise HTTPException(status_code=400, detail=f"Geräteprofil '{key}' existiert nicht")
    return definition.id


def _seed_meter_definitions() -> None:
    fixture_dir = Path(__file__).resolve().parents[2] / "config" / "meter-devices"
    if not fixture_dir.is_dir():
        return
    with SessionLocal() as db:
        for path in sorted(fixture_dir.glob("*.json")):
            marker_key = f"meter_definition_file:{path.name}"
            if db.get(AppMetadata, marker_key) is not None:
                continue
            payload = MeterDefinitionCollection.model_validate({
                "definitions": [json.loads(path.read_text(encoding="utf-8"))]
            })
            for definition in payload.definitions:
                existing = db.scalar(select(MeterDefinition).where(MeterDefinition.key == definition.key))
                if existing is None:
                    db.add(MeterDefinition(
                        key=definition.key,
                        name=definition.name,
                        manufacturer=definition.manufacturer,
                        model=definition.model,
                        config=definition.config.model_dump(),
                    ))
            db.add(AppMetadata(key=marker_key, value="seeded"))
        db.commit()


async def _poll_loop():
    while True:
        try:
            with SessionLocal() as db:
                tenants = db.scalars(select(Tenant).where(
                    Tenant.name != f"{INTERNAL_TENANT_PREFIX}system"
                )).all()
                rental_objects = db.scalars(select(RentalObject)).all()
                now = datetime.now(timezone.utc)
                due_ids = [
                    tenant.id for tenant in tenants
                    if tenant.last_polled_at is None
                    or now >= _utc(tenant.last_polled_at) + timedelta(minutes=tenant.interval_minutes)
                ]
                due_rental_ids = [
                    item.id for item in rental_objects
                    if item.last_polled_at is None
                    or now >= _utc(item.last_polled_at) + timedelta(minutes=item.interval_minutes)
                ]
            for tenant_id in due_ids:
                await asyncio.to_thread(poll_tenant, tenant_id, SessionLocal)
            for rental_object_id in due_rental_ids:
                await asyncio.to_thread(poll_rental_object, rental_object_id, SessionLocal)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Fehler in der Modbus-Polling-Schleife")
        await asyncio.sleep(10)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize_database()
    _seed_meter_definitions()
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
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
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
    return [
        {"id": t.id, "name": t.name, "interval_minutes": t.interval_minutes, "kind": "tenant"}
        for t in db.scalars(query)
        if not t.name.startswith(INTERNAL_TENANT_PREFIX)
    ]


@app.get("/api/rental-objects")
def list_rental_objects(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    query = (
        select(RentalObject)
        .join(Renter)
        .options(joinedload(RentalObject.renter))
        .order_by(RentalObject.name)
    )
    if user.role != "admin":
        query = query.where(Renter.user_id == user.id)
    return [_rental_object_payload(item) for item in db.scalars(query)]


@app.post("/api/rental-objects", status_code=201)
def create_rental_object(
    data: RentalObjectCreateInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if db.get(Renter, data.renter_id) is None:
        raise HTTPException(status_code=404, detail="Mieter nicht gefunden")
    _ensure_internal_tenant(db)
    item = RentalObject(**data.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return _rental_object_payload(item)


@app.put("/api/rental-objects/{rental_object_id}")
def update_rental_object(
    rental_object_id: int,
    data: RentalObjectCreateInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = db.get(RentalObject, rental_object_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Mietobjekt nicht gefunden")
    if db.get(Renter, data.renter_id) is None:
        raise HTTPException(status_code=404, detail="Mieter nicht gefunden")
    for key, value in data.model_dump().items():
        setattr(item, key, value)
    db.commit()
    db.refresh(item)
    return _rental_object_payload(item)


@app.delete("/api/rental-objects/{rental_object_id}", status_code=204)
def delete_rental_object(
    rental_object_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = db.get(RentalObject, rental_object_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Mietobjekt nicht gefunden")
    db.delete(item)
    db.commit()


def _rental_object_payload(item: RentalObject) -> dict:
    return {
        "id": item.id,
        "name": item.name,
        "location": item.location,
        "street": item.street,
        "floor": item.floor,
        "level": item.level,
        "renter_id": item.renter_id,
        "renter": f"{item.renter.first_name} {item.renter.last_name}",
        "interval_minutes": item.interval_minutes,
    }


def _renter_payload(item: Renter) -> dict:
    return {
        "id": item.id,
        "first_name": item.first_name,
        "last_name": item.last_name,
        "street": item.street,
        "city": item.city,
        "postal_code": item.postal_code,
        "email": item.email,
        "phone": item.phone,
        "user_id": item.user_id,
        "username": item.user.username,
    }


@app.get("/api/renters")
def list_renters(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [_renter_payload(item) for item in db.scalars(
        select(Renter).options(joinedload(Renter.user)).order_by(Renter.last_name, Renter.first_name)
    )]


@app.post("/api/renters", status_code=201)
def create_renter(
    data: RenterCreateInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if db.scalar(select(User).where(User.username == data.username)):
        raise HTTPException(status_code=409, detail="Benutzername ist bereits vergeben")
    user = User(username=data.username, password_hash=hash_password(data.password), role="user")
    db.add(user)
    db.flush()
    renter_data = data.model_dump(exclude={"username", "password"})
    item = Renter(**renter_data, user_id=user.id)
    db.add(item)
    db.commit()
    db.refresh(item)
    return _renter_payload(item)


@app.put("/api/renters/{renter_id}")
def update_renter(
    renter_id: int,
    data: RenterUpdateInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = db.get(Renter, renter_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Mieter nicht gefunden")
    username_owner = db.scalar(select(User).where(User.username == data.username))
    if username_owner is not None and username_owner.id != item.user_id:
        raise HTTPException(status_code=409, detail="Benutzername ist bereits vergeben")
    item.user.username = data.username
    if data.password:
        item.user.password_hash = hash_password(data.password)
    for key, value in data.model_dump(exclude={"username", "password"}).items():
        setattr(item, key, value)
    db.commit()
    db.refresh(item)
    return _renter_payload(item)


@app.delete("/api/renters/{renter_id}", status_code=204)
def delete_renter(
    renter_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = db.get(Renter, renter_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Mieter nicht gefunden")
    if item.rental_objects:
        raise HTTPException(status_code=409, detail="Mieter kann erst gelöscht werden, wenn keine Mietobjekte mehr zugeordnet sind")
    db.delete(item)
    db.delete(item.user)
    db.commit()


def _meter_definition_payload(item: MeterDefinition) -> dict:
    return {
        "key": item.key,
        "name": item.name,
        "manufacturer": item.manufacturer,
        "model": item.model,
        "config": item.config,
    }


@app.get("/api/meter-definitions")
def list_meter_definitions(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    definitions = db.scalars(select(MeterDefinition).order_by(MeterDefinition.manufacturer, MeterDefinition.model))
    return {"definitions": [_meter_definition_payload(item) for item in definitions]}


def _save_meter_definition(db: Session, entry: MeterDefinitionInput) -> MeterDefinition:
    item = db.scalar(select(MeterDefinition).where(MeterDefinition.key == entry.key))
    if item is None:
        item = MeterDefinition(key=entry.key, name=entry.name, config={})
        db.add(item)
    item.name = entry.name
    item.manufacturer = entry.manufacturer
    item.model = entry.model
    item.config = entry.config.model_dump()
    return item


@app.put("/api/meter-definitions")
def save_meter_definitions(
    data: MeterDefinitionCollection,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    for entry in data.definitions:
        _save_meter_definition(db, entry)
    db.commit()
    return list_meter_definitions(_admin, db)


@app.get("/api/meter-definitions/{key}")
def get_meter_definition(
    key: str,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = db.scalar(select(MeterDefinition).where(MeterDefinition.key == key))
    if item is None:
        raise HTTPException(status_code=404, detail="Geräteprofil nicht gefunden")
    return _meter_definition_payload(item)


@app.put("/api/meter-definitions/{key}")
def save_meter_definition(
    key: str,
    data: MeterDefinitionInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if data.key != key:
        raise HTTPException(status_code=400, detail="Der Profil-Schlüssel muss zur URL passen")
    item = _save_meter_definition(db, data)
    db.commit()
    db.refresh(item)
    return _meter_definition_payload(item)


@app.delete("/api/meter-definitions/{key}", status_code=204)
def delete_meter_definition(
    key: str,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = db.scalar(select(MeterDefinition).where(MeterDefinition.key == key))
    if item is None:
        raise HTTPException(status_code=404, detail="Geräteprofil nicht gefunden")
    devices = db.scalars(select(Device).where(Device.meter_definition_id == item.id)).all()
    for device in devices:
        device.meter_definition_id = None
    db.delete(item)
    db.commit()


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
    rental_object_id: int | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
    since: datetime | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = (
        select(Reading, MeasurementPoint, Device, Site, Tenant, RentalObject, Renter)
        .join(MeasurementPoint, Reading.point_id == MeasurementPoint.id)
        .join(Device, MeasurementPoint.device_id == Device.id)
        .join(Site, Device.site_id == Site.id)
        .join(Tenant, Site.tenant_id == Tenant.id)
        .outerjoin(RentalObject, Site.rental_object_id == RentalObject.id)
        .outerjoin(Renter, RentalObject.renter_id == Renter.id)
    )
    if user.role != "admin":
        query = query.where(or_(Tenant.user_id == user.id, Renter.user_id == user.id))
    if tenant_id is not None:
        query = query.where(Tenant.id == tenant_id)
    if rental_object_id is not None:
        query = query.where(RentalObject.id == rental_object_id)
    if since is not None:
        if since.tzinfo is not None:
            since = since.astimezone(timezone.utc)
            if db.bind.dialect.name == "sqlite":
                since = since.replace(tzinfo=None)
        query = query.where(Reading.timestamp >= since)
    rows = db.execute(query.order_by(Reading.timestamp.desc()).limit(limit)).all()
    return [{
        "id": reading.id,
        "timestamp": _utc(reading.timestamp).isoformat(),
        "value": reading.value,
        "unit": point.unit,
        "comment": reading.comment,
        "tenant_id": tenant.id,
        "tenant": rental_object.name if rental_object else tenant.name,
        "rental_object_id": rental_object.id if rental_object else None,
        "site": site.name,
        "device": device.name,
        "point_id": point.id,
        "point": point.name,
    } for reading, point, device, site, tenant, rental_object, _renter in rows]
