"""`scripts/privacy_close_attacks.py`: the attacks on the close order of the absence record, and
the report that backs the owner's decision (`docs/PRIVACY-CLOSE-ATTACKS.md`).

Every repository here is a scratch one under a temporary directory. The repository's own
`docs/private/` is never read. Where an attack needs a machine that holds the directory, the
scratch one is empty or, for a receipt, holds synthetic words drawn at run time. No test
claims a comparison with the real private text ran.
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
        assert b"The repository's `docs/private/` is never read" in data or b"The repository's docs/private/ is never read" in data
        assert b"nothing here is evidence about it" in data
    for row in json.loads((_ROOT / pca.REPORT_JSON).read_text())["attacks"]:
        assert not any(pca._IDS.search(reason) for reason in row["reasons_now"])


def test_the_document_and_the_makefile_name_the_report() -> None:
    doc = (_ROOT / "docs" / "PRIVACY-COMPARE.md").read_text()
    assert pca.REPORT_MD in doc and "make privacy-close-attacks" in doc
    makefile = (_ROOT / "Makefile").read_text()
    assert "\nprivacy-close-attacks:" in makefile and "\ncheck-privacy-close-attacks:" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "privacy-close-attacks" not in validate  # the test suite holds the report; no prerequisite is added or removed


# --- the thirteenth wave: what the twelfth head's rule let through -------------------------------


def test_what_passed_the_twelfth_heads_rule_is_refused_or_is_a_declared_limit(report: dict[str, Any]) -> None:
    if "prior" not in report:
        pytest.skip("the twelfth integrated head is not in this clone")
    assert report["prior"]["commit"] == pca.PRIOR_COMMIT
    later = {a.name for a in pca.W13_ATTACKS}
    for row in report["attacks"]:
        if row["rule_at_prior"] == pca.REFUSED:
            assert row["rule_now"] == pca.REFUSED, row["name"]
        if row["name"] in later:
            # Each was written against that head's rule and passed it.
            assert row["rule_at_prior"] == pca.PASSED, row["name"]
            assert row["family"] in {"names", "environment", "private", "receipt"}
    since = (*pca.W13_ATTACKS, *pca.W14_ATTACKS)
    assert report["counts"]["passed_at_prior_and_refused_now"] == sum(a.expect == pca.MUST_REFUSE for a in since)
    assert {family for family, _ in pca.FAMILIES} == {a.family for a in pca.ATTACKS}


def test_a_receipt_is_current_only_on_its_own_commit_and_a_stale_one_excuses_nothing_but_residue(report: dict[str, Any]) -> None:
    order = report["receipt_order"]
    assert [row["state"] for row in order] == ["CURRENT", "STALE", "STALE", "STALE"]
    assert [row["require"] == pca.PASSED for row in order] == [True, False, False, False]
    # No head of choice D has a receipt that covers the tree and a stamp that names the content commit.
    assert not any(row["state"] == "CURRENT" and row["stamp_is_current"] for row in order)
    assert all(row["close"] == pca.PASSED for row in order) and [row["fresh"] == pca.PASSED for row in order] == [True, False, False, False]
    assert report["the_honest_closed_head_of_a_receipt"] == {k: v for k, v in order[-1].items() if k != "step"}
    by_name = {row["name"]: row for row in report["attacks"]}
    for name in ("stale_receipt_then_public_document", "stale_receipt_then_merge", "receipt_committed_with_a_document"):
        assert any("STALE by more than a close writes" in reason for reason in by_name[name]["reasons_now"]), name


def test_the_choices_table_is_read_off_the_step_tables(report: dict[str, Any]) -> None:
    rows = pca.choice_rows(report)
    assert [label[0] for label, _, _ in rows] == ["A", "B", "B", "C", "D", "D"]
    assert rows[0][1] == report["order"][3] and rows[-1][1] == report["receipt_order"][-1]
    text = pca.render_md(report)
    assert "## The four choices at their last head" in text and "No row is a head of this repository" in text


def test_no_record_is_taken_in_a_linked_work_tree_of_a_checkout_that_holds_the_directory(tmp_path: Path) -> None:
    root = pca.build_before_record(tmp_path / "holder")
    (root / pr.PRIVATE_DIR).mkdir()
    linked = tmp_path / "linked"
    pca._git(root, "worktree", "add", "-q", "--detach", str(linked))
    assert not pr.private_exists(linked) and pr.private_holders(linked) == ["1 other work tree(s) of this repository"]
    with pytest.raises(pc.GateError, match="another work tree"):
        pr.record_absence(linked, controls=dict.fromkeys(pr.CONTROL_KEYS, True))
    (root / pr.PRIVATE_DIR).rmdir()
    assert pr.private_holders(linked) == []
    record, findings = pr.record_absence(linked, controls=dict.fromkeys(pr.CONTROL_KEYS, True))
    assert record is not None and not findings


@pytest.mark.parametrize("where", ["branch", "path", "message"])
def test_no_record_is_taken_over_a_canary_that_no_blob_holds(tmp_path: Path, where: str) -> None:
    root = pca.build_before_record(tmp_path / "scratch")
    token = pc.new_canary()
    if where == "branch":
        pca._git(root, "branch", f"topic/{token}")
    elif where == "path":
        pca._commit(root, {f"docs/{token}.md": "A public sentence in a file whose name is the token.\n"}, "a named file")
    else:
        pca._commit(root, {"docs/MORE.md": "A public sentence.\n"}, f"more {token}")
    assert pc.scan_canaries(root, history=True)[0] == []
    record, findings = pr.record_absence(root, controls=dict.fromkeys(pr.CONTROL_KEYS, True))
    assert record is None and len(findings) == 1 and "canary in the" in findings[0] and token not in findings[0]


def test_the_environment_refusal_lets_a_hooks_own_index_through(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = pca.build_before_record(tmp_path / "scratch")
    assert pr.close_environment_reasons(root) == []
    monkeypatch.setenv("GIT_INDEX_FILE", ".git/index")
    assert pr.close_environment_reasons(root) == []
    monkeypatch.setenv("GIT_INDEX_FILE", str(tmp_path / "another-index"))
    assert any("GIT_INDEX_FILE" in reason for reason in pr.close_environment_reasons(root))


def test_what_this_clones_configuration_hides_from_git_status_is_refused_from_the_bytes(tmp_path: Path) -> None:
    """The fourteenth wave's family. A clean filter and `core.fileMode=false` are set in files no
    push carries; each leaves `git status` silent over a work tree that is not HEAD's, and the
    twelfth and thirteenth heads' rules read "no tracked file differs" from that silence."""
    template = pca.build_closed(tmp_path / "closed")
    assert pr.unreported_edits(template) == []  # the honest closed head: every tracked file is HEAD's, byte for byte
    names = {a.name for a in pca.W14_ATTACKS}
    rows = {r["name"]: r for r in pca.run_attacks(template, tmp_path, None, only=names)}
    assert set(rows) == names == {"edit_hidden_by_clean_filter", "executable_bit_hidden_by_file_mode", "file_ignored_by_configured_rules_file"}
    for name in ("edit_hidden_by_clean_filter", "executable_bit_hidden_by_file_mode"):
        assert rows[name]["rule_now"] == pca.REFUSED
        assert any("git reports no edit to them" in reason for reason in rows[name]["reasons_now"]), rows[name]
    # The third is a limit, published as one: the rule counts what git does not ignore.
    assert rows["file_ignored_by_configured_rules_file"]["rule_now"] == pca.PASSED


def test_a_plain_edit_and_a_flagged_entry_are_left_to_the_reasons_that_already_name_them(tmp_path: Path) -> None:
    """`unreported_edits` adds nothing to an edit git reports, or to one the index flags refuse."""
    root = pca.build_closed(tmp_path / "closed")
    (root / "README.md").write_text("An edit git reports.\n")
    assert pr.unreported_edits(root) == []
    pca._git(root, "checkout", "-q", "--", "README.md")
    pca._a_assume_unchanged(root)
    assert pr.unreported_edits(root) == ["README.md"]
    assert pr.unreported_edits(root, flagged={"README.md"}) == []
    assert not any("git reports no edit to them" in reason for reason in pr.close_clone_reasons(root))
