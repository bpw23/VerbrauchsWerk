from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, JSON, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="user")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    temporary_lock_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    permanently_locked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    renter_id: Mapped[int | None] = mapped_column(
        ForeignKey("renters.id", ondelete="SET NULL"), nullable=True, index=True
    )


class Renter(Base):
    __tablename__ = "renters"

    id: Mapped[int] = mapped_column(primary_key=True)
    first_name: Mapped[str] = mapped_column(String(120))
    last_name: Mapped[str] = mapped_column(String(120), index=True)
    street: Mapped[str] = mapped_column(String(255), default="")
    city: Mapped[str] = mapped_column(String(120), default="")
    postal_code: Mapped[str] = mapped_column(String(20), default="")
    email: Mapped[str] = mapped_column(String(255), default="")
    phone: Mapped[str] = mapped_column(String(80), default="")
    move_in_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    move_out_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), unique=True, nullable=True
    )
    user: Mapped[User | None] = relationship(foreign_keys=[user_id])
    rental_objects: Mapped[list["RentalObject"]] = relationship(back_populates="renter")


class Building(Base):
    __tablename__ = "buildings"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), index=True)
    location: Mapped[str] = mapped_column(String(120), default="")
    postal_code: Mapped[str] = mapped_column(String(20), default="")
    street: Mapped[str] = mapped_column(String(255), default="")
    comment: Mapped[str] = mapped_column(Text, default="")
    rental_objects: Mapped[list["RentalObject"]] = relationship(back_populates="building")


