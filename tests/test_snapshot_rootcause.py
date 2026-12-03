"""`scripts/snapshot_rootcause.py`: a stale record is a retake that is due, or a record that
was never true, and the two are told apart from git objects.

Each case builds a scratch repository, makes a record stale in one way, and says which verdict
that way gets. The freshness gate (`scripts/snapshot_freshness.py`) prints the same sentence for
all of them; the first test below shows that, so the cases after it are not restating the gate.
No network anywhere; git runs only inside scratch repositories, except in the last two tests,
which read this checkout.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import snapshot_freshness as sf  # noqa: E402
import snapshot_rootcause as rc  # noqa: E402

_DATA = "data/result.json"
_STATS = "space/public/data/stats.json"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git(root: Path, *args: str) -> str:
    env = {
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "PATH": "/usr/bin:/bin:/usr/local/bin",
    }  # fmt: skip
    return subprocess.run(["git", *args], cwd=root, env=env, capture_output=True, text=True, check=True).stdout.strip()


def _commit(root: Path, message: str) -> str:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--no-gpg-sign", "-m", message)
    return _git(root, "rev-parse", "HEAD")


def _decisions(*numbers: int) -> str:
    return "# Decisions\n" + "".join(f"\n## D{n:03d} — entry {n}\n\ntext\n" for n in numbers)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q", "-b", "main")
    for rel, text in {
        "MEASUREMENT_CARD.json": json.dumps({"content_digest": "sha256:aaa"}),
        _DATA: "{}\n",
        "paper/vernier.tex": "v1\n",
        "CITATION.cff": 'version: "paper-v9.9"\n',
        "space/README.md": "card\n",
        _STATS: '{"repo": {"n_decisions": 2}}\n',
        "docs/DECISIONS.md": _decisions(1, 2),
    }.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text)
    _commit(tmp_path, "tagged")
    return tmp_path


def _snapshot(root: Path, commit: str, tag: str) -> dict[str, Any]:
    def entry(rel: str) -> dict[str, Any]:
        return {"repo_path": rel, "repo_sha256": _sha((root / rel).read_bytes())}

    return {
        "compared_against_commit": commit,
        "release": {"citation_version": "paper-v9.9", "version_tag_commit": tag},
        "checkout": {
            "paper_files_changed_since_version_tag": sf._changed_since(root, tag, "paper"),
            "metadata_files_changed_since_version_tag": sf._changed_since(root, tag, "CITATION.cff", ".zenodo.json"),
        },
        "hub": {
            "repo_card_digest": json.loads((root / "MEASUREMENT_CARD.json").read_text())["content_digest"],
            "dataset": {"files": {"results/result.json": entry(_DATA)}},
            "model": {"http_status": 404},
            "space": {"files": {"data/stats.json": entry(_STATS)}},
        },
    }


def _plan(root: Path, commit: str) -> dict[str, Any]:
    return {
        "built_from_commit": commit,
        "tracked_files_differ_from_commit": False,
        "repo_card_digest": json.loads((root / "MEASUREMENT_CARD.json").read_text())["content_digest"],
        "targets": {
            "dataset": {
                "staged": {
                    "results/result.json": {"sha256": _sha((root / _DATA).read_bytes())},
                    "README.md": {"sha256": "1" * 64},  # built by the exporter, copied from no file
                }
            },
            "model": {"staged": {}},
            "space": {"staged": {"data/stats.json": {"sha256": _sha((root / _STATS).read_bytes())}}},
        },
    }


def _staged(root: Path, readme: str = "1" * 64) -> dict[str, dict[str, str]]:
    return {"dataset": {"results/result.json": _sha((root / _DATA).read_bytes()), "README.md": readme}, "model": {}}


_SOURCES = {"dataset": {"results/result.json": _DATA}, "model": {}}


def _account(root: Path, snapshot: dict[str, Any]) -> dict[str, Any]:
    result = rc.account(root, rc.availability_claims(root, snapshot), {sf.AVAILABILITY: sf.availability_errors(root, snapshot)})
    record: dict[str, Any] = result["records"][sf.AVAILABILITY]
    return record


def _verdicts(record: dict[str, Any]) -> list[tuple[str, str]]:
    return [(item["path"], item["verdict"]) for item in record["stale"]]


# --- the gate's sentence is the same for a due retake and for a record that was never true ----


def test_the_freshness_gate_prints_one_sentence_for_both_and_the_account_does_not(repo: Path) -> None:
    tag = _git(repo, "rev-parse", "HEAD")
    honest = _snapshot(repo, tag, tag)
    (repo / _DATA).write_text('{"moved": 1}\n')
    forged = _snapshot(repo, tag, tag)  # hashes an edit its commit never held
    later = _commit(repo, "a result moves")
    (repo / _DATA).write_text('{"moved": 2}\n')
    _commit(repo, "and again")

    gate_honest, gate_forged = sf.availability_errors(repo, honest), sf.availability_errors(repo, forged)
    assert gate_honest == gate_forged and len(gate_honest) == 1 and "has changed since" in gate_honest[0]

    due, defect = _account(repo, honest), _account(repo, forged)
    assert (due["state"], _verdicts(due)) == ("retake", [(_DATA, "retake")])
    assert [c["commit"] for c in due["stale"][0]["moved_by"]][-1] == later  # the oldest is the one that made it stale
    assert (defect["state"], _verdicts(defect)) == ("defect", [(_DATA, "not-true-at-its-commit")])
    assert defect["stale"][0]["at_record_commit"] == _sha(b"{}\n") != defect["stale"][0]["recorded"]


# --- each way a record goes stale ----------------------------------------------------------------


def test_a_record_of_this_tree_is_fresh(repo: Path) -> None:
    tag = _git(repo, "rev-parse", "HEAD")
    record = _account(repo, _snapshot(repo, tag, tag))
    assert (record["state"], record["stale"], record["unclassified"]) == ("fresh", [], [])
    assert record["hashed"] == 5  # two files, the card digest, the two lists against the tag


@pytest.mark.parametrize("rel", [_DATA, _STATS, "MEASUREMENT_CARD.json"])
def test_a_file_a_later_commit_moved_is_a_retake_and_names_the_commit(repo: Path, rel: str) -> None:
    tag = _git(repo, "rev-parse", "HEAD")
    snapshot = _snapshot(repo, tag, tag)
    (repo / rel).write_text(json.dumps({"content_digest": "sha256:bbb"}))
    moved = _commit(repo, "the file moves")
    (repo / "README.md").write_text("unrelated\n")
    _commit(repo, "a commit that does not touch it")
    record = _account(repo, snapshot)
    assert (record["state"], _verdicts(record), record["unclassified"]) == ("retake", [(rel, "retake")], [])
    assert [c["commit"] for c in record["stale"][0]["moved_by"]] == [moved]


def test_an_uncommitted_edit_is_the_work_trees_and_not_a_commits(repo: Path) -> None:
    tag = _git(repo, "rev-parse", "HEAD")
    snapshot = _snapshot(repo, tag, tag)
    (repo / _STATS).write_text("{}\n")
    record = _account(repo, snapshot)
    assert (record["state"], _verdicts(record)) == ("retake", [(_STATS, "work-tree")])
    assert "moved_by" not in record["stale"][0]
    _commit(repo, "now it is a commit's")
    assert _verdicts(_account(repo, snapshot)) == [(_STATS, "retake")]


def test_a_record_naming_a_commit_this_history_does_not_hold_is_a_defect(repo: Path) -> None:
    tag = _git(repo, "rev-parse", "HEAD")
    snapshot = _snapshot(repo, "0" * 40, tag)
    (repo / _DATA).write_text("[]\n")
    _commit(repo, "moves")
    record = _account(repo, snapshot)
    assert (record["state"], _verdicts(record)) == ("defect", [(_DATA, "unknown-commit")])


def test_a_record_taken_on_a_branch_head_does_not_descend_from_is_a_defect(repo: Path) -> None:
    tag = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "-b", "side")
    (repo / _DATA).write_text('{"side": 1}\n')
    side = _commit(repo, "on a side branch")
    snapshot = _snapshot(repo, side, tag)
    _git(repo, "checkout", "-q", "main")
    record = _account(repo, snapshot)
    assert (record["state"], _verdicts(record)) == ("defect", [(_DATA, "unknown-commit")])
    assert len(record["unclassified"]) == 1 and "does not descend" in record["unclassified"][0]


def test_the_lists_against_the_version_tag_are_held_like_a_file(repo: Path) -> None:
    tag = _git(repo, "rev-parse", "HEAD")
    snapshot = _snapshot(repo, tag, tag)
    (repo / "paper/vernier.tex").write_text("v2\n")
    moved = _commit(repo, "the paper moves past its tag")
    record = _account(repo, snapshot)
    assert (record["state"], _verdicts(record), record["unclassified"]) == ("retake", [("paper", "retake")], [])
    assert [c["commit"] for c in record["stale"][0]["moved_by"]] == [moved]
    # the same list typed into a record whose commit never had it
    forged = _snapshot(repo, tag, tag)
    (repo / "paper/vernier.tex").write_text("v3\n")
    (repo / "paper/extra.tex").write_text("x\n")
    _commit(repo, "and again")
    assert _verdicts(_account(repo, forged)) == [("paper", "not-true-at-its-commit")]


def test_a_gate_error_with_no_stale_value_behind_it_is_not_swallowed(repo: Path) -> None:
    tag = _git(repo, "rev-parse", "HEAD")
    snapshot = _snapshot(repo, tag, tag)
    result = rc.account(repo, rc.availability_claims(repo, snapshot), {sf.AVAILABILITY: ["a refusal this account has no value for"]})
    record = result["records"][sf.AVAILABILITY]
    assert (result["overall"], record["state"], record["stale"]) == ("defect", "defect", [])
    assert record["unclassified"] == ["a refusal this account has no value for"]
    assert rc.lines(result)[-1].startswith("snapshot-rootcause: DEFECT")


# --- the publish plan ----------------------------------------------------------------------------


def test_a_copied_staged_file_is_traced_to_its_source_and_a_built_one_is_said_to_be_derived(repo: Path) -> None:
    head = _git(repo, "rev-parse", "HEAD")
    plan = _plan(repo, head)
    fresh = rc.account(repo, rc.plan_claims(repo, plan, _staged(repo), _SOURCES), {sf.PLAN: sf.plan_errors(repo, plan, _staged(repo))})
    assert (fresh["overall"], fresh["records"][sf.PLAN]["hashed"]) == ("fresh", 4)

    (repo / _DATA).write_text("[1]\n")
    moved = _commit(repo, "a staged result moves")
    staged = _staged(repo)
    record = rc.account(repo, rc.plan_claims(repo, plan, staged, _SOURCES), {sf.PLAN: sf.plan_errors(repo, plan, staged)})["records"][sf.PLAN]
    assert (record["state"], _verdicts(record), record["unclassified"]) == ("retake", [(_DATA, "retake")], [])
    assert [c["commit"] for c in record["stale"][0]["moved_by"]] == [moved]

    # the exporter's own output moved: no one tracked file explains it, and the account says so
    staged = _staged(repo, readme="2" * 64)
    result = rc.account(repo, rc.plan_claims(repo, plan, staged, _SOURCES), {sf.PLAN: sf.plan_errors(repo, plan, staged)})
    record = result["records"][sf.PLAN]
    assert (result["overall"], _verdicts(record)) == ("defect", [(None, "derived"), (_DATA, "retake")])
    assert record["unclassified"] == []


def test_a_plan_built_from_an_edited_tree_is_a_defect_whatever_its_hashes(repo: Path) -> None:
    head = _git(repo, "rev-parse", "HEAD")
    plan = {**_plan(repo, head), "tracked_files_differ_from_commit": True}
    result = rc.account(repo, rc.plan_claims(repo, plan, _staged(repo), _SOURCES), {sf.PLAN: sf.plan_errors(repo, plan, _staged(repo))})
    record = result["records"][sf.PLAN]
    assert (record["state"], record["stale"]) == ("defect", [])
    assert len(record["unclassified"]) == 1 and "uncommitted changes" in record["unclassified"][0]


# --- the rehearsal's decision number -------------------------------------------------------------


def _followup(commit: str, entry: str) -> dict[str, Any]:
    steps = [{"step": "docs/DECISIONS.md", "observed": {"appended": [entry]}}]
    return {"removal_rehearsal": {"head_commit": commit, "steps": steps}}


def test_a_rehearsal_whose_number_was_the_next_free_one_at_its_commit_is_a_retake(repo: Path) -> None:
    head = _git(repo, "rev-parse", "HEAD")
    record = _followup(head, "D003")
    assert rc.account(repo, rc.followup_claims(repo, record), {})["overall"] == "fresh"
    (repo / "docs/DECISIONS.md").write_text(_decisions(1, 2, 3))
    moved = _commit(repo, "D003")
    result = rc.account(repo, rc.followup_claims(repo, record), {rc.FOLLOWUP: ["it appended D003, and the next free entry is now D004"]})
    item = result["records"][rc.FOLLOWUP]["stale"][0]
    assert (result["overall"], item["verdict"], item["recorded"], item["now"]) == ("retake", "retake", "D003", "D004")
    assert [c["commit"] for c in item["moved_by"]] == [moved]


def test_a_rehearsal_whose_number_was_not_the_next_free_one_at_its_commit_is_a_defect(repo: Path) -> None:
    head = _git(repo, "rev-parse", "HEAD")
    (repo / "docs/DECISIONS.md").write_text(_decisions(1, 2, 3))
    _commit(repo, "D003")
    result = rc.account(repo, rc.followup_claims(repo, _followup(head, "D007")), {rc.FOLLOWUP: ["it appended D007"]})
    item = result["records"][rc.FOLLOWUP]["stale"][0]
    assert (result["overall"], item["verdict"], item["at_record_commit"]) == ("defect", "not-true-at-its-commit", "D003")


def test_a_record_with_no_rehearsal_makes_no_claim(tmp_path: Path) -> None:
    assert rc.followup_claims(tmp_path, {"removal_rehearsal": None}) == []


def test_a_line_added_above_a_passage_the_removal_edits_is_said_to_move_positions_only(tmp_path: Path) -> None:
    """The rehearsal's digest is over a patch with hunk headers. An insertion above a passage the
    removal edits moves it, and the slow rehearsal is asked for again, though the removal would
    write the same lines. The gate's rule is not changed here (D149, D156: equality); the account
    says which kind of move it was, so the owner does not look for a changed edit that is not there."""
    import secret_scan

    if not secret_scan.HISTORY_WAIVERS:
        pytest.skip("the waiver is removed: there is no removal edit to build")
    _git(tmp_path, "init", "-q", "-b", "main")
    for rel in (*rc.REMOVAL_PATHS, "docs/DECISIONS.md"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text((_ROOT / rel).read_text())
    head = _commit(tmp_path, "the files the removal edits")
    digest = rc._patch_digest(tmp_path, None)
    assert digest is not None and digest == rc._patch_digest(tmp_path, head)
    entry = rc.next_decision((tmp_path / "docs/DECISIONS.md").read_bytes())
    record = {"removal_rehearsal": {**_followup(head, entry)["removal_rehearsal"], "removal_inputs_sha256": digest}}
    assert rc.account(tmp_path, rc.followup_claims(tmp_path, record, with_patch=True), {})["overall"] == "fresh"

    handoff = tmp_path / "docs/HANDOFF.md"
    handoff.write_text("a line above everything\n" + handoff.read_text())
    moved = _commit(tmp_path, "one line added at the top of the handoff")
    result = rc.account(tmp_path, rc.followup_claims(tmp_path, record, with_patch=True), {rc.FOLLOWUP: ["the removal edit changed since it was rehearsed"]})
    (item,) = result["records"][rc.FOLLOWUP]["stale"]
    assert (result["overall"], item["verdict"], result["records"][rc.FOLLOWUP]["unclassified"]) == ("retake", "retake", [])
    assert item["note"].startswith("positions only") and [c["commit"] for c in item["moved_by"]] == [moved]
    assert any("positions only" in line for line in rc.lines(result))

    # a digest the record's commit never gave is a defect, not a move
    forged = {"removal_rehearsal": {**record["removal_rehearsal"], "removal_inputs_sha256": "0" * 64}}
    (item,) = rc.account(tmp_path, rc.followup_claims(tmp_path, forged, with_patch=True), {})["records"][rc.FOLLOWUP]["stale"]
    assert item["verdict"] == "not-true-at-its-commit"


def test_the_patch_built_here_is_the_patch_the_rehearsal_digests() -> None:
    import history_waiver_followup as hwf
    import secret_scan

    if not secret_scan.HISTORY_WAIVERS:
        pytest.skip("the waiver is removed: there is no removal edit to build")
    assert rc._patch_digest(_ROOT, None) == hwf.removal_inputs_digest(_ROOT)
    edited = {Path(p).as_posix() for p in __import__("history_waiver_cleanup").removal_edits(lambda p: (_ROOT / p).read_text())}
    assert edited == set(rc.REMOVAL_PATHS)


# --- what is printed, and the exit code ----------------------------------------------------------


def test_the_printed_account_names_the_oldest_commits_first_and_the_retake(repo: Path) -> None:
    tag = _git(repo, "rev-parse", "HEAD")
    snapshot = _snapshot(repo, tag, tag)
    commits = []
    for n in range(rc.SHOWN + 2):
        (repo / _STATS).write_text(f"{n}\n")
        commits.append(_commit(repo, f"stats move {n}"))
    result = rc.account(repo, rc.availability_claims(repo, snapshot), {sf.AVAILABILITY: sf.availability_errors(repo, snapshot)})
    text = "\n".join(rc.lines(result))
    assert [line.split()[3] for line in text.splitlines() if "touched since by" in line] == [c[:12] for c in commits[: rc.SHOWN]]
    assert "and by 2 later commit(s)" in text and "retake: `make availability`" in text
    assert text.splitlines()[-1].startswith("snapshot-rootcause: RETAKE DUE")


@pytest.mark.parametrize(("overall", "code"), [("fresh", 0), ("retake", 1), ("defect", 2)])
def test_the_exit_code_separates_fresh_due_and_defect(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], overall: str, code: int) -> None:
    monkeypatch.setattr(rc, "build", lambda: {"overall": overall, "records": {}, "head": "0" * 40})
    assert rc.main([]) == code
    assert overall.split("-")[0].upper() in capsys.readouterr().out.splitlines()[-1].upper()


# --- this checkout -------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def committed() -> dict[str, Any]:
    if not sf.is_git_checkout(_ROOT) or sf._is_shallow(_ROOT):
        pytest.skip("a shallow clone or an export has no history to read the records' commits from")
    return rc.build(_ROOT)


def test_no_committed_record_is_stale_for_a_reason_a_retake_would_hide(committed: dict[str, Any]) -> None:
    """Holds whether or not the records are fresh. A stale record fails `make validate` in the
    freshness tests; what this adds is that the staleness is the kind a retake answers: every
    stale value was its commit's, and every gate error has such a value behind it."""
    if committed["uncommitted"]:
        pytest.skip("the work tree differs from HEAD; this is a statement about committed records")
    for rel, record in committed["records"].items():
        bad = [(item["what"], item["verdict"]) for item in record["stale"] if item["verdict"] in rc.DEFECTS]
        assert bad == [] and record["unclassified"] == [], f"{rel}: run `make snapshot-rootcause` before any retake"
    assert committed["overall"] in ("fresh", "retake")


def test_the_account_covers_every_value_the_freshness_gates_compare(committed: dict[str, Any]) -> None:
    """A value added to a snapshot and compared by its gate, and absent here, would be a refusal
    this account calls `unclassified` only once it is stale. Count them while they are fresh."""
    snap = json.loads((_ROOT / sf.AVAILABILITY).read_text())
    hashed = sum(len(snap["hub"][repo].get("files", {})) for repo in ("dataset", "model", "space"))
    assert committed["records"][sf.AVAILABILITY]["hashed"] == hashed + 1 + 2  # the card digest, the two lists
    plan = json.loads((_ROOT / sf.PLAN).read_text())
    tracked_space = sum(1 for path in plan["targets"]["space"]["staged"] if sf._space_source(_ROOT, path) is not None)
    staged_now = committed["records"][sf.PLAN]["hashed"] - 1 - tracked_space
    assert staged_now >= sum(len(plan["targets"][name]["staged"]) for name in ("dataset", "model"))
    # every file the exporters copy byte for byte is traced to a tracked file that exists
    for name, table in rc.copied_sources().items():
        for hub_path, source in table.items():
            assert hub_path in plan["targets"][name]["staged"] and (_ROOT / source).is_file(), (name, hub_path)
