"""Register addresses and protocol values for the Qidian QDY30A."""

from __future__ import annotations

from enum import IntEnum
from typing import Final

ADDRESS = 0x0000
BAUD_CODE = 0x0001
MEASUREMENT_UNIT = 0x0002
DECIMAL_PLACES = 0x0003
VALUE_INT = 0x0004
RANGE_ZERO = 0x0005
RANGE_FULL = 0x0006
ZERO_OFFSET = 0x000C
SAVE_COMMAND = 0x000F
RESET_COMMAND = 0x0010
VALUE_FLOAT = 0x0016
PARITY = 0x0025

MAX_DECIMAL_PLACES = 4


class MeasurementUnit(IntEnum):
    """Unit code from register ``0x0002``."""

    MPA = 0
    KPA = 1
    PA = 2
    BAR = 3
    MBAR = 4
    KGCM2 = 5
    PSI = 6
    MH2O = 7
    MMH2O = 8
    INH2O = 9
    H2O_UNSPECIFIED = 10
    MHG = 11
    MMHG = 12
    INHG = 13
    ATM = 14
    TORR = 15
    M = 16
    CM = 17
    MM = 18
    KG = 19
    CELSIUS = 20
    PH = 21
    FAHRENHEIT = 22
    EMPTY = 23


_BAUD_RATES: Final[tuple[int, ...]] = (
    1200,
    2400,
    4800,
    9600,
    19200,
    38400,
    57600,
    115200,
)


class BaudCode(IntEnum):
    """Speed code from register ``0x0001``."""

    BPS_1200 = 0
    BPS_2400 = 1
    BPS_4800 = 2
    BPS_9600 = 3
    BPS_19200 = 4
    BPS_38400 = 5
    BPS_57600 = 6
    BPS_115200 = 7

    @property
    def baudrate(self) -> int:
        """Return the speed in bit/s represented by this code."""
        return _BAUD_RATES[self.value]


class Parity(IntEnum):
    """Parity code from register ``0x0025`` as measured on HF-1."""

    NONE = 0
    ODD = 1
    EVEN = 2
