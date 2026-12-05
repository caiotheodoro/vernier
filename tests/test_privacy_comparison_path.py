"""`scripts/privacy_comparison_path.py`: the first content-comparison path rehearsed end to end.

Every private sentence, file name, canary and key here is synthetic and exists only in scratch
repositories under a temporary directory. The repository's own `docs/private/` is never read,
and no test claims that a comparison with real private text has run.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import privacy_compare as pc  # noqa: E402
import privacy_comparison_path as pcp  # noqa: E402


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    return pcp.build_report()


def test_the_committed_report_is_what_this_tree_generates(report: dict[str, Any]) -> None:
    assert json.loads((_ROOT / pcp.REPORT_JSON).read_text()) == report
    assert (_ROOT / pcp.REPORT_JSON).read_text() == pcp.render_json(report)
    assert (_ROOT / pcp.REPORT_MD).read_text() == pcp.render_md(report)


def test_every_rehearsal_held_and_the_counts_are_the_rows(report: dict[str, Any]) -> None:
    rows = report["rehearsals"]
    assert rows and len({row["name"] for row in rows}) == len(rows)
    assert {row["result"] for row in rows} == {pcp.HELD}
    assert report["counts"] == {"rehearsals": len(rows), "held": len(rows), "failed": 0}


def test_the_path_covers_transport_exposure_attestation_leaks_and_document_order(report: dict[str, Any]) -> None:
    names = {row["name"] for row in report["rehearsals"]}
    assert {
        "private-files-stay-out-of-git",
        "operator-attestation",
        "receipt-carries-no-private-material",
        "import-dry-run",
        "import-receipt",
        "courier-clone-current-but-unverified",
        "operator-receipt-commits-alone",
        "pulled-receipt-current-but-unverified",
        "nothing-private-crosses-to-shared-clones",
        "exposure-scan-positive-control",
        "forgery-boundary",
        "clean-download-scan",
        "private-content-in-download-refused",
        "copied-canary-in-download-refused",
        "document-edited-after-receipt",
        "document-pin-fails-only-in-preparation-gap",
        "verbatim-leak",
        "reflowed-leak",
        "canary-copy",
        "state-independent-document-edit-before-receipt",
    } <= names
    by_name = {row["name"]: row for row in report["rehearsals"]}
    assert "keyed commitment explicitly unverified" in by_name["courier-clone-current-but-unverified"]["expected"]
    assert "refused by the key holder" in by_name["forgery-boundary"]["expected"]
    assert "work tree, in a reachable blob and as a private path" in by_name["exposure-scan-positive-control"]["expected"]
    assert "preparation commit fails the pin" in by_name["document-pin-fails-only-in-preparation-gap"]["expected"]


def _leaves(node: object) -> list[object]:
    if isinstance(node, dict):
        return [leaf for value in node.values() for leaf in _leaves(value)]
    if isinstance(node, list):
        return [leaf for value in node for leaf in _leaves(value)]
    return [node]


def test_the_json_report_has_no_boolean_and_no_secret_shaped_string(report: dict[str, Any]) -> None:
    """A direct docs/*.json surface is read by the registered-boundary gate. This report uses
    strings such as `held` rather than booleans, so adding it does not move that gate's lists."""
    assert not any(isinstance(leaf, bool) for leaf in _leaves(report))
    data = (_ROOT / pcp.REPORT_JSON).read_bytes() + (_ROOT / pcp.REPORT_MD).read_bytes()
    assert pc.CANARY_RE.search(data) is None
    text = data.decode()
    assert not re.search(r"(?:synthetic|negative|document)[0-9a-f]{16}", text)
    assert "operator-note-" not in text and "loose-" not in text
    assert not re.search(r"\b[0-9a-f]{64}\b", text)


def test_the_report_says_what_it_is_not_and_preserves_the_operator_boundary(report: dict[str, Any]) -> None:
    assert "not evidence that the real docs/private/ has ever been compared" in "\n".join(report["limits"])
    assert "No real docs/private file is read" in report["what_this_is"]
    path = "\n".join(step["stage"] + " " + step["boundary"] for step in report["rehearsed_safe_path"])
    for stage in ("prepare", "plant", "attest", "carry only the receipt", "scan what would be published", "resolve the document order explicitly"):
        assert stage in path
    assert "does not make that operator decision" in path
    boundary = "\n".join(report["attestation_boundary"])
    assert "not proof transferable to a keyless clone" in boundary
    assert "keyed commitment was not verified" in boundary
    assert "key holder refuses" in boundary
    orders = {row["order"]: row for row in report["document_order_reading"]}
    assert orders["edit the protocol document after the receipt"]["observed"].startswith("STALE")
    assert "operator's decision" in orders["edit it before attestation, then commit the receipt alone"]["meaning"]


def test_the_document_and_the_makefile_name_the_report_and_validate_is_not_rewired() -> None:
    doc = (_ROOT / "docs" / "PRIVACY-COMPARE.md").read_text()
    assert pcp.REPORT_MD in doc and "make privacy-comparison-path" in doc and "make check-privacy-comparison-path" in doc
    assert "no true content comparison has run here" in doc
    makefile = (_ROOT / "Makefile").read_text()
    assert "\nprivacy-comparison-path:" in makefile and "\ncheck-privacy-comparison-path:" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "privacy-comparison-path" not in validate  # the test suite holds the report; no prerequisite is added or removed


def test_the_script_is_scratch_only_and_the_report_schema_is_closed(report: dict[str, Any]) -> None:
    source = (_ROOT / "scripts" / "privacy_comparison_path.py").read_text()
    assert "TemporaryDirectory" in source and "repositories only" in source and "No real `docs/private/` is read" in source
    assert set(report) == {
        "schema", "what_this_is", "roles", "rehearsed_safe_path", "rehearsals", "document_order_reading",
        "attestation_boundary", "limits", "counts",
    }
    assert report["schema"] == pcp.SCHEMA
