"""Validation and variant-based analysis for NVD CVE 2.0 payloads."""

import math
from typing import Any, TypeGuard

ALLOWED_CVSS_VALUES: dict[str, set[str]] = {
    "attackVector": {"NETWORK", "ADJACENT_NETWORK", "LOCAL", "PHYSICAL"},
    "attackComplexity": {"LOW", "HIGH"},
    "privilegesRequired": {"NONE", "LOW", "HIGH"},
    "userInteraction": {"NONE", "REQUIRED"},
    "scope": {"UNCHANGED", "CHANGED"},
    "confidentialityImpact": {"NONE", "LOW", "HIGH"},
    "integrityImpact": {"NONE", "LOW", "HIGH"},
    "availabilityImpact": {"NONE", "LOW", "HIGH"},
}

VARIANT_RULES: dict[int, dict[str, Any]] = {
    1: {"threshold": 7.0, "field": "attackVector", "expected": "NETWORK"},
    2: {"threshold": 8.0, "field": "attackComplexity", "expected": "LOW"},
    3: {"threshold": 7.0, "field": "privilegesRequired", "expected": "NONE"},
    4: {"threshold": 8.0, "field": "userInteraction", "expected": "NONE"},
    5: {"threshold": 7.0, "field": "confidentialityImpact", "expected": "HIGH"},
    6: {"threshold": 7.0, "field": "integrityImpact", "expected": "HIGH"},
    7: {"threshold": 7.0, "field": "availabilityImpact", "expected": "HIGH"},
    8: {"threshold": 9.0, "field": "scope", "expected": "CHANGED"},
    9: {"threshold": 5.0, "field": "attackVector", "expected": "LOCAL"},
    10: {"threshold": 6.0, "field": "privilegesRequired", "expected": "LOW"},
    11: {"threshold": 6.0, "field": "userInteraction", "expected": "REQUIRED"},
    12: {"threshold": 6.0, "field": "confidentialityImpact", "expected": "LOW"},
    13: {"threshold": 6.0, "field": "integrityImpact", "expected": "LOW"},
    14: {"threshold": 6.0, "field": "availabilityImpact", "expected": "LOW"},
    15: {"threshold": 8.0, "field": "attackComplexity", "expected": "HIGH"},
}


def _is_dict(value: Any) -> TypeGuard[dict[str, Any]]:
    """Check whether a value is a dictionary."""
    return isinstance(value, dict)


def _is_list(value: Any) -> TypeGuard[list[Any]]:
    """Check whether a value is a list."""
    return isinstance(value, list)


def _is_str(value: Any) -> TypeGuard[str]:
    """Check whether a value is a string."""
    return isinstance(value, str)


def _extract_english_description(cve: dict[str, Any]) -> str | None:
    """Validate descriptions list and return first non-empty English value."""
    if "descriptions" not in cve:
        return None
    descriptions = cve["descriptions"]
    if not _is_list(descriptions):
        raise ValueError("'descriptions' must be a list.")

    en_description: str | None = None
    for item in descriptions:
        if not _is_dict(item):
            raise ValueError("Each item in 'descriptions' must be an object.")
        lang = item.get("lang")
        value = item.get("value")
        if not _is_str(lang) or not _is_str(value):
            raise ValueError("Description 'lang' and 'value' must be strings.")
        if en_description is None and lang == "en" and value.strip():
            en_description = value
    return en_description


def _parse_optional_non_empty_str(
    container: dict[str, Any],
    key: str,
) -> str | None:
    """Return None if absent, or validate present value is non-empty str."""
    if key not in container:
        return None
    val = container[key]
    if not _is_str(val) or not val.strip():
        raise ValueError(f"Field '{key}' must be a non-empty string when present.")
    return val


