import asyncio
import json
import logging
import os
import sqlite3
from calendar import monthrange
from contextlib import asynccontextmanager, contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from sqlalchemy import delete, false, func, or_, select
from sqlalchemy.orm import Session, joinedload

from .auth import (
    create_access_token, get_current_user, get_db, get_token_expire_minutes,
    hash_password, require_admin, update_token_expire_minutes, user_is_locked, verify_password,
)
from .database import DATABASE_URL, SessionLocal, engine, initialize_database
from .maintenance import _new_backup_path, _sqlite_path, backup_and_reset
from .logstore import (
    LOG_CATEGORIES, LOG_LEVELS, MODBUS_NO_RESPONSE_MESSAGE, add_log,
    get_logging_preferences, modbus_no_response_excluded, update_logging_preferences, write_log,
)
from .mailer import send_email, smtp_configured, smtp_settings_payload
from .models import (
    AppMetadata, Building, Device, Invoice, InvoiceSettings, LogEntry, MeterDefinition, MeasurementPoint,
    Reading, RentalObject, Renter, Site, Tenant, User, utc_now,
)
from .modbus import poll_device, read_device_values
from .web_api import poll_web_api_device, read_web_api_values
from .updater import UpdateJobManager
from .invoicing import APP_VERSION, MONTH_NAMES, _load_app_version, build_invoice_pdf
from .heating import (
    fetch_dwd_degree_days, fetch_dwd_stations, fetch_heizspiegel, get_dwd_settings, get_heizspiegel_settings,
    save_dwd_settings, save_heizspiegel_settings,
)
from .text_blocks import DEFAULT_INVOICE_TEXT_BLOCKS
from .schemas import (
    AdminSetupInput,
    BuildingInput,
    ConfigurationInput,
    DatabaseResetInput,
    DwdFetchInput,
    DwdSettingsInput,
    HeizspiegelFetchInput,
    HeizspiegelSettingsInput,
    InvoiceGenerateInput,
    InvoiceSettingsInput,
    JsonPathConfig,
    LoginInput,
    LoginSettingsInput,
    LoggingSettingsInput,
    ManualReadingInput,
    ReadingUpdateInput,
    MeterDefinitionCollection,
    MeterInput,
    MeterDefinitionInput,
    MeterStatusInput,
    PointInput,
    PasswordChangeInput,
    RegisterConfig,
    RentalObjectCreateInput,
    RenterCreateInput,
    RenterUpdateInput,
    SiteInput,
    SoftwareUpdateRunInput,
    UserCreateInput,
    UserUpdateInput,
)

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)
INTERNAL_TENANT_PREFIX = "__rental_object__:"


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _log_event(
    db: Session,
    category: str,
    message: str,
    *,
    level: str = "info",
    source: str = "application",
    device: Device | None = None,
) -> None:
    add_log(db, level, message, source, device, category=category)


def _auth_user_payload(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "created_at": _utc(user.created_at).isoformat() if user.created_at else None,
    }


def _building_address(building: Building | None) -> str:
    if building is None:
        return ""
    return ", ".join(filter(None, [
        f"{building.postal_code} {building.location}".strip(),
        building.street,
    ]))


