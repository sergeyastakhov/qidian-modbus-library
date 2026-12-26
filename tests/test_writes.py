"""Validated writes, readback of the zero offset and bus line changes."""

from __future__ import annotations

from typing import Any

import pytest
from modbus_connection import ModbusTimeoutError
from modbus_connection.mock import MockModbusConnection, MockModbusUnit, WriteEvent

from qidian_modbus_library import (
    BaudCode,
    Parity,
    QidianError,
    QidianSensorDevice,
    Settings,
    WriteVerificationError,
)


def writes(unit: MockModbusUnit) -> list[WriteEvent]:
    """Capture writes that have passed through the mock unit."""
    seen: list[WriteEvent] = []
    unit.on_write(seen.append)
    return seen


def copy_to_unit(source: MockModbusUnit, target_id: int) -> MockModbusUnit:
    """Clone the register stores into a fresh unit, as a caller would reconnect."""
    connection = MockModbusConnection()
    target = connection.for_unit(target_id)
    target.holding.update(source.holding)
    return target


def test_settings_has_only_four_typed_write_methods() -> None:
    """There is no string-dispatched async_write(name, value)."""
    names = sorted(name for name in dir(Settings) if name.startswith("async_write"))

    assert names == [
        "async_write_address",
        "async_write_baud_code",
        "async_write_parity",
        "async_write_zero_offset",
    ]
    assert not hasattr(Settings, "async_write")


@pytest.mark.parametrize("value", [0, 256])
async def test_address_out_of_range_is_refused_before_the_bus(
    unit: MockModbusUnit, value: int
) -> None:
    """An invalid address raises ValueError without a write or a read."""
    device = QidianSensorDevice(unit)
    seen = writes(unit)

    with pytest.raises(ValueError, match="between 1 and 255"):
        await device.settings.async_write_address(value)

    assert seen == []
    assert unit.read_events == []
    assert unit.holding[0x0000] == 1


@pytest.mark.parametrize("value", [-1, 8, "fast", True])
async def test_baud_code_is_validated_before_the_bus(unit: MockModbusUnit, value: Any) -> None:
    """Only a BaudCode in the declared number range reaches the encoder."""
    device = QidianSensorDevice(unit)
    seen = writes(unit)

    with pytest.raises(ValueError):
        await device.settings.async_write_baud_code(value)

    assert seen == []
    assert unit.read_events == []
    assert unit.holding[0x0001] == 3


@pytest.mark.parametrize("value", [-1, 3, "odd", True])
async def test_parity_is_validated_before_the_bus(unit: MockModbusUnit, value: Any) -> None:
    """Only 0, 1 or 2 are valid parity codes."""
    device = QidianSensorDevice(unit)
    seen = writes(unit)

    with pytest.raises(ValueError):
        await device.settings.async_write_parity(value)

    assert seen == []
    assert unit.read_events == []
    assert unit.holding[0x0025] == 0


@pytest.mark.parametrize("value", [-3276.9, 3276.8, "2.5", True, float("nan"), float("inf")])
async def test_zero_offset_is_validated_before_the_bus(unit: MockModbusUnit, value: Any) -> None:
    """The scaled offset is checked against the signed-16 raw range."""
    device = QidianSensorDevice(unit)
    await device.async_update_settings()
    seen = writes(unit)
    reads = len(unit.read_events)

    with pytest.raises(ValueError):
        await device.settings.async_write_zero_offset(value)

    assert seen == []
    assert len(unit.read_events) == reads
    assert unit.holding[0x000C] == 0


async def test_zero_offset_requires_the_decimal_scale(unit: MockModbusUnit) -> None:
    """A converted write cannot be encoded before Settings has been read."""
    device = QidianSensorDevice(unit)
    seen = writes(unit)

    with pytest.raises(ValueError, match="decimal_places is unknown"):
        await device.settings.async_write_zero_offset(2.5)

    assert seen == []
    assert unit.read_events == []
    assert unit.holding[0x000C] == 0


async def test_direct_component_write_cannot_bypass_the_validator(
    unit: MockModbusUnit,
) -> None:
    """The field itself carries the same limit as its SettingSpec."""
    device = QidianSensorDevice(unit)
    seen = writes(unit)

    with pytest.raises(ValueError, match="between 0 and 2"):
        await device.settings.write("parity", 3)

    assert seen == []
    assert unit.read_events == []


async def test_raw_diagnostic_fields_are_not_writable(unit: MockModbusUnit) -> None:
    """The raw offset register is a diagnostic, not a second write API."""
    device = QidianSensorDevice(unit)
    seen = writes(unit)

    with pytest.raises(AttributeError, match="read-only"):
        await device.settings.write("zero_offset_raw", 25)

    assert seen == []
    assert unit.read_events == []


async def test_zero_offset_is_confirmed_and_refreshes_settings(
    unit: MockModbusUnit,
) -> None:
    """FC06 is followed by one Settings readback."""
    device = QidianSensorDevice(unit)
    await device.async_update_settings()
    seen = writes(unit)
    reads = len(unit.read_events)

    assert await device.settings.async_write_zero_offset(2.5) is None

    assert seen == [WriteEvent("holding", 0x000C, [25], 0x06)]
    assert [event.address for event in unit.read_events[reads:]] == [
        0x0000,
        0x0005,
        0x000C,
        0x0025,
    ]
    assert all(event.register_type == "holding" for event in unit.read_events[reads:])
    assert device.settings.zero_offset_raw == 25
    assert device.settings.zero_offset == 2.5


