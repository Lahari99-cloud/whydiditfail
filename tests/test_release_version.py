from pathlib import Path

import pytest

from scripts.check_release_version import (
    main,
    package_version,
    validate_release_tag,
)


def test_package_version_reads_project_version(tmp_path: Path):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        '[project]\nname = "example"\nversion = "1.2.3"\n',
        encoding="utf-8",
    )

    assert package_version(pyproject) == "1.2.3"


def test_validate_release_tag_accepts_matching_version():
    validate_release_tag("v1.2.3", "1.2.3")


def test_validate_release_tag_rejects_mismatch():
    with pytest.raises(ValueError, match="expected 'v1.2.3'"):
        validate_release_tag("v1.2.4", "1.2.3")


def test_main_returns_failure_for_mismatched_tag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        '[project]\nname = "example"\nversion = "1.2.3"\n',
        encoding="utf-8",
    )

    exit_code = main(["v1.2.4", "--pyproject", str(pyproject)])

    assert exit_code == 1
    assert "Release version check failed" in capsys.readouterr().err
