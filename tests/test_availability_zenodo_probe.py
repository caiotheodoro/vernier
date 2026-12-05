"""Negative controls for the Zenodo availability probe (the wave-14 verifier's N7).

No network is used. `_open_once` is replaced by a transport that returns or raises exactly
what the case says, so a retry, a redirect chain, or an over-promoted record id cannot pass
unnoticed.
"""

from __future__ import annotations

import json
import sys
import urllib.error
from pathlib import Path
from typing import Any, Callable

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import check_availability as ca  # noqa: E402
import check_release_metadata as crm  # noqa: E402

OpenOnce = Callable[[str, float], tuple[int, bytes, str | None]]


def _install(monkeypatch: pytest.MonkeyPatch, transport: OpenOnce) -> None:
    monkeypatch.setattr(ca, "_open_once", transport)


def test_network_errors_are_retried_inside_the_tree_and_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def transport(url: str, timeout: float) -> tuple[int, bytes, str | None]:
        calls.append(url)
        if len(calls) < 3:
            raise urllib.error.URLError(TimeoutError("TLS handshake timed out"))
        return 200, b"body", None

    _install(monkeypatch, transport)
    sleeps: list[float] = []
    report = ca._fetch_report("https://doi.org/10.5281/zenodo.fake", sleep=sleeps.append)

    assert calls == ["https://doi.org/10.5281/zenodo.fake"] * 3
    assert sleeps == [ca._RETRY_BACKOFF_SECONDS, ca._RETRY_BACKOFF_SECONDS * 2]
    assert report["http_status"] == 200
    assert report["body"] == b"body"
    assert report["n_attempts"] == 3
    assert [a["network_error"] is not None for a in report["attempts"]] == [True, True, False]
    assert report["attempts"][0]["network_error"]["type"] == "URLError"


@pytest.mark.parametrize("status", [200, 302, 400, 404])
def test_ordinary_http_answers_are_observations_not_retried(monkeypatch: pytest.MonkeyPatch, status: int) -> None:
    calls = 0

    def transport(url: str, timeout: float) -> tuple[int, bytes, str | None]:
        nonlocal calls
        calls += 1
        return status, b"", None

    _install(monkeypatch, transport)
    report = ca._fetch_report("https://doi.org/10.5281/zenodo.fake", sleep=lambda seconds: None)
    assert calls == 1
    assert report["n_attempts"] == 1
    assert report["http_status"] == status


def test_transient_http_status_is_retried_then_the_success_carries_the_attempts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answers = iter([(503, b"", None), (200, b"ok", None)])

    def transport(url: str, timeout: float) -> tuple[int, bytes, str | None]:
        return next(answers)

    _install(monkeypatch, transport)
    report = ca._fetch_report("https://example.org/x", sleep=lambda seconds: None)
    assert report["http_status"] == 200
    assert report["n_attempts"] == 2
    assert [a["http_status"] for a in report["attempts"]] == [503, 200]


def test_exhausted_network_errors_do_not_become_a_status_or_a_record(monkeypatch: pytest.MonkeyPatch) -> None:
    def transport(url: str, timeout: float) -> tuple[int, bytes, str | None]:
        raise urllib.error.URLError("TLS handshake timed out")

    _install(monkeypatch, transport)
    report = ca._fetch_report("https://doi.org/10.5281/zenodo.fake", sleep=lambda seconds: None)
    assert report["n_attempts"] == ca._RETRY_ATTEMPTS
    assert report["http_status"] is None
    assert report["network_error"] is not None
    resolution = ca.interpret_doi_resolution(report)
    assert resolution["record_id"] is None
    assert resolution["candidate_record_id"] is None
    assert "no resolution is established" in str(resolution["uncertainty"])
    with pytest.raises(RuntimeError, match="failed after"):
        ca._get_final("https://doi.org/10.5281/zenodo.fake")


