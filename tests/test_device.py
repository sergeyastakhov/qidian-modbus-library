"""Device construction, raw diagnostics, commands and exchange errors."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from modbus_connection import IllegalDataValueError, ModbusTimeoutError
from modbus_connection.mock import MockModbusUnit, WriteEvent

from qidian_modbus_library import QidianSensorDevice, Settings, State

ROOT = Path(__file__).resolve().parents[1]


def writes(unit: MockModbusUnit) -> list[WriteEvent]:
    """Capture write events emitted by the unit."""
    seen: list[WriteEvent] = []
    unit.on_write(seen.append)
    return seen


def test_device_creates_both_components_without_io(unit: MockModbusUnit) -> None:
    """Construction does not read or write the bus."""
    seen = writes(unit)

    device = QidianSensorDevice(unit)

    assert isinstance(device.state, State)
    assert isinstance(device.settings, Settings)
    assert device.state._settings is device.settings
    assert unit.read_events == []
    assert seen == []


def test_device_has_no_model_or_firmware_properties(unit: MockModbusUnit) -> None:
    """The common contract does not invent identification data."""
    device = QidianSensorDevice(unit)

    for attribute in ("model", "model_id", "firmware_version", "serial_number"):
        assert not hasattr(device, attribute)
        assert not hasattr(device.settings, attribute)
        assert not hasattr(device.state, attribute)


def test_import_does_not_load_home_assistant() -> None:
    """The package works without Home Assistant in the interpreter."""
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]); "
        "import qidian_modbus_library; print('homeassistant' in sys.modules)"
    )
    env = os.environ.copy()
    result = subprocess.run(
        [sys.executable, "-c", code, str(ROOT / "src")],
        capture_output=True,
        text=True,
        check=True,
        env=env,
    )

    assert result.stdout.strip() == "False"


async def test_raw_snapshot_contains_all_documented_addresses(unit: MockModbusUnit) -> None:
    """The inherited diagnostic dump is keyed by register space and address."""
    unit.holding.update(
        {
            0x0000: 1,
            0x0001: 3,
            0x0002: 17,
            0x0003: 1,
            0x0004: 17,
            0x0005: 12,
            0x0006: 5000,
            0x000C: 25,
            0x0016: [0x3EC1, 0x4B66],
            0x0017: 0x4B66,
            0x0025: 1,
        }
    )
    device = QidianSensorDevice(unit)

    raw = await device.async_read_raw(("state", "settings"))

    assert set(raw) == {"holding"}
    holding = raw["holding"]
    assert {
        0x0000,
        0x0001,
        0x0002,
        0x0003,
        0x0004,
        0x0005,
        0x0006,
        0x000C,
        0x0016,
        0x0017,
        0x0025,
    } <= set(holding)
    assert holding[0x0004] == 17
    assert holding[0x0016] == 0x3EC1
    assert holding[0x0017] == 0x4B66


async def test_raw_snapshot_default_covers_both_components(unit: MockModbusUnit) -> None:
    """Calling async_read_raw without names also reads State and Settings."""
    device = QidianSensorDevice(unit)

    raw = await device.async_read_raw()

    assert set(raw["holding"]) >= {0x0000, 0x0004, 0x0016, 0x0017, 0x0025}


async def test_save_sends_only_one_fc06_write(unit: MockModbusUnit) -> None:
    """Save is explicit and does not read anything back."""
    device = QidianSensorDevice(unit)
    seen = writes(unit)

    assert await device.async_save() is None

    assert seen == [WriteEvent("holding", 0x000F, [0], 0x06)]
    assert unit.read_events == []
    assert device.modbus_unit is unit


async def test_reset_sends_only_one_fc06_write(unit: MockModbusUnit) -> None:
    """Reset is explicit, does not read back and does not reconnect."""
    device = QidianSensorDevice(unit)
    seen = writes(unit)

    assert await device.async_reset() is None

    assert seen == [WriteEvent("holding", 0x0010, [1], 0x06)]
    assert unit.read_events == []
    assert device.modbus_unit is unit


@pytest.mark.parametrize(
    ("method_name", "address", "error"),
    [
        ("async_save", 0x000F, ModbusTimeoutError("save timeout")),
        ("async_reset", 0x0010, IllegalDataValueError("reset refused")),
    ],
)
async def test_save_and_reset_propagate_write_errors(
    unit: MockModbusUnit, method_name: str, address: int, error: Exception
) -> None:
    """A failed command raises the original modbus-connection exception."""
    unit.fail_write(address, error)
    device = QidianSensorDevice(unit)

    with pytest.raises(type(error)) as caught:
        await getattr(device, method_name)()

    assert caught.value is error
    assert unit.read_events == []


async def test_settings_update_propagates_exchange_error(unit: MockModbusUnit) -> None:
    """A failed Settings read does not create a zero-filled snapshot."""
    error = ModbusTimeoutError("settings timeout")
    unit.fail_read(0x0000, error)
    device = QidianSensorDevice(unit)

    with pytest.raises(ModbusTimeoutError) as caught:
        await device.async_update_settings()

    assert caught.value is error
    assert device.settings.address is None


async def test_user_write_exception_is_not_wrapped(unit: MockModbusUnit) -> None:
    """An exception reply from FC06 keeps its modbus-connection type."""
    error = IllegalDataValueError("refused parity")
    unit.fail_write(0x0025, error)
    device = QidianSensorDevice(unit)

    with pytest.raises(IllegalDataValueError) as caught:
        await device.settings.async_write_parity(1)

    assert caught.value is error
