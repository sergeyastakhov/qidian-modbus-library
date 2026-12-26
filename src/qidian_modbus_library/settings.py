"""Configuration registers, limits and controlled writes for the QDY30A."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Final

from modbus_connection.model import (
    Component,
    Range,
    RegisterSpace,
    WriteValidator,
    enum,
    integer,
)

from .const import (
    ADDRESS,
    BAUD_CODE,
    DECIMAL_PLACES,
    MAX_DECIMAL_PLACES,
    MEASUREMENT_UNIT,
    PARITY,
    RANGE_FULL,
    RANGE_ZERO,
    ZERO_OFFSET,
    BaudCode,
    MeasurementUnit,
    Parity,
)
from .errors import WriteVerificationError

_DECIMAL_SCALES: Final[tuple[int, ...]] = (1, 10, 100, 1000, 10000)
_SIGNED_16_MIN = -32768
_SIGNED_16_MAX = 32767


def _digits(step: float) -> int:
    """Return the decimal places granted by a step."""
    text = f"{step:f}".rstrip("0")
    return len(text.split(".")[1]) if "." in text else 0


@dataclass(frozen=True, slots=True)
class SettingSpec:
    """Declarative bounds and metadata for one user-facing setting."""

    name: str
    address: int
    minimum: float | None
    maximum: float | None
    step: float | None
    unit: str | None
    raw_minimum: int
    raw_maximum: int
    integer: bool
    writable: bool

    def coerce(self, value: Any) -> int | float:
        """Return the value to write, or reject it before any I/O.

        Code-like fields accept integers only. Settings stored with a decimal
        scale accept finite ints or floats and snap them to their step.
        """
        if isinstance(value, bool):
            raise ValueError(f"{self.name} takes a number, not {value!r}")
        if self.integer:
            if not isinstance(value, int):
                raise ValueError(f"{self.name} takes an integer, not {value!r}")
            number: int | float = int(value)
        else:
            if not isinstance(value, int | float):
                raise ValueError(f"{self.name} takes a number, not {value!r}")
            number = float(value)
            if not math.isfinite(number):
                raise ValueError(f"{self.name} takes a finite number, not {value!r}")
            if self.step is None:
                raise ValueError(f"{self.name} has no scale; read the settings first")
            number = round(number, _digits(self.step))
        if self.minimum is None or self.maximum is None:
            raise ValueError(f"{self.name} has no scale; read the settings first")
        if not self.minimum <= number <= self.maximum:
            raise ValueError(
                f"{self.name} must be between {self.minimum} and {self.maximum}, not {value!r}"
            )
        return number


_PLAIN_SPECS: Final[dict[str, SettingSpec]] = {
    spec.name: spec
    for spec in (
        SettingSpec("address", ADDRESS, 1, 255, 1, None, 1, 255, True, True),
        SettingSpec("baud_code", BAUD_CODE, 0, 7, 1, None, 0, 7, True, True),
        SettingSpec("unit", MEASUREMENT_UNIT, 0, 23, 1, None, 0, 23, True, False),
        SettingSpec("decimal_places", DECIMAL_PLACES, 0, 4, 1, None, 0, 4, True, False),
        SettingSpec("parity", PARITY, 0, 2, 1, None, 0, 2, True, True),
    )
}


def _scaled_spec(name: str, address: int, scale: int | None, *, writable: bool) -> SettingSpec:
    """Build a description of a signed-16 register in its configured scale."""
    if scale is None:
        minimum = maximum = step = None
    else:
        minimum = _SIGNED_16_MIN / scale
        maximum = _SIGNED_16_MAX / scale
        step = 1 / scale
    return SettingSpec(
        name,
        address,
        minimum,
        maximum,
        step,
        None,
        _SIGNED_16_MIN,
        _SIGNED_16_MAX,
        False,
        writable,
    )


def _validate(name: str) -> WriteValidator:
    """Bind a field validator to the same bounds exposed in its SettingSpec."""
    spec = _PLAIN_SPECS[name]

    def check(value: Any) -> int:
        return int(spec.coerce(value))

    return check


class Settings(Component):
    """The sensor's configuration registers, read from holding space."""

    register_space: RegisterSpace = "holding"
    register_ranges: tuple[Range, ...] = (
        (ADDRESS, DECIMAL_PLACES),
        (RANGE_ZERO, RANGE_FULL),
        (ZERO_OFFSET, ZERO_OFFSET),
        (PARITY, PARITY),
    )

    address = integer(ADDRESS, signed=False, writable=_validate("address"))
    """Slave address on the bus, 1 to 255."""

    baud_code = enum(BAUD_CODE, BaudCode, writable=_validate("baud_code"))
    """Speed code, 0 to 7."""

    unit = enum(MEASUREMENT_UNIT, MeasurementUnit)
    """Measurement unit code, 0 to 23."""

    decimal_places = integer(DECIMAL_PLACES, signed=False)
    """Number of decimal places used for scaled values, 0 to 4."""

    range_zero_raw = integer(RANGE_ZERO, signed=True)
    """Lower range endpoint as a diagnostic signed-16 register."""

    range_full_raw = integer(RANGE_FULL, signed=True)
    """Upper range endpoint as a diagnostic signed-16 register."""

    zero_offset_raw = integer(ZERO_OFFSET, signed=True)
    """Zero-point offset as a diagnostic signed-16 register."""

    parity = enum(PARITY, Parity, writable=_validate("parity"))
    """Serial parity code: 0 none, 1 odd, 2 even."""

    @property
    def _scale(self) -> int | None:
        """Return the current power-of-ten divisor, if the scale is known."""
        decimal_places = self.decimal_places
        if decimal_places is None or not 0 <= decimal_places <= MAX_DECIMAL_PLACES:
            return None
        return _DECIMAL_SCALES[decimal_places]

    def _scaled_value(self, raw: int | None) -> float | None:
        """Divide one diagnostic register by the currently read scale."""
        scale = self._scale
        if raw is None or scale is None:
            return None
        return raw / scale

    @property
    def baudrate(self) -> int | None:
        """Return the selected speed in bit/s, or ``None`` before a read."""
        code = self.baud_code
        return None if code is None else code.baudrate

    @property
    def range_zero(self) -> float | None:
        """Lower range endpoint in the configured measurement unit."""
        return self._scaled_value(self.range_zero_raw)

    @property
    def range_full(self) -> float | None:
        """Upper range endpoint in the configured measurement unit."""
        return self._scaled_value(self.range_full_raw)

    @property
    def zero_offset(self) -> float | None:
        """Zero-point offset in the configured measurement unit."""
        return self._scaled_value(self.zero_offset_raw)

    def setting_specs(self) -> tuple[SettingSpec, ...]:
        """Return user-facing specifications using the scale last read."""
        scale = self._scale
        return (
            _PLAIN_SPECS["address"],
            _PLAIN_SPECS["baud_code"],
            _PLAIN_SPECS["unit"],
            _PLAIN_SPECS["decimal_places"],
            _scaled_spec("range_zero", RANGE_ZERO, scale, writable=False),
            _scaled_spec("range_full", RANGE_FULL, scale, writable=False),
            _scaled_spec("zero_offset", ZERO_OFFSET, scale, writable=True),
            _PLAIN_SPECS["parity"],
        )

    def writable_fields(self) -> tuple[SettingSpec, ...]:
        """Return metadata for the four writable parameters in register order."""
        return tuple(spec for spec in self.setting_specs() if spec.writable)

    async def async_write_zero_offset(self, value: float) -> None:
        """Write a converted zero-point offset and read Settings back once."""
        scale = self._scale
        if scale is None:
            raise ValueError("decimal_places is unknown; read the settings first")
        spec = _scaled_spec("zero_offset", ZERO_OFFSET, scale, writable=True)
        expected = float(spec.coerce(value))
        raw = round(expected * scale)
        await self.modbus_unit.write_register(ZERO_OFFSET, raw & 0xFFFF)
        await self.async_update()
        if self.zero_offset_raw != raw:
            raise WriteVerificationError("zero_offset", expected, self.zero_offset)

    async def async_write_address(self, address: int) -> None:
        """Write the bus address with one FC06 request and no readback."""
        expected = _PLAIN_SPECS["address"].coerce(address)
        await self.write("address", expected)

    async def async_write_baud_code(self, code: BaudCode) -> None:
        """Write the speed code with one FC06 request and no readback."""
        expected = _PLAIN_SPECS["baud_code"].coerce(code)
        await self.write("baud_code", expected)

    async def async_write_parity(self, parity: Parity) -> None:
        """Write the parity code with one FC06 request and no readback."""
        expected = _PLAIN_SPECS["parity"].coerce(parity)
        await self.write("parity", expected)