async def test_zero_offset_negative_value_round_trips(unit: MockModbusUnit) -> None:
    """A signed offset is encoded as a 16-bit two's-complement register value."""
    device = QidianSensorDevice(unit)
    await device.async_update_settings()
    seen = writes(unit)

    await device.settings.async_write_zero_offset(-1.0)

    assert seen == [WriteEvent("holding", 0x000C, [0xFFF6], 0x06)]
    assert device.settings.zero_offset_raw == -10
    assert device.settings.zero_offset == -1.0


@pytest.mark.parametrize(
    ("decimals", "value", "raw", "word"),
    [
        (0, 25.0, 25, 25),
        (2, 12.34, 1234, 1234),
        (4, -0.0007, -7, 0xFFF9),
    ],
)
async def test_zero_offset_conversion_follows_decimal_places(
    unit: MockModbusUnit, decimals: int, value: float, raw: int, word: int
) -> None:
    """The inverse scale uses the decimal places of the current Settings read."""
    unit.holding[0x0003] = decimals
    device = QidianSensorDevice(unit)
    await device.async_update_settings()
    seen = writes(unit)

    await device.settings.async_write_zero_offset(value)

    assert seen == [WriteEvent("holding", 0x000C, [word], 0x06)]
    assert device.settings.zero_offset_raw == raw
    assert device.settings.zero_offset == pytest.approx(value)


async def test_zero_offset_mismatch_raises_verification_error(
    unit: MockModbusUnit,
) -> None:
    """A stored value different from the request is not reported as success."""
    device = QidianSensorDevice(unit)
    await device.async_update_settings()
    seen = writes(unit)
    reads = len(unit.read_events)
    unit.on_write(lambda event: unit.holding.__setitem__(event.address, 24))

    with pytest.raises(WriteVerificationError) as caught:
        await device.settings.async_write_zero_offset(2.5)

    assert isinstance(caught.value, QidianError)
    assert caught.value.field == "zero_offset"
    assert caught.value.requested == 2.5
    assert caught.value.stored == 2.4
    assert device.settings.zero_offset_raw == 24
    assert len(seen) == 1
    assert seen[0].address == 0x000C
    assert [event.address for event in unit.read_events[reads:]] == [
        0x0000,
        0x0005,
        0x000C,
        0x0025,
    ]


async def test_zero_offset_transport_error_is_not_wrapped(
    unit: MockModbusUnit,
) -> None:
    """A write timeout stays a modbus-connection error."""
    error = ModbusTimeoutError("no answer")
    unit.fail_write(0x000C, error)
    device = QidianSensorDevice(unit)
    await device.async_update_settings()
    reads = len(unit.read_events)

    with pytest.raises(ModbusTimeoutError) as caught:
        await device.settings.async_write_zero_offset(2.5)

    assert caught.value is error
    assert device.settings.zero_offset_raw == 0
    assert len(unit.read_events) == reads


async def test_address_write_is_one_fc06_without_a_readback(
    unit: MockModbusUnit,
) -> None:
    """The old link is no longer used after the address changes."""
    device = QidianSensorDevice(unit)
    await device.async_update_settings()
    seen = writes(unit)
    reads = len(unit.read_events)

    await device.settings.async_write_address(2)

    assert seen == [WriteEvent("holding", 0x0000, [2], 0x06)]
    assert len(unit.read_events) == reads
    assert device.settings.address == 1
    assert device.modbus_unit is unit

    new_device = QidianSensorDevice(copy_to_unit(unit, 2))
    await new_device.async_update_settings()
    assert new_device.settings.address == 2


async def test_baud_code_write_is_one_fc06_without_a_readback(
    unit: MockModbusUnit,
) -> None:
    """The baud register is data; the caller reconnects with a new unit."""
    device = QidianSensorDevice(unit)
    await device.async_update_settings()
    seen = writes(unit)
    reads = len(unit.read_events)

    await device.settings.async_write_baud_code(BaudCode.BPS_19200)

    assert seen == [WriteEvent("holding", 0x0001, [4], 0x06)]
    assert len(unit.read_events) == reads
    assert device.settings.baudrate == 9600
    assert device.modbus_unit is unit

    new_device = QidianSensorDevice(copy_to_unit(unit, 1))
    await new_device.async_update_settings()
    assert new_device.settings.baud_code is BaudCode.BPS_19200
    assert new_device.settings.baudrate == 19200


async def test_parity_write_is_one_fc06_without_a_readback(
    unit: MockModbusUnit,
) -> None:
    """Parity is written alone because FC16 does not perform this change."""
    device = QidianSensorDevice(unit)
    await device.async_update_settings()
    seen = writes(unit)
    reads = len(unit.read_events)

    await device.settings.async_write_parity(Parity.ODD)

    assert seen == [WriteEvent("holding", 0x0025, [1], 0x06)]
    assert len(unit.read_events) == reads
    assert device.settings.parity is Parity.NONE
    assert device.modbus_unit is unit

    new_device = QidianSensorDevice(copy_to_unit(unit, 1))
    await new_device.async_update_settings()
    assert new_device.settings.parity is Parity.ODD


async def test_user_parameter_writes_do_not_save_implicitly(unit: MockModbusUnit) -> None:
    """Saving is an explicit device command, never part of a parameter write."""
    device = QidianSensorDevice(unit)
    await device.async_update_settings()
    seen = writes(unit)

    await device.settings.async_write_zero_offset(1.0)
    await device.settings.async_write_address(2)
    await device.settings.async_write_baud_code(BaudCode.BPS_19200)
    await device.settings.async_write_parity(Parity.ODD)

    assert [event.address for event in seen] == [0x000C, 0x0000, 0x0001, 0x0025]
    assert all(event.function_code == 0x06 for event in seen)
