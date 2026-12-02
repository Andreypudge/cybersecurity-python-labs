"""HTTP client for querying the NVD CVE 2.0 API."""

import os
from typing import Any, TypeGuard

import requests

NVD_API_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
REQUEST_TIMEOUT: tuple[float, int] = (3.05, 10)


def _is_dict(value: Any) -> TypeGuard[dict[str, Any]]:
    """Check whether a decoded JSON value is a dictionary."""
    return isinstance(value, dict)


def build_headers() -> dict[str, str]:
    """Build HTTP headers for NVD API, including apiKey if configured."""
    headers: dict[str, str] = {"Accept": "application/json"}
    raw_key = os.getenv("NVD_API_KEY")
    if raw_key is not None:
        cleaned_key = raw_key.strip()
        if cleaned_key:
            headers["apiKey"] = cleaned_key
    return headers


def fetch_response(cve_id: str) -> dict[str, Any]:
    """Fetch a single CVE record payload from NVD API by its identifier."""
    response = requests.get(
        NVD_API_URL,
        params={"cveId": cve_id},
        headers=build_headers(),
        timeout=REQUEST_TIMEOUT,
        allow_redirects=False,
    )
    response.raise_for_status()
    if response.status_code != 200:
        raise requests.HTTPError(
            f"Unexpected HTTP status: {response.status_code}",
            response=response,
        )

    payload = response.json()
    if not _is_dict(payload):
        raise ValueError("NVD response JSON root must be an object.")
    return payload
