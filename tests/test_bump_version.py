import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "bump_version.py"


def run_bump(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root), *args],
        check=False,
        capture_output=True,
        text=True,
    )


def write_sources(root: Path, pyproject_version: str, init_version: str) -> None:
    (root / "src" / "tinysamcp").mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "tinysamcp"\nversion = "{pyproject_version}"\n',
        encoding="utf-8",
    )
    (root / "src" / "tinysamcp" / "__init__.py").write_text(
        f'"""TinySAMCP."""\n\n__version__ = "{init_version}"\n',
        encoding="utf-8",
    )


def read_sources(root: Path) -> tuple[str, str]:
    pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
    init_file = (root / "src" / "tinysamcp" / "__init__.py").read_text(encoding="utf-8")
    pyproject_version = next(
        line.split("=", 1)[1].strip().strip('"')
        for line in pyproject.splitlines()
        if line.startswith("version = ")
    )
    init_version = next(
        line.split("=", 1)[1].strip().strip('"')
        for line in init_file.splitlines()
        if line.startswith("__version__ = ")
    )
    return pyproject_version, init_version


def test_bump_increments_patch_in_every_source(tmp_path: Path) -> None:
    write_sources(tmp_path, "0.1.0", "0.1.0")

    first = run_bump(tmp_path)
    assert first.returncode == 0, first.stderr
    assert first.stdout.strip() == "Bumped 0.1.0 -> 0.1.1"
    assert read_sources(tmp_path) == ("0.1.1", "0.1.1")

    second = run_bump(tmp_path)
    assert second.returncode == 0, second.stderr
    assert second.stdout.strip() == "Bumped 0.1.1 -> 0.1.2"
    assert read_sources(tmp_path) == ("0.1.2", "0.1.2")


def test_dry_run_leaves_sources_unchanged(tmp_path: Path) -> None:
    write_sources(tmp_path, "0.1.0", "0.1.0")
    result = run_bump(tmp_path, "--dry-run")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "Would bump 0.1.0 -> 0.1.1"
    assert read_sources(tmp_path) == ("0.1.0", "0.1.0")


def test_print_reads_the_shared_version(tmp_path: Path) -> None:
    write_sources(tmp_path, "0.1.0", "0.1.0")
    result = run_bump(tmp_path, "--print")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "0.1.0"


def test_mismatch_is_rejected(tmp_path: Path) -> None:
    write_sources(tmp_path, "0.1.0", "0.1.1")
    result = run_bump(tmp_path)
    assert result.returncode == 1
    assert "version mismatch" in result.stderr
    assert read_sources(tmp_path) == ("0.1.0", "0.1.1")


def test_checked_in_sources_match() -> None:
    result = run_bump(ROOT, "--print")
    assert result.returncode == 0, result.stderr
    version = result.stdout.strip()
    assert version
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    init_file = (ROOT / "src" / "tinysamcp" / "__init__.py").read_text(encoding="utf-8")
    assert f'version = "{version}"' in pyproject
    assert f'__version__ = "{version}"' in init_file


@pytest.mark.parametrize(
    "script",
    [
        ROOT / "packaging" / "debian" / "build-deb.sh",
        ROOT / "packaging" / "appimage" / "build-appimage.sh",
        ROOT / "packaging" / "flatpak" / "build-flatpak.sh",
    ],
)
def test_packaging_scripts_read_pyproject_version(script: Path) -> None:
    text = script.read_text(encoding="utf-8")
    assert "0.1.0" not in text
    assert "scripts/bump_version.py" in text
    assert "--print" in text


def test_ci_bumps_on_main_and_not_on_pull_request() -> None:
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")

    assert "pytest" in ci
    assert "pull_request:" in ci
    assert "github.event_name == 'push'" in ci
    assert "github.ref == 'refs/heads/main'" in ci
    assert "scripts/bump_version.py" in ci
    assert "[skip version]" in ci

    # Release packaging on main must wait for the bump, not race the pre-bump push.
    assert "push:\n    branches: [main]" not in release
    assert "workflow_dispatch:" in release
    assert "github.event_name == 'workflow_dispatch'" in release
