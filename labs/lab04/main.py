"""Command-line interface for fetching and analyzing NVD CVE records."""

import argparse
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TypeGuard

import requests

from labs.lab04.analysis import build_report, extract_record
from labs.lab04.api_client import fetch_response
from shared.student import VARIANT_NUMBER

CVE_PATTERN = re.compile(r"CVE-[0-9]{4}-[0-9]{4,}")


def _is_dict(value: Any) -> TypeGuard[dict[str, Any]]:
    """Check whether a decoded JSON value is a dictionary."""
    return isinstance(value, dict)


def _validate_cve_arg(value: str) -> str:
    """Validate CLI --cve argument format."""
    if CVE_PATTERN.fullmatch(value) is None:
        raise argparse.ArgumentTypeError(
            "CVE identifier must match 'CVE-YYYY-NNNN...' (uppercase)."
        )
    return value


def _build_parser() -> argparse.ArgumentParser:
    """Construct CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="python -m labs.lab04.main",
        description="Fetch and evaluate a CVE record using NVD API 2.0.",
    )
    parser.add_argument(
        "--cve",
        required=True,
        type=_validate_cve_arg,
        help="Target CVE identifier (e.g., CVE-2099-10001).",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="Optional path to a local UTF-8 NVD JSON file for offline mode.",
    )
    return parser


def load_response(path: Path | str) -> dict[str, Any]:
    """Read and decode a local UTF-8 NVD JSON response file."""
    file_path = Path(path)
    raw_text = file_path.read_text(encoding="utf-8")
    payload = json.loads(raw_text)
    if not _is_dict(payload):
        raise ValueError("Local NVD JSON root must be an object.")
    return payload


def _print_error(message: str) -> None:
    """Write a concise error message to stderr without secrets or tracebacks."""
    print(f"Error: {message}", file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    """Run CLI workflow and return process exit code (0, 1, or 2)."""
    if (
        isinstance(VARIANT_NUMBER, bool)
        or not isinstance(VARIANT_NUMBER, int)
        or not (1 <= VARIANT_NUMBER <= 15)
    ):
        _print_error(
            "Invalid VARIANT_NUMBER in shared.student (expected integer 1..15)."
        )
        return 2

    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        if args.input is not None:
            payload = load_response(args.input)
        else:
            payload = fetch_response(args.cve)

        record = extract_record(payload, args.cve)
        report = build_report(record, args.cve, VARIANT_NUMBER)
    except OSError:
        _print_error("Failed to read local NVD JSON file.")
        return 1
    except json.JSONDecodeError:
        _print_error("Response body is not valid JSON.")
        return 1
    except requests.Timeout:
        _print_error("NVD API request timed out.")
        return 1
    except requests.HTTPError as err:
        status = err.response.status_code if err.response is not None else "unknown"
        _print_error(f"NVD API returned HTTP error (status {status}).")
        return 1
    except requests.RequestException:
        _print_error("Network error occurred while contacting NVD API.")
        return 1
    except ValueError as err:
        _print_error(f"Invalid NVD data structure: {err}")
        return 1

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