class RentalObject(Base):
    __tablename__ = "rental_objects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), index=True)
    unit_type: Mapped[str] = mapped_column(String(80), default="")
    building_id: Mapped[int | None] = mapped_column(
        ForeignKey("buildings.id", ondelete="SET NULL"), nullable=True, index=True
    )
    building: Mapped[Building | None] = relationship(back_populates="rental_objects")
    location: Mapped[str] = mapped_column(String(120), default="")
    street: Mapped[str] = mapped_column(String(255), default="")
    floor: Mapped[str] = mapped_column(String(80), default="")
    level: Mapped[str] = mapped_column(String(80), default="")
    heated_area_sqm: Mapped[float | None] = mapped_column(Float, nullable=True)
    heating_type: Mapped[str] = mapped_column(String(80), default="")
    renter_id: Mapped[int | None] = mapped_column(
        ForeignKey("renters.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    renter: Mapped[Renter | None] = relationship(back_populates="rental_objects")
    sites: Mapped[list["Site"]] = relationship(back_populates="rental_object", cascade="all, delete-orphan")


class MeterDefinition(Base):
    __tablename__ = "meter_definitions"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    manufacturer: Mapped[str] = mapped_column(String(120), default="")
    model: Mapped[str] = mapped_column(String(120), default="")
    kind: Mapped[str] = mapped_column(String(16), default="strom")
    config: Mapped[dict] = mapped_column(JSON)


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    comment: Mapped[str] = mapped_column(Text, default="")
    sites: Mapped[list["Site"]] = relationship(back_populates="tenant", cascade="all, delete-orphan")
    user: Mapped[User | None] = relationship()


class Site(Base):
    __tablename__ = "sites"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    address: Mapped[str] = mapped_column(String(255), default="")
    comment: Mapped[str] = mapped_column(Text, default="")
    tenant: Mapped[Tenant] = relationship(back_populates="sites")
    rental_object_id: Mapped[int | None] = mapped_column(
        ForeignKey("rental_objects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    rental_object: Mapped[RentalObject | None] = relationship(back_populates="sites")
    devices: Mapped[list["Device"]] = relationship(back_populates="site", cascade="all, delete-orphan")


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    meter_number: Mapped[str] = mapped_column(String(100), default="")
    kind: Mapped[str] = mapped_column(String(16), default="strom")
    reading_mode: Mapped[str] = mapped_column(String(16), default="modbus")
    tenant_reading_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    interval_minutes: Mapped[int] = mapped_column(Integer, default=15)
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    installation_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    calibration_years: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decommissioned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    host: Mapped[str] = mapped_column(String(255), default="")
    port: Mapped[int] = mapped_column(Integer, default=502)
    unit_id: Mapped[int] = mapped_column(Integer, default=1)
    meter_definition_id: Mapped[int | None] = mapped_column(
        ForeignKey("meter_definitions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    comment: Mapped[str] = mapped_column(Text, default="")
    site: Mapped[Site] = relationship(back_populates="devices")
    meter_definition: Mapped[MeterDefinition | None] = relationship()
    points: Mapped[list["MeasurementPoint"]] = relationship(
        back_populates="device", cascade="all, delete-orphan"
    )


class MeasurementPoint(Base):
    __tablename__ = "measurement_points"

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    register: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    unit: Mapped[str] = mapped_column(String(32), default="")
    comment: Mapped[str] = mapped_column(Text, default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    device: Mapped[Device] = relationship(back_populates="points")
    readings: Mapped[list["Reading"]] = relationship(back_populates="point", cascade="all, delete-orphan")


class Reading(Base):
    __tablename__ = "readings"
    __table_args__ = (Index("ix_readings_point_timestamp", "point_id", "timestamp"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    point_id: Mapped[int] = mapped_column(ForeignKey("measurement_points.id", ondelete="CASCADE"), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    value: Mapped[float] = mapped_column(Float)
    comment: Mapped[str] = mapped_column(Text, default="")
    point: Mapped[MeasurementPoint] = relationship(back_populates="readings")


class AppMetadata(Base):
    __tablename__ = "app_metadata"

    key: Mapped[str] = mapped_column(String(255), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class LogEntry(Base):
    __tablename__ = "log_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    level: Mapped[str] = mapped_column(String(16), index=True)
    category: Mapped[str] = mapped_column(String(32), default="data_source", index=True)
    source: Mapped[str] = mapped_column(String(80), default="application")
    message: Mapped[str] = mapped_column(Text)
    device_id: Mapped[int | None] = mapped_column(
        ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True
    )
    device_name: Mapped[str] = mapped_column(String(160), default="")


class InvoiceSettings(Base):
    __tablename__ = "invoice_settings"

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    issuer_name: Mapped[str] = mapped_column(String(160), default="")
    issuer_street: Mapped[str] = mapped_column(String(255), default="")
    issuer_postal_code: Mapped[str] = mapped_column(String(20), default="")
    issuer_city: Mapped[str] = mapped_column(String(120), default="")
    issuer_email: Mapped[str] = mapped_column(String(255), default="")
    issuer_phone: Mapped[str] = mapped_column(String(80), default="")
    admin_email: Mapped[str] = mapped_column(String(255), default="")
    auto_monthly_invoices: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    auto_yearly_invoices: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    smtp_host: Mapped[str | None] = mapped_column(String(255), nullable=True)
    smtp_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    smtp_username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    smtp_use_tls: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    smtp_use_ssl: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    smtp_from: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email_greeting: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    invoice_text_blocks: Mapped[list[dict] | None] = mapped_column(JSON, default=list, nullable=True)


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(primary_key=True)
    renter_id: Mapped[int | None] = mapped_column(
        ForeignKey("renters.id", ondelete="SET NULL"), nullable=True, index=True
    )
    renter_name: Mapped[str] = mapped_column(String(240), default="")
    rental_object_names: Mapped[str] = mapped_column(Text, default="")
    invoice_type: Mapped[str] = mapped_column(String(16))
    year: Mapped[int] = mapped_column(Integer)
    month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    header_text: Mapped[str] = mapped_column(Text, default="")
    footer_text: Mapped[str] = mapped_column(Text, default="")
    filename: Mapped[str] = mapped_column(String(255), default="")
    pdf_content: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    email_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
