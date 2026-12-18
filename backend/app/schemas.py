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
    enabled: bool = True
    comment: str = ""
    points: list[PointInput] = Field(default_factory=list)


class SiteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=1, max_length=160)
    address: str = Field(default="", max_length=255)
    comment: str = ""
    devices: list[DeviceInput] = Field(default_factory=list)


class TenantInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=1, max_length=160)
    interval_minutes: int = Field(default=15, ge=1, le=10080)
    user: str | None = None
    comment: str = ""
    sites: list[SiteInput] = Field(default_factory=list)


class ConfigurationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenants: list[TenantInput]

    @field_validator("tenants")
    @classmethod
    def unique_tenant_names(cls, tenants):
        names = [tenant.name.casefold() for tenant in tenants]
        if len(names) != len(set(names)):
            raise ValueError("Mieternamen müssen eindeutig sein")
        return tenants


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)


class UserCreateInput(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.@-]+$")
    password: str = Field(min_length=12, max_length=1024)
