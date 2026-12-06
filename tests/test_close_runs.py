"""The hosted runs of a close as events in its order (`scripts/close_runs.py`, `docs/CLOSE-RUNS.md`).

Three kinds of test. The model: the order with its runs is accepted, and each order that has a
commit hold its own run is refused for its reason. The witness in scratch repositories: a close
is found by its shape, the closed head's run is owed until a later commit lists it, and a
close or a whole listing made past an unlisted closed head is refused. The witness on this
repository's history, where the clone has it."""

from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "scripts"))

import ci_red_history as red  # noqa: E402
import ci_runs_status as crs  # noqa: E402
import close_chain as cc  # noqa: E402
import close_runs as cr  # noqa: E402

# --- the model ------------------------------------------------------------------------------------


def test_the_model_holds_and_the_page_is_its_rendering() -> None:
    assert cr.model_errors() == []
    assert (_ROOT / cr.DOC).read_text() == cr.render()


@pytest.mark.parametrize("execution", cr.EXECUTIONS, ids=lambda e: e[0])
@pytest.mark.parametrize("previous", [cr.SUCCESS, cr.FAILURE, None])
def test_each_execution_is_accepted_by_both_walks_and_owes_its_last_push_alone(
    execution: tuple[str, str, tuple[cr.Event, ...]], previous: str | None
) -> None:
    _, _, order = execution
    done = cr.walk(order, previous=previous)
    assert done.violations == []
    assert done.owed == [done.pushes[-1]] == ["push-3"]
    assert (
        done.pushes[-1] not in done.ended
    )  # the model never says how the closed head's run ended
    assert cc.violations(cr.phases(order)) == []


def test_the_execution_without_a_red_candidate_is_the_order_of_the_close_chain() -> (
    None
):
    assert cr.phases(cr.executed(0)) == cc.ORDER
    red_runs = [
        e
        for e in cr.executed(0)
        if isinstance(e, cr.RunEnds) and e.conclusion != cr.SUCCESS
    ]
    assert [e.push for e in red_runs] == ["push-1"]


@pytest.mark.parametrize("candidates", [1, 2, 3])
def test_each_red_candidate_adds_one_push_and_one_ledgered_red_run(
    candidates: int,
) -> None:
    done = cr.walk(cr.executed(candidates))
    assert done.violations == []
    assert len(done.pushes) == 3 + candidates
    assert sum(1 for c in done.ended.values() if c != cr.SUCCESS) == 1 + candidates


@pytest.mark.parametrize("control", cr.CONTROLS, ids=lambda c: c.key)
def test_each_refused_order_is_refused_for_its_reason(control: cr.Control) -> None:
    found = cr.walk(control.order, previous=control.previous).violations
    for want in control.expect:
        assert any(want in line for line in found), (control.key, want, found)
    assert cr.control_failures([control]) == []


def test_a_control_that_expects_what_the_walk_does_not_say_is_reported() -> None:
    lying = dataclasses.replace(cr.CONTROLS[0], order=cr.executed(0))
    assert any("did not fire" in line for line in cr.control_failures([lying]))


def test_no_phase_of_any_position_can_hold_the_run_of_the_last_push() -> None:
    """Whichever phase is said to hold the closed head's run, the walk refuses: before the push
    because the run does not exist, and after it because the order ends before the run does."""
    order = cr.executed(0)
    for at, event in enumerate(order):
        if not isinstance(event, cc.Phase):
            continue
        claimed = (*order[:at], cr.Holds(event, ("push-3",)), *order[at + 1 :])
        found = cr.walk(claimed).violations
        want = (
            "and it had not ended"
            if event.key == "closed"
            else cr.NO_COMMIT_RECORDS_ITS_OWN_RUN
        )  # `closed` comes after the push, and the run has not ended
        assert any(want in line for line in found), (event.key, found)


