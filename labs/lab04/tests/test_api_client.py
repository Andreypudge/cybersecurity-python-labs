"""Unit tests for the NVD API HTTP client."""

from unittest.mock import Mock

import pytest
import requests

from labs.lab04 import api_client


def test_build_headers_without_key() -> None:
    """Return only Accept header when NVD_API_KEY is unset."""
    assert api_client.build_headers() == {"Accept": "application/json"}


def test_build_headers_ignores_whitespace_only_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Omit apiKey header when NVD_API_KEY contains only spaces."""
    monkeypatch.setenv("NVD_API_KEY", "   \t  ")
    assert api_client.build_headers() == {"Accept": "application/json"}


def test_build_headers_with_key_strips_whitespace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Include trimmed apiKey header when NVD_API_KEY is set."""
    monkeypatch.setenv("NVD_API_KEY", "  dummy-secret-key-123  ")
    assert api_client.build_headers() == {
        "Accept": "application/json",
        "apiKey": "dummy-secret-key-123",
    }


def test_fetch_response_success(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify request URL, query params, headers, timeout, and redirect policy."""
    payload = {"startIndex": 0, "totalResults": 0, "vulnerabilities": []}
    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.json.return_value = payload

    fake_get = Mock(return_value=response)
    monkeypatch.setattr(api_client.requests, "get", fake_get)

    result = api_client.fetch_response("CVE-2099-10001")

    assert result == payload
    fake_get.assert_called_once_with(
        "https://services.nvd.nist.gov/rest/json/cves/2.0",
        params={"cveId": "CVE-2099-10001"},
        headers={"Accept": "application/json"},
        timeout=(3.05, 10),
        allow_redirects=False,
    )
    response.raise_for_status.assert_called_once_with()


def test_fetch_response_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Propagate HTTPError when raise_for_status fails."""
    response = Mock(spec=requests.Response)
    response.status_code = 503
    response.raise_for_status.side_effect = requests.HTTPError(
        "Service Unavailable",
        response=response,
    )

    monkeypatch.setattr(api_client.requests, "get", Mock(return_value=response))

    with pytest.raises(requests.HTTPError):
        api_client.fetch_response("CVE-2099-10001")


def test_fetch_response_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    """Propagate Timeout when network request times out."""
    monkeypatch.setattr(
        api_client.requests,
        "get",
        Mock(side_effect=requests.Timeout("Connection timed out")),
    )

    with pytest.raises(requests.Timeout):
        api_client.fetch_response("CVE-2099-10001")


def test_fetch_response_invalid_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """Propagate JSONDecodeError when response body is malformed JSON."""
    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.json.side_effect = requests.exceptions.JSONDecodeError(
        "Invalid JSON",
        "{",
        1,
    )

    monkeypatch.setattr(api_client.requests, "get", Mock(return_value=response))

    with pytest.raises(requests.exceptions.JSONDecodeError):
        api_client.fetch_response("CVE-2099-10001")
