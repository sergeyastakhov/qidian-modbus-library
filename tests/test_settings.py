"""Settings decoding, field metadata and typed register ranges."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest
from modbus_connection.mock import MockModbusUnit, ReadEvent, WriteEvent

from qidian_modbus_library import (
    BaudCode,
    MeasurementUnit,
    Parity,
    QidianSensorDevice,
    Settings,
    SettingSpec,
)


async def test_settings_fields_are_none_before_the_first_read(unit: MockModbusUnit) -> None:
    """An unread Settings object does not invent defaults."""
    settings = QidianSensorDevice(unit).settings

    assert settings.address is None
    assert settings.baud_code is None
    assert settings.baudrate is None
    assert settings.unit is None
    assert settings.decimal_places is None
    assert settings.range_zero_raw is None
    assert settings.range_full_raw is None
    assert settings.zero_offset_raw is None
    assert settings.range_zero is None
    assert settings.range_full is None
    assert settings.zero_offset is None
    assert settings.parity is None


async def test_settings_update_reads_only_the_four_documented_blocks(
    unit: MockModbusUnit,
) -> None:
    """Settings uses FC03 reads in four blocks and never reads 0x0004."""
    writes: list[WriteEvent] = []
    unit.on_write(writes.append)
    device = QidianSensorDevice(unit)

    assert await device.async_update_settings() is None

    assert unit.read_events == [
        ReadEvent("holding", 0x0000, 4),
        ReadEvent("holding", 0x0005, 2),
        ReadEvent("holding", 0x000C, 1),
        ReadEvent("holding", 0x0025, 1),
    ]
    assert writes == []


async def test_settings_decodes_all_eight_fields(unit: MockModbusUnit) -> None:
    """Each Settings register reaches its typed attribute with the right value."""
    device = QidianSensorDevice(unit)

    await device.async_update_settings()

    assert device.settings.address == 1
    assert device.settings.baud_code is BaudCode.BPS_9600
    assert device.settings.baudrate == 9600
    assert device.settings.unit is MeasurementUnit.CM
    assert device.settings.decimal_places == 1
    assert type(device.settings.decimal_places) is int
    assert device.settings.range_zero_raw == 0
    assert device.settings.range_full_raw == 5000
    assert device.settings.zero_offset_raw == 0
    assert device.settings.range_zero == 0.0
    assert device.settings.range_full == 500.0
    assert device.settings.zero_offset == 0.0
    assert device.settings.parity is Parity.NONE


async def test_settings_decodes_mhg_and_alternate_parity(unit: MockModbusUnit) -> None:
    """Code 11 is the library's mHg unit; parity 1 is odd."""
    unit.holding[0x0001] = 0
    unit.holding[0x0002] = 11
    unit.holding[0x0025] = 1
    device = QidianSensorDevice(unit)

    await device.async_update_settings()

    assert MeasurementUnit.MHG.value == 11
    assert device.settings.unit is MeasurementUnit.MHG
    assert device.settings.baud_code is BaudCode.BPS_1200
    assert device.settings.baudrate == 1200
    assert device.settings.parity is Parity.ODD


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        (0, 1200),
        (1, 2400),
        (2, 4800),
        (3, 9600),
        (4, 19200),
        (5, 38400),
        (6, 57600),
        (7, 115200),
    ],
)
def test_baud_code_maps_every_speed(code: int, expected: int) -> None:
    """The eight documented codes map to their bit rates."""
    assert BaudCode(code).baudrate == expected


async def test_unknown_enum_codes_decode_to_none(unit: MockModbusUnit) -> None:
    """Undefined enum values are not guessed."""
    unit.holding[0x0001] = 8
    unit.holding[0x0002] = 99
    unit.holding[0x0025] = 9
    device = QidianSensorDevice(unit)

    await device.async_update_settings()

    assert device.settings.baud_code is None
    assert device.settings.baudrate is None
    assert device.settings.unit is None
    assert device.settings.parity is None


def test_every_user_facing_setting_has_matching_metadata(unit: MockModbusUnit) -> None:
    """SettingSpec names and addresses agree with the public setting fields."""
    specs = {spec.name: spec for spec in Settings(unit).setting_specs()}
    fields = Settings.declared_fields

    assert list(specs) == [
        "address",
        "baud_code",
        "unit",
        "decimal_places",
        "range_zero",
        "range_full",
        "zero_offset",
        "parity",
    ]
    for name in ("address", "baud_code", "unit", "decimal_places", "parity"):
        assert specs[name].address == fields[name].address
        assert specs[name].integer is True
    for scaled, raw in (
        ("range_zero", "range_zero_raw"),
        ("range_full", "range_full_raw"),
        ("zero_offset", "zero_offset_raw"),
    ):
        assert specs[scaled].address == fields[raw].address
        assert specs[scaled].integer is False
    assert "zero_offset_raw" not in specs