def test_the_first_push_is_red_for_a_reason_the_tables_give_and_not_when_the_snapshots_need_no_push() -> (
    None
):
    assert cr.first_push_reasons()
    offline = tuple(
        dataclasses.replace(p, pushed=False) if p.key == "snapshots" else p
        for p in cc.ORDER
    )
    assert cr.first_push_reasons(offline) == []


def test_the_sentence_of_the_ledger_page_is_the_one_the_walk_refuses_with() -> None:
    assert (
        cr.NO_COMMIT_RECORDS_ITS_OWN_RUN.lower()
        in red.NO_COMMIT_RECORDS_ITS_OWN_RUN.lower()
    )


# --- the witness, in scratch repositories ---------------------------------------------------------

BRANCH = "hillclimb/w1-integrated"
_GIT_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
}  # fmt: skip


class Repo:
    """A repository whose commits are a second apart, so that dates can be compared."""

    def __init__(self, root: Path) -> None:
        self.root, self.clock = root, 1_800_000_000
        self.git("init", "-q", "-b", BRANCH)

    def git(self, *args: str) -> str:
        self.clock += 1
        env = {
            **os.environ,
            **_GIT_ENV,
            "GIT_AUTHOR_DATE": f"{self.clock} +0000",
            "GIT_COMMITTER_DATE": f"{self.clock} +0000",
        }
        return subprocess.run(
            ["git", "-C", str(self.root), *args],
            capture_output=True,
            text=True,
            check=True,
            env=env,
        ).stdout.strip()

    def commit(self, files: dict[str, str]) -> str:
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "change " + ", ".join(files))
        return self.git("rev-parse", "HEAD")


def _snapshot(
    head: str,
    run_id: int,
    conclusion: str = "success",
    *,
    listed: list[tuple[int, str, str]] | None = None,
) -> str:
    """A run record taken for `head`, whose newest run is `run_id`; `listed` are further (id, head, conclusion)."""
    runs = [(run_id, head, conclusion), *(listed or [])]
    rows = [
        {
            "id": i,
            "head_sha": sha,
            "status": "completed",
            "conclusion": c,
            "created_at": "2020-01-01T00:00:00Z",
        }
        for i, sha, c in runs
    ]
    snapshot = {
        "branches": {BRANCH: {"runs": rows}},
        "remote_heads": {"contained_in": {"branch": BRANCH, "head_sha": head}, "heads": [{"branch": BRANCH, "head_sha": head, "runs_for_head": [{"id": run_id, "status": "completed", "conclusion": conclusion}]}]},
    }  # fmt: skip
    return json.dumps(snapshot, indent=2, sort_keys=True) + "\n"


def _handoff(text: str) -> str:
    return f"# handoff\n{crs.STATUS_BEGIN}\n{text}\n{crs.STATUS_END}\n"


def _stamp(rev: str) -> str:
    return f"\\newcommand{{\\vernierGitRev}}{{{rev}}}\n"


def _close(
    repo: Repo, run_id: int, *, listed: list[tuple[int, str, str]] | None = None
) -> tuple[str, str]:
    """A close of HEAD as `make ci-record-close` commits it: the record and the handoff's block, then the stamp. Returns the candidate and the closed head."""
    candidate = repo.git("rev-parse", "HEAD")
    repo.commit(
        {
            cc.RUN_RECORD[0]: _snapshot(candidate, run_id, listed=listed),
            cc.HANDOFF: _handoff(f"closed at {candidate}"),
        }
    )
    return candidate, repo.commit({cc.STAMP: _stamp(candidate)})


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    repo = Repo(tmp_path)
    repo.commit({"a": "a", cc.HANDOFF: _handoff("none"), cc.STAMP: _stamp("none")})
    return repo


def test_a_closed_head_is_found_by_its_shape_and_its_run_is_owed(repo: Repo) -> None:
    candidate, left = _close(repo, 10)
    seen = cr.witness(repo.root)
    assert [
        (c["candidate"], c["left_head"], c["owed"], c["under_the_order"])
        for c in seen["closes"]
    ] == [(candidate, left, True, False)]
    assert seen["violations"] == [] and seen["owed"] == [left]
    assert cr.print_witness(repo.root) == 0
    assert (
        cr.print_witness(repo.root, settled=True) == 1
    )  # on a closed head `--settled` fails by construction


