"""A green run at a branch head is not a green branch, and the tree has to say so.

`scripts/ci_red_history.py`, `docs/DECISIONS.md` D189; the wave-10 verifier's item N3. The
first tests hold the committed tree: the four red runs of the tenth integration and the
gate-red commit `966395d` are visible in every place a reader meets the green one, in the exact
words. The rest build the smallest ledger or repository that has a property and require the
check to refuse it.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import ci_red_history as red  # noqa: E402
import ci_runs_status  # noqa: E402
import evidence_archive  # noqa: E402
import observe_ci_runs  # noqa: E402

W10 = "hillclimb/w10-integrated-vernier"
# The verifier's N3, by run and by the pushed head each ran on. Fixtures of this test, compared
# with the committed record and ledger below; neither file is written from them.
W10_RED = {
    46990470155: "f20452be94b7",
    47001772776: "824d2fb8bea9",
    47008478802: "a78e464f8bb8",
    47010077933: "724dab0db410",
}
W10_GREEN = (47015329533, "8d1ca9e4bb13")
GATE_RED = "966395dc9f164f14c2c46a6c59a8cd74df12c047"
GATE_FIX = "20d3d0d"


def _snapshot() -> dict[str, Any]:
    snapshot: dict[str, Any] = json.loads((_REPO / red.SNAPSHOT).read_text())
    return snapshot


def _ledger() -> dict[str, Any]:
    return red.load(_REPO)


# --- the committed tree -------------------------------------------------------------------


def test_the_exact_disclosure_wording_is_pinned() -> None:
    """Rewording any of these softer fails here first; the pages are held to them below."""
    assert red.NOT_LINEAR_GREEN == (
        "**The history of this repository is not a linear chain of green commits, and a green run at "
        "the head of a branch does not make it one.**"
    )
    assert red.NOT_A_SEARCH == "**This page is not a search, and absence from it is not evidence that a commit was green.**"
    assert red.NOTHING_REMOVED == "**Nothing is removed from this page.**"
    assert observe_ci_runs.READ_NO_BRANCH_AS_GREEN == "**Read no branch below as a chain of green commits.**"
    assert observe_ci_runs.NOT_A_GREEN_CHAIN == "**Not a chain of green runs.**"
    assert ci_runs_status.NOT_GREEN_CHAIN == "That branch is not a chain of green commits"
    assert evidence_archive.NOT_A_GREEN_HISTORY == "**A closed wave is a complete record, not a chain of green commits.**"


def test_the_ledger_keeps_the_four_red_runs_of_the_tenth_integration() -> None:
    held = {r["run_id"]: r for r in _ledger()["red_runs"]}
    for run_id, sha in W10_RED.items():
        assert run_id in held, f"run {run_id} is not in {red.LEDGER}"
        assert held[run_id]["branch"] == W10
        assert held[run_id]["head_sha"].startswith(sha)
        assert held[run_id]["conclusion"] == "failure"
        assert any(j["name"] == "validate" and j["conclusion"] == "failure" and j["failed_steps"] for j in held[run_id]["jobs"])
    assert W10_GREEN[0] not in held


def test_the_ledger_holds_every_red_run_the_committed_record_lists() -> None:
    """True at this commit. After a retake by `make ci-record-close` it need not be, and the
    non-strict check then says NOT CURRENT; an integration runs `make ci-red-history`."""
    errors, missing = red.snapshot_errors(_ledger(), _snapshot())
    assert errors == []
    if missing:
        _, notes = red.check(_REPO)
        assert any(n.startswith("NOT CURRENT") for n in notes)


def test_the_page_says_the_history_is_not_green_and_shows_each_run_and_the_commit() -> None:
    page = (_REPO / red.PAGE).read_text()
    assert page == red.render(_ledger())
    for sentence in red.REQUIRED_SENTENCES:
        assert sentence in page
    assert page.index(red.NOT_LINEAR_GREEN) < page.index("## Hosted runs"), "the disclosure stands above the tables"
    for run_id, sha in W10_RED.items():
        row = next(line for line in page.splitlines() if line.startswith(f"| [{run_id}]("))
        assert f"`{sha}`" in row and "`failure`" in row and "`success`" not in row
    assert f"`{GATE_RED}`" in page
    assert "exit code 1" in page and "exit code 0" in page


def test_the_gate_red_commit_is_listed_with_d185s_own_sentence_and_a_rerun() -> None:
    entries = [e for e in _ledger()["gate_red_commits"] if e["commit"] == GATE_RED]
    assert len(entries) == 1
    entry = entries[0]
    assert entry["decision"] == "D185"
    body = red.decision_body((_REPO / red.DECISIONS).read_text(), "D185")
    assert body is not None and entry["disclosure"] in body
    assert "`966395d`" in entry["disclosure"] and "finds that gate red" in entry["disclosure"]
    assert entry["fixed_by"].startswith(GATE_FIX)
    rerun = entry["reproduction"]
    assert rerun["command"] == entry["command"] == "python3 scripts/check_registered_boundaries.py"
    assert rerun["at_commit"]["exit_code"] == 1
    assert any("REFUSING" in line for line in rerun["at_commit"]["last_lines"])
    assert rerun["at_fixed_by"]["exit_code"] == 0


def test_the_run_record_page_says_under_the_green_row_that_four_runs_were_not() -> None:
    page = (_REPO / "docs" / "CI-RUNS.md").read_text()
    assert page == observe_ci_runs.render(_snapshot())
    lead = page.index(observe_ci_runs.READ_NO_BRANCH_AS_GREEN)
    assert lead < page.index("## `"), "the lead stands above the first branch"
    section = page.split(f"## `{W10}`", 1)[1].split("\n## ", 1)[0]
    sentence = next(line for line in section.splitlines() if line.startswith(observe_ci_runs.NOT_A_GREEN_CHAIN))
    assert "4 of the 5 runs listed did not conclude `success`" in sentence
    for run_id, sha in W10_RED.items():
        assert f"{run_id} on `{sha}` (`failure`)" in sentence
    green_id, green_sha = W10_GREEN
    assert f"The newest run listed, {green_id} on `{green_sha}`, concluded `success`; that is a statement about `{green_sha}` and not about the commits the other runs ran on." in sentence
    assert red.PAGE in page


def test_every_branch_section_of_the_run_record_says_whether_its_runs_were_green() -> None:
    snapshot = _snapshot()
    page = observe_ci_runs.render(snapshot)
    for branch, record in snapshot["branches"].items():
        if record["http_status"] != 200 or not record["runs"]:
            continue
        section = page.split(f"## `{branch}`\n", 1)[1].split("\n## ", 1)[0]
        not_green = observe_ci_runs.not_success(record["runs"])
        if not_green:
            assert observe_ci_runs.NOT_A_GREEN_CHAIN in section, branch
            assert f"{len(not_green)} of the {len(record['runs'])} run" in section
            for run in not_green:
                assert observe_ci_runs.run_phrase(run) in section
        else:
            assert observe_ci_runs.NOT_A_GREEN_CHAIN not in section, branch
            assert f"All {len(record['runs'])} run" in section


def test_the_handoff_block_names_the_red_runs_beside_the_green_one() -> None:
    handoff = (_REPO / "docs" / "HANDOFF.md").read_text()
    block = handoff.split(ci_runs_status.STATUS_BEGIN, 1)[1].split(ci_runs_status.STATUS_END, 1)[0]
    line = ci_runs_status.red_line(_snapshot(), ci_runs_status.recorded_head(_snapshot())["branch"])  # type: ignore[index]
    assert line in block
    if ci_runs_status.recorded_head(_snapshot())["branch"] == W10:  # type: ignore[index]
        assert f"**{ci_runs_status.NOT_GREEN_CHAIN}:** 4 of the 5 runs the record lists for it did not conclude `success`" in block
        for run_id, sha in W10_RED.items():
            assert f"{run_id} on `{sha}` (`failure`)" in block
    assert red.PAGE in block


def test_the_archive_index_says_a_closed_wave_is_not_a_green_history() -> None:
    index = (_REPO / evidence_archive.INDEX).read_text()
    assert evidence_archive.NOT_A_GREEN_HISTORY in index
    manifest = evidence_archive.load_manifest(_REPO)
    for closure in evidence_archive.wave_closure(_REPO, manifest):
        for run in closure["red_runs_on_branch"]:
            assert run["conclusion"] != "success" and run["head_sha"] not in closure["commits"]
            assert f"{run['id']} on `{run['head_sha'][:12]}` (`{run['conclusion']}`)" in index
        if not closure["red_runs_on_branch"]:
            assert f"- wave {closure['wave']}: no such run is observed." in index


def test_the_check_passes_on_this_repository() -> None:
    errors, notes = red.check(_REPO)
    assert errors == [], errors
    assert any("gate-red commit(s) are kept" in n for n in notes)


# --- the rendering of a run table ----------------------------------------------------------


def _run(run_id: int, sha: str, conclusion: str | None, status: str = "completed") -> dict[str, Any]:
    return {
        "id": run_id, "head_sha": sha * 40, "conclusion": conclusion, "status": status, "event": "push", "attempt": 1,
        "created_at": "2026-01-01T00:00:00Z", "url": f"https://example.invalid/{run_id}", "pull_requests": 0,
        "jobs": [{"name": "validate", "status": status, "conclusion": conclusion, "steps": [{"name": "Run make validate", "conclusion": conclusion}]}],
    }  # fmt: skip


def test_a_green_newest_run_over_a_red_one_is_called_not_a_chain() -> None:
    text = observe_ci_runs.green_chain_lines({"runs": [_run(2, "b", "success"), _run(1, "a", "failure")], "total_runs": 2})[0]
    assert text.startswith(observe_ci_runs.NOT_A_GREEN_CHAIN)
    assert "1 of the 2 runs listed did not conclude `success`: 1 on `aaaaaaaaaaaa` (`failure`)." in text
    assert "that is a statement about `bbbbbbbbbbbb`" in text


def test_a_red_newest_run_a_cancelled_run_and_an_unfinished_run_are_all_not_green() -> None:
    runs = [_run(3, "c", None, status="in_progress"), _run(2, "b", "cancelled"), _run(1, "a", "success")]
    text = observe_ci_runs.green_chain_lines({"runs": runs, "total_runs": 3})[0]
    assert "2 of the 3 runs listed" in text
    assert "3 on `cccccccccccc` (not finished, `in_progress`)" in text and "2 on `bbbbbbbbbbbb` (`cancelled`)" in text
    assert text.endswith("The newest run listed is among them.")


def test_all_green_rows_are_said_to_be_only_the_rows_listed() -> None:
    text = observe_ci_runs.green_chain_lines({"runs": [_run(2, "b", "success"), _run(1, "a", "success")], "total_runs": 7})[0]
    assert observe_ci_runs.NOT_A_GREEN_CHAIN not in text
    assert text == "All 2 runs listed concluded `success`. 5 of this branch's 7 runs are not listed, and nothing here says how they concluded."


def test_the_lead_counts_the_runs_that_were_not_green_across_branches() -> None:
    snapshot = {"branches": {"x": {"runs": [_run(2, "b", "success"), _run(1, "a", "failure")]}, "y": {"runs": [_run(3, "c", "failure")]}, "z": {"runs": []}}}
    lead = " ".join(observe_ci_runs.green_chain_lead(snapshot))
    assert lead.startswith(observe_ci_runs.READ_NO_BRANCH_AS_GREEN)
    assert "Of the 3 runs listed under the branches named, 2 did not conclude `success`" in lead


def test_the_handoff_sentence_for_a_green_branch_and_for_one_not_listed() -> None:
    snapshot = {"branches": {"x": {"runs": [_run(1, "a", "success")]}}}
    assert ci_runs_status.red_line(snapshot, "x").startswith("All 1 run the record lists for that branch concluded `success`")
    assert ci_runs_status.red_line(snapshot, "absent").startswith("The record lists no run of that branch")
    assert ci_runs_status.NOT_GREEN_CHAIN not in ci_runs_status.red_line(snapshot, "x")


# --- the ledger ----------------------------------------------------------------------------


def _record(*runs: dict[str, Any]) -> dict[str, Any]:
    return {"observed_at": "2026-01-02T00:00:00Z", "branches": {"x": {"http_status": 200, "total_runs": len(runs), "runs": list(runs)}}}


def test_update_copies_red_runs_only_and_never_changes_an_entry() -> None:
    ledger = red.empty_ledger()
    added = red.update(ledger, _record(_run(3, "c", None, status="in_progress"), _run(2, "b", "success"), _run(1, "a", "failure")))
    assert added == [1]
    assert [r["run_id"] for r in ledger["red_runs"]] == [1]
    before = copy.deepcopy(ledger)
    # The record is retaken and no longer lists run 1; a new red run appears.
    assert red.update(ledger, _record(_run(4, "d", "cancelled"))) == [4]
    assert [r for r in ledger["red_runs"] if r["run_id"] == 1] == before["red_runs"]
    assert red.update(ledger, _record(_run(4, "d", "cancelled"))) == []


def test_a_rerun_that_went_green_is_added_beside_the_red_attempt_and_does_not_replace_it() -> None:
    ledger = red.empty_ledger()
    red.update(ledger, _record(_run(1, "a", "failure")))
    rerun = {**_run(1, "a", "success"), "attempt": 2}
    assert red.update(ledger, _record(rerun)) == []
    entry = ledger["red_runs"][0]
    assert entry["conclusion"] == "failure" and entry["attempt"] == 1
    assert entry["other_attempts"] == [{"attempt": 2, "conclusion": "success", "recorded_from_observation_of": "2026-01-02T00:00:00Z"}]
    assert "attempt 2: `success`" in red.render(ledger)
    assert red.snapshot_errors(ledger, _record(rerun)) == ([], [])


def test_a_ledger_that_contradicts_the_record_is_refused() -> None:
    ledger = red.empty_ledger()
    red.update(ledger, _record(_run(1, "a", "failure")))
    errors, _ = red.snapshot_errors(ledger, _record(_run(1, "a", "success")))
    assert len(errors) == 1 and "attempt 1" in errors[0]
    errors, _ = red.snapshot_errors(ledger, _record(_run(1, "b", "failure")))
    assert len(errors) == 1 and "commit" in errors[0]


def _git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
    }  # fmt: skip
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, env=env).stdout.strip()


def _commit(root: Path, message: str) -> str:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--allow-empty", "-m", message)
    return _git(root, "rev-parse", "HEAD")


DISCLOSURE = "The commit `{short}` was made while the gate refused it."


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository with a run record of one red and one green run, a gate-red commit and its
    fix, a decision entry that names the commit, and a committed ledger and page."""
    root = tmp_path / "r"
    (root / "docs").mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    (root / "gate.py").write_text("raise SystemExit(1)\n")
    bad = _commit(root, "the commit a gate refused")
    (root / "gate.py").write_text("raise SystemExit(0)\n")
    fix = _commit(root, "the fix")
    (root / red.SNAPSHOT).write_text(json.dumps(_record(_run(2, "b", "success"), _run(1, "a", "failure"))))
    (root / red.DECISIONS).write_text(f"# Decisions\n\n## D001 — one\n\n{DISCLOSURE.format(short=bad[:7])}\n\n## D002 — two\n\nNothing.\n")
    ledger = red.empty_ledger()
    red.update(ledger, json.loads((root / red.SNAPSHOT).read_text()))
    ledger["gate_red_commits"].append(
        {
            "commit": bad, "fixed_by": fix, "subject": "the commit a gate refused", "gate": "the gate",
            "command": f"{sys.executable} gate.py", "decision": "D001", "disclosure": DISCLOSURE.format(short=bad[:7]),
        }  # fmt: skip
    )
    (root / red.LEDGER).write_text(red.dump(ledger))
    (root / red.PAGE).write_text(red.render(ledger))
    _commit(root, "ledger")
    return root


