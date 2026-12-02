"""Unit tests for NVD payload validation and Variant 9 analysis rules."""

import copy
from typing import Any

import pytest

from labs.lab04.analysis import build_report, extract_record


@pytest.mark.parametrize(
    ("score", "expected_decision"),
    [
        (4.9, "other"),
        (5.0, "review"),
        (5.1, "review"),
    ],
)
def test_variant9_threshold_boundaries(
    sample_payload: dict[str, Any],
    score: float,
    expected_decision: str,
) -> None:
    """Check below, equal, and above threshold 5.0 when attackVector is LOCAL."""
    cvss = sample_payload["vulnerabilities"][0]["cve"]["metrics"]["cvssMetricV31"][0][
        "cvssData"
    ]
    cvss["attackVector"] = "LOCAL"
    cvss["baseScore"] = score

    record = extract_record(sample_payload, "CVE-2099-10001")
    report = build_report(record, "CVE-2099-10001", variant=9)

    assert report["observed"] == "LOCAL"
    assert report["score"] == score
    assert report["decision"] == expected_decision


def test_variant9_high_score_with_non_local_vector(
    sample_payload: dict[str, Any],
) -> None:
    """Return 'other' when score >= 5.0 but attackVector is NETWORK."""
    record = extract_record(sample_payload, "CVE-2099-10001")
    report = build_report(record, "CVE-2099-10001", variant=9)

    assert report["score"] == 9.8
    assert report["observed"] == "NETWORK"
    assert report["decision"] == "other"


def test_not_found_when_vulnerabilities_empty() -> None:
    """Return 'not_found' report with null data fields for empty results."""
    payload = {"vulnerabilities": []}
    record = extract_record(payload, "CVE-2099-99999")
    report = build_report(record, "CVE-2099-99999", variant=9)

    assert record is None
    assert report == {
        "cve_id": "CVE-2099-99999",
        "variant": 9,
        "description": None,
        "vuln_status": None,
        "cvss_version": None,
        "score": None,
        "score_source": None,
        "vector": None,
        "rule": {"threshold": 5.0, "field": "attackVector", "expected": "LOCAL"},
        "observed": None,
        "decision": "not_found",
    }


def test_rejected_status_skips_metrics(sample_payload: dict[str, Any]) -> None:
    """Return 'rejected' without analyzing CVSS metrics even if score is high."""
    cve = sample_payload["vulnerabilities"][0]["cve"]
    cve["vulnStatus"] = "Rejected"
    cve["metrics"]["cvssMetricV31"][0]["cvssData"]["attackVector"] = "LOCAL"

    record = extract_record(sample_payload, "CVE-2099-10001")
    report = build_report(record, "CVE-2099-10001", variant=9)

    assert report["vuln_status"] == "Rejected"
    assert report["description"] == "Synthetic vulnerability for offline API testing."
    assert report["score"] is None
    assert report["observed"] is None
    assert report["decision"] == "rejected"


def test_missing_vuln_status_returns_insufficient_data(
    sample_payload: dict[str, Any],
) -> None:
    """Return 'insufficient_data' when vulnStatus key is absent."""
    del sample_payload["vulnerabilities"][0]["cve"]["vulnStatus"]

    record = extract_record(sample_payload, "CVE-2099-10001")
    report = build_report(record, "CVE-2099-10001", variant=9)

    assert report["vuln_status"] is None
    assert report["score"] is None
    assert report["observed"] is None
    assert report["decision"] == "insufficient_data"


def test_missing_metrics_or_target_field_returns_insufficient_data(
    sample_payload: dict[str, Any],
) -> None:
    """Return 'insufficient_data' when CVSS v3.1 or attackVector is absent."""
    cvss = sample_payload["vulnerabilities"][0]["cve"]["metrics"]["cvssMetricV31"][0][
        "cvssData"
    ]
    del cvss["attackVector"]

    record = extract_record(sample_payload, "CVE-2099-10001")
    report = build_report(record, "CVE-2099-10001", variant=9)

    assert report["score"] == 9.8
    assert report["observed"] is None
    assert report["decision"] == "insufficient_data"