def extract_record(payload: dict[str, Any], cve_id: str) -> dict[str, Any] | None:
    """Validate NVD payload and extract normalized internal CVE record.

    Internal record dictionary schema:
        - vuln_status (str | None): NVD vulnerability status.
        - description (str | None): First non-empty English description.
        - has_metric (bool): True if a valid CVSS v3.1 entry was selected.
        - cvss_version (str | None): CVSS version string ('3.1') if present.
        - score (float | None): Selected baseScore in [0.0, 10.0].
        - score_source (str | None): Source identifier of selected metric.
        - vector (str | None): CVSS vector string if present.
        - cvss_data (dict[str, Any] | None): Shallow copy of selected cvssData.
    """
    if not _is_dict(payload):
        raise ValueError("Payload root must be a JSON object.")
    if "vulnerabilities" not in payload or not _is_list(payload["vulnerabilities"]):
        raise ValueError("Payload must contain a 'vulnerabilities' list.")

    vulnerabilities = payload["vulnerabilities"]
    if len(vulnerabilities) == 0:
        return None
    if len(vulnerabilities) > 1:
        raise ValueError("Expected at most one vulnerability record for exact CVE ID.")

    wrapper = vulnerabilities[0]
    if not _is_dict(wrapper) or not _is_dict(wrapper.get("cve")):
        raise ValueError("Vulnerability item must contain a 'cve' object.")

    cve = wrapper["cve"]
    record_id = cve.get("id")
    if not _is_str(record_id) or record_id != cve_id:
        raise ValueError("CVE identifier in response does not match requested ID.")

    vuln_status = _parse_optional_non_empty_str(cve, "vulnStatus")
    description = _extract_english_description(cve)

    base_record: dict[str, Any] = {
        "vuln_status": vuln_status,
        "description": description,
        "has_metric": False,
        "cvss_version": None,
        "score": None,
        "score_source": None,
        "vector": None,
        "cvss_data": None,
    }

    if vuln_status is None or vuln_status == "Rejected":
        return base_record

    if "metrics" not in cve:
        return base_record
    metrics = cve["metrics"]
    if not _is_dict(metrics):
        raise ValueError("'metrics' must be an object when present.")

    if "cvssMetricV31" not in metrics:
        return base_record
    metric_list = metrics["cvssMetricV31"]
    if not _is_list(metric_list):
        raise ValueError("'cvssMetricV31' must be a list when present.")
    if len(metric_list) == 0:
        return base_record

    for entry in metric_list:
        if not _is_dict(entry):
            raise ValueError("All elements in 'cvssMetricV31' must be objects.")

    selected = next(
        (entry for entry in metric_list if entry.get("type") == "Primary"),
        metric_list[0],
    )

    cvss_data = selected.get("cvssData")
    if not _is_dict(cvss_data):
        raise ValueError("Selected CVSS v3.1 entry must contain a 'cvssData' object.")

    raw_score = cvss_data.get("baseScore")
    if (
        isinstance(raw_score, bool)
        or not isinstance(raw_score, (int, float))
        or not math.isfinite(raw_score)
        or not (0 <= raw_score <= 10)
    ):
        raise ValueError("'baseScore' must be a finite number between 0 and 10.")

    cvss_version = _parse_optional_non_empty_str(cvss_data, "version")
    if cvss_version is not None and cvss_version != "3.1":
        raise ValueError("'cvssData.version' must equal '3.1' when present.")

    vector = _parse_optional_non_empty_str(cvss_data, "vectorString")
    score_source = _parse_optional_non_empty_str(selected, "source")

    base_record.update(
        {
            "has_metric": True,
            "cvss_version": cvss_version,
            "score": float(raw_score),
            "score_source": score_source,
            "vector": vector,
            "cvss_data": dict(cvss_data),
        }
    )
    return base_record


def build_report(
    record: dict[str, Any] | None,
    cve_id: str,
    variant: int,
) -> dict[str, Any]:
    """Apply variant rule to an extracted record and build final report."""
    if (
        isinstance(variant, bool)
        or not isinstance(variant, int)
        or variant not in VARIANT_RULES
    ):
        raise ValueError("Variant number must be an integer between 1 and 15.")

    rule = dict(VARIANT_RULES[variant])
    field_name: str = rule["field"]
    threshold: float = rule["threshold"]
    expected_value: str = rule["expected"]

    if record is None:
        return {
            "cve_id": cve_id,
            "variant": variant,
            "description": None,
            "vuln_status": None,
            "cvss_version": None,
            "score": None,
            "score_source": None,
            "vector": None,
            "rule": rule,
            "observed": None,
            "decision": "not_found",
        }

    vuln_status: str | None = record["vuln_status"]
    description: str | None = record["description"]

    if vuln_status == "Rejected":
        return {
            "cve_id": cve_id,
            "variant": variant,
            "description": description,
            "vuln_status": vuln_status,
            "cvss_version": None,
            "score": None,
            "score_source": None,
            "vector": None,
            "rule": rule,
            "observed": None,
            "decision": "rejected",
        }

    if vuln_status is None or not record["has_metric"] or record["cvss_data"] is None:
        return {
            "cve_id": cve_id,
            "variant": variant,
            "description": description,
            "vuln_status": vuln_status,
            "cvss_version": record["cvss_version"],
            "score": record["score"],
            "score_source": record["score_source"],
            "vector": record["vector"],
            "rule": rule,
            "observed": None,
            "decision": "insufficient_data",
        }

    cvss_data: dict[str, Any] = record["cvss_data"]
    if field_name not in cvss_data:
        return {
            "cve_id": cve_id,
            "variant": variant,
            "description": description,
            "vuln_status": vuln_status,
            "cvss_version": record["cvss_version"],
            "score": record["score"],
            "score_source": record["score_source"],
            "vector": record["vector"],
            "rule": rule,
            "observed": None,
            "decision": "insufficient_data",
        }

    observed = cvss_data[field_name]
    allowed = ALLOWED_CVSS_VALUES[field_name]
    if not _is_str(observed) or observed not in allowed:
        raise ValueError(f"Invalid value for CVSS field '{field_name}'.")

    score: float = record["score"]
    is_match = score >= threshold and observed == expected_value
    decision = "review" if is_match else "other"

    return {
        "cve_id": cve_id,
        "variant": variant,
        "description": description,
        "vuln_status": vuln_status,
        "cvss_version": record["cvss_version"],
        "score": score,
        "score_source": record["score_source"],
        "vector": record["vector"],
        "rule": rule,
        "observed": observed,
        "decision": decision,
    }