def test_redirect_chain_is_preserved_and_http_200_at_the_record_url_confirms_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = {
        "https://doi.org/10.5281/zenodo.fake": (302, b"", "https://zenodo.org/doi/10.5281/zenodo.fake"),
        "https://zenodo.org/doi/10.5281/zenodo.fake": (302, b"", "/records/24481860"),
        "https://zenodo.org/records/24481860": (200, b"record", None),
    }

    def transport(url: str, timeout: float) -> tuple[int, bytes, str | None]:
        return responses[url]

    _install(monkeypatch, transport)
    report = ca._fetch_report("https://doi.org/10.5281/zenodo.fake", sleep=lambda seconds: None)
    assert [entry["http_status"] for entry in report["redirect_chain"]] == [302, 302, 200]
    assert report["redirect_chain"][1]["location"] == "/records/24481860"
    resolution = ca.interpret_doi_resolution(report)
    assert resolution["http_status"] == 200
    assert resolution["record_id"] == "24481860"
    assert resolution["record_id_evidence"] == "terminal_http_200_zenodo_record_url"
    assert resolution["candidate_record_id"] == "24481860"
    assert resolution["uncertainty"] is None


def test_redirect_location_is_a_candidate_not_a_fact_when_the_target_cannot_be_fetched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def transport(url: str, timeout: float) -> tuple[int, bytes, str | None]:
        if url == "https://doi.org/10.5281/zenodo.fake":
            return 302, b"", "https://zenodo.org/records/24481860"
        raise urllib.error.URLError("TLS handshake timed out")

    _install(monkeypatch, transport)
    report = ca._fetch_report("https://doi.org/10.5281/zenodo.fake", sleep=lambda seconds: None)
    resolution = ca.interpret_doi_resolution(report)
    assert report["n_attempts"] == ca._RETRY_ATTEMPTS
    assert resolution["http_status"] is None
    assert resolution["record_id"] is None
    assert resolution["candidate_record_id"] == "24481860"
    assert resolution["candidate_record_ids"] == [
        {"record_id": "24481860", "source": "redirect_location", "url": "https://zenodo.org/records/24481860"}
    ]
    assert "no HTTP 200 Zenodo record page was fetched" in str(resolution["uncertainty"])


