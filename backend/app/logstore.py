import logging
from collections.abc import Callable

from sqlalchemy.orm import Session

from .models import Device, LogEntry


logger = logging.getLogger(__name__)
LOG_LEVELS = ("error", "warning", "info")
LOG_CATEGORIES = ("user", "data_source", "meter")


def add_log(
    db: Session,
    level: str,
    message: str,
    source: str,
    device: Device | None = None,
    category: str = "data_source",
) -> LogEntry:
    if level not in LOG_LEVELS:
        raise ValueError(f"Unbekannte Log-Stufe: {level}")
    if category not in LOG_CATEGORIES:
        raise ValueError(f"Unbekannte Log-Kategorie: {category}")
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