def _rewrite(root: Path, change: Any) -> None:
    ledger = json.loads((root / red.LEDGER).read_text())
    change(ledger)
    (root / red.LEDGER).write_text(red.dump(ledger))
    (root / red.PAGE).write_text(red.render(ledger))


def test_the_control_passes_and_an_unrerun_commit_is_said_to_be_the_entrys_claim(repo: Path) -> None:
    errors, notes = red.check(repo)
    assert errors == [], errors
    assert any("1 committed version(s) of the ledger read" in n for n in notes)
    assert red.NOT_RERUN in (repo / red.PAGE).read_text()


def test_removing_a_red_run_from_the_ledger_is_refused_even_with_the_page_rerendered(repo: Path) -> None:
    (repo / red.SNAPSHOT).write_text(json.dumps(_record(_run(2, "b", "success"))))  # the retake dropped the red row
    _rewrite(repo, lambda ledger: ledger["red_runs"].clear())
    errors, _ = red.check(repo)
    assert any("run 1" in e and "no longer in it" in e for e in errors), errors
    _commit(repo, "the removal, committed")
    errors, _ = red.check(repo)
    assert any("run 1" in e and "no longer in it" in e for e in errors), "committing the removal does not launder it"


def test_turning_a_red_run_green_in_the_ledger_is_refused(repo: Path) -> None:
    (repo / red.SNAPSHOT).unlink()
    _rewrite(repo, lambda ledger: ledger["red_runs"][0].update(conclusion="cancelled"))
    errors, _ = red.check(repo)
    assert any("run 1" in e and "An entry is not changed" in e for e in errors), errors
    _rewrite(repo, lambda ledger: ledger["red_runs"][0].update(conclusion="success"))
    errors, _ = red.check(repo)
    assert any("is not a red run" in e for e in errors), errors


