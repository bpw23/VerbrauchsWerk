from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


MeterKind = Literal["strom", "wasser", "gas", "heizung", "luft"]
ReadingMode = Literal["modbus", "manual", "web_api"]


def _validate_meter_number(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("Zählernummer darf nicht leer sein")
    return value


def _validate_connection(model):
    if model.reading_mode != "manual" and model.tenant_reading_enabled:
        raise ValueError("Mieterablesung ist nur für Ablesezähler verfügbar")
    if model.reading_mode == "manual":
        if model.host.strip():
            raise ValueError("Bei Ablesezählern muss Host/IP leer bleiben")
        if any(point.register is not None for point in model.points or []):
            raise ValueError("Manuelle Messpunkte dürfen kein Modbus-Register enthalten")
    elif model.reading_mode == "web_api":
        url = model.host.strip()
        if not url:
            raise ValueError("URL ist für Web-API-Zähler erforderlich")
        if not (url.startswith("http://") or url.startswith("https://")):
            raise ValueError("URL muss mit http:// oder https:// beginnen")
        for index, point in enumerate(model.points or [], start=1):
            if not isinstance(point.register, JsonPathConfig):
                raise ValueError(f"Messpunkt {index}: JSON-Pfad ist erforderlich")
    else:
        if not model.host.strip():
            raise ValueError("Host/IP ist für Modbus-Zähler erforderlich")
        for index, point in enumerate(model.points or [], start=1):
            if not isinstance(point.register, RegisterConfig):
                raise ValueError(f"Messpunkt {index}: Modbus-Register ist erforderlich")
    return model


class RegisterConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: int = Field(ge=0, le=65535)
    function: Literal["holding", "input"] = "holding"
    data_type: Literal["uint16", "int16", "uint32", "int32", "uint64", "int64", "float32", "float64"]
    endian: Literal["big", "little"] = "big"
    word_order: Literal["big", "little"] = "big"
    scale: float = Field(default=1, allow_inf_nan=False)
    offset: float = Field(default=0, allow_inf_nan=False)

    @property
    def register_count(self) -> int:
        return {"uint16": 1, "int16": 1, "uint32": 2, "int32": 2,
                "float32": 2, "uint64": 4, "int64": 4, "float64": 4}[self.data_type]

    @model_validator(mode="after")
    def address_range_fits(self):
        if self.address + self.register_count > 65536:
            raise ValueError("Registerbereich überschreitet die Modbus-Adressgrenze")
        return self


class JsonPathConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    json_path: str = Field(min_length=1, max_length=255)
    scale: float = Field(default=1, allow_inf_nan=False)
    offset: float = Field(default=0, allow_inf_nan=False)

    @field_validator("json_path", mode="before")
    @classmethod
    def validate_json_path(cls, value):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("JSON-Pfad darf nicht leer sein")
        return value.strip()


class PointInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = Field(default=None, gt=0)
    name: str = Field(max_length=160)
    register: RegisterConfig | JsonPathConfig | None = None
    unit: str = Field(default="", max_length=32)
    comment: str = ""
    enabled: bool = True

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Messpunktname darf nicht leer sein")
        return value.strip()


class DeviceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=1, max_length=160)
    meter_number: str = Field(min_length=1, max_length=100)
    kind: MeterKind = "strom"
    reading_mode: ReadingMode = "modbus"
    tenant_reading_enabled: bool = False
    interval_minutes: int = Field(default=15, ge=1, le=10080)
    installation_date: date | None = None
    calibration_years: int | None = Field(default=None, ge=1, le=6)
    host: str = Field(default="", max_length=255)
    port: int = Field(default=502, ge=1, le=65535)
    unit_id: int = Field(default=1, ge=0, le=255)
    meter_definition: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_.-]{1,100}$")
    enabled: bool = True
    comment: str = ""
    points: list[PointInput] = Field(default_factory=list)

    @field_validator("meter_number")
    @classmethod
    def validate_meter_number(cls, value: str) -> str:
        return _validate_meter_number(value)

    @model_validator(mode="after")
    def validate_connection(self):
        return _validate_connection(self)


class MeterInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    meter_number: str = Field(min_length=1, max_length=100)
    kind: MeterKind = "strom"
    reading_mode: ReadingMode = "modbus"
    tenant_reading_enabled: bool = False
    interval_minutes: int = Field(default=15, ge=1, le=10080)
    installation_date: date | None = None
    calibration_years: int | None = Field(default=None, ge=1, le=6)
    host: str = Field(default="", max_length=255)
    port: int = Field(default=502, ge=1, le=65535)
    unit_id: int = Field(default=1, ge=0, le=255)
    meter_definition: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_.-]{1,100}$")
    rental_object_id: int | None = Field(default=None, gt=0)
    enabled: bool = True
    comment: str = ""
    points: list[PointInput] | None = Field(default=None)

    @field_validator("meter_number")
    @classmethod
    def validate_meter_number(cls, value: str) -> str:
        return _validate_meter_number(value)

    @model_validator(mode="after")
    def validate_connection(self):
        return _validate_connection(self)


class MeterStatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decommissioned: bool


class ManualReadingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    point_id: int = Field(gt=0)
    timestamp: datetime
    value: float = Field(allow_inf_nan=False)
    comment: str = Field(default="", max_length=1000)


class ReadingUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timestamp: datetime
    value: float = Field(allow_inf_nan=False)
    comment: str = Field(default="", max_length=1000)


class SiteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=1, max_length=160)
    comment: str = ""
    rental_object_id: int | None = Field(default=None, gt=0)
    devices: list[DeviceInput] = Field(default_factory=list)


class TenantInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=1, max_length=160)
    user: str | None = None
    comment: str = ""
    sites: list[SiteInput] = Field(default_factory=list)


class RentalObjectInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=1, max_length=160)
    floor: str = Field(default="", max_length=80)
    level: str = Field(default="", max_length=80)
    heated_area_sqm: float | None = Field(default=None, gt=0, le=100000, allow_inf_nan=False)
    heating_type: str = Field(default="", max_length=80)
    unit_type: str = Field(default="", max_length=80)
    building_id: int | None = Field(default=None, gt=0)
    renter_id: int | None = Field(default=None, gt=0)
    sites: list[SiteInput] = Field(default_factory=list)


class BuildingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    location: str = Field(default="", max_length=120)
    postal_code: str = Field(default="", max_length=20)
    street: str = Field(default="", max_length=255)
    comment: str = ""


class BuildingConfigInput(BuildingInput):
    id: int | None = Field(default=None, gt=0)


class ConfigurationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    buildings: list[BuildingConfigInput] = Field(default_factory=list)
    tenants: list[TenantInput] = Field(default_factory=list)
    rental_objects: list[RentalObjectInput] = Field(default_factory=list)

    @field_validator("tenants")
    @classmethod
    def unique_tenant_names(cls, tenants):
        names = [tenant.name.casefold() for tenant in tenants]
        if len(names) != len(set(names)):
            raise ValueError("Mieternamen müssen eindeutig sein")
        return tenants


class MeterDefaults(BaseModel):
    model_config = ConfigDict(extra="forbid")

    port: int = Field(default=502, ge=1, le=65535)
    unit_id: int = Field(default=1, ge=0, le=255)


class MeterProfileConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: int = Field(default=1, ge=1)
    protocol: Literal["modbus_tcp", "manual", "web_api"] = "modbus_tcp"
    kind: MeterKind = "strom"
    description: str = ""
    documentation_url: str = ""
    defaults: MeterDefaults = Field(default_factory=MeterDefaults)
    points: list[PointInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_protocol_points(self):
        for index, point in enumerate(self.points, start=1):
            if self.protocol == "modbus_tcp" and not isinstance(point.register, RegisterConfig):
                raise ValueError(f"Messpunkt {index}: Modbus-Register ist erforderlich")
            if self.protocol == "web_api" and not isinstance(point.register, JsonPathConfig):
                raise ValueError(f"Messpunkt {index}: JSON-Pfad ist erforderlich")
            if self.protocol == "manual" and point.register is not None:
                raise ValueError(f"Messpunkt {index}: Manuelle Messpunkte dürfen kein Register enthalten")
        return self


class MeterDefinitionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9_.-]+$")
    name: str = Field(min_length=1, max_length=160)
    manufacturer: str = Field(default="", max_length=120)
    model: str = Field(default="", max_length=120)
    config: MeterProfileConfig


class MeterDefinitionCollection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    definitions: list[MeterDefinitionInput] = Field(default_factory=list)

    @field_validator("definitions")
    @classmethod
    def unique_keys(cls, definitions):
        keys = [definition.key.casefold() for definition in definitions]
        if len(keys) != len(set(keys)):
            raise ValueError("Geräteprofil-Schlüssel müssen eindeutig sein")
        return definitions


class RenterFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first_name: str = Field(min_length=1, max_length=120)
    last_name: str = Field(min_length=1, max_length=120)
    street: str = Field(default="", max_length=255)
    city: str = Field(default="", max_length=120)
    postal_code: str = Field(default="", max_length=20)
    email: str = Field(default="", max_length=255)
    phone: str = Field(default="", max_length=80)
    move_in_date: date | None = None
    move_out_date: date | None = None
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.@-]+$")

    @model_validator(mode="after")
    def validate_dates(self):
        if self.move_in_date and self.move_out_date and self.move_out_date < self.move_in_date:
            raise ValueError("Das Auszugsdatum darf nicht vor dem Einzugsdatum liegen")
        return self


class RenterCreateInput(RenterFields):
    password: str = Field(min_length=12, max_length=1024)
    move_in_date: date = Field(default_factory=date.today)


class RenterUpdateInput(RenterFields):
    username: str | None = Field(default=None, min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.@-]+$")
    password: str | None = Field(default=None, min_length=12, max_length=1024)


class RentalObjectCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    unit_type: str = Field(default="", max_length=80)
    building_id: int | None = Field(default=None, gt=0)
    floor: str = Field(default="", max_length=80)
    level: str = Field(default="", max_length=80)
    heated_area_sqm: float | None = Field(default=None, gt=0, le=100000, allow_inf_nan=False)
    heating_type: str = Field(default="", max_length=80)
    renter_id: int | None = Field(default=None, gt=0)
    meter_ids: list[int] | None = Field(default=None)


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)


class AdminSetupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.@-]+$")
    password: str = Field(min_length=12, max_length=1024)


class PasswordChangeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=1024)


class DatabaseResetInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_delete: Literal[True]
    confirm_backup: Literal[True]


class LoggingSettingsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exclude_modbus_no_response: bool = True


class LoginSettingsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token_expire_minutes: int = Field(ge=5, le=43200)


class DwdMonthInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month: int = Field(ge=1, le=12)
    degree_days: float | None = Field(default=None, ge=0, le=2000, allow_inf_nan=False)
    heating_days: float | None = Field(default=None, ge=0, le=31, allow_inf_nan=False)


class DwdSettingsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    year: int = Field(ge=2010, le=2100)
    station_id: str = Field(default="", max_length=32)
    station_name: str = Field(default="", max_length=160)
    source_url: str = Field(default="", max_length=500)
    months: list[DwdMonthInput] = Field(default_factory=list)


class DwdFetchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    year: int = Field(ge=2010, le=2100)
    station_id: str = Field(default="", max_length=32)


class HeizspiegelRowInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    energy_source: str = Field(min_length=1, max_length=120)
    area_class: str = Field(min_length=1, max_length=120)
    low: float | None = Field(default=None, ge=0, le=10000, allow_inf_nan=False)
    medium: float | None = Field(default=None, ge=0, le=10000, allow_inf_nan=False)
    high: float | None = Field(default=None, ge=0, le=10000, allow_inf_nan=False)
    very_high: float | None = Field(default=None, ge=0, le=10000, allow_inf_nan=False)


class HeizspiegelSettingsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    year: int = Field(ge=2000, le=2100)
    edition: str = Field(default="", max_length=120)
    source_url: str = Field(default="", max_length=500)
    rows: list[HeizspiegelRowInput] = Field(default_factory=list)


class HeizspiegelFetchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_url: str = Field(default="", max_length=500)


class SoftwareUpdateRunInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_update: Literal[True]
    confirm_release_notes: Literal[True]
    create_backups: bool = True
    update_packages: bool = False


class UserFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.@-]+$")
    is_admin: bool = False
    renter_id: int | None = Field(default=None, gt=0)
    is_active: bool = True

    @model_validator(mode="after")
    def validate_assignment(self):
        if self.is_admin and self.renter_id is not None:
            raise ValueError("Administratoren dürfen keinem Mieter zugeordnet sein")
        if not self.is_admin and self.renter_id is None:
            raise ValueError("Lesezugänge müssen einem Mieter zugeordnet sein")
        return self


class UserCreateInput(UserFields):
    password: str = Field(min_length=12, max_length=1024)


class UserUpdateInput(UserFields):
    password: str | None = Field(default=None, min_length=12, max_length=1024)


class InvoiceTextBlockInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    text: str = Field(min_length=1, max_length=2000)
    position: Literal["header", "footer"] = "header"

    @field_validator("name", "text")
    @classmethod
    def validate_not_blank(cls, value):
        if not value.strip():
            raise ValueError("Textbaustein darf nicht leer sein")
        return value


class InvoiceSettingsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issuer_name: str = Field(default="", max_length=160)
    issuer_street: str = Field(default="", max_length=255)
    issuer_postal_code: str = Field(default="", max_length=20)
    issuer_city: str = Field(default="", max_length=120)
    issuer_email: str = Field(default="", max_length=255)
    issuer_phone: str = Field(default="", max_length=80)
    admin_email: str = Field(default="", max_length=255)
    auto_monthly_invoices: bool = False
    auto_yearly_invoices: bool = False
    invoice_text_blocks: list[InvoiceTextBlockInput] = Field(default_factory=list)
    smtp_host: str | None = Field(default=None, max_length=255)
    smtp_port: int | None = Field(default=None, ge=1, le=65535)
    smtp_username: str | None = Field(default=None, max_length=255)
    smtp_use_tls: bool | None = None
    smtp_use_ssl: bool | None = None
    smtp_from: str | None = Field(default=None, max_length=255)
    email_greeting: str | None = Field(default=None, max_length=255)
    email_name: str | None = Field(default=None, max_length=255)


class InvoiceGenerateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    renter_id: int | None = Field(default=None, gt=0)
    invoice_type: Literal["monthly", "yearly"]
    year: int = Field(ge=2000, le=2100)
    month: int | None = Field(default=None, ge=1, le=12)
    include_previous_year: bool = False
    header_text: str = Field(default="", max_length=2000)
    footer_text: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def validate_period(self):
        if self.invoice_type == "monthly" and self.month is None:
            raise ValueError("Für eine Monatsabrechnung ist ein Monat erforderlich")
        if self.invoice_type == "yearly" and self.month is not None:
            raise ValueError("Eine Jahresabrechnung darf keinen Monat enthalten")
        return self
