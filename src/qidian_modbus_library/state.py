"""Measured values of the QDY30A and their derived display value."""

from __future__ import annotations

from typing import TYPE_CHECKING

from modbus_connection.model import Component, Range, RegisterSpace, float32, integer

from .const import MAX_DECIMAL_PLACES, VALUE_FLOAT, VALUE_INT

_SCALES = (1.0, 10.0, 100.0, 1000.0, 10000.0)

if TYPE_CHECKING:
    from modbus_connection import ModbusUnit

    from .settings import Settings


class State(Component):
    """The current measurement, read from two documented holding blocks."""

    register_space: RegisterSpace = "holding"
    register_ranges: tuple[Range, ...] = (
        (VALUE_INT, VALUE_INT),
        (VALUE_FLOAT, VALUE_FLOAT + 1),
    )

    value_int = integer(VALUE_INT, signed=True)
    """The signed 16-bit value in ``0x0004`` without applying the decimal scale.

    The device has already rounded and limited this value before returning it.
    """

    value_float = float32(VALUE_FLOAT, word_order="big")
    """The additional IEEE 754 value in ``0x0016``, in the configured unit."""

    def __init__(self, unit: ModbusUnit, settings: Settings) -> None:
        """Bind the measurement to the unit and to the scale-owning Settings."""
        super().__init__(unit)
        self._settings = settings

    @property
    def value(self) -> float | None:
        """Return the primary value derived from ``value_int`` and the decimal scale.

        ``None`` is returned until both the integer reading and a valid
        ``Settings.decimal_places`` have been read. This property does not use
        ``value_float`` and does not perform any I/O.
        """
        value_int = self.value_int
        decimal_places = self._settings.decimal_places
        if (
            value_int is None
            or decimal_places is None
            or not 0 <= decimal_places <= MAX_DECIMAL_PLACES
        ):
            return None
        return float(value_int) / _SCALES[decimal_places]