def test_removing_the_gate_red_commit_is_refused(repo: Path) -> None:
    _rewrite(repo, lambda ledger: ledger["gate_red_commits"].clear())
    errors, _ = red.check(repo)
    assert any(e.startswith("commit ") and "no longer in it" in e for e in errors), errors


def test_a_page_edited_to_soften_the_disclosure_is_refused(repo: Path) -> None:
    page = repo / red.PAGE
    page.write_text(page.read_text().replace("is not a linear chain of green commits", "is mostly green"))
    errors, _ = red.check(repo)
    assert any("is not the rendering" in e for e in errors)
    page.write_text(red.render(json.loads((repo / red.LEDGER).read_text())).replace("`failure`", "`success`"))
    errors, _ = red.check(repo)
    assert any("is not the rendering" in e for e in errors)


def test_a_disclosure_the_decision_entry_does_not_hold_is_refused(repo: Path) -> None:
    decisions = repo / red.DECISIONS
    original = decisions.read_text()
    decisions.write_text(original.replace("was made while the gate refused it", "was fine"))
    errors, _ = red.check(repo)
    assert any("does not hold the sentence quoted" in e for e in errors), errors
    # The sentence under another entry than the one named does not count.
    sentence = next(line for line in original.splitlines() if "was made while" in line)
    decisions.write_text(original.replace(sentence + "\n\n", "").replace("Nothing.", sentence))
    errors, _ = red.check(repo)
    assert any("does not hold the sentence quoted" in e for e in errors), errors