def test_a_record_that_names_a_red_head_or_another_commit_is_not_a_close(
    repo: Repo,
) -> None:
    head = repo.git("rev-parse", "HEAD")
    repo.commit({cc.RUN_RECORD[0]: _snapshot(head, 10, "failure")})
    other = repo.commit({"b": "b"})
    repo.commit({"c": "c"})
    repo.commit(
        {cc.RUN_RECORD[0]: _snapshot(other, 11)}
    )  # green, and not the commit's parent
    assert cr.witness(repo.root)["closes"] == []


def test_a_later_retake_that_lists_the_closed_heads_run_settles_it_and_names_the_commit(
    repo: Repo,
) -> None:
    _, left = _close(repo, 10)
    repo.commit({"b": "b"})
    holder = repo.commit(
        {
            cc.RUN_RECORD[0]: _snapshot(
                repo.git("rev-parse", "HEAD"),
                12,
                "failure",
                listed=[(11, left, "success")],
            )
        }
    )
    close = cr.witness(repo.root)["closes"][0]
    assert close["owed"] is False
    assert close["left_head_runs"] == [
        {
            "run_id": 11,
            "state": "success",
            "held_by": holder,
            "held_in": cc.RUN_RECORD[0],
        }
    ]
    assert cr.print_witness(repo.root, settled=True) == 0


def test_the_settlement_plan_derives_the_exact_owed_commit_and_never_a_run_id(repo: Repo) -> None:
    _, left = _close(repo, 10)
    plan = cr.settlement_rows(repo.root)
    assert plan["rows"] == [
        {
            "left_head": left,
            "branch": BRANCH,
            "candidate": plan["rows"][0]["candidate"],
            "left_head_committed_at": plan["rows"][0]["left_head_committed_at"],
        }
    ]
    assert plan["head_sha_argument"] == left and plan["also_argument"] == BRANCH
    text = cr.settlement_plan_text(repo.root)
    assert f'HEAD_SHA="{left}"' in text and "make ci-runs-all" in text
    assert "run 10" not in text and "run_id" not in text  # no run id is settlement input
    repo.commit({"b": "b"})
    repo.commit({cc.RUN_RECORD[0]: _snapshot(repo.git("rev-parse", "HEAD"), 12, "failure", listed=[(11, left, "success")])})
    assert cr.settlement_rows(repo.root)["rows"] == []
    assert "no earlier closed head is owed" in cr.settlement_plan_text(repo.root)


def test_a_run_listed_as_unfinished_does_not_settle_the_closed_head(repo: Repo) -> None:
    _, left = _close(repo, 10)
    at = repo.commit({"b": "b"})
    seen = {
        "observed_at": "2100-01-01T00:00:00Z",
        "taken_at_commit": at,
        "unfinished": [{"run_id": 11, "head_sha": left, "status": "in_progress"}],
        "runs_since_previous_observation": {"runs": []},
    }
    repo.commit({cc.LEDGER[0]: json.dumps({"red_runs": [], "observations": [seen]})})
    done = cr.witness(repo.root)
    assert done["owed"] == [left] and done["violations"] == []


def test_a_second_close_made_while_the_first_closed_heads_run_is_in_no_record_is_refused(
    repo: Repo,
) -> None:
    _, left = _close(repo, 10)
    repo.commit({"b": "b"})
    _, second = _close(repo, 20)
    found = cr.witness(repo.root)["violations"]
    assert found == [
        f"the close at {second[:12]} was made while the run of {left[:12]}, {cr.PREVIOUS}, was in no record"
    ]
    assert cr.print_witness(repo.root) == 1


