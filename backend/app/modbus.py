import math
import logging
import struct
from collections.abc import Callable

from pymodbus.client import ModbusTcpClient
from sqlalchemy.orm import Session

from .models import Device, MeasurementPoint, Reading, RentalObject, Tenant, utc_now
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


def _poll_devices(db: Session, devices: list[Device], collected_at) -> None:
    for device in devices:
        if not device.enabled or device.decommissioned_at is not None or not device.host:
            continue
        points = [point for point in device.points if point.enabled and point.register]
        if not points:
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
                    except Exception:
                        logger.exception(
                            "Messpunkt %s am Gerät %s konnte nicht gelesen werden",
                            point.name, device.name,
                        )
            finally:
                client.close()
        except Exception:
            logger.exception(
                "Modbus-Abfrage des Geräts %s (%s:%s) fehlgeschlagen",
                device.name, device.host, device.port,
            )


def poll_tenant(tenant_id: int, session_factory: Callable[[], Session]) -> None:
    with session_factory() as db:
        tenant = db.get(Tenant, tenant_id)
        if tenant is None:
            return
        devices = [
            device
            for site in tenant.sites
            if site.rental_object_id is None
            for device in site.devices
        ]
        collected_at = utc_now()
        _poll_devices(db, devices, collected_at)
        tenant.last_polled_at = collected_at
        db.commit()


def poll_rental_object(rental_object_id: int, session_factory: Callable[[], Session]) -> None:
    with session_factory() as db:
        rental_object = db.get(RentalObject, rental_object_id)
        if rental_object is None:
            return
        devices = [device for site in rental_object.sites for device in site.devices]
        collected_at = utc_now()
        _poll_devices(db, devices, collected_at)
        rental_object.last_polled_at = collected_at
        db.commit()
