"""Resolve a modbus-connection install spec from the project manifest.

The CI matrix asks for either the lower bound declared in ``pyproject.toml`` or
the newest release inside the declared range. Keeping the version here would
let the workflow check something other than what the package actually ships.
"""

from __future__ import annotations

import argparse
import tomllib
from pathlib import Path

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "pyproject.toml"
PACKAGE = "modbus-connection"


def dependency() -> Requirement:
    """Return the modbus-connection requirement from the manifest."""
    data = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
    for raw in data["project"]["dependencies"]:
        requirement = Requirement(raw)
        if requirement.name == PACKAGE:
            return requirement
    raise SystemExit(f"{PACKAGE} is not declared in [project].dependencies")


def install_spec(channel: str) -> str:
    """Turn a matrix channel name into an installable requirement."""
    requirement = dependency()
    lower = None
    upper = None
    for specifier in requirement.specifier:
        if specifier.operator == ">=":
            lower = specifier.version
        elif specifier.operator == "<":
            upper = specifier.version

    if channel == "floor":
        if lower is None:
            raise SystemExit(f"{PACKAGE} has no lower bound in {MANIFEST}")
        return f"{requirement.name}=={lower}"
    if channel == "latest":
        if upper is None:
            return requirement.name
        return f"{requirement.name}<{upper}"
    raise ValueError(f"unsupported channel {channel!r}")


def main(argv: list[str] | None = None) -> int:
    """Print the install specification for the requested CI channel."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", choices=("floor", "latest"), required=True)
    args = parser.parse_args(argv)
    print(install_spec(args.channel))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