def test_a_gate_red_commit_that_is_not_in_this_history_or_whose_fix_does_not_follow_is_refused(repo: Path) -> None:
    ledger = json.loads((repo / red.LEDGER).read_text())
    entry = copy.deepcopy(ledger["gate_red_commits"][0])
    head = _git(repo, "rev-parse", "HEAD")
    absent = {**entry, "commit": "0" * 40, "disclosure": DISCLOSURE.format(short="0" * 7)}
    (repo / red.DECISIONS).write_text((repo / red.DECISIONS).read_text() + f"\n## D003 — three\n\n{absent['disclosure']}\n")
    absent["decision"] = "D003"
    errors = red.gate_red_errors(repo, {**ledger, "gate_red_commits": [absent]}, head=head)
    assert any("is not a commit of this history" in e for e in errors), errors
    swapped = {**entry, "fixed_by": entry["commit"]}
    errors = red.gate_red_errors(repo, {**ledger, "gate_red_commits": [swapped]}, head=head)
    assert any("does not descend" in e for e in errors), errors
    renamed = {**entry, "subject": "a clean commit"}
    errors = red.gate_red_errors(repo, {**ledger, "gate_red_commits": [renamed]}, head=head)
    assert any("not the one recorded" in e for e in errors), errors


def _named(repo: Path, record: dict[str, Any], rev: str = "HEAD") -> dict[str, Any]:
    """The record, naming `rev` as the branch head it was taken for (as `make ci-runs-all` does)."""
    sha = _git(repo, "rev-parse", rev)
    return {**record, "remote_heads": {"contained_in": {"branch": "x", "head_sha": sha}}}


