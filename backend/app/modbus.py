import math
import logging
import math
import struct
from collections.abc import Callable

from pymodbus.client import ModbusTcpClient
from sqlalchemy.orm import Session

from .models import Device, MeasurementPoint, Reading, utc_now
from .logstore import add_log, write_log
from .schemas import RegisterConfig


logger = logging.getLogger(__name__)
_FORMAT = {
    "uint16": "H", "int16": "h", "uint32": "I", "int32": "i",
    "uint64": "Q", "int64": "q", "float32": "f", "float64": "d",
}


def decode_registers(registers: list[int], config: RegisterConfig) -> float:
    if len(registers) != config.register_count:
        raise ValueError(f"{config.data_type} benötigt {config.register_count} Register")
    if config.word_order == "little" and len(registers) > 1:
        registers = list(reversed(registers))
    raw = b"".join(struct.pack(">H", register) for register in registers)
    byteorder = ">" if config.endian == "big" else "<"
    value = struct.unpack(byteorder + _FORMAT[config.data_type], raw)[0]
    scaled = value * config.scale + config.offset
    if not math.isfinite(scaled):
        raise ValueError("Der dekodierte Messwert ist nicht endlich")
    return float(scaled)


def _read_point(client: ModbusTcpClient, device: Device, point: MeasurementPoint) -> float:
    config = RegisterConfig.model_validate(point.register)
    read: Callable = client.read_holding_registers if config.function == "holding" else client.read_input_registers
    response = read(address=config.address, count=config.register_count, device_id=device.unit_id)
    if response.isError():
        raise OSError(f"Modbus-Fehler bei Register {config.address}: {response}")
    return decode_registers(response.registers, config)


def read_device_values(device: Device, points: list[MeasurementPoint]) -> list[dict]:
    if device.reading_mode != "modbus":
        raise ValueError("Der Verbindungstest ist nur für Modbus-Zähler verfügbar")
    if not device.host:
        raise ValueError("Host/IP ist für den Verbindungstest erforderlich")
    enabled_points = [point for point in points if point.enabled and point.register]
    if not enabled_points:
        raise ValueError("Bitte mindestens einen Messpunkt mit Register konfigurieren")
    client = ModbusTcpClient(device.host, port=device.port, timeout=5)
    try:
        if not client.connect():
            raise ConnectionError(f"Verbindung zu {device.host}:{device.port} fehlgeschlagen")
        results = []
        for point in enabled_points:
            try:
                value = _read_point(client, device, point)
            except Exception as exc:
                results.append({"point": point.name, "unit": point.unit, "error": str(exc)})
            else:
                results.append({"point": point.name, "unit": point.unit, "value": value})
        return results
    finally:
        client.close()


def _poll_devices(db: Session, devices: list[Device], collected_at) -> tuple[int, int]:
    collected = 0
    failed = 0
    for device in devices:
        if device.reading_mode != "modbus" or not device.enabled or device.decommissioned_at is not None:
            continue
        if not device.host:
            add_log(db, "warning", f"Gerät {device.name} ist aktiv, hat aber keine Host/IP", "modbus", device)
            continue
        points = [point for point in device.points if point.enabled and point.register]
        if not points:
            add_log(db, "warning", f"Gerät {device.name} hat keine aktiven Messpunkte", "modbus", device)
            continue
        try:
            client = ModbusTcpClient(device.host, port=device.port, timeout=5)
            try:
                if not client.connect():
                    raise ConnectionError(f"Verbindung zu {device.host}:{device.port} fehlgeschlagen")
                for point in points:
                    try:
                        value = _read_point(client, device, point)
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
                            "modbus", device,
                        )
            finally:
                client.close()
        except Exception as exc:
            failed += 1
            logger.exception(
                "Modbus-Abfrage des Geräts %s (%s:%s) fehlgeschlagen",
                device.name, device.host, device.port,
            )
            add_log(
                db, "error",
                f"Modbus-Abfrage des Geräts {device.name} ({device.host}:{device.port}) fehlgeschlagen: {exc}",
                "modbus", device,
            )
    return collected, failed


def poll_device(device_id: int, session_factory: Callable[[], Session]) -> None:
    try:
        with session_factory() as db:
            device = db.get(Device, device_id)
            if device is None:
                return
            collected_at = utc_now()
            collected, failed = _poll_devices(db, [device], collected_at)
            device.last_polled_at = collected_at
            if collected and not failed:
                add_log(
                    db, "info",
                    f"Datenquelle {device.name} erfolgreich abgerufen ({collected} Messwerte)",
                    "modbus", device,
                )
            elif collected and failed:
                add_log(
                    db, "warning",
                    f"Datenquelle {device.name} teilweise abgerufen ({collected} Messwerte, {failed} Fehler)",
                    "modbus", device,
                )
            db.commit()
    except Exception as exc:
        logger.exception("Datenquellen-Abruf des Geräts %s fehlgeschlagen", device_id)
        write_log(
            session_factory, "error",
            f"Datenquellen-Abruf des Geräts {device_id} fehlgeschlagen: {exc}",
            "modbus", device_id=device_id,
        )
