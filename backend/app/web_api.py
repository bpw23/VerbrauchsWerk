import json
import logging
import math
from collections.abc import Callable
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from sqlalchemy.orm import Session

from .logstore import add_log, write_log
from .models import Device, MeasurementPoint, Reading, utc_now
from .schemas import JsonPathConfig

logger = logging.getLogger(__name__)


def _validate_url(url: str) -> str:
    url = url.strip()
    if not url:
        raise ValueError("URL ist für Web-API-Zähler erforderlich")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL muss mit http:// oder https:// beginnen")
    return url


def _resolve_path(payload, path: str):
    path = path.strip()
    if not path:
        raise ValueError("JSON-Pfad darf nicht leer sein")
    current = payload
    remaining = path
    while remaining:
        if isinstance(current, dict):
            # Prefer an exact literal key match so keys with dots (e.g. "Max. Leistung") work.
            if remaining in current:
                return current[remaining]
            if "." not in remaining:
                raise KeyError(f"Schlüssel '{remaining}' nicht gefunden")
            head, tail = remaining.split(".", 1)
            if head not in current:
                raise KeyError(f"Schlüssel '{head}' nicht gefunden")
            current = current[head]
            remaining = tail
        elif isinstance(current, list):
            if "." in remaining:
                head, tail = remaining.split(".", 1)
            else:
                head, tail = remaining, ""
            try:
                index = int(head)
            except ValueError as exc:
                raise KeyError(f"Listenindex '{head}' ist ungültig") from exc
            if index < 0 or index >= len(current):
                raise KeyError(f"Listenindex {index} außerhalb des Bereichs")
            current = current[index]
            remaining = tail
        else:
            raise KeyError(f"Pfad '{remaining}' kann nicht auf Wert vom Typ {type(current).__name__} angewendet werden")
    return current


def _to_float(raw) -> float:
    if isinstance(raw, bool):
        raise ValueError("Boolescher Wert kann nicht als Messwert gespeichert werden")
    if isinstance(raw, (int, float)):
        return float(raw)
    if isinstance(raw, str):
        text = raw.strip()
        if "," in text and "." not in text:
            text = text.replace(",", ".")
        try:
            return float(text)
        except ValueError as exc:
            raise ValueError(f"Wert '{raw}' ist keine gültige Zahl") from exc
    raise ValueError(f"Wert vom Typ {type(raw).__name__} ist keine gültige Zahl")


def extract_json_value(payload, config: JsonPathConfig) -> float:
    raw = _resolve_path(payload, config.json_path)
    value = _to_float(raw)
    scaled = value * config.scale + config.offset
    if not math.isfinite(scaled):
        raise ValueError("Der gelesene Messwert ist nicht endlich")
    return float(scaled)


def fetch_json(url: str, timeout: float = 10):
    validated = _validate_url(url)
    request = Request(validated, headers={"Accept": "application/json", "User-Agent": "VerbrauchsWerk"})
    with urlopen(request, timeout=timeout) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        body = response.read().decode(charset, errors="replace")
    return json.loads(body)


def read_web_api_values(device: Device, points: list[MeasurementPoint]) -> list[dict]:
    if device.reading_mode != "web_api":
        raise ValueError("Der Verbindungstest ist nur für Modbus- und Web-API-Zähler verfügbar")
    enabled_points = [point for point in points if point.enabled and point.register]
    if not enabled_points:
        raise ValueError("Bitte mindestens einen Messpunkt mit JSON-Pfad konfigurieren")
    payload = fetch_json(device.host)
    results = []
    for point in enabled_points:
        try:
            config = JsonPathConfig.model_validate(point.register)
            value = extract_json_value(payload, config)
        except Exception as exc:
            results.append({"point": point.name, "unit": point.unit, "error": str(exc)})
        else:
            results.append({"point": point.name, "unit": point.unit, "value": value})
    return results


def _poll_web_api_devices(db: Session, devices: list[Device], collected_at) -> tuple[int, int]:
    collected = 0
    failed = 0
    for device in devices:
        if device.reading_mode != "web_api" or not device.enabled or device.decommissioned_at is not None:
            continue
        if not device.host:
            add_log(db, "warning", f"Gerät {device.name} ist aktiv, hat aber keine Web-API-URL", "web_api", device)
            continue
        points = [point for point in device.points if point.enabled and point.register]
        if not points:
            add_log(db, "warning", f"Gerät {device.name} hat keine aktiven Messpunkte", "web_api", device)
            continue
        try:
            payload = fetch_json(device.host)
            for point in points:
                try:
                    config = JsonPathConfig.model_validate(point.register)
                    value = extract_json_value(payload, config)
                    db.add(Reading(
                        point_id=point.id,
                        timestamp=collected_at,
                        value=value,
                        comment=point.comment,
                    ))
                    collected += 1
                except Exception as exc:
                    failed += 1
                    logger.exception(
                        "Messpunkt %s am Gerät %s konnte nicht gelesen werden",
                        point.name, device.name,
                    )
                    add_log(
                        db, "error",
                        f"Messpunkt {point.name} am Gerät {device.name} konnte nicht gelesen werden: {exc}",
                        "web_api", device,
                    )
        except Exception as exc:
            failed += 1
            logger.exception(
                "Web-API-Abfrage des Geräts %s (%s) fehlgeschlagen",
                device.name, device.host,
            )
            add_log(
                db, "error",
                f"Web-API-Abfrage des Geräts {device.name} ({device.host}) fehlgeschlagen: {exc}",
                "web_api", device,
            )
    return collected, failed


def poll_web_api_device(device_id: int, session_factory: Callable[[], Session]) -> None:
    try:
        with session_factory() as db:
            device = db.get(Device, device_id)
            if device is None:
                return
            collected_at = utc_now()
            _poll_web_api_devices(db, [device], collected_at)
            device.last_polled_at = collected_at
            db.commit()
    except Exception as exc:
        logger.exception("Web-API-Abruf des Geräts %s fehlgeschlagen", device_id)
        write_log(
            session_factory, "error",
            f"Web-API-Abruf des Geräts {device_id} fehlgeschlagen: {exc}",
            "web_api", device_id=device_id,
        )