def _rental_object_scope(user: User):
    if user.renter_id is None:
        return false()
    return RentalObject.renter_id == user.renter_id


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
            "user": tenant.user.username if tenant.user else None,
            "comment": tenant.comment,
            "sites": [{
                "id": site.id,
                "name": site.name,
                "rental_object_id": site.rental_object_id,
                "comment": site.comment,
                "devices": [{
                    "id": device.id,
                    "name": device.name,
                    "meter_number": device.meter_number,
                    "kind": device.kind,
                    "reading_mode": device.reading_mode,
                    "tenant_reading_enabled": device.tenant_reading_enabled,
                    "interval_minutes": device.interval_minutes,
                    "installation_date": _date_payload(device.installation_date),
                    "calibration_years": device.calibration_years,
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
    buildings = db.scalars(select(Building).order_by(Building.name)).all()
    rental_objects = db.scalars(
        select(RentalObject).options(
            joinedload(RentalObject.renter),
            joinedload(RentalObject.sites).joinedload(Site.devices).joinedload(Device.points),
        ).order_by(RentalObject.name)
    ).unique().all()
    return {
        "buildings": [{
            "id": item.id,
            "name": item.name,
            "location": item.location,
            "postal_code": item.postal_code,
            "street": item.street,
            "comment": item.comment,
        } for item in buildings],
        "tenants": result,
        "rental_objects": [{
            "id": item.id,
            "name": item.name,
            "floor": item.floor,
            "level": item.level,
            "heated_area_sqm": item.heated_area_sqm,
            "heating_type": item.heating_type,
            "unit_type": item.unit_type,
            "building_id": item.building_id,
            "renter_id": item.renter_id,
            "sites": [{
                "id": site.id,
                "name": site.name,
                "rental_object_id": site.rental_object_id,
                "comment": site.comment,
                "devices": [{
                    "id": device.id,
                    "name": device.name,
                    "meter_number": device.meter_number,
                    "kind": device.kind,
                    "reading_mode": device.reading_mode,
                    "tenant_reading_enabled": device.tenant_reading_enabled,
                    "interval_minutes": device.interval_minutes,
                    "installation_date": _date_payload(device.installation_date),
                    "calibration_years": device.calibration_years,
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
        tenant = Tenant(name=f"{INTERNAL_TENANT_PREFIX}system")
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
        instance.register = item.register.model_dump() if item.register is not None else None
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
    for building_data in config.buildings:
        _upsert(db, Building, building_data)
    db.flush()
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
                device = _upsert(
                    db, Device, device_data, "site_id", site.id,
                )
                _set_meter_definition(db, device, device_data.meter_definition)
                db.flush()
                point_data_list = device_data.points or _profile_points(db, device_data.meter_definition)
                for point_data in point_data_list:
                    _upsert(db, MeasurementPoint, point_data, "device_id", device.id)
    internal_tenant = None
    for object_data in config.rental_objects:
        if object_data.renter_id is not None and db.get(Renter, object_data.renter_id) is None:
            raise HTTPException(status_code=400, detail=f"Mieter-ID {object_data.renter_id} existiert nicht")
        if object_data.building_id is not None and db.get(Building, object_data.building_id) is None:
            raise HTTPException(status_code=400, detail=f"Gebäude-ID {object_data.building_id} existiert nicht")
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
                    device = _upsert(
                        db, Device, device_data, "site_id", site.id,
                        )
                    _set_meter_definition(db, device, device_data.meter_definition)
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


def _set_meter_definition(db: Session, device: Device, key: str | None) -> None:
    definition_id = _meter_definition_id(db, key)
    device.meter_definition_id = definition_id
    if definition_id is not None:
        device.kind = db.get(MeterDefinition, definition_id).kind


def _unassigned_site(db: Session) -> Site:
    tenant = _ensure_internal_tenant(db)
    site = db.scalar(select(Site).where(
        Site.tenant_id == tenant.id,
        Site.rental_object_id.is_(None),
        Site.name == "Nicht zugeordnet",
    ))
    if site is None:
        site = Site(tenant_id=tenant.id, rental_object_id=None, name="Nicht zugeordnet")
        db.add(site)
        db.flush()
    return site


def _site_for_rental_object(db: Session, rental_object_id: int) -> Site:
    if db.get(RentalObject, rental_object_id) is None:
        raise HTTPException(status_code=404, detail="Mietobjekt nicht gefunden")
    site = db.scalar(
        select(Site)
        .where(Site.rental_object_id == rental_object_id)
        .order_by(Site.id)
    )
    if site is None:
        tenant = _ensure_internal_tenant(db)
        site = Site(tenant_id=tenant.id, rental_object_id=rental_object_id, name="Messstellen")
        db.add(site)
        db.flush()
    return site


def _assign_meters(db: Session, rental_object_id: int, meter_ids: list[int]) -> None:
    if len(set(meter_ids)) != len(meter_ids):
        raise HTTPException(status_code=400, detail="Zähler-IDs müssen eindeutig sein")
    devices = []
    if meter_ids:
        devices = db.scalars(select(Device).where(Device.id.in_(meter_ids))).all()
        if len(devices) != len(meter_ids):
            raise HTTPException(status_code=404, detail="Ein oder mehrere Zähler wurden nicht gefunden")
    target_site = _site_for_rental_object(db, rental_object_id) if devices else None
    for device in devices:
        if device.site.rental_object_id != rental_object_id:
            device.site = target_site
    current_devices = db.scalars(
        select(Device).join(Site, Device.site_id == Site.id).where(
            Site.rental_object_id == rental_object_id
        )
    ).all()
    unassigned_site = None
    for device in current_devices:
        if device.id not in meter_ids:
            if unassigned_site is None:
                unassigned_site = _unassigned_site(db)
            device.site = unassigned_site
    db.flush()


def _point_name_key(point) -> str:
    return point.name.strip().casefold()


def _point_register_key(point) -> tuple | None:
    register = point.register
    if register is None:
        return None
    if isinstance(register, dict):
        if "json_path" in register:
            return "json_path", register.get("json_path")
        return "modbus", register.get("function", "input"), register.get("address")
    if isinstance(register, JsonPathConfig):
        return "json_path", register.json_path
    return "modbus", register.function, register.address


def _preserve_point_identity(
    original_points: list[MeasurementPoint],
    point_inputs: list[PointInput],
) -> list[PointInput]:
    """Reuse IDs for replaced points so their readings are not cascade-deleted."""
    retained_ids = {point.id for point in point_inputs if point.id is not None}
    remaining_points = [point for point in original_points if point.id not in retained_ids]
    remaining_inputs = [point for point in point_inputs if point.id is None]
    replacements: dict[int, int] = {}

    def match_unique(key_function) -> None:
        nonlocal remaining_points, remaining_inputs
        for point_input in list(remaining_inputs):
            key = key_function(point_input)
            if key is None:
                continue
            candidates = [
                point for point in remaining_points
                if key_function(point) == key
            ]
            if len(candidates) != 1:
                continue
            replacements[id(point_input)] = candidates[0].id
            remaining_points.remove(candidates[0])
            remaining_inputs.remove(point_input)

    match_unique(_point_name_key)
    match_unique(_point_register_key)

    # Manual points have no register identity. If a profile correction renames
    # the only point, the unit can preserve its history without guessing at a
    # different Modbus register.
    if len(remaining_points) == 1 and len(remaining_inputs) == 1:
        old_point = remaining_points[0]
        new_point = remaining_inputs[0]
        old_unit = (old_point.unit or "").strip().casefold()
        new_unit = (new_point.unit or "").strip().casefold()
        if (
            old_point.register is None
            and new_point.register is None
            and old_unit
            and old_unit == new_unit
        ):
            replacements[id(new_point)] = old_point.id

    return [
        point.model_copy(update={"id": replacements[id(point)]})
        if point.id is None and id(point) in replacements else point
        for point in point_inputs
    ]


def _sync_meter_points(db: Session, device: Device, point_inputs: list[PointInput] | None) -> None:
    if point_inputs is None:
        return
    for index, point_data in enumerate(point_inputs, start=1):
        if device.reading_mode == "modbus" and not isinstance(point_data.register, RegisterConfig):
            raise HTTPException(status_code=400, detail=f"Messpunkt {index}: Modbus-Register ist erforderlich")
        if device.reading_mode == "web_api" and not isinstance(point_data.register, JsonPathConfig):
            raise HTTPException(status_code=400, detail=f"Messpunkt {index}: JSON-Pfad ist erforderlich")
        if device.reading_mode == "manual" and point_data.register is not None:
            raise HTTPException(status_code=400, detail="Manuelle Messpunkte dürfen kein Modbus-Register enthalten")
    original_points = list(device.points)
    point_inputs = _preserve_point_identity(original_points, point_inputs)
    saved_ids = set()
    seen_point_ids = set()
    seen_point_names = set()
    for point_data in point_inputs:
        if point_data.id is not None:
            if point_data.id in seen_point_ids:
                raise HTTPException(status_code=400, detail="Messpunkt-IDs müssen eindeutig sein")
            seen_point_ids.add(point_data.id)
        normalized_name = point_data.name.casefold()
        if normalized_name in seen_point_names:
            raise HTTPException(status_code=400, detail="Messpunktnamen müssen innerhalb eines Zählers eindeutig sein")
        seen_point_names.add(normalized_name)
        point = _upsert(db, MeasurementPoint, point_data, "device_id", device.id)
        saved_ids.add(point.id)
    db.flush()
    for point in original_points:
        if point.id not in saved_ids:
            db.delete(point)
    db.flush()


def _replacement_date(item: Device) -> date | None:
    if item.installation_date is None or item.calibration_years is None:
        return None
    year = item.installation_date.year + item.calibration_years
    day = min(item.installation_date.day, monthrange(year, item.installation_date.month)[1])
    return date(year, item.installation_date.month, day)


def _meter_payload(item: Device) -> dict:
    site = item.site
    rental_object = site.rental_object
    renter = rental_object.renter if rental_object else None
    replacement_date = _replacement_date(item)
    return {
        "id": item.id,
        "name": item.name,
        "meter_number": item.meter_number,
        "kind": item.kind,
        "reading_mode": item.reading_mode,
        "tenant_reading_enabled": item.tenant_reading_enabled,
        "interval_minutes": item.interval_minutes,
        "last_polled_at": _utc(item.last_polled_at).isoformat() if item.last_polled_at else None,
        "installation_date": _date_payload(item.installation_date),
        "calibration_years": item.calibration_years,
        "replacement_date": _date_payload(replacement_date),
        "is_expired": replacement_date is not None and replacement_date <= date.today(),
        "decommissioned_at": _utc(item.decommissioned_at).isoformat() if item.decommissioned_at else None,
        "is_decommissioned": item.decommissioned_at is not None,
        "host": item.host,
        "port": item.port,
        "unit_id": item.unit_id,
        "meter_definition": item.meter_definition.key if item.meter_definition else None,
        "rental_object_id": site.rental_object_id,
        "rental_object": rental_object.name if rental_object else None,
        "renter_id": rental_object.renter_id if rental_object else None,
        "renter": f"{renter.first_name} {renter.last_name}" if renter else None,
        "tenant_id": site.tenant_id,
        "site_id": site.id,
        "site": site.name,
        "enabled": item.enabled,
        "comment": item.comment,
        "points": [{
            "id": point.id,
            "name": point.name,
            "register": point.register,
            "unit": point.unit,
            "comment": point.comment,
            "enabled": point.enabled,
        } for point in sorted(item.points, key=lambda point: point.name)],
    }


def _meter_query():
    return select(Device).options(
        joinedload(Device.site).joinedload(Site.rental_object).joinedload(RentalObject.renter),
        joinedload(Device.meter_definition),
        joinedload(Device.points),
    )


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
                        kind=definition.config.kind,
                        config=definition.config.model_dump(),
                    ))
            db.add(AppMetadata(key=marker_key, value="seeded"))
        db.commit()


async def _poll_loop():
    while True:
        try:
            with SessionLocal() as db:
                devices = db.scalars(
                    select(Device).where(Device.reading_mode.in_(["modbus", "web_api"]))
                ).all()
                now = datetime.now(timezone.utc)
                due_devices = [
                    (device.id, device.reading_mode) for device in devices
                    if device.last_polled_at is None
                    or now >= _utc(device.last_polled_at) + timedelta(minutes=device.interval_minutes)
                ]
            for device_id, reading_mode in due_devices:
                if reading_mode == "web_api":
                    await asyncio.to_thread(poll_web_api_device, device_id, SessionLocal)
                else:
                    await asyncio.to_thread(poll_device, device_id, SessionLocal)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Fehler in der Polling-Schleife")
            write_log(
                SessionLocal, "error", f"Fehler in der Polling-Schleife: {exc}", "modbus",
            )
        await asyncio.sleep(10)


async def _automation_loop():
    while True:
        try:
            await asyncio.to_thread(run_automations)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Fehler in der Automatisierungs-Schleife")
            write_log(SessionLocal, "error", f"Fehler in der Automatisierungs-Schleife: {exc}", "automation")
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize_database()
    _seed_meter_definitions()
    task = asyncio.create_task(_poll_loop())
    automation_task = asyncio.create_task(_automation_loop())
    yield
    task.cancel()
    automation_task.cancel()
    for pending_task in (task, automation_task):
        try:
            await pending_task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="VerbrauchsWerk API", version=APP_VERSION, lifespan=lifespan)
update_jobs = UpdateJobManager()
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


def _visible_log_query(query, exclude_modbus_no_response: bool):
    if exclude_modbus_no_response:
        return query.where(~LogEntry.message.contains(MODBUS_NO_RESPONSE_MESSAGE, autoescape=True))
    return query


@app.get("/api/logs/unread-count")
def unread_log_count(
    since: datetime = Query(...),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    query = select(func.count(LogEntry.id)).where(
        LogEntry.category == "data_source",
        LogEntry.level == "error",
        LogEntry.timestamp > _db_datetime(since, db),
    )
    query = _visible_log_query(query, modbus_no_response_excluded(db))
    return {"count": db.scalar(query) or 0}


@app.get("/api/logs")
def list_logs(
    category: str | None = Query(default=None),
    level: str | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=1000),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if category is not None and category not in LOG_CATEGORIES:
        raise HTTPException(status_code=400, detail="Unbekannte Log-Kategorie")
    if level is not None and level not in LOG_LEVELS:
        raise HTTPException(status_code=400, detail="Unbekannte Log-Stufe")
    query = select(LogEntry).order_by(LogEntry.timestamp.desc(), LogEntry.id.desc())
    if category is not None:
        query = query.where(LogEntry.category == category)
    if level is not None:
        query = query.where(LogEntry.level == level)
    exclude_modbus_no_response = modbus_no_response_excluded(db)
    query = _visible_log_query(query, exclude_modbus_no_response)
    entries = db.scalars(query.limit(limit)).all()
    counts = {}
    for name in LOG_CATEGORIES:
        count_query = select(func.count(LogEntry.id)).where(LogEntry.category == name)
        count_query = _visible_log_query(count_query, exclude_modbus_no_response)
        counts[name] = db.scalar(count_query) or 0
    return {
        "entries": [{
            "id": item.id,
            "timestamp": _utc(item.timestamp).isoformat(),
            "category": item.category,
            "level": item.level,
            "source": item.source,
            "message": item.message,
            "device_id": item.device_id,
            "device_name": item.device_name,
        } for item in entries],
        "counts": counts,
    }


@app.get("/api/logs/messages")
def list_log_messages(
    category: str | None = Query(default=None),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if category is not None and category not in LOG_CATEGORIES:
        raise HTTPException(status_code=400, detail="Unbekannte Log-Kategorie")
    query = select(LogEntry.message).distinct().order_by(LogEntry.message)
    if category is not None:
        query = query.where(LogEntry.category == category)
    query = _visible_log_query(query, modbus_no_response_excluded(db))
    return {"messages": db.scalars(query).all()}


@app.delete("/api/logs")
def delete_logs(
    message: str = Query(..., min_length=1),
    category: str | None = Query(default=None),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if category is not None and category not in LOG_CATEGORIES:
        raise HTTPException(status_code=400, detail="Unbekannte Log-Kategorie")
    query = delete(LogEntry).where(LogEntry.message.contains(message, autoescape=True))
    if category is not None:
        query = query.where(LogEntry.category == category)
    result = db.execute(query)
    db.commit()
    return {"status": "ok", "deleted": max(result.rowcount or 0, 0)}


@app.post("/api/auth/login")
def login(data: LoginInput, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == data.username))
    now = utc_now()
    if user is not None and user.permanently_locked:
        _log_event(db, "user", f"Loginversuch für dauerhaft gesperrten Benutzer {user.username}", level="error", source="auth")
        db.commit()
        raise HTTPException(status_code=403, detail="Benutzer ist dauerhaft gesperrt. Bitte den Administrator kontaktieren.")
    if user is not None and user.is_active and user_is_locked(user, now):
        _log_event(db, "user", f"Loginversuch für temporär gesperrten Benutzer {user.username}", level="error", source="auth")
        db.commit()
        raise HTTPException(status_code=423, detail="Benutzer ist für 5 Minuten gesperrt. Bitte später erneut versuchen.")

    password_valid = (
        user is not None
        and user.is_active
        and verify_password(data.password, user.password_hash)
    )
    if user is None or not user.is_active or not password_valid:
        lock_note = ""
        if user is not None and user.is_active:
            user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
            if user.failed_login_attempts >= 3:
                user.failed_login_attempts = 0
                if user.temporary_lock_count:
                    user.permanently_locked = True
                    user.locked_until = None
                    lock_note = "; Benutzer wurde dauerhaft gesperrt"
                else:
                    user.temporary_lock_count = 1
                    user.locked_until = now + timedelta(minutes=5)
                    lock_note = "; Benutzer wurde für 5 Minuten gesperrt"
        _log_event(db, "user", f"Login fehlgeschlagen für {data.username}{lock_note}", level="error", source="auth")
        db.commit()
        if user is not None and user.permanently_locked:
            raise HTTPException(status_code=403, detail="Benutzer ist dauerhaft gesperrt. Bitte den Administrator kontaktieren.")
        if user is not None and user_is_locked(user, now):
            raise HTTPException(status_code=423, detail="Benutzer ist für 5 Minuten gesperrt. Bitte später erneut versuchen.")
        raise HTTPException(status_code=401, detail="Benutzername oder Passwort ist falsch")

    user.failed_login_attempts = 0
    user.temporary_lock_count = 0
    user.locked_until = None
    _log_event(db, "user", f"Login erfolgreich für {user.username}", source="auth")
    db.commit()
    return {
        "access_token": create_access_token(user, expire_minutes=get_token_expire_minutes(db)),
        "token_type": "bearer",
        "user": _auth_user_payload(user),
    }


@app.get("/api/auth/status")
def auth_status(db: Session = Depends(get_db)):
    return {"setup_required": db.scalar(select(User.id).limit(1)) is None}


@app.post("/api/auth/setup-admin", status_code=201)
def setup_admin(data: AdminSetupInput, db: Session = Depends(get_db)):
    with _admin_write_transaction(db):
        if db.scalar(select(User.id).limit(1)) is not None:
            raise HTTPException(
                status_code=409,
                detail="Die Ersteinrichtung ist nur mit einer leeren Datenbank möglich",
            )
        user = User(
            username=data.username,
            password_hash=hash_password(data.password),
            role="admin",
            is_active=True,
            renter_id=None,
        )
        db.add(user)
        _log_event(db, "user", f"Administrator {user.username} angelegt", source="auth")
        db.commit()
        db.refresh(user)
    return {
        "access_token": create_access_token(user, expire_minutes=get_token_expire_minutes(db)),
        "token_type": "bearer",
        "user": _auth_user_payload(user),
    }


@app.get("/api/auth/me")
def me(user: User = Depends(get_current_user)):
    return _auth_user_payload(user)


@app.post("/api/auth/password")
def change_password(
    data: PasswordChangeInput,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(data.current_password, user.password_hash):
        _log_event(db, "user", f"Passwortwechsel fehlgeschlagen für {user.username}", level="error", source="auth")
        db.commit()
        raise HTTPException(status_code=400, detail="Das aktuelle Passwort ist falsch")
    user.password_hash = hash_password(data.new_password)
    _log_event(db, "user", f"Passwort für {user.username} geändert", source="auth")
    db.commit()
    return {"status": "ok"}


@app.get("/api/account")
def account(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    objects = []
    meters = []
    if user.renter_id is not None:
        objects = db.scalars(
            select(RentalObject)
            .options(joinedload(RentalObject.building))
            .where(RentalObject.renter_id == user.renter_id)
            .order_by(RentalObject.name)
        ).all()
        object_ids = [item.id for item in objects]
        if object_ids:
            meters = db.scalars(
                select(Device)
                .options(joinedload(Device.site).joinedload(Site.rental_object))
                .where(Device.site.has(Site.rental_object_id.in_(object_ids)))
                .order_by(Device.name)
            ).all()
    return {
        "user": _auth_user_payload(user),
        "rental_objects": [{
            "id": item.id,
            "name": item.name,
            "building_name": item.building.name if item.building else None,
            "building_address": _building_address(item.building) or None,
            "floor": item.floor,
            "level": item.level,
        } for item in objects],
        "meters": [{
            "id": item.id,
            "name": item.name,
            "meter_number": item.meter_number,
            "kind": item.kind,
            "rental_object": item.site.rental_object.name if item.site.rental_object else None,
            "site": item.site.name,
            "is_decommissioned": item.decommissioned_at is not None,
        } for item in meters],
    }


@app.get("/api/tenants")
def list_tenants(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    query = select(Tenant).order_by(Tenant.name)
    return [
        {"id": t.id, "name": t.name, "kind": "tenant"}
        for t in db.scalars(query)
        if not t.name.startswith(INTERNAL_TENANT_PREFIX)
    ]


def _building_payload(item: Building) -> dict:
    heated_areas = [
        rental_object.heated_area_sqm
        for rental_object in item.rental_objects
        if rental_object.heated_area_sqm is not None
    ]
    return {
        "id": item.id,
        "name": item.name,
        "location": item.location,
        "postal_code": item.postal_code,
        "street": item.street,
        "comment": item.comment,
        "unit_count": len(item.rental_objects),
        "heated_area_sqm": sum(heated_areas) if heated_areas else None,
    }


@app.get("/api/buildings")
def list_buildings(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    query = select(Building).options(joinedload(Building.rental_objects)).order_by(Building.name)
    return [_building_payload(item) for item in db.scalars(query).unique()]


@app.post("/api/buildings", status_code=201)
def create_building(
    data: BuildingInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = Building(**data.model_dump())
    db.add(item)
    _log_event(db, "meter", f"Gebäude {item.name} angelegt", source="mietobjekte")
    db.commit()
    db.refresh(item)
    return _building_payload(item)


@app.put("/api/buildings/{building_id}")
def update_building(
    building_id: int,
    data: BuildingInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = db.get(Building, building_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Gebäude nicht gefunden")
    for key, value in data.model_dump().items():
        setattr(item, key, value)
    _log_event(db, "meter", f"Gebäude {item.name} aktualisiert", source="mietobjekte")
    db.commit()
    db.refresh(item)
    return _building_payload(item)


@app.delete("/api/buildings/{building_id}", status_code=204)
def delete_building(
    building_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = db.get(Building, building_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Gebäude nicht gefunden")
    db.delete(item)
    db.commit()


@app.get("/api/rental-objects")
def list_rental_objects(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    query = (
        select(RentalObject)
        .outerjoin(Renter)
        .options(joinedload(RentalObject.renter), joinedload(RentalObject.building))
        .order_by(RentalObject.name)
    )
    if user.role != "admin":
        query = query.where(_rental_object_scope(user))
    return [_rental_object_payload(item) for item in db.scalars(query)]


@app.post("/api/rental-objects", status_code=201)
def create_rental_object(
    data: RentalObjectCreateInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if data.renter_id is not None and db.get(Renter, data.renter_id) is None:
        raise HTTPException(status_code=404, detail="Mieter nicht gefunden")
    if data.building_id is not None and db.get(Building, data.building_id) is None:
        raise HTTPException(status_code=404, detail="Gebäude nicht gefunden")
    _ensure_internal_tenant(db)
    item = RentalObject(**data.model_dump(exclude={"meter_ids"}))
    db.add(item)
    db.flush()
    if data.meter_ids is not None:
        _assign_meters(db, item.id, data.meter_ids)
    _log_event(db, "meter", f"Mietobjekt {item.name} angelegt", source="mietobjekte")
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
    if data.renter_id is not None and db.get(Renter, data.renter_id) is None:
        raise HTTPException(status_code=404, detail="Mieter nicht gefunden")
    if data.building_id is not None and db.get(Building, data.building_id) is None:
        raise HTTPException(status_code=404, detail="Gebäude nicht gefunden")
    for key, value in data.model_dump(exclude={"meter_ids"}).items():
        setattr(item, key, value)
    if data.meter_ids is not None:
        _assign_meters(db, item.id, data.meter_ids)
    renter = db.get(Renter, item.renter_id) if item.renter_id is not None else None
    renter_label = f"{renter.first_name} {renter.last_name}" if renter else "kein Mieter"
    _log_event(db, "meter", f"Mietobjekt {item.name} aktualisiert (Mieter: {renter_label})", source="mietobjekte")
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
    # Zähler und ihre Messwerte gehören nicht zum Mietobjekt und bleiben erhalten.
    _assign_meters(db, item.id, [])
    _log_event(db, "meter", f"Mietobjekt {item.name} gelöscht", source="mietobjekte")
    db.delete(item)
    db.commit()


def _rental_object_payload(item: RentalObject) -> dict:
    building = item.building
    building_address = _building_address(building)
    return {
        "id": item.id,
        "name": item.name,
        "unit_type": item.unit_type,
        "building_id": item.building_id,
        "building_name": building.name if building else None,
        "building_address": building_address or None,
        "floor": item.floor,
        "level": item.level,
        "heated_area_sqm": item.heated_area_sqm,
        "heating_type": item.heating_type,
        "renter_id": item.renter_id,
        "renter": f"{item.renter.first_name} {item.renter.last_name}" if item.renter else None,
        "meter_ids": [device.id for site in item.sites for device in site.devices],
    }


def _date_payload(value: date | None) -> str | None:
    return value.isoformat() if value else None


def _renter_is_former(item: Renter) -> bool:
    return item.move_out_date is not None and item.move_out_date <= date.today()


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
        "move_in_date": _date_payload(item.move_in_date),
        "move_out_date": _date_payload(item.move_out_date),
        "is_former": _renter_is_former(item),
        "user_id": item.user_id,
        "username": item.user.username if item.user else "",
    }


@app.get("/api/renters")
def list_renters(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [_renter_payload(item) for item in db.scalars(
        select(Renter).options(joinedload(Renter.user)).order_by(Renter.last_name, Renter.first_name)
    )]


@app.get("/api/consumption/renters")
def list_consumption_renters(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Renter).options(joinedload(Renter.rental_objects))
    if user.role != "admin":
        if user.renter_id is None:
            query = query.where(false())
        else:
            query = query.where(Renter.id == user.renter_id)
    return [{
        "id": item.id,
        "name": f"{item.first_name} {item.last_name}",
        "move_in_date": _date_payload(item.move_in_date),
        "move_out_date": _date_payload(item.move_out_date),
        "is_former": _renter_is_former(item),
        "rental_object_ids": [rental_object.id for rental_object in item.rental_objects],
    } for item in db.scalars(query.order_by(Renter.last_name, Renter.first_name)).unique()]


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
    db.flush()
    user.renter_id = item.id
    _log_event(db, "user", f"Benutzer {data.username} für Mieter {item.first_name} {item.last_name} angelegt", source="renters")
    _log_event(db, "meter", f"Mieter {item.first_name} {item.last_name} angelegt", source="renters")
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
    move_in = data.move_in_date if "move_in_date" in data.model_fields_set else item.move_in_date
    move_out = data.move_out_date if "move_out_date" in data.model_fields_set else item.move_out_date
    if move_in and move_out and move_out < move_in:
        raise HTTPException(status_code=400, detail="Das Auszugsdatum darf nicht vor dem Einzugsdatum liegen")
    if data.username:
        username_owner = db.scalar(select(User).where(User.username == data.username))
        if username_owner is not None and username_owner.id != item.user_id:
            raise HTTPException(status_code=409, detail="Benutzername ist bereits vergeben")
    if item.user is not None:
        if data.username:
            item.user.username = data.username
        item.user.renter_id = item.id
        if data.password:
            item.user.password_hash = hash_password(data.password)
    elif data.username:
        if not data.password:
            raise HTTPException(status_code=400, detail="Für einen neuen primären Lesezugang ist ein Passwort erforderlich")
        user = User(username=data.username, password_hash=hash_password(data.password), role="user")
        db.add(user)
        db.flush()
        item.user_id = user.id
        item.user = user
        user.renter_id = item.id
    elif data.password:
        raise HTTPException(status_code=400, detail="Für ein Passwort wird ein Benutzername benötigt")
    for key, value in data.model_dump(exclude={"username", "password"}).items():
        if key in {"move_in_date", "move_out_date"} and key not in data.model_fields_set:
            continue
        setattr(item, key, value)
    _log_event(db, "meter", f"Mieter {item.first_name} {item.last_name} aktualisiert", source="renters")
    if data.username or data.password:
        _log_event(db, "user", f"Benutzerzugang {item.user.username if item.user else data.username} aktualisiert", source="renters")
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
    additional_users = [
        user for user in db.scalars(select(User).where(User.renter_id == item.id)).all()
        if user.id != item.user_id
    ]
    if additional_users:
        raise HTTPException(status_code=409, detail="Mieter kann erst gelöscht werden, wenn weitere Benutzer entfernt oder neu zugeordnet sind")
    _log_event(db, "meter", f"Mieter {item.first_name} {item.last_name} gelöscht", source="renters")
    if item.user is not None:
        _log_event(db, "user", f"Benutzer {item.user.username} gelöscht", source="renters")
    db.delete(item)
    if item.user is not None:
        db.delete(item.user)
    db.commit()


def _meter_definition_payload(item: MeterDefinition) -> dict:
    return {
        "key": item.key,
        "name": item.name,
        "manufacturer": item.manufacturer,
        "model": item.model,
        "kind": item.kind,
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
    item.kind = entry.config.kind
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


@app.get("/api/meters")
def list_meters(
    rental_object_id: int | None = None,
    renter_id: int | None = None,
    tenant_id: int | None = None,
    include_decommissioned: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = (
        _meter_query()
        .join(Site, Device.site_id == Site.id)
        .outerjoin(RentalObject, Site.rental_object_id == RentalObject.id)
        .outerjoin(Renter, RentalObject.renter_id == Renter.id)
    )
    if user.role != "admin":
        query = query.where(_rental_object_scope(user))
    if user.role != "admin" or not include_decommissioned:
        query = query.where(Device.decommissioned_at.is_(None))
    if rental_object_id is not None:
        query = query.where(Site.rental_object_id == rental_object_id)
    if renter_id is not None:
        query = query.where(RentalObject.renter_id == renter_id)
    if tenant_id is not None:
        query = query.where(Site.tenant_id == tenant_id)
    return [
        _meter_payload(item)
        for item in db.scalars(query.order_by(Device.name)).unique().all()
    ]


@app.post("/api/meters/test-connection")
def test_meter_connection(
    data: MeterInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    device = Device(
        name=data.name,
        reading_mode=data.reading_mode,
        host=data.host.strip(),
        port=data.port,
        unit_id=data.unit_id,
    )
    point_inputs = data.points if data.points is not None else _profile_points(db, data.meter_definition)
    points = [
        MeasurementPoint(
            name=point.name,
            unit=point.unit,
            register=point.register.model_dump() if point.register else None,
            enabled=point.enabled,
        )
        for point in point_inputs
    ]
    source = "web_api" if data.reading_mode == "web_api" else "modbus"
    try:
        results = read_web_api_values(device, points) if data.reading_mode == "web_api" else read_device_values(device, points)
    except ValueError as exc:
        _log_event(db, "data_source", f"Verbindungstest für {data.name} fehlgeschlagen: {exc}", level="error", source=source, device=device)
        db.commit()
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        _log_event(db, "data_source", f"Verbindungstest für {data.name} fehlgeschlagen: {exc}", level="error", source=source, device=device)
        db.commit()
        raise HTTPException(status_code=502, detail=str(exc))
    for result in results:
        if result.get("error"):
            _log_event(
                db,
                "data_source",
                f"Messpunkt {result['point']} beim Verbindungstest für {data.name}: {result['error']}",
                level="error",
                source="modbus",
                device=device,
            )
    db.commit()
    return {"results": results}


@app.post("/api/meters", status_code=201)
def create_meter(
    data: MeterInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if data.rental_object_id is not None:
        site = _site_for_rental_object(db, data.rental_object_id)
    else:
        site = _unassigned_site(db)
    item = Device(
        site=site,
        name=data.name,
        meter_number=data.meter_number.strip(),
        kind=data.kind,
        reading_mode=data.reading_mode,
        tenant_reading_enabled=data.tenant_reading_enabled,
        interval_minutes=data.interval_minutes,
        installation_date=data.installation_date,
        calibration_years=data.calibration_years,
        host=data.host.strip(),
        port=data.port,
        unit_id=data.unit_id,
        enabled=data.enabled,
        comment=data.comment,
    )
    db.add(item)
    db.flush()
    _set_meter_definition(db, item, data.meter_definition)
    point_inputs = data.points
    if point_inputs is None and item.meter_definition_id is not None:
        point_inputs = _profile_points(db, data.meter_definition)
    _sync_meter_points(db, item, point_inputs)
    _log_event(db, "meter", f"Zähler {item.name} (Nr. {item.meter_number}) angelegt", source="zaehler", device=item)
    db.commit()
    db.refresh(item)
    return _meter_payload(item)


@app.put("/api/meters/{meter_id}")
def update_meter(
    meter_id: int,
    data: MeterInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = db.get(Device, meter_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Zähler nicht gefunden")
    for key in (
        "name", "meter_number", "kind", "host", "port", "unit_id", "enabled", "comment",
        "reading_mode", "tenant_reading_enabled", "interval_minutes", "installation_date", "calibration_years",
    ):
        setattr(item, key, getattr(data, key))
    item.meter_number = data.meter_number.strip()
    item.host = data.host.strip()
    _set_meter_definition(db, item, data.meter_definition)
    if item.reading_mode == "manual":
        for point in item.points:
            point.register = None
    elif data.points is None and any(point.register is None for point in item.points):
        raise HTTPException(status_code=400, detail="Für Modbus-Zähler müssen alle Messpunkte Register haben")
    if "rental_object_id" in data.model_fields_set:
        if data.rental_object_id is not None:
            if item.site.rental_object_id != data.rental_object_id:
                item.site = _site_for_rental_object(db, data.rental_object_id)
        elif item.site.rental_object_id is not None:
            item.site = _unassigned_site(db)
    point_inputs = data.points
    if point_inputs is None and not item.points and item.meter_definition_id is not None:
        point_inputs = _profile_points(db, data.meter_definition)
    _sync_meter_points(db, item, point_inputs)
    assignment_note = "; Mietobjektzuordnung geändert" if "rental_object_id" in data.model_fields_set else ""
    _log_event(db, "meter", f"Zähler {item.name} aktualisiert{assignment_note}", source="zaehler", device=item)
    db.commit()
    db.refresh(item)
    return _meter_payload(item)


@app.patch("/api/meters/{meter_id}/status")
def update_meter_status(
    meter_id: int,
    data: MeterStatusInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = db.get(Device, meter_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Zähler nicht gefunden")
    item.decommissioned_at = utc_now() if data.decommissioned else None
    status_text = "als ausgebaut markiert" if data.decommissioned else "wieder aktiviert"
    _log_event(db, "meter", f"Zähler {item.name} {status_text}", source="zaehler", device=item)
    db.commit()
    db.refresh(item)
    return _meter_payload(item)


def _reading_result(device: Device, point: MeasurementPoint, reading: Reading) -> dict:
    return {
        "id": reading.id,
        "device_id": device.id,
        "point_id": point.id,
        "timestamp": _utc(reading.timestamp).isoformat(),
        "value": reading.value,
        "unit": point.unit,
        "comment": reading.comment,
    }


@app.post("/api/meters/{meter_id}/readings", status_code=201)
def create_manual_reading(
    meter_id: int,
    data: ManualReadingInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = db.get(Device, meter_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Zähler nicht gefunden")
    point = db.get(MeasurementPoint, data.point_id)
    if point is None or point.device_id != item.id:
        raise HTTPException(status_code=404, detail="Messpunkt nicht gefunden")
    reading = Reading(
        point_id=point.id,
        timestamp=_db_datetime(data.timestamp, db),
        value=data.value,
        comment=data.comment,
    )
    db.add(reading)
    db.commit()
    db.refresh(reading)
    return _reading_result(item, point, reading)


def _latest_readings_by_point(db: Session, point_ids: list[int]) -> dict[int, Reading]:
    if not point_ids:
        return {}
    ranked_readings = (
        select(
            Reading.id.label("id"),
            func.row_number().over(
                partition_by=Reading.point_id,
                order_by=(Reading.timestamp.desc(), Reading.id.desc()),
            ).label("position"),
        )
        .where(Reading.point_id.in_(point_ids))
        .subquery()
    )
    readings = db.scalars(
        select(Reading)
        .join(ranked_readings, ranked_readings.c.id == Reading.id)
        .where(ranked_readings.c.position == 1)
    ).all()
    return {reading.point_id: reading for reading in readings}


def _tenant_meter_query(user: User):
    query = (
        select(Device)
        .join(Site, Device.site_id == Site.id)
        .join(RentalObject, Site.rental_object_id == RentalObject.id)
        .options(
            joinedload(Device.site).joinedload(Site.rental_object),
            joinedload(Device.points),
        )
        .where(
            Device.tenant_reading_enabled.is_(True),
            Device.enabled.is_(True),
            Device.decommissioned_at.is_(None),
        )
    )
    if user.renter_id is None:
        return query.where(false())
    return query.where(RentalObject.renter_id == user.renter_id)


def _tenant_meter_payload(item: Device, latest_readings: dict[int, Reading] | None = None) -> dict:
    rental_object = item.site.rental_object
    points = []
    for point in sorted(item.points, key=lambda point: point.name):
        if not point.enabled:
            continue
        point_payload = {
            "id": point.id,
            "name": point.name,
            "unit": point.unit,
        }
        if latest_readings is not None:
            reading = latest_readings.get(point.id)
            point_payload["last_reading"] = {
                "timestamp": _utc(reading.timestamp).isoformat(),
                "value": reading.value,
            } if reading else None
        points.append(point_payload)
    return {
        "id": item.id,
        "name": item.name,
        "meter_number": item.meter_number,
        "kind": item.kind,
        "rental_object": rental_object.name if rental_object else None,
        "site": item.site.name,
        "points": points,
    }


@app.get("/api/tenant/meters")
def list_tenant_reading_meters(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.renter_id is None:
        return []
    items = db.scalars(_tenant_meter_query(user).order_by(Device.name)).unique().all()
    return [_tenant_meter_payload(item) for item in items]


@app.get("/api/tenant/meters/{meter_id}")
def get_tenant_reading_meter(
    meter_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = db.scalars(
        _tenant_meter_query(user).where(Device.id == meter_id)
    ).unique().first()
    if item is None:
        raise HTTPException(status_code=404, detail="Zähler nicht gefunden")
    point_ids = [point.id for point in item.points if point.enabled]
    return _tenant_meter_payload(item, _latest_readings_by_point(db, point_ids))


@app.post("/api/tenant/meters/{meter_id}/readings", status_code=201)
def create_tenant_reading(
    meter_id: int,
    data: ManualReadingInput,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.renter_id is None:
        raise HTTPException(status_code=403, detail="Kein Mieterzugang zugeordnet")
    item = db.get(Device, meter_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Zähler nicht gefunden")
    rental_object = item.site.rental_object
    if (
        not item.tenant_reading_enabled
        or not item.enabled
        or item.decommissioned_at is not None
        or rental_object is None
        or rental_object.renter_id != user.renter_id
    ):
        raise HTTPException(status_code=403, detail="Dieser Zähler ist für die Mieterablesung nicht freigegeben")
    point = db.get(MeasurementPoint, data.point_id)
    if point is None or point.device_id != item.id or not point.enabled:
        raise HTTPException(status_code=404, detail="Messpunkt nicht gefunden")
    reading = Reading(
        point_id=point.id,
        timestamp=_db_datetime(data.timestamp, db),
        value=data.value,
        comment="Mieterablesung",
    )
    db.add(reading)
    _log_event(
        db, "meter",
        f"Mieterablesung für {item.name} (Nr. {item.meter_number}) erfasst",
        source="tenant_reading", device=item,
    )
    db.commit()
    db.refresh(reading)
    return _reading_result(item, point, reading)


@app.put("/api/readings/{reading_id}")
def update_reading(
    reading_id: int,
    data: ReadingUpdateInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    reading = db.get(Reading, reading_id)
    if reading is None:
        raise HTTPException(status_code=404, detail="Messwert nicht gefunden")
    point = db.get(MeasurementPoint, reading.point_id)
    if point is None:
        raise HTTPException(status_code=404, detail="Messpunkt nicht gefunden")
    reading.timestamp = _db_datetime(data.timestamp, db)
    reading.value = data.value
    reading.comment = data.comment
    db.commit()
    db.refresh(reading)
    device = db.get(Device, point.device_id)
    return _reading_result(device, point, reading)


@app.delete("/api/readings/{reading_id}", status_code=204)
def delete_reading(
    reading_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    reading = db.get(Reading, reading_id)
    if reading is None:
        raise HTTPException(status_code=404, detail="Messwert nicht gefunden")
    db.delete(reading)
    db.commit()


@app.delete("/api/meters/{meter_id}", status_code=204)
def delete_meter(
    meter_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = db.get(Device, meter_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Zähler nicht gefunden")
    _log_event(db, "meter", f"Zähler {item.name} (Nr. {item.meter_number}) gelöscht", source="zaehler", device=item)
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


def _user_payload(item: User, db: Session) -> dict:
    renter = db.get(Renter, item.renter_id) if item.renter_id is not None else None
    if renter is None:
        renter = db.scalar(select(Renter).where(Renter.user_id == item.id))
    return {
        "id": item.id,
        "username": item.username,
        "role": item.role,
        "is_admin": item.role == "admin",
        "is_active": item.is_active,
        "is_locked": user_is_locked(item),
        "locked_until": _utc(item.locked_until).isoformat() if item.locked_until else None,
        "permanently_locked": item.permanently_locked,
        "renter_id": renter.id if renter else None,
        "renter": f"{renter.first_name} {renter.last_name}" if renter else None,
    }


@contextmanager
def _admin_write_transaction(db: Session):
    if db.bind.dialect.name != "sqlite":
        yield db
        return
    # Die Authentifizierung hat bereits eine Lese-Transaktion geöffnet.
    # Sie muss beendet werden, bevor SQLite den Schreiblock anfordert.
    db.rollback()
    try:
        connection = db.connection()
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        yield db
    except Exception:
        db.rollback()
        raise


def _admin_count(db: Session, active_only: bool = False, exclude_id: int | None = None) -> int:
    query = select(User).where(User.role == "admin").order_by(User.id).with_for_update()
    if active_only:
        query = query.where(User.is_active.is_(True))
    if exclude_id is not None:
        query = query.where(User.id != exclude_id)
    return len(db.scalars(query).all())


def _lock_admin_rows(db: Session) -> None:
    # In fester Reihenfolge sperren, bevor die Zielzeile gelesen wird.
    db.scalars(
        select(User).where(User.role == "admin").order_by(User.id).with_for_update()
    ).all()


def _ensure_admin_change_allowed(
    db: Session,
    item: User,
    *,
    deleting: bool = False,
    role: str | None = None,
    active: bool | None = None,
) -> None:
    if item.role != "admin":
        return
    if deleting:
        if _admin_count(db) <= 1 or (
            item.is_active and _admin_count(db, active_only=True, exclude_id=item.id) == 0
        ):
            raise HTTPException(status_code=409, detail="Der letzte Admin kann nicht gelöscht werden")
        return
    remains_active_admin = role == "admin" and active
    if item.is_active and not remains_active_admin and _admin_count(
        db, active_only=True, exclude_id=item.id
    ) == 0:
        raise HTTPException(status_code=409, detail="Der letzte aktive Admin kann nicht deaktiviert oder herabgestuft werden")


@app.get("/api/users")
def list_users(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [
        _user_payload(user, db)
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
    if not data.is_admin and db.get(Renter, data.renter_id) is None:
        raise HTTPException(status_code=404, detail="Mieter nicht gefunden")
    user = User(
        username=data.username,
        password_hash=hash_password(data.password),
        role="admin" if data.is_admin else "user",
        is_active=data.is_active,
        renter_id=None if data.is_admin else data.renter_id,
    )
    db.add(user)
    _log_event(db, "user", f"Benutzer {user.username} angelegt", source="users")
    db.commit()
    db.refresh(user)
    return _user_payload(user, db)


@app.put("/api/users/{user_id}")
def update_user(
    user_id: int,
    data: UserUpdateInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    with _admin_write_transaction(db) as db:
        _lock_admin_rows(db)
        item = db.scalar(select(User).where(User.id == user_id))
        if item is None:
            raise HTTPException(status_code=404, detail="Benutzer nicht gefunden")
        username_owner = db.scalar(select(User).where(User.username == data.username))
        if username_owner is not None and username_owner.id != item.id:
            raise HTTPException(status_code=409, detail="Benutzername ist bereits vergeben")
        if not data.is_admin and db.get(Renter, data.renter_id) is None:
            raise HTTPException(status_code=404, detail="Mieter nicht gefunden")
        primary_renter = db.scalar(select(Renter).where(Renter.user_id == item.id))
        if data.is_admin and item.role != "admin" and primary_renter is not None:
            raise HTTPException(status_code=409, detail="Ein primärer Mieterzugang kann nicht zum Admin werden")
        if primary_renter is not None and not data.is_admin and data.renter_id != primary_renter.id:
            raise HTTPException(status_code=409, detail="Die primäre Mieterzuordnung kann nur über die Mieterverwaltung geändert werden")
        _ensure_admin_change_allowed(
            db, item, role="admin" if data.is_admin else "user", active=data.is_active
        )
        item.username = data.username
        item.role = "admin" if data.is_admin else "user"
        item.is_active = data.is_active
        item.renter_id = None if data.is_admin else data.renter_id
        if data.password:
            item.password_hash = hash_password(data.password)
        password_note = "; Passwort geändert" if data.password else ""
        _log_event(db, "user", f"Benutzer {item.username} aktualisiert{password_note}", source="users")
        db.commit()
        db.refresh(item)
        return _user_payload(item, db)


@app.post("/api/users/{user_id}/unlock")
def unlock_user(
    user_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    with _admin_write_transaction(db) as db:
        _lock_admin_rows(db)
        item = db.scalar(select(User).where(User.id == user_id))
        if item is None:
            raise HTTPException(status_code=404, detail="Benutzer nicht gefunden")
        item.is_active = True
        item.failed_login_attempts = 0
        item.temporary_lock_count = 0
        item.locked_until = None
        item.permanently_locked = False
        _log_event(db, "user", f"Benutzer {item.username} durch Administrator freigeschaltet", source="users")
        db.commit()
        db.refresh(item)
        return _user_payload(item, db)


@app.delete("/api/users/{user_id}", status_code=204)
def delete_user(
    user_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    with _admin_write_transaction(db) as db:
        _lock_admin_rows(db)
        item = db.scalar(select(User).where(User.id == user_id))
        if item is None:
            raise HTTPException(status_code=404, detail="Benutzer nicht gefunden")
        _ensure_admin_change_allowed(db, item, deleting=True)
        primary_renter = db.scalar(select(Renter).where(Renter.user_id == item.id))
        if primary_renter is not None:
            primary_renter.user_id = None
            primary_renter.user = None
            db.flush()
        _log_event(db, "user", f"Benutzer {item.username} gelöscht", source="users")
        db.delete(item)
        db.commit()


def _db_datetime(value: datetime, db: Session) -> datetime:
    if value.tzinfo is None:
        return value
    value = value.astimezone(timezone.utc)
    return value.replace(tzinfo=None) if db.bind.dialect.name == "sqlite" else value


def _readings_query(user: User):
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
        query = query.where(_rental_object_scope(user))
    return query


def _reading_payload(row) -> dict:
    reading, point, device, site, tenant, rental_object, _renter = row
    return {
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
        "device_id": device.id,
        "point_id": point.id,
        "point": point.name,
    }


@app.get("/api/readings/count")
def count_readings(
    tenant_id: int | None = None,
    rental_object_id: int | None = None,
    renter_id: int | None = None,
    device_id: int | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = _readings_query(user).with_only_columns(func.count(Reading.id)).order_by(None)
    if tenant_id is not None:
        query = query.where(Tenant.id == tenant_id)
    if rental_object_id is not None:
        query = query.where(RentalObject.id == rental_object_id)
    if renter_id is not None:
        query = query.where(RentalObject.renter_id == renter_id)
    if device_id is not None:
        query = query.where(Device.id == device_id)
    if since is not None:
        query = query.where(Reading.timestamp >= _db_datetime(since, db))
    if until is not None:
        query = query.where(Reading.timestamp < _db_datetime(until, db))
    return {"count": db.scalar(query) or 0}


@app.get("/api/readings")
def list_readings(
    tenant_id: int | None = None,
    rental_object_id: int | None = None,
    renter_id: int | None = None,
    device_id: int | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
    since: datetime | None = None,
    until: datetime | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = _readings_query(user)
    if tenant_id is not None:
        query = query.where(Tenant.id == tenant_id)
    if rental_object_id is not None:
        query = query.where(RentalObject.id == rental_object_id)
    if renter_id is not None:
        query = query.where(RentalObject.renter_id == renter_id)
    if device_id is not None:
        query = query.where(Device.id == device_id)
    if since is not None:
        query = query.where(Reading.timestamp >= _db_datetime(since, db))
    if until is not None:
        query = query.where(Reading.timestamp < _db_datetime(until, db))
    rows = db.execute(query.order_by(Reading.timestamp.desc()).limit(limit)).all()
    return [_reading_payload(row) for row in rows]


@app.get("/api/meters/{meter_id}/values")
def list_meter_values(
    meter_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = _readings_query(user).where(Device.id == meter_id)
    rows = db.execute(query.order_by(Reading.timestamp.asc())).all()
    return [_reading_payload(row) for row in rows]


def _energy_point_filter():
    return or_(
        func.lower(func.trim(MeasurementPoint.unit)).in_(["kwh", "kvarh"]),
        MeasurementPoint.name.ilike("%energie%"),
        MeasurementPoint.name.ilike("%verbrauch%"),
        MeasurementPoint.name.ilike("%energy%"),
    )


@app.get("/api/consumption/daily")
def daily_consumption(
    days: int = Query(default=30, ge=1, le=366),
    rental_object_id: int | None = None,
    renter_id: int | None = None,
    tenant_id: int | None = None,
    device_id: int | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    today = datetime.now(timezone.utc).date()
    start_day = today - timedelta(days=days - 1)
    start_dt = datetime.combine(start_day, datetime.min.time(), tzinfo=timezone.utc)
    end_dt = datetime.combine(today + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)

    query = _readings_query(user).where(
        Reading.timestamp >= _db_datetime(start_dt, db),
        Reading.timestamp < _db_datetime(end_dt, db),
        _energy_point_filter(),
    )
    if tenant_id is not None:
        query = query.where(Tenant.id == tenant_id)
    if rental_object_id is not None:
        query = query.where(RentalObject.id == rental_object_id)
    if renter_id is not None:
        query = query.where(RentalObject.renter_id == renter_id)
    if device_id is not None:
        query = query.where(Device.id == device_id)
    rows = db.execute(query.order_by(Reading.timestamp.asc())).all()

    grouped = {}
    for reading, point, device, _site, _tenant, _rental_object, _renter in rows:
        group = grouped.setdefault(point.id, {
            "point": point,
            "device": device,
            "by_day": {},
        })
        day_key = _utc(reading.timestamp).date()
        group["by_day"].setdefault(day_key, []).append(reading.value)

    previous_by_point = {}
    if grouped:
        point_ids = list(grouped.keys())
        previous_query = (
            select(Reading.point_id, Reading.timestamp, Reading.value)
            .where(
                Reading.point_id.in_(point_ids),
                Reading.timestamp < _db_datetime(start_dt, db),
            )
            .order_by(Reading.point_id.asc(), Reading.timestamp.desc(), Reading.id.desc())
        )
        for point_id, _ts, value in db.execute(previous_query).all():
            if point_id not in previous_by_point:
                previous_by_point[point_id] = value

    day_list = [start_day + timedelta(days=offset) for offset in range(days)]
    points = []
    for group in sorted(grouped.values(), key=lambda g: (g["device"].name, g["point"].name)):
        point = group["point"]
        device = group["device"]
        previous_value = previous_by_point.get(point.id)
        values = []
        for day in day_list:
            day_readings = group["by_day"].get(day)
            if not day_readings:
                values.append({"date": day.isoformat(), "value": None, "reset": False})
                continue
            last_value = day_readings[-1]
            value = None
            reset = False
            if previous_value is not None:
                value = last_value - previous_value
            elif len(day_readings) > 1:
                value = last_value - day_readings[0]
            if value is not None and value < 0:
                value = last_value
                reset = True
            previous_value = last_value
            values.append({"date": day.isoformat(), "value": value, "reset": reset})
        points.append({
            "point_id": point.id,
            "device_id": device.id,
            "device": device.name,
            "point": point.name,
            "unit": point.unit,
            "values": values,
        })

    return {
        "days": days,
        "start_date": start_day.isoformat(),
        "end_date": today.isoformat(),
        "points": points,
    }


@app.get("/api/consumption/monthly")
def monthly_consumption(
    year: int = Query(..., ge=2000, le=2100),
    rental_object_id: int | None = None,
    renter_id: int | None = None,
    tenant_id: int | None = None,
    device_id: int | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    end = datetime(year + 1, 1, 1, tzinfo=timezone.utc)
    query = _readings_query(user).where(
        Reading.timestamp < _db_datetime(end, db),
        _energy_point_filter(),
    )
    if tenant_id is not None:
        query = query.where(Tenant.id == tenant_id)
    if rental_object_id is not None:
        query = query.where(RentalObject.id == rental_object_id)
    if renter_id is not None:
        query = query.where(RentalObject.renter_id == renter_id)
    if device_id is not None:
        query = query.where(Device.id == device_id)
    rows = db.execute(query.order_by(Reading.timestamp.asc())).all()

    grouped = {}
    for reading, point, device, _site, _tenant, _rental_object, _renter in rows:
        group = grouped.setdefault(point.id, {
            "point": point,
            "device": device,
            "readings": [],
        })
        group["readings"].append((_utc(reading.timestamp), reading.value))
    groups = sorted(
        grouped.values(),
        key=lambda group: (group["device"].name, group["point"].name),
    )

    months = []
    for month in range(1, 13):
        month_start = datetime(year, month, 1, tzinfo=timezone.utc)
        next_month = (
            datetime(year + 1, 1, 1, tzinfo=timezone.utc)
            if month == 12 else datetime(year, month + 1, 1, tzinfo=timezone.utc)
        )
        for group in groups:
            readings = group["readings"]
            current = [item for item in readings if month_start <= item[0] < next_month]
            previous = [item for item in readings if item[0] < month_start]
            value = None
            complete = False
            reset = False
            if current:
                end_value = current[-1][1]
                if previous:
                    baseline_time, start_value = previous[-1]
                    previous_month_start = (
                        datetime(year - 1, 12, 1, tzinfo=timezone.utc)
                        if month == 1 else datetime(year, month - 1, 1, tzinfo=timezone.utc)
                    )
                    if baseline_time >= previous_month_start:
                        value = end_value - start_value
                        complete = True
                    elif month == 12:
                        # Bei jährlichen Ablesungen steht der Gesamtverbrauch
                        # seit dem letzten Stand im Dezember.
                        value = end_value - start_value
                    # Andere ältere Stände bleiben ohne Monatszuordnung,
                    # damit kein mehrmonatiger Verbrauch fälschlich vollständig wird.
                else:
                    start_value = current[0][1]
                    value = end_value - start_value
                if value is not None and value < 0:
                    value = end_value
                    complete = False
                    reset = True
            months.append({
                "month": month,
                "point_id": group["point"].id,
                "device_id": group["device"].id,
                "device": group["device"].name,
                "point": group["point"].name,
                "unit": group["point"].unit,
                "value": value,
                "complete": complete,
                "reset": reset,
            })
    return {"year": year, "months": months}


def _invoice_settings(db: Session, create: bool = False) -> InvoiceSettings:
    item = db.get(InvoiceSettings, 1)
    if item is None:
        item = InvoiceSettings(
            id=1,
            invoice_text_blocks=[dict(block) for block in DEFAULT_INVOICE_TEXT_BLOCKS],
        )
        if create:
            db.add(item)
            db.flush()
    return item


def _invoice_text_blocks(item: InvoiceSettings) -> list[dict]:
    blocks = item.invoice_text_blocks
    if blocks is None:
        blocks = DEFAULT_INVOICE_TEXT_BLOCKS
    return [dict(block) for block in blocks]


def _invoice_settings_payload(item: InvoiceSettings) -> dict:
    return {
        "issuer_name": item.issuer_name or "",
        "issuer_street": item.issuer_street or "",
        "issuer_postal_code": item.issuer_postal_code or "",
        "issuer_city": item.issuer_city or "",
        "issuer_email": item.issuer_email or "",
        "issuer_phone": item.issuer_phone or "",
        "admin_email": item.admin_email or "",
        "auto_monthly_invoices": bool(item.auto_monthly_invoices),
        "auto_yearly_invoices": bool(item.auto_yearly_invoices),
        "invoice_text_blocks": _invoice_text_blocks(item),
        "email_greeting": item.email_greeting or "Mit freundlichen Grüßen",
        "email_name": item.email_name or "VerbrauchsWerk",
        **smtp_settings_payload(item),
    }


def _email_signature(settings) -> str:
    greeting = settings.email_greeting or "Mit freundlichen Grüßen"
    name = settings.email_name or "VerbrauchsWerk"
    return f"{greeting}\n{name}"


@app.get("/api/invoice-settings")
def get_invoice_settings(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return _invoice_settings_payload(_invoice_settings(db))


@app.put("/api/invoice-settings")
def update_invoice_settings(
    data: InvoiceSettingsInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = _invoice_settings(db, create=True)
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(item, key, value)
    db.commit()
    db.refresh(item)
    if item.auto_monthly_invoices or item.auto_yearly_invoices:
        run_invoice_automations(db)
    return _invoice_settings_payload(item)


@app.post("/api/settings/email-test")
def test_email_settings(
    data: InvoiceSettingsInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    recipient = (data.admin_email or "").strip()
    if not recipient:
        raise HTTPException(status_code=400, detail="Bitte zuerst eine Admin-E-Mail-Adresse eintragen.")
    try:
        send_email(
            recipient,
            "Test-E-Mail von VerbrauchsWerk",
            f"Diese Test-E-Mail bestätigt den SMTP-Versand von VerbrauchsWerk.\n\n{_email_signature(data)}",
            from_email=data.issuer_email or data.smtp_from or None,
            config=data,
        )
    except Exception as exc:
        _log_event(db, "user", f"E-Mail-Test an {recipient} fehlgeschlagen: {exc}", level="error", source="smtp")
        db.commit()
        raise HTTPException(
            status_code=502,
            detail="Test-E-Mail konnte nicht gesendet werden. Bitte SMTP-Konfiguration prüfen.",
        ) from exc
    _log_event(db, "user", f"E-Mail-Test an {recipient} gesendet", source="email")
    db.commit()
    return {"status": "sent", "recipient": recipient}


def _metadata_datetime(db: Session, key: str) -> datetime | None:
    item = db.get(AppMetadata, key)
    if item is None or not item.value:
        return None
    try:
        return datetime.fromisoformat(item.value)
    except ValueError:
        return None


def _metadata_text(db: Session, key: str) -> str:
    item = db.get(AppMetadata, key)
    return item.value if item is not None else ""


def _set_metadata(db: Session, key: str, value: str) -> None:
    item = db.get(AppMetadata, key)
    if item is None:
        item = AppMetadata(key=key, value=value)
        db.add(item)
    else:
        item.value = value


def _github_json(path: str):
    request = Request(
        f"https://api.github.com/repos/bpw23/mieterstrom{path}",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "VerbrauchsWerk"},
    )
    with urlopen(request, timeout=5) as response:
        return json.load(response)


def _software_update(db: Session, force: bool = False) -> dict:
    current_version = _load_app_version().lstrip("v")
    cached_raw = _metadata_text(db, "software_update_check")
    if not force and cached_raw:
        try:
            cached = json.loads(cached_raw)
            checked_at = datetime.fromisoformat(cached["checked_at"])
            cached_result = cached["result"]
            if (
                isinstance(cached_result, dict)
                and cached_result.get("current_version") == current_version
                and utc_now() - _utc(checked_at) < timedelta(hours=6)
            ):
                return cached_result
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            pass

    project_url = "https://github.com/bpw23/mieterstrom"

    def version_result(latest_version: str, url: str, release_notes: str = "") -> dict:
        return {
            "available": bool(latest_version and latest_version != current_version),
            "current_version": current_version,
            "latest_version": latest_version or None,
            "url": url,
            "release_notes": release_notes,
        }

    try:
        releases = _github_json("/releases?per_page=1")
        release = releases[0] if isinstance(releases, list) and releases else None
        latest_version = str((release or {}).get("tag_name") or (release or {}).get("name") or "").lstrip("v")
        if latest_version:
            result = version_result(
                latest_version,
                (release or {}).get("html_url") or f"{project_url}/releases",
                str((release or {}).get("body") or ""),
            )
        else:
            tags = _github_json("/tags?per_page=1")
            tag = tags[0] if isinstance(tags, list) and tags else None
            tag_name = str((tag or {}).get("name") or "")
            if tag_name:
                result = version_result(
                    tag_name.lstrip("v"),
                    f"{project_url}/tree/{quote(tag_name, safe='')}",
                )
            else:
                result = {
                    "available": False,
                    "current_version": current_version,
                    "latest_version": None,
                    "url": project_url,
                    "error": "Keine Releases oder Tags vorhanden. Für den Update-Check wird ein Release oder Tag benötigt.",
                }
    except Exception as exc:
        logger.warning("Software-Update-Prüfung fehlgeschlagen: %s", exc)
        result = {
            "available": False,
            "current_version": current_version,
            "error": "Update-Prüfung ist derzeit nicht verfügbar",
        }
    _set_metadata(
        db,
        "software_update_check",
        json.dumps({"checked_at": utc_now().isoformat(), "result": result}),
    )
    db.commit()
    return result


@app.get("/api/settings/login")
def get_login_settings_endpoint(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return {"token_expire_minutes": get_token_expire_minutes(db)}


@app.put("/api/settings/login")
def update_login_settings_endpoint(
    data: LoginSettingsInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    minutes = update_token_expire_minutes(db, data.token_expire_minutes)
    _log_event(db, "user", f"Login-Token-Gültigkeit auf {minutes} Minuten geändert", source="settings")
    db.commit()
    return {"token_expire_minutes": minutes}


@app.get("/api/settings/heating")
def get_heating_settings_endpoint(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return {
        "dwd": get_dwd_settings(db),
        "heizspiegel": get_heizspiegel_settings(db),
    }


@app.get("/api/settings/heating/dwd/stations")
def list_dwd_stations_endpoint(
    year: int | None = Query(default=None, ge=2010, le=2100),
    _admin: User = Depends(require_admin),
):
    try:
        return {"stations": fetch_dwd_stations(year=year)}
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.put("/api/settings/heating/dwd")
def update_dwd_settings_endpoint(
    data: DwdSettingsInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    result = save_dwd_settings(db, data.model_dump())
    _log_event(db, "user", f"DWD-Gradtagszahlen für {data.year} gespeichert", source="settings")
    db.commit()
    return result


@app.post("/api/settings/heating/dwd/fetch")
def fetch_dwd_settings_endpoint(
    data: DwdFetchInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        fetched = fetch_dwd_degree_days(data.year, station_id=data.station_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        _log_event(db, "data_source", f"DWD-Gradtagszahlen für {data.year} konnten nicht geladen werden: {exc}", level="error", source="heating")
        db.commit()
        raise HTTPException(status_code=502, detail=f"DWD-Daten konnten nicht geladen werden: {exc}")
    result = save_dwd_settings(db, fetched)
    _log_event(db, "user", f"DWD-Gradtagszahlen für {data.year} geladen ({result['station_name'] or 'alle Stationen'})", source="heating")
    db.commit()
    return result


@app.put("/api/settings/heating/heizspiegel")
def update_heizspiegel_settings_endpoint(
    data: HeizspiegelSettingsInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    result = save_heizspiegel_settings(db, data.model_dump())
    _log_event(db, "user", f"Heizspiegel für {data.year} gespeichert ({len(result['rows'])} Zeilen)", source="settings")
    db.commit()
    return result


@app.post("/api/settings/heating/heizspiegel/fetch")
def fetch_heizspiegel_settings_endpoint(
    data: HeizspiegelFetchInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        fetched = fetch_heizspiegel(source_url=data.source_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        _log_event(db, "data_source", f"Heizspiegel konnte nicht geladen werden: {exc}", level="error", source="heating")
        db.commit()
        raise HTTPException(status_code=502, detail=f"Heizspiegel konnte nicht geladen werden: {exc}")
    result = save_heizspiegel_settings(db, fetched)
    _log_event(db, "user", f"Heizspiegel für {result['year']} aktualisiert ({len(result['rows'])} Zeilen)", source="heating")
    db.commit()
    return result


@app.get("/api/settings/logging")
def get_logging_settings_endpoint(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return get_logging_preferences(db)


@app.put("/api/settings/logging")
def update_logging_settings_endpoint(
    data: LoggingSettingsInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    result = update_logging_preferences(db, data.exclude_modbus_no_response)
    db.commit()
    return result


@app.get("/api/settings/update")
def get_software_update(
    force: bool = False,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return _software_update(db, force)


@app.post("/api/settings/update/run")
def run_software_update(
    data: SoftwareUpdateRunInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    update = _software_update(db)
    if not update.get("available"):
        raise HTTPException(status_code=400, detail="Es ist kein Softwareupdate verfügbar.")
    try:
        return update_jobs.start(
            create_backups=data.create_backups,
            update_packages=data.update_packages,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/settings/update/jobs/{job_id}")
def get_software_update_job(
    job_id: str,
    _admin: User = Depends(require_admin),
):
    job = update_jobs.status(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Update-Job nicht gefunden")
    return job


@app.get("/api/settings/update/jobs/{job_id}/log")
def get_software_update_job_log(
    job_id: str,
    _admin: User = Depends(require_admin),
):
    path = update_jobs.log_path(job_id)
    if path is None:
        raise HTTPException(status_code=404, detail="Update-Log nicht gefunden")
    return FileResponse(
        path,
        filename=f"verbrauchswerk-update-{job_id}.log",
        media_type="text/plain",
    )


def _database_statistics(db: Session) -> dict:
    models = {
        "users": User,
        "renters": Renter,
        "buildings": Building,
        "rental_objects": RentalObject,
        "meters": Device,
        "readings": Reading,
        "invoices": Invoice,
    }
    counts = {
        name: db.scalar(select(func.count(model.id))) or 0
        for name, model in models.items()
    }
    try:
        database_path = _sqlite_path(DATABASE_URL)
        size_bytes = database_path.stat().st_size if database_path.is_file() else 0
    except ValueError:
        size_bytes = 0
    last_download = _metadata_datetime(db, "database_last_download")
    return {
        "counts": counts,
        "size_bytes": size_bytes,
        "last_download": _utc(last_download).isoformat() if last_download else None,
    }


@app.get("/api/settings/database")
def get_database_statistics(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return _database_statistics(db)


@app.get("/api/settings/database/download")
def download_database(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        database_path = _sqlite_path(DATABASE_URL)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not database_path.is_file():
        raise HTTPException(status_code=404, detail="Datenbankdatei nicht gefunden")

    backup_path = _new_backup_path(database_path)
    db.rollback()
    source = sqlite3.connect(str(database_path), timeout=30)
    target = None
    try:
        target = sqlite3.connect(str(backup_path), timeout=30)
        source.backup(target)
        target.commit()
    except Exception as exc:
        backup_path.unlink(missing_ok=True)
        logger.exception("SQLite-Sicherung für den Download fehlgeschlagen")
        raise HTTPException(status_code=500, detail="Datenbank-Download konnte nicht erstellt werden") from exc
    finally:
        if target is not None:
            target.close()
        source.close()

    metadata = db.get(AppMetadata, "database_last_download")
    if metadata is None:
        metadata = AppMetadata(key="database_last_download", value="")
        db.add(metadata)
    metadata.value = utc_now().isoformat()
    db.commit()
    return FileResponse(
        backup_path,
        filename=f"verbrauchswerk-{utc_now().strftime('%Y%m%d-%H%M%S')}.db",
        media_type="application/octet-stream",
        background=BackgroundTask(backup_path.unlink, missing_ok=True),
    )


@app.post("/api/settings/reset")
def reset_settings_database(
    data: DatabaseResetInput,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    # Die Authentifizierungs-Transaktion muss vor dem direkten SQLite-Zugriff
    # beendet werden, damit Backup und Löschen nicht blockiert werden.
    db.rollback()
    db.close()
    try:
        backup_path = backup_and_reset(DATABASE_URL)
        engine.dispose()
        _seed_meter_definitions()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Datenbank-Reset fehlgeschlagen")
        raise HTTPException(
            status_code=500,
            detail="Datenbank-Reset fehlgeschlagen. Prüfen Sie die Serverprotokolle und den Backup-Ordner.",
        ) from exc
    return {
        "status": "ok",
        "backup_path": str(backup_path),
        "admin_required": True,
    }


def _user_can_access_renter(db: Session, user: User, renter_id: int | None) -> bool:
    if user.role == "admin":
        return True
    if renter_id is None:
        return False
    return user.renter_id == renter_id


UNRENTED_INVOICE_NAME = "Hausverwaltung / unvermietete Mietobjekte"


def _invoice_period(renter: Renter | None, year: int, month: int | None) -> tuple[date, date]:
    year_start = date(year, 1, 1)
    year_end = date(year, 12, 31)
    if renter is None:
        period_start, period_end = year_start, year_end
    else:
        period_start = max(year_start, renter.move_in_date or year_start)
        period_end = min(year_end, renter.move_out_date or year_end)
    if month is not None:
        month_start = date(year, month, 1)
        next_month = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
        month_end = next_month - timedelta(days=1)
        period_start = max(period_start, month_start)
        period_end = min(period_end, month_end)
    if renter is not None and period_start > period_end:
        raise HTTPException(status_code=400, detail="Der Mieter war im ausgewählten Zeitraum nicht im Mietobjekt")
    return period_start, period_end


def _is_energy_point(point: MeasurementPoint) -> bool:
    name = point.name.casefold()
    return (
        (point.unit or "").strip().casefold() in {"kwh", "kvarh"}
        or "energie" in name
        or "verbrauch" in name
        or "energy" in name
    )


def _invoice_consumption(
    db: Session,
    user: User,
    year: int,
    renter: Renter | None,
    objects: list[RentalObject],
) -> dict:
    if renter is not None:
        monthly_rows = monthly_consumption(
            year=year,
            rental_object_id=None,
            renter_id=renter.id,
            tenant_id=None,
            device_id=None,
            user=user,
            db=db,
        )["months"]
    else:
        monthly_rows = []
        for rental_object in objects:
            monthly_rows.extend(monthly_consumption(
                year=year,
                rental_object_id=rental_object.id,
                renter_id=None,
                tenant_id=None,
                device_id=None,
                user=user,
                db=db,
            )["months"])
    return {
        (row["month"], row["point_id"]): row
        for row in monthly_rows
    }


def _invoice_rows(
    db: Session,
    user: User,
    renter: Renter | None,
    year: int,
    month: int | None,
    include_previous_year: bool = False,
    objects: list[RentalObject] | None = None,
) -> tuple[list[dict], date, date, list[RentalObject]]:
    period_start, period_end = _invoice_period(renter, year, month)
    if objects is None:
        object_query = select(RentalObject)
        if renter is None:
            object_query = object_query.where(RentalObject.renter_id.is_(None))
        else:
            object_query = object_query.where(RentalObject.renter_id == renter.id)
        objects = db.scalars(object_query.order_by(RentalObject.name)).all()
    devices = []
    if objects:
        devices = db.scalars(
            select(Device)
            .join(Site, Device.site_id == Site.id)
            .where(Site.rental_object_id.in_([item.id for item in objects]))
            .options(
                joinedload(Device.site).joinedload(Site.rental_object),
                joinedload(Device.points),
            )
            .order_by(Device.name)
        ).unique().all()

    consumption = _invoice_consumption(db, user, year, renter, objects)
    previous_consumption = {}
    if include_previous_year and year > 2000:
        previous_consumption = _invoice_consumption(db, user, year - 1, renter, objects)
    selected_months = [month] if month is not None else list(range(1, 13))
    rows = []
    for device in devices:
        rental_object = device.site.rental_object
        for point in device.points:
            if not _is_energy_point(point):
                continue
            for month_number in selected_months:
                month_start = date(year, month_number, 1)
                next_month = (
                    date(year + 1, 1, 1) if month_number == 12
                    else date(year, month_number + 1, 1)
                )
                month_end = next_month - timedelta(days=1)
                if month_end < period_start or month_start > period_end:
                    continue
                consumption_row = consumption.get((month_number, point.id), {})
                rows.append({
                    "month": month_number,
                    "point_id": point.id,
                    "device_id": device.id,
                    "device": device.name,
                    "meter_number": device.meter_number,
                    "point": point.name,
                    "unit": point.unit,
                    "rental_object": rental_object.name if rental_object else device.site.name,
                    "value": consumption_row.get("value"),
                    "previous_value": (
                        previous_consumption.get((month_number, point.id), {}).get("value")
                        if include_previous_year else None
                    ),
                    "complete": consumption_row.get("complete", False),
                    "reset": consumption_row.get("reset", False),
                })
    rows.sort(key=lambda row: (row["rental_object"], row["device"], row["point"], row["month"]))
    return rows, period_start, period_end, objects


def _invoice_payload(item: Invoice) -> dict:
    return {
        "id": item.id,
        "renter_id": item.renter_id,
        "renter_name": item.renter_name,
        "rental_object_names": item.rental_object_names,
        "invoice_type": item.invoice_type,
        "year": item.year,
        "month": item.month,
        "period_start": _date_payload(item.period_start),
        "period_end": _date_payload(item.period_end),
        "filename": item.filename,
        "created_at": _utc(item.created_at).isoformat(),
        "email_sent_at": _utc(item.email_sent_at).isoformat() if item.email_sent_at else None,
    }


@app.get("/api/invoices")
def list_invoices(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Invoice).order_by(
        Invoice.year.desc(),
        Invoice.month.desc(),
        Invoice.period_start.desc(),
        Invoice.created_at.desc(),
    )
    if user.role != "admin":
        if user.renter_id is None:
            query = query.where(false())
        else:
            query = query.where(Invoice.renter_id == user.renter_id)
    return [_invoice_payload(item) for item in db.scalars(query).all()]


@app.post("/api/invoices/pdf")
def create_invoice_pdf(
    data: InvoiceGenerateInput,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    download: bool = True,
):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Adminrechte erforderlich")
    settings = _invoice_settings(db)
    objects = None
    if data.renter_id is None:
        renter = None
        objects = db.scalars(
            select(RentalObject)
            .where(RentalObject.renter_id.is_(None))
            .order_by(RentalObject.name)
        ).all()
        if not objects:
            raise HTTPException(status_code=400, detail="Keine unvermieteten Mietobjekte gefunden")
        renter_id = None
        renter_name = UNRENTED_INVOICE_NAME
        recipient = {
            "name": renter_name,
            "street": settings.issuer_street,
            "postal_code": settings.issuer_postal_code,
            "city": settings.issuer_city,
        }
        filename_prefix = "abrechnung_unvermietete"
    else:
        renter = db.get(Renter, data.renter_id)
        if renter is None:
            raise HTTPException(status_code=404, detail="Mieter nicht gefunden")
        renter_id = renter.id
        renter_name = f"{renter.first_name} {renter.last_name}"
        recipient = {
            "name": renter_name,
            "street": renter.street,
            "postal_code": renter.postal_code,
            "city": renter.city,
        }
        filename_prefix = f"abrechnung_{renter.id}"

    rows, period_start, period_end, objects = _invoice_rows(
        db, user, renter, data.year, data.month,
        include_previous_year=data.include_previous_year,
        objects=objects,
    )
    if data.invoice_type == "monthly":
        title = f"Verbrauchsabrechnung {MONTH_NAMES[data.month - 1]} {data.year}"
        period_suffix = f"{data.year}-{data.month:02d}"
    else:
        title = f"Verbrauchsabrechnung {data.year}"
        period_suffix = f"{data.year}-jahr"
    created_at = utc_now()
    pdf_content = build_invoice_pdf({
        "title": title,
        "created_at": created_at,
        "invoice_type": data.invoice_type,
        "include_previous_year": data.include_previous_year,
        "settings": _invoice_settings_payload(settings),
        "renter": recipient,
        "rental_objects": [item.name for item in objects],
        "rental_object_details": {
            item.name: {
                "heated_area_sqm": item.heated_area_sqm,
                "heating_type": item.heating_type,
            }
            for item in objects
        },
        "period_label": f"{period_start.strftime('%d.%m.%Y')} – {period_end.strftime('%d.%m.%Y')}",
        "header_text": data.header_text,
        "footer_text": data.footer_text,
        "rows": rows,
    })
    filename = f"{filename_prefix}_{period_suffix}.pdf"
    invoice = Invoice(
        renter_id=renter_id,
        renter_name=renter_name,
        rental_object_names=", ".join(item.name for item in objects),
        invoice_type=data.invoice_type,
        year=data.year,
        month=data.month,
        period_start=period_start,
        period_end=period_end,
        header_text=data.header_text,
        footer_text=data.footer_text,
        filename=filename,
        pdf_content=pdf_content,
        created_at=created_at,
    )
    db.add(invoice)
    db.commit()
    db.refresh(invoice)
    if not download:
        return _invoice_payload(invoice)
    return Response(
        content=pdf_content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{invoice.filename}"'},
    )


def _create_automatic_invoices(
    db: Session,
    admin: User,
    invoice_type: str,
    year: int,
    month: int | None,
) -> tuple[int, int, int]:
    created = 0
    skipped = 0
    errors = 0
    targets = [
        (renter.id, f"{renter.first_name} {renter.last_name}")
        for renter in db.scalars(select(Renter).order_by(Renter.id)).all()
    ]
    has_unrented_objects = db.scalar(
        select(RentalObject.id).where(RentalObject.renter_id.is_(None)).limit(1)
    )
    if has_unrented_objects is not None:
        targets.append((None, UNRENTED_INVOICE_NAME))
    for renter_id, renter_name in targets:
        renter_filter = (
            Invoice.renter_id.is_(None) if renter_id is None
            else Invoice.renter_id == renter_id
        )
        existing = db.scalar(
            select(Invoice.id).where(
                renter_filter,
                Invoice.invoice_type == invoice_type,
                Invoice.year == year,
                Invoice.month == month,
            )
        )
        if existing is not None:
            skipped += 1
            continue
        try:
            create_invoice_pdf(
                InvoiceGenerateInput(
                    renter_id=renter_id,
                    invoice_type=invoice_type,
                    year=year,
                    month=month,
                ),
                admin,
                db,
            )
            created += 1
        except HTTPException as exc:
            db.rollback()
            if exc.status_code == 400:
                skipped += 1
            else:
                errors += 1
                _log_event(db, "user", f"Automatische Abrechnung für {renter_name} fehlgeschlagen: {exc.detail}", level="error", source="automation")
        except Exception as exc:
            db.rollback()
            errors += 1
            _log_event(db, "user", f"Automatische Abrechnung für {renter_name} fehlgeschlagen: {exc}", level="error", source="automation")
    db.commit()
    return created, skipped, errors


def send_annual_backup_reminder(
    db: Session,
    settings: InvoiceSettings | None = None,
    now: datetime | None = None,
) -> bool:
    settings = settings or _invoice_settings(db)
    now = now or utc_now()
    if not settings.admin_email or not smtp_configured(settings):
        return False
    last_sent = _metadata_datetime(db, "backup_reminder_last_sent")
    if last_sent and _utc(last_sent).year == now.year:
        return False
    last_attempt = _metadata_datetime(db, "backup_reminder_last_attempt")
    if last_attempt and now - _utc(last_attempt) < timedelta(hours=24):
        return False
    try:
        send_email(
            settings.admin_email,
            "Erinnerung: Datenbanksicherung von VerbrauchsWerk",
            f"Bitte erstellen Sie eine aktuelle Sicherungskopie der VerbrauchsWerk-Datenbank.\n\n{_email_signature(settings)}",
            from_email=settings.issuer_email or None,
            config=settings,
        )
    except Exception as exc:
        _set_metadata(db, "backup_reminder_last_attempt", now.isoformat())
        _log_event(db, "user", f"Jährliche Backup-Erinnerung konnte nicht gesendet werden: {exc}", level="error", source="backup")
        db.commit()
        return False
    _set_metadata(db, "backup_reminder_last_sent", now.isoformat())
    _set_metadata(db, "backup_reminder_last_attempt", now.isoformat())
    _log_event(db, "user", f"Jährliche Backup-Erinnerung an {settings.admin_email} gesendet", source="backup")
    db.commit()
    return True


def run_invoice_automations(db: Session, now: datetime | None = None) -> None:
    settings = _invoice_settings(db)
    now = now or utc_now()
    admin = db.scalar(
        select(User).where(User.role == "admin", User.is_active.is_(True)).order_by(User.id)
    )
    if settings.auto_monthly_invoices and admin is not None:
        try:
            previous_month = now.replace(day=1) - timedelta(days=1)
            period_key = f"{previous_month.year}-{previous_month.month:02d}"
            if _metadata_text(db, "auto_monthly_last_period") != period_key:
                _created, _skipped, errors = _create_automatic_invoices(
                    db, admin, "monthly", previous_month.year, previous_month.month,
                )
                if errors == 0:
                    _set_metadata(db, "auto_monthly_last_period", period_key)
                    db.commit()
        except Exception as exc:
            db.rollback()
            logger.exception("Monatliche automatische Abrechnungen fehlgeschlagen")
            _log_event(db, "user", f"Monatliche Automatisierung fehlgeschlagen: {exc}", level="error", source="automation")
            db.commit()
    if settings.auto_yearly_invoices and admin is not None:
        try:
            period_key = str(now.year - 1)
            if _metadata_text(db, "auto_yearly_last_period") != period_key:
                _created, _skipped, errors = _create_automatic_invoices(
                    db, admin, "yearly", now.year - 1, None,
                )
                if errors == 0:
                    _set_metadata(db, "auto_yearly_last_period", period_key)
                    db.commit()
        except Exception as exc:
            db.rollback()
            logger.exception("Jährliche automatische Abrechnungen fehlgeschlagen")
            _log_event(db, "user", f"Jährliche Automatisierung fehlgeschlagen: {exc}", level="error", source="automation")
            db.commit()


def run_automations() -> None:
    with SessionLocal() as db:
        now = utc_now()
        run_invoice_automations(db, now)
        send_annual_backup_reminder(db, _invoice_settings(db), now)


def _send_invoice_email(db: Session, item: Invoice) -> dict:
    renter = db.get(Renter, item.renter_id) if item.renter_id is not None else None
    if renter is None or not renter.email:
        raise HTTPException(status_code=400, detail="Dem Mieter ist keine E-Mail-Adresse hinterlegt")
    settings = _invoice_settings(db)
    period = f"{MONTH_NAMES[item.month - 1]} " if item.month else ""
    try:
        send_email(
            renter.email,
            f"Verbrauchsabrechnung {period}{item.year}",
            f"Guten Tag {renter.first_name} {renter.last_name},\n\nanbei erhalten Sie Ihre Verbrauchsabrechnung.\n\n{_email_signature(settings)}",
            from_email=settings.issuer_email or settings.admin_email or None,
            attachments=((item.filename, bytes(item.pdf_content), "application/pdf"),),
            config=settings,
        )
    except Exception as exc:
        _log_event(db, "user", f"E-Mail-Versand der Abrechnung {item.id} an {renter.email} fehlgeschlagen: {exc}", level="error", source="email")
        db.commit()
        raise HTTPException(status_code=502, detail="E-Mail konnte nicht gesendet werden. Bitte SMTP-Konfiguration prüfen.") from exc
    item.email_sent_at = utc_now()
    _log_event(db, "user", f"Abrechnung {item.id} an {renter.email} per E-Mail gesendet", source="email")
    db.commit()
    return {"status": "sent", "recipient": renter.email}


@app.post("/api/invoices/{invoice_id}/send")
def send_invoice_by_email(
    invoice_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = db.get(Invoice, invoice_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Abrechnung nicht gefunden")
    return _send_invoice_email(db, item)


@app.delete("/api/invoices/{invoice_id}", status_code=204)
def delete_invoice(
    invoice_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    item = db.get(Invoice, invoice_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Abrechnung nicht gefunden")
    _log_event(db, "user", f"Abrechnung {item.id} ({item.renter_name}) gelöscht", source="invoices")
    db.delete(item)
    db.commit()


@app.get("/api/invoices/{invoice_id}/pdf")
def download_invoice_pdf(
    invoice_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = db.get(Invoice, invoice_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Abrechnung nicht gefunden")
    if not _user_can_access_renter(db, user, item.renter_id):
        raise HTTPException(status_code=403, detail="Keine Berechtigung für diese Abrechnung")
    return Response(
        content=bytes(item.pdf_content),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{item.filename}"'},
    )
