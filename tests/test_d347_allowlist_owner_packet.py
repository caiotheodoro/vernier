"""The D347 allowlist owner packet is computed, carries no secret-shaped string and decides nothing.

`scripts/d347_allowlist_owner_packet.py` writes the packet the owner's ruling on D347's one
secret-scan allowlist entry can be read from. These tests hold that the committed files are what
the script computes now, that the scope it reports is the scan's own, that the value is never
copied, and that the packet neither rules nor is read by the scan.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import d347_allowlist_owner_packet as pkg  # noqa: E402
import secret_scan  # noqa: E402


@pytest.fixture(scope="module")
def record() -> dict[str, Any]:
    return pkg.build(_REPO)


def test_the_committed_packet_is_what_the_script_computes(record: dict[str, Any]) -> None:
    assert pkg.check(_REPO) == []
    assert json.loads((_REPO / pkg.PACKET_JSON).read_text()) == record


def test_the_entry_is_one_rule_one_content_addressed_path_and_one_digest(record: dict[str, Any]) -> None:
    assert pkg.KEY in secret_scan.ALLOWLIST
    assert record["entry"]["present"] is True
    assert record["object"]["file_name_is_sha256_of_bytes"] is True
    assert record["object"]["manifest_row"]["artifact_digest_is_object_sha256"] is True
    assert record["object"]["manifest_row"]["member_sha256_agrees"] is True
    without = record["without_entry"]
    assert without["rules"] == [pkg.RULE]
    assert without["digests"] == [pkg.DIGEST]
    assert without["findings"] == len(without["lines_in_member"]) > 0
    assert record["with_entry"]["findings"] == 0


def test_the_entry_covers_no_other_path_and_no_other_value(record: dict[str, Any]) -> None:
    width = record["width"]
    assert width["same_bytes_at_another_path_findings"] == record["without_entry"]["findings"]
    assert width["another_value_at_this_path_findings"] == record["without_entry"]["findings"]
    assert width["another_value_digests_differ_from_entry"] is True
    # Building the packet leaves the scan's own table as committed.
    before = dict(secret_scan.ALLOWLIST)
    pkg.build(_REPO)
    assert secret_scan.ALLOWLIST == before


def test_the_value_is_shaped_like_the_generator_and_is_never_copied(record: dict[str, Any]) -> None:
    value = record["value"]
    assert value["printed_here"] is False
    assert value["distinct_values"] == 1
    assert value["every_value_has_that_shape"] is True
    assert value["generator_expression_occurrences"] >= 1
    assert value["tracked_files_holding_it_elsewhere"] == []
    for rel in (pkg.PACKET_JSON, pkg.PACKET_MD):
        text = (_REPO / rel).read_text()
        assert not re.search(r"synthetic[0-9a-f]{16}", text)
        assert list(secret_scan.scan_text(text, rel)) == []


def test_nothing_is_decided_and_the_scan_does_not_read_the_packet(record: dict[str, Any]) -> None:
    assert record["state"] == "NOT DECIDED"
    assert record["recommendation"] is None
    assert {o["id"] for o in record["options"]} == {
        "approve-as-written",
        "approve-with-tightening",
        "reject-revert-entry-only",
        "reject-remove-object",
    }
    assert (_REPO / pkg.PACKET_MD).read_text().rstrip().endswith("NOT DECIDED.")
    assert "d347_allowlist_owner_packet" not in (_REPO / "scripts/secret_scan.py").read_text()
    # The wave-20 control is reported as it stands, not moved by this packet.
    assert record["wave20_control"]["agrees"] is False