def test_strict_fails_and_the_default_prints_not_current_when_the_record_has_a_red_run_the_ledger_lacks(repo: Path) -> None:
    (repo / red.SNAPSHOT).write_text(json.dumps(_named(repo, _record(_run(3, "c", "failure"), _run(2, "b", "success"), _run(1, "a", "failure")))))
    errors, notes = red.check(repo)
    assert errors == [] and any(n.startswith("NOT CURRENT: 1 red run(s)") and "run 3" in n for n in notes)
    errors, _ = red.check(repo, strict=True)
    assert any("run 3" in e and "the ledger does not hold" in e for e in errors)
    assert red.main(["--update", "--root", str(repo)]) == 0
    assert red.check(repo, strict=True)[0] == []
    assert "| [3](" in (repo / red.PAGE).read_text()


def test_reproduce_writes_what_the_gate_did_at_the_commit_and_at_its_fix(repo: Path) -> None:
    bad = json.loads((repo / red.LEDGER).read_text())["gate_red_commits"][0]["commit"]
    result = red.reproduce(repo, bad[:10], now="2026-01-03T00:00:00Z")
    assert result["at_commit"]["exit_code"] == 1 and result["at_fixed_by"]["exit_code"] == 0
    page = (repo / red.PAGE).read_text()
    assert red.NOT_RERUN not in page and "exit code 1" in page and "exit code 0" in page
    assert red.check(repo)[0] == []
    assert _git(repo, "worktree", "list").count("\n") == 0, "the scratch worktrees are removed"