def test_a_second_close_whose_own_retake_lists_the_first_closed_heads_run_is_accepted(
    repo: Repo,
) -> None:
    _, left = _close(repo, 10)
    repo.commit({"b": "b"})
    _, second = _close(repo, 20, listed=[(11, left, "success")])
    seen = cr.witness(repo.root)
    assert seen["violations"] == [] and seen["owed"] == [second]


def test_a_run_listed_only_after_the_second_close_does_not_excuse_it(
    repo: Repo,
) -> None:
    _, left = _close(repo, 10)
    repo.commit({"b": "b"})
    _, second = _close(repo, 20)
    repo.commit({"c": "c"})
    repo.commit(
        {
            cc.RUN_RECORD[0]: _snapshot(
                repo.git("rev-parse", "HEAD"),
                30,
                "failure",
                listed=[(11, left, "success"), (21, second, "success")],
            )
        }
    )
    seen = cr.witness(repo.root)
    assert seen["owed"] == []
    assert any(
        f"was made while the run of {left[:12]}" in line for line in seen["violations"]
    )


def test_a_whole_listing_read_after_the_closed_head_that_lists_no_run_of_it_is_refused(
    repo: Repo,
) -> None:
    _, left = _close(repo, 10)
    at = repo.commit({"b": "b"})
    seen = {
        "observed_at": "2100-01-01T00:00:00Z",
        "taken_at_commit": at,
        "unfinished": [],
        "runs_since_previous_observation": {"runs": []},
    }
    repo.commit({cc.LEDGER[0]: json.dumps({"red_runs": [], "observations": [seen]})})
    assert any(
        f"after the closed head {left[:12]}, lists no run of it" in line
        for line in cr.witness(repo.root)["violations"]
    )


def test_a_record_dated_before_the_run_it_holds_was_created_is_refused(
    repo: Repo,
) -> None:
    pushed = repo.commit({"b": "b"})
    repo.commit({"c": "c"})
    row: dict[str, Any] = {
        "run_id": 9,
        "head_sha": pushed,
        "conclusion": "failure",
        "created_at": "2100-01-01T00:00:00Z",
    }
    repo.commit({cc.LEDGER[0]: json.dumps({"red_runs": [row], "observations": []})})
    _close(repo, 10)
    assert any(
        f"run 9 of {pushed[:12]} was created 2100-01-01T00:00:00Z" in line
        and cr.NO_COMMIT_RECORDS_ITS_OWN_RUN in line
        for line in cr.witness(repo.root)["violations"]
    )


def _under_the_order(
    repo: Repo, *, ledger_rows: Any, absence_alone: bool = True
) -> tuple[str, str, str]:
    """A close whose candidate carries scripts/close_chain.py: a pushed red head, the ledger, the absence record, the stamp."""
    pushed = repo.commit({"scripts/close_chain.py": "# the order\n", "b": "b"})
    repo.commit({cc.RUN_RECORD[0]: _snapshot(pushed, 9, "failure")})
    repo.commit(
        {
            cc.LEDGER[0]: json.dumps(
                {
                    "red_runs": ledger_rows(pushed)
                    if callable(ledger_rows)
                    else ledger_rows,
                    "observations": [],
                }
            )
        }
    )
    repo.commit({cc.ABSENCE: "{}\n", **({} if absence_alone else {"d": "d"})})
    repo.commit({cc.STAMP: _stamp("content")})
    candidate, left = _close(repo, 10, listed=[(9, pushed, "failure")])
    return pushed, candidate, left


def test_under_the_order_a_candidate_that_carries_its_predecessors_red_run_on_the_absence_record_alone_is_accepted(
    repo: Repo,
) -> None:
    made = _under_the_order(
        repo,
        ledger_rows=lambda sha: [
            {
                "run_id": 9,
                "head_sha": sha,
                "conclusion": "failure",
                "created_at": "2020-01-01T00:00:00Z",
            }
        ],
    )
    seen = cr.witness(repo.root)
    close = seen["closes"][0]
    assert seen["violations"] == []
    assert (
        close["under_the_order"]
        and close["candidate_is_the_stamp_alone"]
        and close["before_it_the_absence_record_alone"]
    )
    assert {
        "head_sha": made[0],
        "run_id": 9,
        "state": "failure",
        "role": "other pushed head",
        "in_the_candidates_ledger": True,
    } in close["pushed_heads"]


