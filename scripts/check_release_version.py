"""Validate that a GitHub release tag matches the package version."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib


def package_version(pyproject_path: Path) -> str:
    with pyproject_path.open("rb") as pyproject_file:
        pyproject = tomllib.load(pyproject_file)
    return str(pyproject["project"]["version"])


def validate_release_tag(tag: str, version: str) -> None:
    expected_tag = f"v{version}"
    if tag != expected_tag:
        raise ValueError(
            f"Release tag {tag!r} does not match package version {version!r}; "
            f"expected {expected_tag!r}."
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check that a vX.Y.Z release tag matches pyproject.toml."
    )
    parser.add_argument("tag", help="GitHub release tag, for example v0.1.0")
    parser.add_argument(
        "--pyproject",
        type=Path,
        default=Path("pyproject.toml"),
        help="Path to pyproject.toml (default: pyproject.toml)",
    )
    args = parser.parse_args(argv)

    try:
        version = package_version(args.pyproject)
        validate_release_tag(args.tag, version)
    except (KeyError, OSError, ValueError, tomllib.TOMLDecodeError) as error:
        print(f"Release version check failed: {error}", file=sys.stderr)
        return 1

    print(f"Release tag {args.tag!r} matches package version {version!r}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