def test_a_reproduction_that_does_not_show_the_refusal_is_refused(repo: Path) -> None:
    def fake(ledger: dict[str, Any]) -> None:
        entry = ledger["gate_red_commits"][0]
        entry["reproduction"] = {
            "utc": "2026-01-03T00:00:00Z", "command": entry["command"], "where": "nowhere",
            "at_commit": {"exit_code": 0, "last_lines": []}, "at_fixed_by": {"exit_code": 0, "last_lines": []},
        }  # fmt: skip

    _rewrite(repo, fake)
    errors, _ = red.check(repo)
    assert any("does not show the gate refusing the commit" in e for e in errors), errors


def test_without_history_the_check_says_what_it_did_not_compare(tmp_path: Path) -> None:
    root = tmp_path / "plain"
    (root / "docs").mkdir(parents=True)
    ledger = red.empty_ledger()
    (root / red.LEDGER).write_text(red.dump(ledger))
    (root / red.PAGE).write_text(red.render(ledger))
    errors, notes = red.check(root)
    assert errors == []
    assert any(n.startswith("NOT compared with earlier versions of the ledger") for n in notes)


def test_the_make_targets_run_the_script_and_validate_is_not_loosened() -> None:
    makefile = (_REPO / "Makefile").read_text()
    assert "\tpython3 scripts/ci_red_history.py --check $(if $(STRICT),--strict)\n" in makefile
    assert "\tpython3 scripts/ci_red_history.py --update\n" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    for gate in ("check-ci-workflow", "check-ci-observations", "check-ci-runs-status", "check-evidence-archive", "test"):
        assert f" {gate} " in validate, f"{gate} is no longer a prerequisite of validate"


