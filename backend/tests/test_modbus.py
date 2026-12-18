import pytest
from pydantic import ValidationError

from app.modbus import decode_registers
from app.schemas import RegisterConfig


def register_config(**overrides):
    return RegisterConfig.model_validate({
        "address": 100,
        "function": "holding",
        "data_type": "uint16",
        **overrides,
    })


def test_decodes_scaled_uint16():
    assert decode_registers([1234], register_config(scale=0.1, offset=2)) == pytest.approx(125.4)


def test_decodes_float32_with_little_word_order():
    config = register_config(data_type="float32", word_order="little")
    assert decode_registers([0x0000, 0x4120], config) == pytest.approx(10.0)


def test_rejects_register_range_overflow():
    with pytest.raises(ValidationError, match="Adressgrenze"):
        register_config(address=65535, data_type="uint32")


def test_rejects_non_finite_measurement():
    config = register_config(data_type="float32")
    with pytest.raises(ValueError, match="nicht endlich"):
        decode_registers([0x7FC0, 0x0000], config)