def test_under_the_order_a_candidate_whose_ledger_lacks_a_red_run_pushed_before_it_is_refused(
    repo: Repo,
) -> None:
    pushed, candidate, left = _under_the_order(repo, ledger_rows=[])
    assert (
        f"the close at {left[:12]}: the candidate {candidate[:12]} does not carry red run 9 of {pushed[:12]} in its ledger"
        in cr.witness(repo.root)["violations"]
    )


def test_under_the_order_a_commit_of_more_than_the_absence_record_before_the_candidate_is_refused(
    repo: Repo,
) -> None:
    _, candidate, left = _under_the_order(
        repo,
        ledger_rows=lambda sha: [
            {"run_id": 9, "head_sha": sha, "conclusion": "failure"}
        ],
        absence_alone=False,
    )
    assert (
        f"the close at {left[:12]}: the commit before the candidate {candidate[:12]} is not the absence record alone"
        in cr.witness(repo.root)["violations"]
    )


# --- the witness, on this history -----------------------------------------------------------------

W12_CANDIDATE, W12_CLOSED = "9dadfe96fa39", "617f0d53954f"


def test_this_history_has_no_finding_and_the_twelfth_close_has_the_shape_the_order_gives() -> (
    None
):
    """The twelfth integration's close is the first made under the order. Its two red pushed
    heads are the head the snapshots were taken on and a candidate that was not closed, and its
    candidate carries both. Whether the closed head is still owed depends on the checkout: it
    is `OWED` until a commit lists its run, and the test holds only that the two agree."""
    seen = cr.witness(_ROOT)
    if "error" in seen or not any(
        c["left_head"].startswith(W12_CLOSED) for c in seen.get("closes", [])
    ):
        pytest.skip(
            "the twelfth close is not in this clone's history (a shallow clone, or another history)"
        )
    assert seen["violations"] == []
    close = next(c for c in seen["closes"] if c["left_head"].startswith(W12_CLOSED))
    assert close["candidate"].startswith(W12_CANDIDATE) and close["under_the_order"]
    assert (
        close["candidate_is_the_stamp_alone"]
        and close["before_it_the_absence_record_alone"]
        and close["second_stamp"]
    )
    on_the_line = [
        p for p in close["pushed_heads"] if p["role"] != "head of a merged branch"
    ]
    assert [p["role"] for p in on_the_line if p["state"] != "success"][-2:] == [
        "snapshot head",
        "refused candidate",
    ]
    assert (
        on_the_line[-1]["role"] == "candidate" and on_the_line[-1]["state"] == "success"
    )
    assert all(
        p["in_the_candidates_ledger"]
        for p in close["pushed_heads"]
        if p["state"] != "success"
    )
    assert close["owed"] == (close["left_head_runs"] == [])
    for run in close["left_head_runs"]:
        assert (
            subprocess.run(
                [
                    "git",
                    "merge-base",
                    "--is-ancestor",
                    close["left_head"],
                    run["held_by"],
                ],
                cwd=_ROOT,
                check=False,
            ).returncode
            == 0
        )
        assert run["held_by"] != close["left_head"]
    for earlier in seen["closes"]:
        if earlier is not close and not earlier["left_head"].startswith(W12_CLOSED):
            assert earlier["owed"] is False or earlier is seen["closes"][-1]


# --- the wiring: where the order asks the model (N7 of the thirteenth verifier) --------------------