def test_strict_refuses_a_record_that_is_not_of_this_head(repo: Path) -> None:
    """D195 (the eleventh verifier's N4): strict passed at a head whose own red runs the record
    could not list, because the record was of an earlier head. It now says so and fails."""
    complete = _record(_run(2, "b", "success"), _run(1, "a", "failure"))
    # The fixture's record names no head: nothing places it, and strict refuses; the default does not.
    assert red.check(repo)[0] == []
    errors, _ = red.check(repo, strict=True)
    assert len(errors) == 1 and "names no branch head" in errors[0]
    # Named for this head: strict passes, and still passes after commits of the close's files and the ledger's.
    (repo / red.SNAPSHOT).write_text(json.dumps(_named(repo, complete)))
    assert red.check(repo, strict=True)[0] == []
    _commit(repo, "the run record")
    (repo / "docs" / "HANDOFF.md").write_text("a status block\n")
    _commit(repo, "the handoff")
    (repo / "paper" / "generated").mkdir(parents=True)
    (repo / "paper" / "generated" / "provenance.tex").write_text("a stamp\n")
    _commit(repo, "the stamp")
    assert red.check(repo, strict=True)[0] == []
    # One commit of anything else: its push has a run the record cannot list.
    (repo / "gate.py").write_text("raise SystemExit(0)  # edited\n")
    _commit(repo, "content")
    errors, _ = red.check(repo, strict=True)
    assert len(errors) == 1 and "1 commit(s)" not in errors[0] and "1 changing files no close writes" in errors[0], errors
    assert "make ci-runs-all" in errors[0]
    assert red.check(repo)[0] == []
    assert red.main(["--check", "--strict", "--root", str(repo)]) == 1
    # A record of a commit this history does not hold, or does not descend from.
    (repo / red.SNAPSHOT).write_text(json.dumps({**complete, "remote_heads": {"contained_in": {"branch": "x", "head_sha": "f" * 40}}}))
    assert "not a commit of this clone" in red.check(repo, strict=True)[0][0]
    head = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "-b", "side", "HEAD~1")
    (repo / "side.txt").write_text("side\n")
    side = _commit(repo, "side")
    _git(repo, "checkout", "-q", "main")
    assert _git(repo, "rev-parse", "HEAD") == head
    (repo / red.SNAPSHOT).write_text(json.dumps({**complete, "remote_heads": {"contained_in": {"branch": "x", "head_sha": side}}}))
    assert "does not descend from" in red.check(repo, strict=True)[0][0]
    # A merge between the named head and this commit, even one that changes only the close's files.
    (repo / red.SNAPSHOT).write_text(json.dumps(_named(repo, complete)))
    base = _commit(repo, "the run record, named for this head")
    (repo / red.SNAPSHOT).write_text(json.dumps({**complete, "remote_heads": {"contained_in": {"branch": "x", "head_sha": base}}}))
    _commit(repo, "the record names its parent")
    assert red.check(repo, strict=True)[0] == []
    _git(repo, "merge", "-q", "--no-ff", "-s", "ours", "-m", "merge side", "side")
    errors, _ = red.check(repo, strict=True)
    assert len(errors) == 1 and "1 of them merge(s)" in errors[0], errors


def test_the_ledger_is_not_among_the_files_a_closed_head_may_carry_after_its_record() -> None:
    """D195: why the ledger is updated before the absence record and not after `ci-record-close`.
    The privacy close and the run-record close admit the same four files after the head GitHub
    passed, and the ledger is none of them; strict here admits the ledger's own two beside them."""
    _ROOT = Path(red.__file__).resolve().parent.parent
    import privacy_receipt

    assert set(privacy_receipt.CLOSE_RESIDUE) == set(red.RECORD_FOLLOWERS) - {red.LEDGER, red.PAGE}
    assert red.LEDGER not in privacy_receipt.CLOSE_RESIDUE and red.PAGE not in privacy_receipt.CLOSE_RESIDUE
    doc = (_ROOT / "scripts" / "ci_red_history.py").read_text()
    assert "copied before the absence record is taken" in doc
    compare = " ".join((_ROOT / "docs" / "PRIVACY-COMPARE.md").read_text().split())
    assert "`make ci-runs-all` and `make ci-red-history`" in compare
    assert "a red run the ledger lacks sends the order back to step 1" in compare
