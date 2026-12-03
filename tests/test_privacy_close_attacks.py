"""`scripts/privacy_close_attacks.py`: the attacks on the close order of the absence record, and
the report that backs the owner's decision (`docs/PRIVACY-CLOSE-ATTACKS.md`).

Every scratch repository here is a public history without a `docs/private/`. Nothing private
is read, created or simulated, and no test claims a content comparison ran.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import export_paper_tables as ept  # noqa: E402
import privacy_close_attacks as pca  # noqa: E402
import privacy_compare as pc  # noqa: E402
import privacy_receipt as pr  # noqa: E402

_GUARDED = sorted({a.guard for a in pca.ATTACKS if a.guard})


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    return pca.build_report()


def test_the_committed_report_is_what_this_tree_generates(report: dict[str, Any]) -> None:
    committed = json.loads((_ROOT / pca.REPORT_JSON).read_text())
    if "base" not in report:  # a clone without the eleventh head: the earlier rule's column is not rerun
        assert pca.comparable(committed) == pca.comparable(report)
        return
    if not report["base"]["helpers_are_the_bases_bytes"]:
        # D201: a tree in which a script the rule calls is no longer the eleventh head's (the waiver's
        # removal edits scripts/secret_scan.py) cannot rerun the earlier rule's column as that head ran
        # it, and the fresh report says so. This tree's own column is still held, value for value.
        assert pca.comparable(committed) == pca.comparable(report)
        return
    assert committed == report
    assert (_ROOT / pca.REPORT_JSON).read_text() == pca.render_json(report)
    assert (_ROOT / pca.REPORT_MD).read_text() == pca.render_md(report)


def test_every_attack_ends_as_it_declares_and_none_is_refused_without_a_reason(report: dict[str, Any]) -> None:
    assert [a["name"] for a in report["attacks"]] == [a.name for a in pca.ATTACKS] and len({a.name for a in pca.ATTACKS}) == len(pca.ATTACKS)
    assert report["counts"]["declared_and_not_met"] == 0
    for row in report["attacks"]:
        assert (row["rule_now"] == pca.REFUSED) == (row["declared"] == pca.MUST_REFUSE), row["name"]
        assert bool(row["reasons_now"]) == (row["rule_now"] == pca.REFUSED), row["name"]
        # A limit is published with what holds it instead, or with the word that nothing does.
        assert ("held_instead_by" in row) == (row["declared"] == pca.LIMIT), row["name"]
    # The honest close is not refused by the stricter rule, and is still no receipt's word.
    assert report["the_honest_closed_head"] == {**report["the_honest_closed_head"], "close": pca.PASSED, "fresh": pca.REFUSED, "stamp_is_current": True}


def test_the_stricter_rule_refuses_everything_the_earlier_rule_refused(report: dict[str, Any]) -> None:
    if "base" not in report:
        pytest.skip("the eleventh integrated head is not in this clone")
    if not report["base"]["helpers_are_the_bases_bytes"]:
        pytest.skip("a script the rule calls is not the eleventh head's here: the earlier rule's column is not that head's rule (D201)")
    assert report["base"]["helpers_are_the_bases_bytes"] is True
    assert report["the_honest_closed_head"]["close_at_base"] == pca.PASSED
    for row in report["attacks"]:
        if row["rule_at_base"] == pca.REFUSED:
            assert row["rule_now"] == pca.REFUSED, row["name"]
        # A guard is named exactly where the earlier rule let the attack through and this one does not.
        if row["rule_at_base"] == pca.PASSED and row["rule_now"] == pca.REFUSED:
            assert row.get("refused_by") in _GUARDED, row["name"]


@pytest.mark.parametrize("guard", _GUARDED)
def test_an_attack_passes_again_when_the_guard_named_for_it_is_taken_out(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, guard: str) -> None:
    """The report's `refused_by` column is held to the code: without that one function, each
    attack that names it passes, unless another reason of the rule also refuses it."""
    template = pca.build_closed(tmp_path / "closed")
    names = {a.name for a in pca.ATTACKS if a.guard == guard}
    with_guard = {r["name"]: r for r in pca.run_attacks(template, tmp_path, None, only=names)}
    assert all(r["rule_now"] == pca.REFUSED for r in with_guard.values())
    monkeypatch.setattr(pr, guard, lambda *args, **kwargs: [])
    without = {r["name"]: r for r in pca.run_attacks(template, tmp_path, None, only=names)}
    for name, row in without.items():
        assert row["reasons_now"] != with_guard[name]["reasons_now"], name
    passing = {name for name, row in without.items() if row["rule_now"] == pca.PASSED}
    # Two attacks are refused twice over (a submodule entry leaves the work tree differing; a
    # typed stamp is also not hexadecimal only under the same guard), so at least one must pass.
    assert passing, (guard, without)


def test_the_order_has_no_head_where_fresh_and_the_stamp_both_hold_and_close_holds_at_each(report: dict[str, Any]) -> None:
    order = report["order"]
    assert len(order) == 6 and all(row["close"] == pca.PASSED for row in order)
    assert not any(row["fresh"] == pca.PASSED and row["stamp_is_current"] for row in order)
    assert [row["fresh"] == pca.PASSED for row in order] == [True, False, False, False, True, False]
    assert [row["stamp_is_current"] for row in order] == [False, True, False, True, False, True]


def test_the_scratch_stamp_is_the_one_the_paper_tables_would_write(tmp_path: Path) -> None:
    root = pca.build_closed(tmp_path / "closed")
    assert ept.content_revision(root) == pr.content_commit(root, "HEAD")[: ept._REV_LENGTH] == ept.committed_stamp(root)
    assert pca.stamp_is_current(root) and ept.check_stamp(root) == 0
    assert pr._CLOSE_REV_VALUE.pattern == ept._REV_LINE.pattern


def test_a_close_does_not_touch_what_the_dated_snapshots_hashed(report: dict[str, Any]) -> None:
    assert report["close_files_the_availability_snapshot_hashed"] == [] == pca.snapshot_overlap()


def test_the_report_holds_no_canary_no_commit_id_of_a_scratch_history_and_says_what_it_is_not() -> None:
    for rel in (pca.REPORT_JSON, pca.REPORT_MD):
        data = (_ROOT / rel).read_bytes()
        assert not pc.CANARY_RE.search(data)
        assert b"No `docs/private/` is read, created or" in data or b"No docs/private/ is read, created or simulated" in data
    for row in json.loads((_ROOT / pca.REPORT_JSON).read_text())["attacks"]:
        assert not any(pca._IDS.search(reason) for reason in row["reasons_now"])


def test_the_document_and_the_makefile_name_the_report() -> None:
    doc = (_ROOT / "docs" / "PRIVACY-COMPARE.md").read_text()
    assert pca.REPORT_MD in doc and "make privacy-close-attacks" in doc
    makefile = (_ROOT / "Makefile").read_text()
    assert "\nprivacy-close-attacks:" in makefile and "\ncheck-privacy-close-attacks:" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "privacy-close-attacks" not in validate  # the test suite holds the report; no prerequisite is added or removed
