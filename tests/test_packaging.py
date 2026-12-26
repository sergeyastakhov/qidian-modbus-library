"""Public package surface, release metadata and dependency-matrix inputs."""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import qidian_modbus_library as qidian

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "pyproject.toml"


def test_version_matches_the_manifest() -> None:
    """The import-time version and project metadata identify 0.1.0."""
    project = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))["project"]

    assert project["version"] == "0.1.0"
    assert qidian.__version__ == "0.1.0"


def test_runtime_dependency_is_the_validated_modbus_connection_floor() -> None:
    """The package declares the stack used by Home Assistant 2026.10.4."""
    project = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))["project"]

    assert project["dependencies"] == ["modbus-connection>=4.12.4,<5"]


def test_public_api_contains_the_documented_names() -> None:
    """Everything the change promises is importable from the package root."""
    expected = {
        "BaudCode",
        "MeasurementUnit",
        "Parity",
        "QidianError",
        "QidianSensorDevice",
        "SettingSpec",
        "Settings",
        "State",
        "WriteVerificationError",
        "__version__",
    }

    assert set(qidian.__all__) == expected
    for name in expected:
        assert hasattr(qidian, name)
    assert not hasattr(qidian, "DecimalPlaces")


def test_dependency_matrix_reads_the_manifest() -> None:
    """CI derives both install specs from the dependency declaration."""
    floor = subprocess.run(
        [sys.executable, "scripts/dependency_matrix.py", "--channel", "floor"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    latest = subprocess.run(
        [sys.executable, "scripts/dependency_matrix.py", "--channel", "latest"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )

    assert floor.stdout.strip() == "modbus-connection==4.12.4"
    assert latest.stdout.strip() == "modbus-connection<5"


def test_ci_runs_both_manifest_channels_without_a_version_literal() -> None:
    """The workflow asks the helper for both channels and copies no version."""
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    assert "modbus_channel: [floor, latest]" in workflow
    assert "scripts/dependency_matrix.py --channel" in workflow
    assert "4.12.4" not in workflow
