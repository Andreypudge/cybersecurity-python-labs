"""Integration and CLI tests for labs.lab04.main."""

import json
from pathlib import Path
from typing import Any

import pytest

from labs.lab04 import main as cli_main


def test_cli_offline_mode_outputs_valid_report(
    sample_payload: dict[str, Any],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Run CLI with --input and verify stdout JSON and exit code 0."""
    sample_payload["vulnerabilities"][0]["cve"]["metrics"]["cvssMetricV31"][0][
        "cvssData"
    ]["attackVector"] = "LOCAL"
    input_file = tmp_path / "sample.json"
    input_file.write_text(json.dumps(sample_payload), encoding="utf-8")

    exit_code = cli_main.main(
        ["--cve", "CVE-2099-10001", "--input", str(input_file)],
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.err == ""
    report = json.loads(captured.out)
    assert report["cve_id"] == "CVE-2099-10001"
    assert report["variant"] == 9
    assert report["observed"] == "LOCAL"
    assert report["decision"] == "review"


def test_cli_missing_input_file_returns_code_1(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Return exit code 1 and write explanation to stderr when file is missing."""
    missing = tmp_path / "does_not_exist.json"

    exit_code = cli_main.main(["--cve", "CVE-2099-10001", "--input", str(missing)])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    assert "Failed to read" in captured.err


def test_cli_malformed_json_returns_code_1(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Return exit code 1 and write explanation to stderr on invalid JSON."""
    broken = tmp_path / "broken.json"
    broken.write_text("{invalid-json", encoding="utf-8")

    exit_code = cli_main.main(["--cve", "CVE-2099-10001", "--input", str(broken)])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    assert "not valid JSON" in captured.err


@pytest.mark.parametrize(
    "invalid_cve", ["cve-2021-44228", "CVE-21-44228", "CVE-2021-12"]
)
def test_cli_invalid_cve_format_exits_with_code_2(
    invalid_cve: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Exit with code 2 when --cve does not match CVE-YYYY-NNNN..."""
    with pytest.raises(SystemExit) as exc_info:
        cli_main.main(["--cve", invalid_cve])

    captured = capsys.readouterr()
    assert exc_info.value.code == 2
    assert captured.out == ""


@pytest.mark.parametrize("bad_variant", [0, 16, True, "9"])
def test_cli_invalid_variant_number_returns_code_2(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    bad_variant: Any,
) -> None:
    """Return exit code 2 when VARIANT_NUMBER in shared.student is invalid."""
    monkeypatch.setattr(cli_main, "VARIANT_NUMBER", bad_variant)

    exit_code = cli_main.main(["--cve", "CVE-2099-10001"])
    captured = capsys.readouterr()

    assert exit_code == 2
    assert captured.out == ""
    assert "VARIANT_NUMBER" in captured.err