def test_the_order_holds_the_runs_between_the_ledger_and_the_absence_record_and_on_the_closed_head() -> (
    None
):
    keys = [p.key for p in cc.ORDER]
    at = keys.index(cc.RUNS_SETTLED.key)
    assert keys.index("ci-red-ledger") < keys.index("close-verifier-adversarial-audit-after-ledger") < at
    assert keys[at + 1] == "close-integration-checklist"
    # the checklist regeneration is the one phase between the holding of the runs and the
    # absence record; it reads the settled ledger and neither pushes, reads the listing nor
    # writes the ledger, so the holding carries through it (`close_runs.walk`)
    assert keys[at + 2] == "privacy-absence"
    assert cc.RUNS_SETTLED.writes == () and cc.RUNS_SETTLED.retakes == ()
    assert cc.RUNS_SETTLED.requires == ("ci-red-ledger",)
    assert cc.RUNS_SETTLED.command == "make close-runs-preclose"
    assert cc.CLOSED.command.endswith("&& make close-runs-witness && make check-close-integration-checklist")
    assert "SETTLED" not in cc.CLOSED.command  # on a closed head it fails by construction
    makefile = (_ROOT / "Makefile").read_text()
    recipe = makefile.split("\nclose-runs-preclose:", 1)[1].split("\n\n", 1)[0]
    assert (
        "python3 scripts/close_runs.py preclose $(if $(CANDIDATE),--candidate)"
        in recipe
    )


def test_the_absence_record_before_the_runs_are_held_is_free_to_the_chain_and_refused_here() -> (
    None
):
    """`close_chain.violations` has no runs, so it lets the absence record pass the phase that
    holds them. This walk does not."""
    # the absence record moves ahead of the holding, with the checklist regeneration ahead of
    # it so no write of the walk stales it: the chain, which has no runs, accepts exactly that
    moved = cc._moved(cc.ORDER, "close-integration-checklist", "close-verifier-adversarial-audit-after-ledger")
    moved = cc._moved(moved, "privacy-absence", "close-integration-checklist")
    assert cc.violations(moved) == []
    order = tuple(
        q
        for e in cr.executed(0)
        if e.key not in ("privacy-absence", "close-integration-checklist")
        for q in (
            (e, cc.CHECKLIST_PHASE, cc.ABSENCE_PHASE) if e.key == "close-verifier-adversarial-audit-after-ledger" else (e,)
        )
    )
    assert cr.phases(order) == moved
    assert any(
        "`privacy-absence` is taken and `close-runs-settled` has not held the runs"
        in line
        for line in cr.walk(order).violations
    )


@pytest.mark.parametrize("candidates", [0, 1, 2])
@pytest.mark.parametrize("wide", [False, True])
def test_every_absence_record_of_an_execution_follows_a_holding_of_the_runs(
    candidates: int, wide: bool
) -> None:
    order = cr.phases(cr.executed(candidates, wide_fix=wide))
    for at, phase in enumerate(order):
        if cr.takes_the_absence_record(phase):
            before = at - 1
            # only the checklist regeneration may sit between the holding of the runs and the
            # absence record: it writes no run evidence, so the holding carries through it
            while order[before].key.split("/", 1)[0] == "close-integration-checklist":
                before -= 1
            assert cr.holds_the_runs(order[before]), phase.key


def test_the_phase_that_holds_the_runs_does_not_ask_for_the_run_of_a_head_pushed_after_it() -> (
    None
):
    """It is run before the candidate and the closed head are pushed. Held to say something
    of either, the walk refuses: no commit records its own run."""
    order = cr.executed(0)
    for later in ("push-2", "push-3"):
        claimed = tuple(
            cr.Holds(e, (later,))
            if isinstance(e, cc.Phase) and e.key == cc.RUNS_SETTLED.key
            else e
            for e in order
        )
        assert any(
            f"`close-runs-settled` holds the run of `{later}`, which is pushed after it: {cr.NO_COMMIT_RECORDS_ITS_OWN_RUN}"
            in line
            for line in cr.walk(claimed).violations
        )


# --- before a close, in scratch repositories ------------------------------------------------------


