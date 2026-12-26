"""Errors raised by the Qidian library itself.

Exchange errors from ``modbus-connection`` pass through unchanged. Callers can
therefore distinguish an unreachable device from a value the library refused
or a write the device did not retain.
"""

from __future__ import annotations


class QidianError(Exception):
    """Base class for errors raised by this library."""


class WriteVerificationError(QidianError):
    """The device reports a different value from the one written."""

    def __init__(self, field: str, requested: int | float, stored: int | float | None) -> None:
        """Remember the field, the requested value and the value actually read."""
        self.field = field
        self.requested = requested
        self.stored = stored
        super().__init__(f"{field}: wrote {requested!r}, the device reports {stored!r}")
