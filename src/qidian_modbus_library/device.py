"""The Qidian QDY30A sensor object over a caller-owned Modbus unit."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

from modbus_connection.model import Device, Raw

from .const import RESET_COMMAND, SAVE_COMMAND
from .settings import Settings
from .state import State

if TYPE_CHECKING:
    from modbus_connection import ModbusUnit

STATE = ("state",)
SETTINGS = ("settings",)
ALL = (*STATE, *SETTINGS)


class QidianSensorDevice(Device):
    """One Qidian QDY30A pressure or level sensor on a ``ModbusUnit``."""

    def __init__(self, unit: ModbusUnit) -> None:
        """Create State and Settings without touching the bus."""
        super().__init__(unit)
        self.settings = Settings(unit)
        self.state = State(unit, self.settings)

    async def async_update_state(self) -> None:
        """Read the current measured values; exchange errors pass through."""
        await self.state.async_update()

    async def async_update_settings(self) -> None:
        """Read configuration and its metadata; exchange errors pass through."""
        await self.settings.async_update()

    async def async_save(self) -> None:
        """Send the user-area save command (FC06, ``0x000F = 0``)."""
        await self.modbus_unit.write_register(SAVE_COMMAND, 0)

    async def async_reset(self) -> None:
        """Send the factory-reset command (FC06, ``0x0010 = 1``)."""
        await self.modbus_unit.write_register(RESET_COMMAND, 1)

    async def async_read_raw(self, names: Iterable[str] = ALL) -> Raw:
        """Read the named sub-systems as raw register words for diagnostics."""
        return await super().async_read_raw(names)
