"""State decoding, the derived value and the exact read plan."""

from __future__ import annotations

import pytest
from modbus_connection import ModbusTimeoutError
from modbus_connection.mock import MockModbusUnit, ReadEvent, WriteEvent

from qidian_modbus_library import QidianSensorDevice


async def test_state_fields_are_none_before_the_first_read(unit: MockModbusUnit) -> None:
    """A new component exposes no invented readings."""
    device = QidianSensorDevice(unit)

    assert device.state.value_int is None
    assert device.state.value_float is None
    assert device.state.value is None


async def test_state_update_reads_only_the_two_measurement_blocks(unit: MockModbusUnit) -> None:
    """State uses one single-word read and one two-word read, and no write."""
    writes: list[WriteEvent] = []
    unit.on_write(writes.append)
    device = QidianSensorDevice(unit)

    assert await device.async_update_state() is None

    assert unit.read_events == [
        ReadEvent("holding", 0x0004, 1),
        ReadEvent("holding", 0x0016, 2),
    ]
    assert writes == []


async def test_value_int_is_signed_and_not_scaled(unit: MockModbusUnit) -> None:
    """The hardware's signed 16-bit word reaches the caller unchanged."""
    unit.holding[0x0004] = 0x0011
    device = QidianSensorDevice(unit)

    await device.async_update_state()

    assert device.state.value_int == 17
    assert isinstance(device.state.value_int, int)


async def test_value_int_decodes_negative_two_complement(unit: MockModbusUnit) -> None:
    """A word above 0x7FFF is a negative signed value."""
    unit.holding[0x0004] = 0xFFFF
    device = QidianSensorDevice(unit)

    await device.async_update_state()

    assert device.state.value_int == -1


async def test_value_float_is_big_endian_abcd(unit: MockModbusUnit) -> None:
    """The float field combines the two words in AB CD order."""
    unit.holding[0x0016] = [0x3EC1, 0x4B66]
    device = QidianSensorDevice(unit)

    await device.async_update_state()

    assert device.state.value_float == pytest.approx(0.377528)
    assert device.state.value_int == 0


async def test_value_float_keeps_a_negative_sign(unit: MockModbusUnit) -> None:
    """The additional float is not clamped to zero like the integer."""
    unit.holding[0x0016] = [0xBF1F, 0x5A4D]
    device = QidianSensorDevice(unit)

    await device.async_update_state()

    assert device.state.value_float == pytest.approx(-0.622472)
    assert device.state.value_float is not None


async def test_nan_float_has_no_value(unit: MockModbusUnit) -> None:
    """An undefined float is missing data, not a zero measurement."""
    unit.holding[0x0016] = [0x7FC0, 0x0000]
    device = QidianSensorDevice(unit)

    await device.async_update_state()

    assert device.state.value_float is None


async def test_value_is_none_until_the_decimal_scale_is_read(unit: MockModbusUnit) -> None:
    """State alone does not obtain Settings or guess a decimal point."""
    unit.holding[0x0004] = 4
    unit.holding[0x0016] = [0x3EC1, 0x4B66]
    device = QidianSensorDevice(unit)
    await device.async_update_state()
    reads_after_state = len(unit.read_events)

    assert device.state.value_int == 4
    assert device.state.value_float == pytest.approx(0.377528)
    assert device.state.value is None
    assert len(unit.read_events) == reads_after_state

    await device.async_update_settings()
    reads_after_settings = len(unit.read_events)

    assert device.state.value == 0.4
    assert len(unit.read_events) == reads_after_settings


@pytest.mark.parametrize(
    ("decimals", "raw", "expected"),
    [
        (0, 17, 17.0),
        (1, 4, 0.4),
        (2, 1234, 12.34),
        (3, 1234, 1.234),
        (4, -7, -0.0007),
    ],
)
async def test_value_uses_decimal_places(
    unit: MockModbusUnit, decimals: int, raw: int, expected: float
) -> None:
    """The integer is divided by ten to the configured power."""
    unit.holding[0x0003] = decimals
    unit.holding[0x0004] = raw & 0xFFFF
    device = QidianSensorDevice(unit)

    await device.async_update_settings()
    await device.async_update_state()

    assert device.settings.decimal_places == decimals
    assert device.state.value == pytest.approx(expected)
    assert isinstance(device.state.value, float)


async def test_value_does_not_use_the_float_register(unit: MockModbusUnit) -> None:
    """The primary value follows value_int, not the more precise float."""
    unit.holding[0x0003] = 1
    unit.holding[0x0004] = 4
    unit.holding[0x0016] = [0x3EC1, 0x4B66]
    device = QidianSensorDevice(unit)

    await device.async_update_settings()
    await device.async_update_state()

    assert device.state.value == 0.4
    assert device.state.value != pytest.approx(0.377528)


async def test_negative_float_does_not_change_the_primary_value(unit: MockModbusUnit) -> None:
    """The clamped integer yields 0.0 while the float keeps its negative sign."""
    unit.holding[0x0003] = 1
    unit.holding[0x0004] = 0
    unit.holding[0x0016] = [0xBF1F, 0x5A4D]
    device = QidianSensorDevice(unit)

    await device.async_update_settings()
    await device.async_update_state()
    reads = len(unit.read_events)

    assert device.state.value_float == pytest.approx(-0.622472)
    assert device.state.value == 0.0
    assert isinstance(device.state.value, float)
    assert len(unit.read_events) == reads


async def test_invalid_decimal_scale_leaves_value_none(unit: MockModbusUnit) -> None:
    """A code outside 0-4 is not a safe scale to calculate with."""
    unit.holding[0x0003] = 5
    unit.holding[0x0004] = 17
    device = QidianSensorDevice(unit)

    await device.async_update_settings()
    await device.async_update_state()

    assert device.settings.decimal_places == 5
    assert device.state.value_int == 17
    assert device.state.value is None


async def test_state_update_propagates_a_timeout(unit: MockModbusUnit) -> None:
    """Exchange errors pass through instead of becoming a zero reading."""
    error = ModbusTimeoutError("no answer")
    unit.fail_read(0x0004, error)
    device = QidianSensorDevice(unit)

    with pytest.raises(ModbusTimeoutError) as caught:
        await device.async_update_state()

    assert caught.value is error
    assert device.state.value_int is None
