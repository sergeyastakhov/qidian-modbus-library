"""Mock Modbus fixture with the documented QDY30A defaults."""

from __future__ import annotations

import pytest
from modbus_connection.mock import MockModbusConnection, MockModbusUnit


@pytest.fixture
def unit() -> MockModbusUnit:
    """Return an in-memory unit seeded with the HF-1 factory settings."""
    mock_unit = MockModbusConnection().for_unit(1)
    mock_unit.holding.update(
        {
            0x0000: 1,
            0x0001: 3,
            0x0002: 17,
            0x0003: 1,
            0x0004: 0,
            0x0005: 0,
            0x0006: 5000,
            0x000C: 0,
            0x0016: [0x0000, 0x0000],
            0x0025: 0,
        }
    )
    return mock_unit
