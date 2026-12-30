#!/usr/bin/env python3
"""Keep TinySAMCP version sources in sync and bump the patch number."""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from pathlib import Path

VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
PYPROJECT_VERSION_RE = re.compile(r'(?m)^version = "([^"]+)"$')
INIT_VERSION_RE = re.compile(r'(?m)^__version__ = "([^"]+)"$')


class VersionError(Exception):
    """Raised when a version source is missing or inconsistent."""


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def pyproject_path(root: Path) -> Path:
    return root / "pyproject.toml"


def init_path(root: Path) -> Path:
    return root / "src" / "tinysamcp" / "__init__.py"


def read_pyproject_version(root: Path) -> str:
    path = pyproject_path(root)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise VersionError(f"missing {path}") from exc
    try:
        version = data["project"]["version"]
    except KeyError as exc:
        raise VersionError(f"{path} has no project.version") from exc
    if not isinstance(version, str) or not VERSION_RE.fullmatch(version):
        raise VersionError(f"{path} version {version!r} is not MAJOR.MINOR.PATCH")
    return version


def read_init_version(root: Path) -> str:
    path = init_path(root)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise VersionError(f"missing {path}") from exc
    match = INIT_VERSION_RE.search(text)
    if not match:
        raise VersionError(f"{path} has no __version__ assignment")
    version = match.group(1)
    if not VERSION_RE.fullmatch(version):
        raise VersionError(f"{path} version {version!r} is not MAJOR.MINOR.PATCH")
    return version


def read_version(root: Path) -> str:
    pyproject_version = read_pyproject_version(root)
    init_version = read_init_version(root)
    if pyproject_version != init_version:
        raise VersionError(
            f"version mismatch: pyproject.toml has {pyproject_version}, "
            f"src/tinysamcp/__init__.py has {init_version}"
        )
    return pyproject_version


def next_patch(version: str) -> str:
    if not VERSION_RE.fullmatch(version):
        raise VersionError(f"version {version!r} is not MAJOR.MINOR.PATCH")
    major, minor, patch = version.split(".")
    return f"{major}.{minor}.{int(patch) + 1}"


def write_version(root: Path, version: str) -> None:
    if not VERSION_RE.fullmatch(version):
        raise VersionError(f"version {version!r} is not MAJOR.MINOR.PATCH")

    pyproject = pyproject_path(root)
    pyproject_text = pyproject.read_text(encoding="utf-8")
    updated_pyproject, pyproject_count = PYPROJECT_VERSION_RE.subn(
        f'version = "{version}"', pyproject_text, count=1
    )
    if pyproject_count != 1:
        raise VersionError(f"could not update version in {pyproject}")

    init_file = init_path(root)
    init_text = init_file.read_text(encoding="utf-8")
    updated_init, init_count = INIT_VERSION_RE.subn(
        f'__version__ = "{version}"', init_text, count=1
    )
    if init_count != 1:
        raise VersionError(f"could not update version in {init_file}")

    pyproject.write_text(updated_pyproject, encoding="utf-8")
    init_file.write_text(updated_init, encoding="utf-8")


def bump_patch(root: Path, dry_run: bool = False) -> tuple[str, str]:
    current = read_version(root)
    nxt = next_patch(current)
    if not dry_run:
        write_version(root, nxt)
    return current, nxt


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=repo_root(),
        help="repository root that holds pyproject.toml",
    )
    parser.add_argument(
        "--print",
        action="store_true",
        dest="print_only",
        help="print the current version and exit",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the next patch version without writing files",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = args.root.resolve()
    try:
        if args.print_only:
            print(read_version(root))
            return 0
        current, nxt = bump_patch(root, dry_run=args.dry_run)
    except VersionError as exc:
        print(exc, file=sys.stderr)
        return 1
    action = "Would bump" if args.dry_run else "Bumped"
    print(f"{action} {current} -> {nxt}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
