import logging
from collections.abc import Callable

from sqlalchemy.orm import Session

from .models import AppMetadata, Device, LogEntry


logger = logging.getLogger(__name__)
LOG_LEVELS = ("error", "warning", "info")
LOG_CATEGORIES = ("user", "data_source", "meter")
LOGGING_EXCLUDE_MODBUS_KEY = "logging_exclude_modbus_no_response"
MODBUS_NO_RESPONSE_MESSAGE = "Modbus Error: [Input/Output] No response received after 3 retries, continue with next request"


def modbus_no_response_excluded(db: Session) -> bool:
    item = db.get(AppMetadata, LOGGING_EXCLUDE_MODBUS_KEY)
    return item is None or item.value.strip().lower() not in {"0", "false"}


def message_is_excluded(db: Session, message: str) -> bool:
    return modbus_no_response_excluded(db) and MODBUS_NO_RESPONSE_MESSAGE in str(message)


def get_logging_preferences(db: Session) -> dict[str, bool]:
    return {"exclude_modbus_no_response": modbus_no_response_excluded(db)}


def update_logging_preferences(db: Session, exclude_modbus_no_response: bool) -> dict[str, bool]:
    item = db.get(AppMetadata, LOGGING_EXCLUDE_MODBUS_KEY)
    if item is None:
        item = AppMetadata(key=LOGGING_EXCLUDE_MODBUS_KEY, value="")
        db.add(item)
    item.value = "1" if exclude_modbus_no_response else "0"
    return get_logging_preferences(db)


def add_log(
    db: Session,
    level: str,
    message: str,
    source: str,
    device: Device | None = None,
    category: str = "data_source",
) -> LogEntry | None:
    if level not in LOG_LEVELS:
        raise ValueError(f"Unbekannte Log-Stufe: {level}")
    if category not in LOG_CATEGORIES:
        raise ValueError(f"Unbekannte Log-Kategorie: {category}")
    if message_is_excluded(db, message):
        return None
    entry = LogEntry(
        level=level,
        category=category,
        source=source,
        message=str(message),
        device_id=device.id if device is not None else None,
        device_name=device.name if device is not None else "",
    )
    db.add(entry)
    return entry


def write_log(
    session_factory: Callable[[], Session],
    level: str,
    message: str,
    source: str,
    device_id: int | None = None,
    device_name: str = "",
    category: str = "data_source",
) -> None:
    if level not in LOG_LEVELS:
        raise ValueError(f"Unbekannte Log-Stufe: {level}")
    if category not in LOG_CATEGORIES:
        raise ValueError(f"Unbekannte Log-Kategorie: {category}")
    try:
        with session_factory() as db:
            if message_is_excluded(db, message):
                return
            device = db.get(Device, device_id) if device_id is not None else None
            db.add(LogEntry(
                level=level,
                category=category,
                source=source,
                message=str(message),
                device_id=device.id if device is not None else None,
                device_name=device.name if device is not None else device_name,
            ))
            db.commit()
    except Exception:
        logger.exception("Log-Eintrag konnte nicht gespeichert werden")