async def test_scaled_fields_and_specs_follow_the_read_scale(unit: MockModbusUnit) -> None:
    """Raw diagnostic registers are converted and their metadata uses the scale."""
    unit.holding[0x0003] = 2
    unit.holding[0x0005] = 1234
    unit.holding[0x0006] = 5678
    unit.holding[0x000C] = -25
    settings = QidianSensorDevice(unit).settings

    await settings.async_update()

    assert settings.range_zero_raw == 1234
    assert settings.range_full_raw == 5678
    assert settings.zero_offset_raw == -25
    assert settings.range_zero == pytest.approx(12.34)
    assert settings.range_full == pytest.approx(56.78)
    assert settings.zero_offset == pytest.approx(-0.25)

    specs = {spec.name: spec for spec in settings.setting_specs()}
    for name in ("range_zero", "range_full", "zero_offset"):
        spec = specs[name]
        assert spec.minimum == pytest.approx(-327.68)
        assert spec.maximum == pytest.approx(327.67)
        assert spec.step == pytest.approx(0.01)
        assert spec.raw_minimum == -32768
        assert spec.raw_maximum == 32767
        assert spec.unit is None
    assert specs["range_zero"].writable is False
    assert specs["range_full"].writable is False
    assert specs["zero_offset"].writable is True


def test_scaled_specs_have_no_numbers_until_the_scale_is_read(
    unit: MockModbusUnit,
) -> None:
    """Unread decimal_places is not guessed as a scale."""
    specs = {spec.name: spec for spec in Settings(unit).setting_specs()}

    for name in ("range_zero", "range_full", "zero_offset"):
        spec = specs[name]
        assert spec.minimum is None
        assert spec.maximum is None
        assert spec.step is None
        assert spec.raw_minimum == -32768
        assert spec.raw_maximum == 32767
        with pytest.raises(ValueError, match="no scale"):
            spec.coerce(1.5)


async def test_invalid_decimal_scale_keeps_scaled_values_and_specs_unknown(
    unit: MockModbusUnit,
) -> None:
    """A code outside 0-4 is not used to scale settings."""
    unit.holding[0x0003] = 5
    unit.holding[0x0005] = 1234
    settings = QidianSensorDevice(unit).settings

    await settings.async_update()

    assert settings.range_zero is None
    assert settings.range_full is None
    assert settings.zero_offset is None
    specs = {spec.name: spec for spec in settings.setting_specs()}
    for name in ("range_zero", "range_full", "zero_offset"):
        assert specs[name].minimum is None
        assert specs[name].maximum is None
        assert specs[name].step is None


def test_writable_fields_are_in_register_order(unit: MockModbusUnit) -> None:
    """Only the four user parameters are writable, by address."""
    specs = Settings(unit).writable_fields()

    assert [spec.name for spec in specs] == [
        "address",
        "baud_code",
        "zero_offset",
        "parity",
    ]
    assert [spec.address for spec in specs] == [0x0000, 0x0001, 0x000C, 0x0025]


def test_address_spec_carries_limits_and_is_frozen(unit: MockModbusUnit) -> None:
    """The UI can read bounds from the spec and cannot edit them."""
    spec: SettingSpec = Settings(unit).writable_fields()[0]

    assert spec.address == 0
    assert spec.minimum == 1
    assert spec.maximum == 255
    assert spec.step == 1
    assert spec.unit is None
    assert spec.raw_minimum == 1
    assert spec.raw_maximum == 255
    assert spec.integer is True
    assert spec.writable is True
    with pytest.raises(FrozenInstanceError):
        spec.minimum = 0  # type: ignore[misc]


@pytest.mark.parametrize("value", ["1", None, True, 1.5])
def test_setting_spec_rejects_non_integer_values(unit: MockModbusUnit, value: object) -> None:
    """A coarse integer code is not silently parsed from text or floats."""
    spec = Settings(unit).writable_fields()[0]

    with pytest.raises(ValueError):
        spec.coerce(value)


@pytest.mark.parametrize(
    ("name", "value"),
    [("address", 0), ("baud_code", 8), ("parity", 3)],
)
def test_setting_spec_rejects_out_of_range_values(
    unit: MockModbusUnit, name: str, value: int
) -> None:
    """The same metadata bounds protect every writable register."""
    spec = {item.name: item for item in Settings(unit).setting_specs()}[name]

    with pytest.raises(ValueError, match="between"):
        spec.coerce(value)
