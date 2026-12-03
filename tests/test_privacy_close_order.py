"""The absence record at a closed head (`scripts/privacy_receipt.py`, `docs/PRIVACY-COMPARE.md`,
"The close order"; the tenth verifier's N1).

Every scratch repository here is a public history without a `docs/private/`. Nothing private
is read, created or simulated, and no test claims a content comparison ran.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import ci_record_close as crc  # noqa: E402
import ci_runs_status as crs  # noqa: E402
import privacy_compare as pc  # noqa: E402
import privacy_gate  # noqa: E402
import privacy_receipt as pr  # noqa: E402

_HELD = dict.fromkeys(pr.CONTROL_KEYS, True)
_FLAG = "--require-absence-of-close"
# The tenth integrated head, the commit its absence record names, and the last commit before the
# stamp that was pushed for the run the close recorded. Commit ids of this history, not results.
_W10_HEAD, _W10_RECORD_OF, _W10_LAST_BEFORE_STAMP = "e45674f648fa67e6d2f6312a7bb1c3ecf9f986ed", "20d3d0dded4f4651daf650a34ad5b4d05c1d7d69", "5bbbd49c2cda"


def _has(rev: str) -> bool:
    return not privacy_gate.is_shallow(_ROOT) and pc._git_ok(_ROOT, "cat-file", "-e", f"{rev}^{{commit}}")


def _git(root: Path, *args: str) -> str:
    return pc._git(root, *args)


@pytest.fixture
def closed(tmp_path: Path) -> tuple[Path, dict[str, Any], str]:
    """(clone, record, the record's commit): a record committed alone, then a stamp, a run
    record with the handoff's block, and a stamp, as `make ci-record-close` leaves them."""
    root = pr._scratch_repo(tmp_path, "clone")
    pr._close_write(
        root,
        {
            pr.CLOSE_RUN_RECORD[0]: '{"runs": []}\n',
            pr.CLOSE_RUN_RECORD[1]: "No run is recorded in this scratch history yet.\n",
            pr.CLOSE_HANDOFF: pr._close_handoff("The run record names no head."),
            pr.CLOSE_STAMP: pr._close_stamp("none"),
        },
        "the files a close writes",
    )
    record, findings = pr.record_absence(root, controls=_HELD)
    assert findings == [] and record is not None
    pr._close_write(root, {pr.ABSENCE: pr.render(record)}, "absence record")
    pr._close_write(root, {pr.CLOSE_STAMP: pr._close_stamp_here(root)}, "stamp")
    pr._close_write(
        root,
        {pr.CLOSE_RUN_RECORD[0]: '{"runs": [1]}\n', pr.CLOSE_RUN_RECORD[1]: "One run.\n", pr.CLOSE_HANDOFF: pr._close_handoff("The run record names the pushed head.")},
        "run record",
    )
    pr._close_write(root, {pr.CLOSE_STAMP: pr._close_stamp_here(root)}, "stamp")
    return root, record, record["commit"]


def _ask(root: Path, **kw: bool) -> tuple[str, list[str], list[str]]:
    return pr.status(root, history=kw.pop("history", True), require_current=False, **kw)


# --- the rule ----------------------------------------------------------------------------------


def test_the_residue_is_the_closes_own_files_and_patterns() -> None:
    """The rule is typed in the script the record hashes; this holds it to the close's."""
    assert set(pr.CLOSE_RESIDUE) == {*crc.RECORD_FILES, crc.STAMP} and len(pr.CLOSE_RESIDUE) == 4
    assert (pr.CLOSE_HANDOFF, pr.CLOSE_STAMP) == (crc.HANDOFF, crc.STAMP)
    assert (pr.CLOSE_STATUS_BEGIN, pr.CLOSE_STATUS_END) == (crs.STATUS_BEGIN, crs.STATUS_END)
    assert (pr._CLOSE_STATUS_BLOCK.pattern, pr._CLOSE_STATUS_BLOCK.flags) == (crc._STATUS_BLOCK.pattern, crc._STATUS_BLOCK.flags)
    assert pr._CLOSE_REV_LINE.pattern == crc._REV_LINE.pattern
    assert not set(pr.CLOSE_RESIDUE) & {pr.ABSENCE, pc.RECEIPT, *pr.ABSENCE_TOOLS}


def test_the_close_controls_hold_and_are_not_written_into_a_record(closed: tuple[Path, dict[str, Any], str]) -> None:
    held = pr.close_controls()
    assert sorted(held) == sorted(pr.CLOSE_CONTROL_KEYS) and all(held.values()), held
    # The record's block and schema are what they were: no close control is a key of a record.
    assert not set(pr.CLOSE_CONTROL_KEYS) & set(pr.CONTROL_KEYS)
    assert set(closed[1]["controls"]) == set(pr.CONTROL_KEYS) and pr.ABSENCE_SCHEMA == "vernier.privacy-absence/2"


@pytest.mark.parametrize(
    ("broken", "fails"),
    [
        ("block", {"close_handoff_prose_outside_block_refused"}),
        ("revision", {"close_stamp_beyond_revision_line_refused"}),
        ("paths", {"close_non_residue_path_refused", "close_path_added_and_removed_refused"}),
        ("merge", {"close_merge_after_record_refused"}),
        ("canary", {"close_canary_in_residue_refused"}),
        ("untracked", {"close_untracked_file_refused"}),
        # The guards added after the attacks of docs/PRIVACY-CLOSE-ATTACKS.md, one at a time.
        ("_regular_file_reasons", {"close_residue_not_regular_file_refused"}),
        ("_text_reasons", {"close_residue_binary_refused", "close_run_record_not_json_refused"}),
        ("_single_pattern_reasons", {"close_second_status_block_refused", "close_second_revision_line_refused"}),
        ("_stamp_value_reasons", {"close_stamp_not_content_commit_refused"}),
        ("_shape_reasons", {"close_stamp_with_run_record_refused", "close_empty_commit_refused"}),
        ("close_clone_reasons", {"close_hidden_index_flag_refused", "close_replace_ref_refused"}),
        ("scan_commit_text", {"close_canary_in_commit_message_refused"}),
    ],
)
def test_a_close_control_fails_when_the_check_it_is_about_is_taken_out(monkeypatch: pytest.MonkeyPatch, broken: str, fails: set[str]) -> None:
    everything = re.compile(r".*", re.DOTALL)
    if broken == "block":
        monkeypatch.setattr(pr, "_CLOSE_STATUS_BLOCK", everything)
    elif broken == "revision":
        monkeypatch.setattr(pr, "_CLOSE_REV_LINE", everything)
    elif broken == "paths":
        monkeypatch.setattr(pr, "CLOSE_RESIDUE", (*pr.CLOSE_RESIDUE, "docs/LATER.md", "docs/BRIEFLY.md"))
    elif broken == "merge":
        real = pc._git

        def linear(root: Path, *args: str) -> str:
            out = real(root, *args)
            if args[:3] == ("rev-list", "--reverse", "--parents"):
                out = "\n".join(" ".join(line.split()[:2]) for line in out.splitlines())
            return out

        monkeypatch.setattr(pc, "_git", linear)
    elif broken == "canary":
        search = pc.scan_canaries
        monkeypatch.setattr(pc, "scan_canaries", lambda root, history: ([], search(root, history=history)[1]))
    elif broken == "untracked":
        monkeypatch.setattr(pr, "_untracked", lambda root: [])
    else:
        monkeypatch.setattr(pr, broken, lambda *args, **kwargs: [])
    held = pr.close_controls()
    failed = {name for name, ok in held.items() if not ok}
    assert fails <= failed, (fails - failed, failed)
    assert held["close_record_of_tree_accepted"]


def test_a_closed_head_meets_the_close_requirement_and_not_the_other_two(closed: tuple[Path, dict[str, Any], str]) -> None:
    root, record, _ = closed
    pos = pr.absence_position(root, record)
    standing, reasons, residue = pr.absence_standing(root, record, pos)
    assert (standing, reasons) == (pr.CLOSE_RESIDUE_ONLY, []) and not pos["of_this_tree"]
    assert residue["holds"] and residue["paths"] == sorted(pr.CLOSE_RESIDUE)
    assert (residue["commits_after_the_records_own"], residue["blobs"], pos["blobs_since"]) == (3, 5, 5)

    state, findings, notes = _ask(root, require_absence_of_close=True)
    assert (state, findings) == ("ABSENCE-RECORDED", [])  # still no comparison, still no receipt's word
    assert any(_FLAG in n and "found nothing" in n and "No content comparison ran" in n for n in notes)
    assert pr.main(["--root", str(root), "status", _FLAG]) == 0
    assert pr.main(["--root", str(root), "status", "--require-absence-of-tree"]) == 1
    assert pr.main(["--root", str(root), "status", "--require-current"]) == 1
    # The residue is searched by this run or by none.
    findings = _ask(root, require_absence_of_close=True, history=False)[1]
    assert len(findings) == 1 and "--no-history" in findings[0]
    assert pr.close_plan(root)[0] == 0 and "nothing to retake" in pr.close_plan(root)[1][-1]


def test_a_machine_that_holds_the_private_directory_does_not_close_on_another_machines_record(closed: tuple[Path, dict[str, Any], str]) -> None:
    """D209; the twelfth verifier's N6. The directory made here is empty and holds nothing
    private: what is tested is that its presence is seen, not what a comparison would find."""
    root, _, _ = closed
    assert _ask(root, require_absence_of_close=True)[1] == []
    (root / pr.PRIVATE_DIR).mkdir(parents=True)
    assert _git(root, "status", "--porcelain") == ""  # ignored, as the tree's rule has it: git sees no change
    state, findings, notes = _ask(root, require_absence_of_close=True)
    assert state == "ABSENCE-RECORDED"
    assert len(findings) == 1 and _FLAG in findings[0] and "exists on this machine" in findings[0] and "make privacy-attest" in findings[0]
    assert not any("found nothing" in n for n in notes)  # the search that would stand in for the comparison is not reported as the close's
    assert pr.main(["--root", str(root), "status", _FLAG]) == 1
    # The plain status still only notes it, and names the same command.
    state, findings, notes = _ask(root)
    assert findings == [] and any("this machine can run `make privacy-attest`" in n for n in notes)
    (root / pr.PRIVATE_DIR).rmdir()
    assert pr.main(["--root", str(root), "status", _FLAG]) == 0


def test_the_plain_status_is_unchanged_by_the_standing(closed: tuple[Path, dict[str, Any], str]) -> None:
    """Behind, by residue or by more, is a dated statement where nothing is required."""
    root, _, _ = closed
    assert _ask(root)[:2] == ("ABSENCE-RECORDED", [])
    pr._close_write(root, {"docs/LATER.md": "A public document that entered after the record's search.\n"}, "later")
    state, findings, notes = _ask(root)
    assert (state, findings) == ("ABSENCE-RECORDED", []) and any("standing in the close order: behind" in n for n in notes)


def test_what_no_close_writes_is_refused_with_its_reason_and_a_retake_puts_it_right(closed: tuple[Path, dict[str, Any], str]) -> None:
    root, record, _ = closed
    later = pr._close_write(root, {"docs/LATER.md": "A public document that entered after the record's search.\n"}, "later")
    state, findings, notes = _ask(root, require_absence_of_close=True)
    assert state == "ABSENCE-RECORDED" and len(findings) == 2 and all(_FLAG in f for f in findings)
    assert f"commit {later[:12]} changes 1 path(s) that no close writes: `docs/LATER.md`" in findings[0] and "retake the record" in findings[1]
    assert not any("found nothing" in n for n in notes)
    code, lines = pr.close_plan(root)
    assert code == 1 and "make privacy-record-absence" in lines[-1]

    again, problems = pr.record_absence(root, controls=_HELD)
    assert problems == [] and again is not None and again["commit"] == later
    pr._close_write(root, {pr.ABSENCE: pr.render(again)}, "absence record")
    assert _ask(root, require_absence_of_close=True, require_absence_of_tree=True)[:2] == ("ABSENCE-RECORDED", [])
    code, lines = pr.close_plan(root)
    assert code == 0 and "make paper-tables" in lines[-1]
    # The old record no longer stands anywhere: the file is the retaken one.
    assert json.loads((root / pr.ABSENCE).read_text())["commit"] != record["commit"]


def test_a_record_not_yet_committed_and_one_of_the_earlier_schema_do_not_close(tmp_path: Path) -> None:
    root = pr._scratch_repo(tmp_path, "clone")
    assert pr.close_plan(root)[0] == 1 and _FLAG in _ask(root, require_absence_of_close=True)[1][0]
    record, _ = pr.record_absence(root, controls=_HELD)
    assert record is not None
    (root / pr.ABSENCE).write_text(pr.render(record))
    assert _ask(root, require_absence_of_tree=True)[1] == []  # the earlier requirement is as it was
    findings = _ask(root, require_absence_of_close=True)[1]
    assert len(findings) == 1 and "not committed alone" in findings[0]
    assert pr.close_plan(root)[0] == 1

    v1 = {**record, "schema": pr.ABSENCE_SCHEMA_V1, "controls": {k: True for k in pr.CONTROL_KEYS_BY_SCHEMA[pr.ABSENCE_SCHEMA_V1]}}
    pr._close_write(root, {pr.ABSENCE: pr.render(v1)}, "absence record")
    findings = _ask(root, require_absence_of_close=True)[1]
    assert len(findings) == 1 and pr.ABSENCE_SCHEMA_V1 in findings[0]


def test_a_changed_tool_is_not_residue(closed: tuple[Path, dict[str, Any], str]) -> None:
    root, record, _ = closed
    tool = "scripts/privacy_receipt.py"
    pr._close_write(root, {tool: (root / tool).read_text() + "\n# a later edit\n"}, "tool")
    standing, reasons, _ = pr.absence_standing(root, record, pr.absence_position(root, record))
    assert standing == pr.BEHIND and any(tool in r and "no close writes" in r for r in reasons) and any("hashed scripts differ" in r for r in reasons)


# --- this history --------------------------------------------------------------------------------


def test_the_tenth_integrated_head_does_not_meet_the_rule_and_the_order_it_names_would_have() -> None:
    """The negative result on real history. The tenth integration took its record before the
    snapshots were retaken, so three commits that no close writes lie between the record and
    the head. Its last three commits alone, after the last of those, are close residue."""
    if not _has(_W10_HEAD):
        pytest.skip("the tenth integrated head is not in this clone")
    record = pr.validate_absence_schema(json.loads(_git(_ROOT, "show", f"{_W10_HEAD}:{pr.ABSENCE}")))
    assert record["commit"] == _W10_RECORD_OF
    residue = pr.close_residue(_ROOT, record, rev=_W10_HEAD)
    assert not residue["holds"] and not any("merge" in r or "record alone" in r for r in residue["reasons"])
    named = sorted(set(re.findall(r"`([^`]+)`", " ".join(residue["reasons"]))))
    assert named == [
        "docs/AVAILABILITY.json", "docs/AVAILABILITY.md", "docs/HF-PUBLISH-PLAN.json", "docs/HF-PUBLISH-PLAN.md",
        "docs/HISTORY-WAIVER-FOLLOWUP.json", "docs/HISTORY-WAIVER-FOLLOWUP.md",
    ]  # fmt: skip
    after = [line.split() for line in _git(_ROOT, "rev-list", "--reverse", "--parents", f"{_W10_LAST_BEFORE_STAMP}..{_W10_HEAD}").splitlines()]
    assert len(after) == 3 and all(len(line) == 2 for line in after)
    assert [pr._residue_commit_reasons(_ROOT, parent, sha) for sha, parent in after] == [[], [], []]


def test_the_rule_agrees_with_the_closes_own_check_commit_by_commit_on_this_history() -> None:
    if not _has(_W10_HEAD):
        pytest.skip("the tenth integrated head is not in this clone")
    lines = [line.split() for line in _git(_ROOT, "rev-list", "--parents", "--no-merges", f"{_W10_RECORD_OF}..{_W10_HEAD}").splitlines()]
    assert lines
    for sha, parent in lines:
        touched = subprocess.run(["git", "-C", str(_ROOT), "diff", "--name-only", parent, sha], capture_output=True, text=True, check=True).stdout.split()
        if touched == [pr.ABSENCE]:
            continue
        assert bool(pr._residue_commit_reasons(_ROOT, parent, sha)) == bool(crc.tree_delta_reasons(_ROOT, parent, sha)), sha


def test_the_committed_record_has_a_standing_and_the_close_requirement_agrees_with_it() -> None:
    """A worker branch is behind and this test does not ask otherwise: it asks that the
    requirement fails exactly when the standing says behind. `CLOSE=1` is a closed head's."""
    path = _ROOT / pr.ABSENCE
    if not path.is_file() or (_ROOT / pc.RECEIPT).is_file() or privacy_gate.is_shallow(_ROOT):
        pytest.skip("no absence record alone in a full clone")
    record = pr.validate_absence_schema(json.loads(path.read_text()))
    pos = pr.absence_position(_ROOT, record)
    standing, reasons, _ = pr.absence_standing(_ROOT, record, pos)
    assert standing in {pr.OF_THIS_TREE, pr.CLOSE_RESIDUE_ONLY, pr.BEHIND} and bool(reasons) == (standing == pr.BEHIND)
    state, findings, _ = pr.status(_ROOT, history=False, require_current=False, require_absence_of_close=True)
    assert state == "ABSENCE-RECORDED" and findings and all(_FLAG in f for f in findings)
    if standing == pr.BEHIND and pos["schema_is_this_scripts"]:
        assert len(findings) == len(reasons) + 1
    code, _ = pr.close_plan(_ROOT)
    assert (code == 0) == (standing != pr.BEHIND and pos["carried_alone_on_its_commit"] is True)


def test_the_document_states_the_order_the_rule_the_controls_and_the_owners_decision() -> None:
    doc = (_ROOT / "docs" / "PRIVACY-COMPARE.md").read_text()
    section = doc.split("\n### The close order: where the record goes, and what a closed head is held to\n", 1)[1].split("\n### Importing a receipt\n", 1)[0]
    listed = re.findall(r"^\| `(close_[a-z_]+)` \| ", section, flags=re.M)
    assert sorted(listed) == sorted(pr.CLOSE_CONTROL_KEYS) and len(listed) == len(set(listed))
    for path in pr.CLOSE_RESIDUE:
        assert f"`{path}`" in section
    for standing in (pr.OF_THIS_TREE, pr.CLOSE_RESIDUE_ONLY, pr.BEHIND):
        assert f"`{standing}`" in section
    assert "#### The owner's decision" in section and "No content comparison has run on any machine" in section
    assert "CLOSE=1" in (_ROOT / "docs" / "HANDOFF.md").read_text()


def test_makefile_passes_the_close_flag_and_has_the_plan() -> None:
    makefile = (_ROOT / "Makefile").read_text()
    assert "$(if $(CLOSE),--require-absence-of-close,)" in makefile and "\nprivacy-close-plan:" in makefile
    assert "$(if $(FRESH),--require-absence-of-tree,)" in makefile
    # Neither requirement is a prerequisite of validate: no worker branch can meet them.
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "privacy-receipt" not in validate and "privacy-close-plan" not in validate