def test_negative_control_fake_404_is_not_retried_or_interpreted(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0

    def transport(url: str, timeout: float) -> tuple[int, bytes, str | None]:
        nonlocal calls
        calls += 1
        return 404, b"", None

    _install(monkeypatch, transport)
    resolution = ca.interpret_doi_resolution(
        ca._fetch_report("https://doi.org/10.5281/zenodo.no-such-control", sleep=lambda seconds: None)
    )
    assert calls == 1
    assert resolution["http_status"] == 404
    assert resolution["record_id"] is None
    assert resolution["candidate_record_id"] is None
    assert "HTTP 404" in str(resolution["uncertainty"])


def test_negative_control_fake_record_number_on_another_host_is_not_a_zenodo_record(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = {
        "https://doi.org/10.5281/zenodo.fake": (302, b"", "https://example.org/records/123456"),
        "https://example.org/records/123456": (200, b"not zenodo", None),
    }

    def transport(url: str, timeout: float) -> tuple[int, bytes, str | None]:
        return responses[url]

    _install(monkeypatch, transport)
    resolution = ca.interpret_doi_resolution(
        ca._fetch_report("https://doi.org/10.5281/zenodo.fake", sleep=lambda seconds: None)
    )
    assert resolution["http_status"] == 200
    assert resolution["record_id"] is None
    assert resolution["candidate_record_id"] is None
    assert "not a Zenodo /records/<id> URL" in str(resolution["uncertainty"])


def test_negative_control_fake_non_http_redirect_is_not_followed_or_interpreted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def transport(url: str, timeout: float) -> tuple[int, bytes, str | None]:
        calls.append(url)
        return 302, b"", "javascript:alert(1)"

    _install(monkeypatch, transport)
    resolution = ca.interpret_doi_resolution(
        ca._fetch_report("https://doi.org/10.5281/zenodo.fake", sleep=lambda seconds: None)
    )
    assert calls == ["https://doi.org/10.5281/zenodo.fake"]
    assert resolution["record_id"] is None
    assert resolution["candidate_record_id"] is None
    assert resolution["redirect_error"] is not None
    assert "scheme is not http/https" in str(resolution["uncertainty"])
    assert ca._zenodo_record_id("ftp://zenodo.org/records/24481860") is None


def test_conflicting_redirect_candidates_are_all_kept_but_only_the_terminal_200_confirms(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = {
        "https://doi.org/x": (302, b"", "https://zenodo.org/records/111"),
        "https://zenodo.org/records/111": (302, b"", "/records/222"),
        "https://zenodo.org/records/222": (200, b"record", None),
    }

    def transport(url: str, timeout: float) -> tuple[int, bytes, str | None]:
        return responses[url]

    _install(monkeypatch, transport)
    resolution = ca.interpret_doi_resolution(ca._fetch_report("https://doi.org/x", sleep=lambda seconds: None))
    assert resolution["record_id"] == "222"
    assert [candidate["record_id"] for candidate in resolution["candidate_record_ids"]] == ["111", "222", "222"]
    assert [candidate["source"] for candidate in resolution["candidate_record_ids"]] == [
        "redirect_location",
        "redirect_location",
        "final_url",
    ]


def test_derive_release_never_uses_a_candidate_as_the_concept_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ca, "_citation_field", lambda name: {"version": "paper-v3.0", "doi": "10.5281/zenodo.2"}[name])
    release = ca.derive_release(
        {
            "tags": {},
            "main": None,
            "releases": {"latest_release_tag": None, "assets": {}},
        },
        {
            "concept_doi": "10.5281/zenodo.1",
            "records": [{"version": "paper-v2.0", "doi": "10.5281/zenodo.2", "record_id": "2", "files": []}],
            "doi_resolution": {
                "10.5281/zenodo.1": {"http_status": 302, "record_id": None, "candidate_record_id": "2"}
            },
        },
        {"dataset": {"files": {}}, "repo_card_digest": "x", "space": {}},
        {
            "commit": "c" * 40,
            "commits_ahead_of_version_tag": None,
            "commits_ahead_of_github_main": None,
            "github_branches_containing_commit": None,
            "paper_files_changed_since_version_tag": None,
        },
    )
    assert release["concept_doi_resolves_to_version"] is None


def test_old_schema_2_snapshot_still_renders_byte_for_byte() -> None:
    snapshot = json.loads((_ROOT / "docs/AVAILABILITY.json").read_text())
    assert ca.render(snapshot) == (_ROOT / "docs/AVAILABILITY.md").read_text()


def test_detailed_resolution_rendering_separates_fact_candidate_and_uncertainty() -> None:
    snapshot = json.loads((_ROOT / "docs/AVAILABILITY.json").read_text())
    doi = snapshot["zenodo"]["records"][-1]["doi"]
    snapshot["zenodo"]["doi_resolution"][doi] = {
        "http_status": None,
        "record_id": None,
        "record_id_evidence": "none",
        "candidate_record_id": "24481860",
        "n_attempts": 3,
        "uncertainty": "network error remained after the recorded retries; no resolution is established",
    }
    rendered = ca.render(snapshot)
    assert "| DOI | HTTP status | Resolves to record | Candidate record | Evidence for the record | Attempts | Uncertainty |" in rendered
    assert f"| `{doi}` | no response | none | 24481860 | none | 3 | network error remained" in rendered


def _resolution_gate_errors(tmp_path: Path, resolution: dict[str, object]) -> list[str]:
    snapshot = json.loads((_ROOT / "docs/AVAILABILITY.json").read_text())
    doi = snapshot["zenodo"]["records"][-1]["doi"]
    snapshot["zenodo"]["doi_resolution"][doi] = resolution
    docs = tmp_path / "docs"
    docs.mkdir(exist_ok=True)
    (docs / "AVAILABILITY.json").write_text(json.dumps(snapshot))
    errors: list[str] = []
    crm.check_doi_resolution_uncertainty(errors, tmp_path)
    return errors


def _valid_uncertain_resolution() -> dict[str, Any]:
    return {
        "http_status": None,
        "record_id": None,
        "record_id_evidence": "none",
        "candidate_record_id": "24481860",
        "candidate_record_ids": [
            {"record_id": "24481860", "source": "redirect_location", "url": "https://zenodo.org/records/24481860"}
        ],
        "final_url": None,
        "redirect_chain": [
            {
                "url": "https://doi.org/10.5281/zenodo.fake",
                "http_status": 302,
                "location": "https://zenodo.org/records/24481860",
            },
            {
                "url": "https://zenodo.org/records/24481860",
                "http_status": None,
                "location": None,
                "error": {"type": "URLError", "message": "TLS handshake timed out"},
            },
        ],
        "attempts": [{"attempt": 1, "chain": []}],
        "n_attempts": 1,
        "network_error": {"type": "URLError", "message": "TLS handshake timed out"},
        "redirect_error": None,
        "redirect_limit_exceeded": False,
        "unfetched_url": "https://zenodo.org/records/24481860",
        "uncertainty": "network error remained after the recorded retries; no resolution is established",
    }


def test_resolution_gate_accepts_an_uncertain_candidate_without_promoting_it(tmp_path: Path) -> None:
    assert _resolution_gate_errors(tmp_path, _valid_uncertain_resolution()) == []

    confirmed = _valid_uncertain_resolution()
    confirmed.update(
        http_status=200,
        record_id="24481860",
        record_id_evidence="terminal_http_200_zenodo_record_url",
        final_url="https://zenodo.org/records/24481860",
        network_error=None,
        uncertainty=None,
    )
    confirmed["candidate_record_ids"].append(
        {"record_id": "24481860", "source": "final_url", "url": "https://zenodo.org/records/24481860"}
    )
    assert _resolution_gate_errors(tmp_path, confirmed) == []
    confirmed["candidate_record_ids"].pop()
    assert any("final_url candidate" in error for error in _resolution_gate_errors(tmp_path, confirmed))


def test_resolution_gate_refuses_a_candidate_promoted_without_terminal_200(tmp_path: Path) -> None:
    resolution = _valid_uncertain_resolution()
    resolution["record_id"] = "24481860"
    errors = _resolution_gate_errors(tmp_path, resolution)
    assert any("without terminal HTTP 200" in error for error in errors)
    assert any("not the record id of the terminal URL" in error for error in errors)


def test_resolution_gate_refuses_detailed_unresolved_record_with_no_uncertainty(tmp_path: Path) -> None:
    resolution = _valid_uncertain_resolution()
    resolution["uncertainty"] = None
    assert any("no explicit uncertainty" in error for error in _resolution_gate_errors(tmp_path, resolution))


def test_resolution_gate_refuses_incoherent_attempts_or_candidate_evidence(tmp_path: Path) -> None:
    resolution = _valid_uncertain_resolution()
    resolution["n_attempts"] = 2
    resolution["candidate_record_ids"] = [
        {"record_id": "24481860", "source": "redirect_location", "url": "https://example.org/records/24481860"}
    ]
    errors = _resolution_gate_errors(tmp_path, resolution)
    assert any("n_attempts" in error for error in errors)
    assert any("not the Zenodo record id of its URL" in error for error in errors)


def test_resolution_gate_preserves_pre_hardening_schema_2_entries_without_reinterpreting_them(tmp_path: Path) -> None:
    errors: list[str] = []
    snapshot = json.loads((_ROOT / "docs/AVAILABILITY.json").read_text())
    docs = tmp_path / "docs"
    docs.mkdir(exist_ok=True)
    (docs / "AVAILABILITY.json").write_text(json.dumps(snapshot))
    crm.check_doi_resolution_uncertainty(errors, tmp_path)
    assert errors == []
