"""Smoke tests for the initial package scaffold."""

from qidian_modbus_library import __version__


def test_package_version() -> None:
    """The scaffold exposes the version declared in the project metadata."""
    assert __version__ == "0.0.1"
