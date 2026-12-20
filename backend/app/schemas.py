from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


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


class PointInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=1, max_length=160)
    register: RegisterConfig
    unit: str = Field(default="", max_length=32)
    comment: str = ""
    enabled: bool = True


class DeviceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=1, max_length=160)
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(default=502, ge=1, le=65535)
    unit_id: int = Field(default=1, ge=0, le=255)
    meter_definition: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_.-]{1,100}$")
    enabled: bool = True
    comment: str = ""
    points: list[PointInput] = Field(default_factory=list)


class MeterInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(default=502, ge=1, le=65535)
    unit_id: int = Field(default=1, ge=0, le=255)
    meter_definition: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_.-]{1,100}$")
    rental_object_id: int | None = Field(default=None, gt=0)
    enabled: bool = True
    comment: str = ""
    points: list[PointInput] | None = Field(default=None)


class SiteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=1, max_length=160)
    address: str = Field(default="", max_length=255)
    comment: str = ""
    rental_object_id: int | None = Field(default=None, gt=0)
    devices: list[DeviceInput] = Field(default_factory=list)


class TenantInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=1, max_length=160)
    interval_minutes: int = Field(default=15, ge=1, le=10080)
    user: str | None = None
    comment: str = ""
    sites: list[SiteInput] = Field(default_factory=list)


class RentalObjectInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=1, max_length=160)
    location: str = Field(default="", max_length=120)
    street: str = Field(default="", max_length=255)
    floor: str = Field(default="", max_length=80)
    level: str = Field(default="", max_length=80)
    renter_id: int = Field(gt=0)
    interval_minutes: int = Field(default=15, ge=1, le=10080)
    sites: list[SiteInput] = Field(default_factory=list)


class ConfigurationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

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
    protocol: Literal["modbus_tcp"] = "modbus_tcp"
    description: str = ""
    documentation_url: str = ""
    defaults: MeterDefaults = Field(default_factory=MeterDefaults)
    points: list[PointInput] = Field(default_factory=list)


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
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.@-]+$")


class RenterCreateInput(RenterFields):
    password: str = Field(min_length=12, max_length=1024)


class RenterUpdateInput(RenterFields):
    password: str | None = Field(default=None, min_length=12, max_length=1024)


class RentalObjectCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    location: str = Field(default="", max_length=120)
    street: str = Field(default="", max_length=255)
    floor: str = Field(default="", max_length=80)
    level: str = Field(default="", max_length=80)
    renter_id: int = Field(gt=0)
    interval_minutes: int = Field(default=15, ge=1, le=10080)
    meter_ids: list[int] | None = Field(default=None)


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)


class UserCreateInput(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.@-]+$")
    password: str = Field(min_length=12, max_length=1024)