def _ledger(
    red: list[tuple[int, str]] | None = None,
    unfinished: list[tuple[int, str]] | None = None,
    at: str = "",
) -> str:
    seen = {
        "observed_at": "2100-01-01T00:00:00Z",
        "taken_at_commit": at,
        "unfinished": [
            {"run_id": i, "head_sha": sha, "status": "in_progress"}
            for i, sha in unfinished or []
        ],
        "runs_since_previous_observation": {"runs": []},
    }
    rows = [
        {"run_id": i, "head_sha": sha, "conclusion": "failure", "created_at": "2020-01-01T00:00:00Z"}
        for i, sha in red or []
    ]  # fmt: skip
    return json.dumps({"red_runs": rows, "observations": [seen] if unfinished else []})


def test_before_a_close_a_head_an_earlier_close_left_must_have_a_finished_run_in_a_record_or_in_the_reading(
    repo: Repo,
) -> None:
    _, left = _close(repo, 10)
    head = repo.commit({"b": "b"})
    seen = cr.preclose(repo.root)
    assert seen["owed"] == [left] and seen["previous_closed_head"] == left
    assert seen["reasons"] == [
        f"no committed run record lists a finished run of {left[:12]}, a head an earlier close left: `make ci-runs-all` with its branch (or `make ci-red-history-observe`) after its run has ended, and commit what it writes"
    ]
    assert cr.print_preclose(repo.root) == 1
    listing = json.loads(_snapshot(head, 12, listed=[(11, left, "failure")]))
    by_reading = cr.preclose(repo.root, candidate=True, taken=listing)
    assert by_reading["reasons"] == []
    assert by_reading["settled_by_the_reading"] == [left]
    listing["branches"][BRANCH]["runs"][1].update(status="in_progress", conclusion=None)
    assert cr.preclose(repo.root, candidate=True, taken=listing)["reasons"] == [
        f"run 11 of {left[:12]}, a head an earlier close left, has not finished in this reading"
    ]
    without = json.loads(_snapshot(head, 12))
    assert [
        "this reading of the listing lists none" in r
        for r in cr.preclose(repo.root, candidate=True, taken=without)["reasons"]
    ] == [True]
    repo.commit({cc.RUN_RECORD[0]: _snapshot(head, 12, "failure", listed=[(11, left, "success")])})  # fmt: skip
    repo.commit({cc.LEDGER[0]: _ledger(red=[(12, head)])})
    assert cr.preclose(repo.root)["reasons"] == []
    assert cr.print_preclose(repo.root) == 0


def test_before_a_close_a_red_run_of_a_head_pushed_since_the_last_close_must_be_in_the_ledger(
    repo: Repo,
) -> None:
    pushed = repo.commit({"b": "b"})
    repo.commit({cc.RUN_RECORD[0]: _snapshot(pushed, 9, "failure")})
    # a tree without a ledger has none to be behind
    assert cr.preclose(repo.root)["reasons"] == []
    repo.commit({cc.LEDGER[0]: _ledger()})
    head = repo.git("rev-parse", "HEAD")
    assert cr.preclose(repo.root)["reasons"] == [
        f"red run 9 of {pushed[:12]} is not in the ledger at {head[:12]}: `make ci-red-history`, before the absence record"
    ]
    repo.commit({cc.LEDGER[0]: _ledger(red=[(9, pushed)])})
    seen = cr.preclose(repo.root)
    assert seen["reasons"] == []
    assert seen["pushed_heads"] == [
        {"head_sha": pushed, "run_id": 9, "state": "failure"}
    ]