@pytest.mark.parametrize("bad_vector", ["REMOTE", None, 123])
def test_invalid_attack_vector_raises_value_error(
    sample_payload: dict[str, Any],
    bad_vector: Any,
) -> None:
    """Raise ValueError when present attackVector has invalid type or enum value."""
    cvss = sample_payload["vulnerabilities"][0]["cve"]["metrics"]["cvssMetricV31"][0][
        "cvssData"
    ]
    cvss["attackVector"] = bad_vector

    record = extract_record(sample_payload, "CVE-2099-10001")
    with pytest.raises(ValueError):
        build_report(record, "CVE-2099-10001", variant=9)


@pytest.mark.parametrize("bad_score", [True, False, "9.8", -0.1, 10.1, float("nan")])
def test_invalid_base_score_raises_value_error(
    sample_payload: dict[str, Any],
    bad_score: Any,
) -> None:
    """Reject booleans, strings, NaN, and out-of-range numbers in baseScore."""
    cvss = sample_payload["vulnerabilities"][0]["cve"]["metrics"]["cvssMetricV31"][0][
        "cvssData"
    ]
    cvss["baseScore"] = bad_score

    with pytest.raises(ValueError):
        extract_record(sample_payload, "CVE-2099-10001")


def test_primary_metric_takes_priority_over_secondary(
    sample_payload: dict[str, Any],
) -> None:
    """Select first Primary metric even if a Secondary metric appears earlier."""
    primary = sample_payload["vulnerabilities"][0]["cve"]["metrics"]["cvssMetricV31"][0]
    secondary = copy.deepcopy(primary)
    secondary["type"] = "Secondary"
    secondary["source"] = "secondary@example.invalid"
    secondary["cvssData"]["baseScore"] = 2.0
    secondary["cvssData"]["attackVector"] = "PHYSICAL"

    primary["cvssData"]["attackVector"] = "LOCAL"
    primary["cvssData"]["baseScore"] = 6.5

    sample_payload["vulnerabilities"][0]["cve"]["metrics"]["cvssMetricV31"] = [
        secondary,
        primary,
    ]

    record = extract_record(sample_payload, "CVE-2099-10001")
    report = build_report(record, "CVE-2099-10001", variant=9)

    assert report["score_source"] == "nvd@nist.gov"
    assert report["score"] == 6.5
    assert report["observed"] == "LOCAL"
    assert report["decision"] == "review"


def test_fallback_to_first_metric_without_primary(
    sample_payload: dict[str, Any],
) -> None:
    """Select the first metric entry when no Primary entry exists."""
    first = sample_payload["vulnerabilities"][0]["cve"]["metrics"]["cvssMetricV31"][0]
    first["type"] = "Secondary"
    first["source"] = "first@example.invalid"
    first["cvssData"]["attackVector"] = "LOCAL"
    first["cvssData"]["baseScore"] = 5.0

    second = copy.deepcopy(first)
    second["source"] = "second@example.invalid"
    second["cvssData"]["baseScore"] = 9.0

    sample_payload["vulnerabilities"][0]["cve"]["metrics"]["cvssMetricV31"] = [
        first,
        second,
    ]

    record = extract_record(sample_payload, "CVE-2099-10001")
    report = build_report(record, "CVE-2099-10001", variant=9)

    assert report["score_source"] == "first@example.invalid"
    assert report["score"] == 5.0
    assert report["decision"] == "review"


def test_extract_record_does_not_mutate_payload(
    sample_payload: dict[str, Any],
) -> None:
    """Ensure input payload remains unchanged after extraction."""
    snapshot = copy.deepcopy(sample_payload)
    extract_record(sample_payload, "CVE-2099-10001")
    assert sample_payload == snapshot