def test_before_a_close_a_run_no_record_lists_finished_can_still_end_red(
    repo: Repo,
) -> None:
    pushed = repo.commit({"b": "b"})
    at = repo.commit({"c": "c"})
    repo.commit({cc.LEDGER[0]: _ledger(unfinished=[(9, pushed)], at=at)})
    want = f"run 9 of {pushed[:12]} is unfinished in every committed record that lists it: it can still end red; retake the record after it ends"
    assert cr.preclose(repo.root)["reasons"] == [want]
    head = repo.git("rev-parse", "HEAD")
    ended = json.loads(_snapshot(head, 12, listed=[(9, pushed, "success")]))
    assert cr.preclose(repo.root, candidate=True, taken=ended)["reasons"] == []
    ended["branches"][BRANCH]["runs"][1].update(status="queued", conclusion=None)
    assert cr.preclose(repo.root, candidate=True, taken=ended)["reasons"] == [
        want,
        f"run 9 of {pushed[:12]} has not finished in this reading: it can still end red",
    ]


def test_before_a_close_under_the_order_the_candidate_is_the_stamp_alone_on_the_absence_record_alone(
    repo: Repo,
) -> None:
    repo.commit({"scripts/close_chain.py": "# the order\n"})
    repo.commit({cc.ABSENCE: "{}\n", "d": "d"})
    head = repo.commit({cc.STAMP: _stamp("content")})
    # not asked before the absence record
    assert cr.preclose(repo.root)["reasons"] == []
    assert cr.preclose(repo.root, candidate=True)["reasons"] == [
        f"the commit before the candidate {head[:12]} is not the absence record alone"
    ]
    repo.commit({cc.ABSENCE: "{ }\n"})
    late = repo.commit({"e": "e"})
    assert cr.preclose(repo.root, candidate=True)["reasons"] == [
        f"the candidate {late[:12]} is not a commit of the stamp alone"
    ]
    repo.commit({cc.ABSENCE: "{}\n"})
    repo.commit({cc.STAMP: _stamp("again")})
    assert cr.preclose(repo.root, candidate=True)["reasons"] == []
    assert cr.print_preclose(repo.root, candidate=True) == 0


def test_no_question_asked_before_a_close_is_of_the_heads_own_run(repo: Repo) -> None:
    """A commit cannot observe itself. Whatever a reading says of the head's own run, red or
    unfinished, `preclose` has no reason from it (the close asks GitHub for that run), and on
    a head a close has just left the run that is owed is not a reason either, while
    `witness --settled` still fails there by construction."""
    repo.commit({"b": "b"})
    head = repo.git("rev-parse", "HEAD")
    for state in ("failure", None):
        reading = json.loads(_snapshot(head, 12, state or "success"))
        if state is None:
            reading["branches"][BRANCH]["runs"][0].update(
                status="in_progress", conclusion=None
            )
        seen = cr.preclose(repo.root, candidate=True, taken=reading)
        assert seen["reasons"] == [] and seen["pushed_heads"] == []
    _, left = _close(repo, 10)
    seen = cr.preclose(repo.root)
    assert seen["head"] == left and seen["owed"] == [] and seen["reasons"] == []
    assert cr.witness(repo.root)["owed"] == [left]
    assert cr.print_witness(repo.root, settled=True) == 1


def test_on_this_history_every_owed_closed_head_and_no_other_is_a_reason_of_that_kind() -> (
    None
):
    seen = cr.preclose(_ROOT)
    if "error" in seen:
        pytest.skip("this clone's history cannot be read (a shallow clone)")
    named = [r for r in seen["reasons"] if "a head an earlier close left" in r]
    assert len(named) == len(seen["owed"])
    assert all(any(o[:12] in r for r in named) for o in seen["owed"])
    assert seen["head"] not in seen["owed"]
    assert all(p["head_sha"] != seen["head"] for p in seen["pushed_heads"])


def test_the_make_targets_exist_and_are_no_prerequisite_of_validate() -> None:
    makefile = (_ROOT / "Makefile").read_text()
    for target in (
        "check-close-runs",
        "close-runs-witness",
        "close-runs-page",
        "close-runs-preclose",
        "close-runs-settlement-plan",
        "close-head-settlement-rehearsal",
    ):
        assert f"\n{target}:" in makefile
    validate = next(
        line for line in makefile.splitlines() if line.startswith("validate:")
    )
    assert "close-runs" not in validate
