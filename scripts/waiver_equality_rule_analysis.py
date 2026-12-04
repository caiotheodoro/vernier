"""D149's equality rule against the runs in which the fourth named file passed: an analysis, not a decision.

`scripts/history_waiver_followup.py rehearse-removal --validate` holds when the test files that
fail on the tree the waiver's removal leaves are exactly the four of `SNAPSHOT_TESTS` (D149).
Two full rehearsals of the thirteenth integration ended with three: `tests/test_hf_dry_run.py`
passed. This module changes no rule and writes no decision. It reads evidence under
`docs/observations/waiver-rehearsal/` and writes `docs/WAIVER-EQUALITY-RULE-ANALYSIS.{json,md}`:

- **runs**: every full rehearsal on file, the two that did not hold among them.
- **probes** (`scripts/waiver_fourth_file_probe.py`): the fourth file run on a commit as
  committed and on the tree the removal leaves, and a chain of statements read from them
  about what makes the file fail. Each statement is computed; none is typed as true.
- **rules**: D149's rule and every corrected rule this module could state, each as a function
  of a run's observations and of nothing else, applied to every run.
- **controls**: one observed run edited by program into situations in which a rehearsal ought
  to refuse or ought to hold. The label of each is its construction's, and is stated.
- **consequences**: what adopting each rule changes, what it costs and how it is reverted.

    python3 scripts/waiver_equality_rule_analysis.py --write | --check

Offline, no network, not part of `make validate`; tests/test_waiver_equality_rule_analysis.py
holds the two files inside `make test`. The page ends with NOT DECIDED: the rule is the owner's.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import history_waiver_followup as hwf  # noqa: E402
import waiver_rule_decision as wrd  # noqa: E402

RECORD = "docs/WAIVER-EQUALITY-RULE-ANALYSIS.json"
RENDERING = "docs/WAIVER-EQUALITY-RULE-ANALYSIS.md"
SCHEMA = "vernier.waiver_equality_rule_analysis/1"
DIR = wrd.EVIDENCE_DIR
PROBES = f"{DIR}/fourth-file-probes.json"
W12_RECORD = f"{DIR}/w12-committed-record-6124d48.json"
W13_RUNS = (f"{DIR}/w13-integration-run-1-34be031.json", f"{DIR}/w13-integration-run-2-8169b5e.json")  # D221: the same bytes two branches imported; kept once
EVIDENCE = (wrd.RECORD_HISTORY, W12_RECORD, *W13_RUNS, wrd.FULL_RUN, PROBES)
ORIGINS = {
    wrd.RECORD_HISTORY: "written by scripts/waiver_rule_decision.py harvest from git history (D187's package)",
    W12_RECORD: "byte for byte `git show 0f6c895:docs/HISTORY-WAIVER-FOLLOWUP.json`: the record the twelfth close committed, which is still the committed record",
    W13_RUNS[0]: "byte for byte the record the thirteenth integration's first rehearsal wrote and did not commit (its report's failed-rehearsal-1)",
    W13_RUNS[1]: "byte for byte the record the thirteenth integration's second rehearsal wrote and did not commit (its report's failed-rehearsal-2)",
    wrd.FULL_RUN: "byte for byte from the unmerged tenth-wave branch (see docs/WAIVER-RULE-DECISION.md)",
    PROBES: "written by scripts/waiver_fourth_file_probe.py collect from this lane's probes",
}

FOURTH = "tests/test_hf_dry_run.py"
CORE = tuple(t for t in hwf.SNAPSHOT_TESTS if t != FOURTH)
GATES = sorted((*hwf.SNAPSHOT_GATES, "test"))
# The commit after which the fourth file's failure cases stopped taking the committed plan as a
# passing baseline. Read from git by the probe's overlay; named here to order the runs.
TEST_CHANGE = "3f5878de21edd5f3f5e881044992591a42f5a8b8"
HOLDS, REFUSES, UNDECIDABLE = wrd.HOLDS, wrd.REFUSES, wrd.UNDECIDABLE
MUST_REFUSE, SHOULD_HOLD = "must refuse", "should hold"


class AnalysisError(Exception):
    """Evidence that is missing or cannot be read."""


def _load(root: Path, rel: str) -> dict[str, Any]:
    path = root / rel
    if not path.is_file():
        raise AnalysisError(f"{rel} is missing")
    loaded: dict[str, Any] = json.loads(path.read_text())
    return loaded


# --- the rules, as functions of observations -------------------------------------------------------
#
# An observation set (`obs`) holds what a rehearsal's record holds today (`targets`, `files`,
# `written`, `counterfactual`) and three things no record holds, which a probe can supply:
# `base_files` (which of the four named files fail on the commit as committed), `base_tests` and
# `after_tests` (the failing tests of the four files in each state), and `derived_stale_after`
# (whether the committed plan's derived half is not what the tree the removal leaves derives).
# A value of None is "not observed"; a rule that needs it is then not decidable.


def _verdict(parts: dict[str, bool | None]) -> dict[str, Any]:
    words = {k: wrd._word(v) for k, v in parts.items()}
    return {"statements": words, "reading": wrd._reading(words)}


def _common(obs: dict[str, Any]) -> dict[str, bool | None]:
    return {
        "targets_failed_equal_the_snapshot_gates_and_test": sorted(obs["targets"]) == GATES,
        "no_tracked_file_written": None if obs.get("written") is None else not obs["written"],
    }


def equality_four(obs: dict[str, Any]) -> dict[str, Any]:
    return _verdict(_common(obs) | {"files_equal_the_four": sorted(obs["files"]) == sorted(hwf.SNAPSHOT_TESTS)})


def equality_three(obs: dict[str, Any]) -> dict[str, Any]:
    return _verdict(_common(obs) | {"files_equal_the_three": sorted(obs["files"]) == sorted(CORE)})


def three_required_fourth_free(obs: dict[str, Any]) -> dict[str, Any]:
    files = set(obs["files"])
    return _verdict(_common(obs) | {"the_three_failed": set(CORE) <= files, "nothing_outside_the_four_failed": files <= set(hwf.SNAPSHOT_TESTS)})


def subset_of_four(obs: dict[str, Any]) -> dict[str, Any]:
    return _verdict(_common(obs) | {"nothing_outside_the_four_failed": set(obs["files"]) <= set(hwf.SNAPSHOT_TESTS)})


def equality_with_baseline(obs: dict[str, Any]) -> dict[str, Any]:
    base = obs.get("base_files")
    parts = _common(obs)
    parts["files_equal_the_three_and_what_already_failed_on_the_commit"] = None if base is None else sorted(obs["files"]) == sorted(set(CORE) | (set(base) & {FOURTH}))
    return _verdict(parts)


def equality_with_baseline_by_test(obs: dict[str, Any]) -> dict[str, Any]:
    base, after = obs.get("base_tests"), obs.get("after_tests")
    files = set(obs["files"])
    parts = _common(obs) | {"the_three_failed": set(CORE) <= files, "nothing_outside_the_four_failed": files <= set(hwf.SNAPSHOT_TESTS)}
    if base is None or after is None:
        parts["what_failed_on_the_commit_still_fails"] = None
        parts["every_test_the_removal_made_fail_is_in_the_three"] = None
    else:
        parts["what_failed_on_the_commit_still_fails"] = set(base) <= set(after)
        parts["every_test_the_removal_made_fail_is_in_the_three"] = all(t.split("::", 1)[0] in CORE for t in set(after) - set(base))
        parts["the_record_and_the_tests_name_the_same_files"] = {t.split("::", 1)[0] for t in after} == files
    return _verdict(parts)


def clean_baseline_then_three(obs: dict[str, Any]) -> dict[str, Any]:
    base = obs.get("base_files")
    parts = _common(obs)
    parts["none_of_the_four_failed_on_the_commit"] = None if base is None else not base
    parts["files_equal_the_three"] = sorted(obs["files"]) == sorted(CORE)
    return _verdict(parts)


def equality_with_derived_half(obs: dict[str, Any]) -> dict[str, Any]:
    stale = obs.get("derived_stale_after")
    parts = _common(obs)
    parts["files_equal_the_three_and_the_fourth_exactly_when_the_derived_half_is_stale"] = None if stale is None else sorted(obs["files"]) == sorted({*CORE, *([FOURTH] if stale else [])})
    return _verdict(parts)


def floor_four_and_counterfactual(obs: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = wrd.floor_reading(obs["targets"], obs["files"], obs.get("written"), obs.get("counterfactual"))
    return found


def floor_three_and_counterfactual(obs: dict[str, Any]) -> dict[str, Any]:
    cf = obs.get("counterfactual")
    cured: bool | None = None
    if cf is not None:
        cured = wrd.counterfactual_holds(cf) and cf.get("test_files_rerun") == sorted(obs["files"]) and cf.get("targets_rerun") == sorted(t for t in obs["targets"] if t != "test")
    return _verdict({
        "every_snapshot_gate_failed": set(GATES) <= set(obs["targets"]),
        "the_three_failed": set(CORE) <= set(obs["files"]),
        "every_failure_passes_once_the_snapshots_describe_the_tree": cured,
        "no_tracked_file_written": None if obs.get("written") is None else not obs["written"],
    })  # fmt: skip


RULES: dict[str, dict[str, Any]] = {
    "equality-four": {
        "fn": equality_four,
        "status": "D149; the rule the checkout carried where this analysis was written, and that `scripts/history_waiver_followup.py` no longer carries since D211 was merged beside it (D221)",
        "says": "the files that fail are exactly the four named",
        "needs": [],
    },
    "equality-three": {
        "fn": equality_three,
        "status": "the rule before D149 (three names), read with today's names",
        "says": "the files that fail are exactly the three that hold the dated snapshots' hash of the Space's statistics",
        "needs": [],
    },
    "three-required-fourth-free": {
        "fn": three_required_fourth_free,
        "status": "candidate; written here, on no branch",
        "says": "the three fail, the fourth may fail or pass, nothing else fails",
        "needs": [],
    },
    "subset-of-four": {
        "fn": subset_of_four,
        "status": "candidate; written here, on no branch",
        "says": "nothing outside the four fails; no file is required to fail",
        "needs": [],
    },
    "equality-with-baseline": {
        "fn": equality_with_baseline,
        "status": "a candidate where this analysis was written; since D211 was merged beside it, the rule `scripts/history_waiver_followup.py` carries, read file by file (D221)",
        "says": "the three fail, and the fourth fails exactly when it already failed on the commit before the removal",
        "needs": ["the four named files run on the commit as committed, before the removal (one more pytest run of four files)"],
    },
    "equality-with-baseline-by-test": {
        "fn": equality_with_baseline_by_test,
        "status": "candidate; written here, on no branch",
        "says": "as equality-with-baseline, read test by test: every test that failed on the commit still fails, and every test the removal made fail is in one of the three",
        "needs": ["the four named files run on the commit as committed", "the failing tests of the four files in both states, by full name (the record keeps file names only)"],
    },
    "clean-baseline-then-three": {
        "fn": clean_baseline_then_three,
        "status": "candidate; written here, on no branch",
        "says": "none of the four fails on the commit before the removal, and exactly the three fail after it: every failure counted is one the removal made",
        "needs": ["the four named files run on the commit as committed", "a close order in which the publish plan and the availability snapshot are taken before the rehearsal, not after it"],
    },
    "equality-with-derived-half": {
        "fn": equality_with_derived_half,
        "status": "candidate; written here, on no branch",
        "says": "the three fail, and the fourth fails exactly when the committed plan's derived half is not what the tree the removal leaves derives, asked of scripts/hf_publish.py directly",
        "needs": ["the dataset and the model staged once more on the tree the removal leaves, outside pytest"],
    },
    "floor-four-and-counterfactual": {
        "fn": floor_four_and_counterfactual,
        "status": "the unmerged rule of the ninth and tenth waves (docs/WAIVER-RULE-DECISION.md)",
        "says": "the four must fail, and whatever failed must pass once the snapshots' record of the stale file is restated",
        "needs": ["the counterfactual: the failed files run twice more and the failed gates once more"],
    },
    "floor-three-and-counterfactual": {
        "fn": floor_three_and_counterfactual,
        "status": "candidate; the unmerged rule with its floor lowered to the three",
        "says": "the three must fail, and whatever failed must pass once the snapshots' record of the stale file is restated",
        "needs": ["the counterfactual: the failed files run twice more and the failed gates once more"],
    },
}


def read(obs: dict[str, Any]) -> dict[str, Any]:
    return {name: rule["fn"](obs) for name, rule in RULES.items()}


# --- evidence: runs and probes ---------------------------------------------------------------------


def probes(root: Path) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = _load(root, PROBES)["probes"]
    return found


def _state(probe: dict[str, Any], state: str) -> dict[str, Any]:
    m = probe[state]
    derived = m.get("derived_half") or {}
    return {
        "files_failed": m.get("files_failed"),
        "tests_failed": m.get("failed"),
        "fourth_tests_failed": None if m.get("failed") is None else [t for t in m["failed"] if t.startswith(FOURTH)],
        "pytest": m.get("summary"),
        "derived_half_asked": bool(derived.get("asked")),
        "derived_half_is_the_checkouts": derived.get("derived_half_is_the_checkouts"),
        "derived_half_differs_in": sorted({*(derived.get("local_part_errors") or []), *(f"targets.{n}.{k}" for n, v in (derived.get("targets_not_equal") or {}).items() for k in v["keys"])}),
    }


def probe_rows(root: Path) -> list[dict[str, Any]]:
    rows = []
    for p in probes(root):
        rows.append({
            "id": p["id"],
            "kind": p["kind"],
            "commit": p["commit"],
            "overlays": p["overlays"],
            "removal_applied": p["removal"]["apply_removal_exit"] == 0 and p["removal"]["space_stats_exit"] == 0 and p["removal"]["commit_exit"] == 0,
            "entry_appended": p["removal"]["entry_appended"],
            "as_committed": _state(p, "as_committed"),
            "after_the_removal": _state(p, "after_the_removal"),
        })  # fmt: skip
    return rows


def _probe_of(rows: list[dict[str, Any]], commit: str) -> dict[str, Any] | None:
    for row in rows:
        if row["kind"] == "observed" and row["commit"] == commit and row["removal_applied"]:
            return row
    return None


def _extra(row: dict[str, Any] | None) -> dict[str, Any]:
    """What a probe of the same commit adds to a run's observations. The probe ran after the
    run, in another scratch clone, on the four named files only."""
    if row is None:
        return {"base_files": None, "base_tests": None, "after_tests": None, "derived_stale_after": None}
    after = row["after_the_removal"]
    stale = None if not after["derived_half_asked"] else not after["derived_half_is_the_checkouts"]
    return {"base_files": row["as_committed"]["files_failed"], "base_tests": row["as_committed"]["tests_failed"], "after_tests": after["tests_failed"], "derived_stale_after": stale}


def runs(root: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for case in wrd.cases(root):
        if not case["id"].startswith(("committed-record-", "full-run-")):
            continue  # the terminated run and the narrowed probe are not full rehearsals
        out.append({k: case.get(k) for k in ("id", "what", "source", "rehearsed_commit", "said_then", "named_then", "targets_failed", "test_files_failed", "tracked_files_written", "counterfactual", "pytest")})
    for rel, ident, what in (
        (W12_RECORD, "committed-record-6124d48", "the twelfth close's rehearsal; its record is the committed one"),
        (W13_RUNS[0], "not-held-run-34be031", "the thirteenth integration's first rehearsal; its record was not committed"),
        (W13_RUNS[1], "not-held-run-8169b5e", "the thirteenth integration's second rehearsal; its record was not committed"),
    ):
        rehearsal = _load(root, rel)["removal_rehearsal"]
        step = wrd._validate_step(rehearsal)
        if step is None:
            raise AnalysisError(f"{rel} has no validate step")
        out.append({
            "id": ident, "what": what, "source": rel, "rehearsed_commit": rehearsal["head_commit"],
            "said_then": HOLDS if step["ok"] else REFUSES, "named_then": len(hwf.SNAPSHOT_TESTS),
            **{k: v for k, v in wrd._case_from_step(step).items()},
        })  # fmt: skip
    seen: set[str] = set()
    unique = [r for r in out if not (r["id"] in seen or seen.add(r["id"]))]  # type: ignore[func-returns-value]
    return unique


def _obs(run: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"targets": run["targets_failed"], "files": run["test_files_failed"], "written": run.get("tracked_files_written"), "counterfactual": run.get("counterfactual"), **_extra(_probe_of(rows, run["rehearsed_commit"]))}


def run_rows(root: Path, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for run in runs(root):
        obs = _obs(run, rows)
        readings = read(obs)
        out.append({
            "id": run["id"], "what": run["what"], "source": run["source"], "rehearsed_commit": run["rehearsed_commit"],
            "said_then": run["said_then"], "named_then": run["named_then"], "pytest": run.get("pytest"),
            "targets_failed": run["targets_failed"], "test_files_failed": run["test_files_failed"],
            "fourth_failed": FOURTH in run["test_files_failed"],
            "not_named_and_failed": wrd.not_named(run["targets_failed"], run["test_files_failed"]),
            "probed": _probe_of(rows, run["rehearsed_commit"]) is not None,
            "readings": {name: found["reading"] for name, found in readings.items()},
            "statements": {name: found["statements"] for name, found in readings.items()},
        })  # fmt: skip
    return out


# --- what the probes say about the fourth file -----------------------------------------------------


def _row(rows: list[dict[str, Any]], ident: str) -> dict[str, Any] | None:
    return next((r for r in rows if r["id"] == ident), None)


def _answer(value: bool | None) -> str:
    return "not probed" if value is None else ("yes" if value else "no")


def chain(rows: list[dict[str, Any]], is_after_change: Callable[[str], bool | None]) -> list[dict[str, Any]]:
    """Statements about what makes the fourth file fail, each computed from probes. `stands` is
    yes, no, or not probed; a statement that does not stand is printed as not standing."""
    observed = [r for r in rows if r["kind"] == "observed" and r["removal_applied"]]
    late = [r for r in observed if is_after_change(r["commit"])]
    early = [r for r in observed if is_after_change(r["commit"]) is False]

    def same(r: dict[str, Any]) -> bool:
        return bool(r["as_committed"]["fourth_tests_failed"] == r["after_the_removal"]["fourth_tests_failed"])

    def derived_same(r: dict[str, Any]) -> bool:
        a, b = r["as_committed"], r["after_the_removal"]
        return bool(a["derived_half_asked"] and b["derived_half_asked"] and a["derived_half_differs_in"] == b["derived_half_differs_in"])

    links: list[dict[str, Any]] = []

    def link(statement: str, stands: bool | None, read_from: list[str], seen: Any) -> None:
        links.append({"statement": statement, "stands": _answer(stands), "read_from": read_from, "observed": seen})

    link(
        "On every probed commit that has the fourth file as it is since `3f5878d`, the tests of that file that fail on the tree the removal leaves are the tests that fail on the commit before the removal: the removal makes no test of the fourth file fail.",
        all(same(r) for r in late) if late else None,
        [r["id"] for r in late],
        {r["id"]: {"as_committed": r["as_committed"]["fourth_tests_failed"], "after_the_removal": r["after_the_removal"]["fourth_tests_failed"]} for r in late},
    )
    link(
        "On every probed commit the removal leaves the plan's derived half as it found it: what differs from the checkout before differs after, and nothing else.",
        all(derived_same(r) for r in observed if r["as_committed"]["derived_half_asked"]) if any(r["as_committed"]["derived_half_asked"] for r in observed) else None,
        [r["id"] for r in observed if r["as_committed"]["derived_half_asked"]],
        {r["id"]: {"as_committed": r["as_committed"]["derived_half_differs_in"], "after_the_removal": r["after_the_removal"]["derived_half_differs_in"]} for r in observed if r["as_committed"]["derived_half_asked"]},
    )
    def cases(r: dict[str, Any], state: str) -> list[str]:
        return [t for t in r[state]["fourth_tests_failed"] or [] if "[" in t]

    link(
        "On every probed commit that has the fourth file as it was before `3f5878d`, the file's failure cases (its parametrised test) fail on the tree the removal leaves: D149's sentence described the file as it then was.",
        all(bool(cases(r, "after_the_removal")) for r in early) if early else None,
        [r["id"] for r in early],
        {r["id"]: {"as_committed": r["as_committed"]["fourth_tests_failed"], "after_the_removal": r["after_the_removal"]["fourth_tests_failed"]} for r in early},
    )
    behind = [r for r in early if cases(r, "as_committed")]
    link(
        "On every one of those commits the failure cases already failed on the commit, before the removal (a rehearsal runs mid-close, on a commit whose snapshots are already behind): before `3f5878d` too, a fourth failure in a rehearsal's record did not show that the removal made it.",
        len(behind) == len(early) if early else None,
        [r["id"] for r in behind],
        {r["id"]: {"as_committed": cases(r, "as_committed"), "derived_half_differs_in": r["as_committed"]["derived_half_differs_in"]} for r in early},
    )
    old_test = _row(rows, "head-with-test-file-before-3f5878d")
    link(
        "Constructed: the integrated head with only the fourth file put back as it was before `3f5878d`. The file passes on that tree and after the removal fails in its failure cases and in nothing else, with the plan's derived half still the checkout's: that commit's change to the failure cases, which took the committed snapshots as a passing baseline, is what stopped the removal from failing the file.",
        None
        if old_test is None
        else (
            not old_test["as_committed"]["fourth_tests_failed"]
            and bool(old_test["after_the_removal"]["fourth_tests_failed"])
            and all("[" in t for t in old_test["after_the_removal"]["fourth_tests_failed"])
            and old_test["after_the_removal"]["derived_half_is_the_checkouts"] is True
        ),
        ["head-with-test-file-before-3f5878d"],
        None if old_test is None else {"as_committed": old_test["as_committed"]["fourth_tests_failed"], "after_the_removal": old_test["after_the_removal"]["fourth_tests_failed"]},
    )
    w12 = _row(rows, "w12-rehearsed-6124d48")
    link(
        "On the commit the twelfth close rehearsed, the fourth file already failed before any removal, and the plan's derived half was not the checkout's: the fourth failure that rehearsal recorded was a retake that was due, not the removal's.",
        None if w12 is None else (bool(w12["as_committed"]["fourth_tests_failed"]) and same(w12) and w12["as_committed"]["derived_half_is_the_checkouts"] is False),
        ["w12-rehearsed-6124d48"],
        None if w12 is None else {"as_committed": w12["as_committed"]["fourth_tests_failed"], "after_the_removal": w12["after_the_removal"]["fourth_tests_failed"], "derived_half_differs_in": w12["as_committed"]["derived_half_differs_in"]},
    )
    old_plan = _row(rows, "head-with-plan-of-6124d48")
    link(
        "Constructed: the integrated head with the publish plan of the commit the twelfth close rehearsed. The fourth file fails before the removal and after it, in the same tests: a plan behind the tree is enough for four files to fail, with or without a removal.",
        None if old_plan is None else (bool(old_plan["as_committed"]["fourth_tests_failed"]) and same(old_plan)),
        ["head-with-plan-of-6124d48"],
        None if old_plan is None else {"as_committed": old_plan["as_committed"]["fourth_tests_failed"], "after_the_removal": old_plan["after_the_removal"]["fourth_tests_failed"]},
    )
    w13 = [r for r in rows if r["id"] in ("w13-rehearsed-8169b5e", "w13-rehearsed-34be031", "head-0cff556", "head-with-plan-of-617f0d5")]
    link(
        "On the commits the thirteenth integration rehearsed, on its head, and on its head with the twelfth close's final plan, the fourth file passes before the removal and after it, and the plan's derived half is the checkout's in both states: on this tree no rehearsal can end with four files failing.",
        all(not r["as_committed"]["fourth_tests_failed"] and not r["after_the_removal"]["fourth_tests_failed"] and r["as_committed"]["derived_half_is_the_checkouts"] and r["after_the_removal"]["derived_half_is_the_checkouts"] for r in w13) if w13 else None,
        [r["id"] for r in w13],
        {r["id"]: {"fourth_after": r["after_the_removal"]["fourth_tests_failed"], "files_after": r["after_the_removal"]["files_failed"]} for r in w13},
    )
    def core(r: dict[str, Any], state: str) -> list[str]:
        return [t for t in r[state]["tests_failed"] or [] if t.split("::", 1)[0] in CORE]

    already = [r for r in observed if core(r, "as_committed") and core(r, "as_committed") == core(r, "after_the_removal")]
    link(
        "On at least one probed commit the three other named files already fail before the removal, in the tests that fail after it: on such a commit the list of files that fail does not show that the removal is what made them fail.",
        bool(already) if observed else None,
        [r["id"] for r in already],
        {r["id"]: {"as_committed": core(r, "as_committed"), "after_the_removal": core(r, "after_the_removal")} for r in observed},
    )
    clean = [r for r in observed if r["as_committed"]["tests_failed"] == []]
    link(
        "On every probed commit on which none of the four files fails before the removal, exactly the three fail after it.",
        all(sorted(r["after_the_removal"]["files_failed"] or []) == sorted(CORE) for r in clean) if clean else None,
        [r["id"] for r in clean],
        {r["id"]: r["after_the_removal"]["files_failed"] for r in clean},
    )
    link(
        "On every probed commit the three other named files fail on the tree the removal leaves.",
        all(set(CORE) <= set(r["after_the_removal"]["files_failed"] or []) for r in observed) if observed else None,
        [r["id"] for r in observed],
        {r["id"]: r["after_the_removal"]["files_failed"] for r in observed},
    )
    return links


# --- controls: one observed run, edited ------------------------------------------------------------

CONTROL_BASE = "not-held-run-8169b5e"
_FIRST_TEST = f"{FOURTH}::test_the_committed_plans_derived_half_is_what_this_checkout_derives"
_OTHER_TEST = f"{FOURTH}::test_a_dry_run_of_a_plan_built_on_a_dirty_tree_is_refused"


def _core_tests(obs: dict[str, Any]) -> list[str]:
    return [t for t in obs["after_tests"] if t.split("::", 1)[0] in CORE]


def _c_as_observed(o: dict[str, Any]) -> None:
    return None


def _c_core_file_passes(o: dict[str, Any]) -> None:
    o["files"] = [f for f in o["files"] if f != CORE[-1]]
    o["after_tests"] = [t for t in o["after_tests"] if not t.startswith(CORE[-1])]


def _c_gate_passes(o: dict[str, Any]) -> None:
    o["targets"] = [t for t in o["targets"] if t != hwf.SNAPSHOT_GATES[0]]


def _c_nothing_fails(o: dict[str, Any]) -> None:
    o["targets"], o["files"], o["after_tests"] = [], [], []


def _c_fifth_file(o: dict[str, Any]) -> None:
    o["targets"] = sorted({*o["targets"], "check-ci-runs-status"})
    o["files"] = sorted({*o["files"], "tests/test_ci_runs_status.py"})


def _c_written(o: dict[str, Any]) -> None:
    o["written"] = ["docs/HANDOFF.md"]


def _c_fourth_broken_by_removal(o: dict[str, Any]) -> None:
    o["files"] = sorted({*o["files"], FOURTH})
    o["after_tests"] = sorted({*o["after_tests"], _OTHER_TEST})


def _stale_before(o: dict[str, Any]) -> None:
    o["base_files"] = sorted({*o["base_files"], FOURTH})
    o["base_tests"] = sorted({*o["base_tests"], _FIRST_TEST})
    o["derived_stale_after"] = True


def _c_plan_behind_and_fourth_fails(o: dict[str, Any]) -> None:
    _stale_before(o)
    o["files"] = sorted({*o["files"], FOURTH})
    o["after_tests"] = sorted({*o["after_tests"], _FIRST_TEST})


def _c_plan_behind_and_fourth_passes(o: dict[str, Any]) -> None:
    _stale_before(o)


def _c_commit_was_clean(o: dict[str, Any]) -> None:
    o["base_files"], o["base_tests"] = [], []


def _c_plan_behind_and_removal_adds_a_test(o: dict[str, Any]) -> None:
    _c_plan_behind_and_fourth_fails(o)
    o["after_tests"] = sorted({*o["after_tests"], _OTHER_TEST})


CONTROLS: tuple[tuple[str, Callable[[dict[str, Any]], None], str | None, str], ...] = (
    ("as-observed", _c_as_observed, None, "the run as it was; whether it ought to hold is the question, so it has no label"),
    ("the-commit-was-clean", _c_commit_was_clean, SHOULD_HOLD, "none of the four files fails on the commit, the three fail after the removal and the fourth passes in both: what the probe of the integrated head found on the four files"),
    ("a-core-file-passes", _c_core_file_passes, MUST_REFUSE, "one of the three files passes: a gate that stopped looking at the snapshots"),
    ("a-snapshot-gate-passes", _c_gate_passes, MUST_REFUSE, "one of the two snapshot gates passes"),
    ("nothing-fails", _c_nothing_fails, MUST_REFUSE, "no target and no file fails: the snapshots did not notice the removal"),
    ("a-fifth-file-fails", _c_fifth_file, MUST_REFUSE, "a gate and a test file outside the names fail, as in the thirteenth integration's first rehearsal"),
    ("a-tracked-file-is-written", _c_written, MUST_REFUSE, "`make -k validate` wrote a tracked file"),
    ("the-removal-breaks-the-fourth-file", _c_fourth_broken_by_removal, MUST_REFUSE, "the fourth file passed on the commit, the plan's derived half is the checkout's, and a test of the fourth file fails after the removal: a failure the removal caused that is not a stale snapshot"),
    ("the-plan-is-behind-and-the-fourth-fails", _c_plan_behind_and_fourth_fails, SHOULD_HOLD, "the fourth file failed on the commit for a plan behind the tree and fails the same way after: the twelfth close's situation; the removal added nothing"),
    ("the-plan-is-behind-and-the-fourth-passes", _c_plan_behind_and_fourth_passes, MUST_REFUSE, "the fourth file failed on the commit for a plan behind the tree and passes after the removal: the file stopped looking"),
    ("the-plan-is-behind-and-the-removal-adds-a-test", _c_plan_behind_and_removal_adds_a_test, MUST_REFUSE, "the fourth file failed on the commit in one test and after the removal fails in that test and in another: a new failure hidden inside a file that was already failing"),
)


def control_rows(base: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for name, edit, label, why in CONTROLS:
        obs = copy.deepcopy(base)
        edit(obs)
        readings = {rule: found["reading"] for rule, found in read(obs).items()}
        out.append({"id": name, "label": label, "why": why, "readings": readings})
    return out


def scores(controls: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    labelled = [c for c in controls if c["label"]]
    for rule in RULES:
        wrong_accept = [c["id"] for c in labelled if c["label"] == MUST_REFUSE and c["readings"][rule] == HOLDS]
        wrong_refuse = [c["id"] for c in labelled if c["label"] == SHOULD_HOLD and c["readings"][rule] == REFUSES]
        undecided = [c["id"] for c in labelled if c["readings"][rule] == UNDECIDABLE]
        out[rule] = {"controls": len(labelled), "holds_where_it_must_refuse": wrong_accept, "refuses_where_it_should_hold": wrong_refuse, "not_decidable": undecided}
    return out


# --- consequences ----------------------------------------------------------------------------------

_REHEARSE = "one full rehearsal on the commit that carries the rule, then phases 4 to 17 of docs/CLOSE-CHAIN.md"
CONSEQUENCES: dict[str, dict[str, Any]] = {
    "equality-four": {
        "changes": ["nothing"],
        "then": [
            "no rehearsal of a tree on which the fourth file passes can hold; while that is so the committed record stays the twelfth close's and the two waiver test files that read it fail",
            "docs/CLOSE-CHAIN.md orders the rehearsal (phase 4) before the plan's retake (phase 7), so the plan a rehearsal meets is an earlier one: whether the fourth file fails then is whether the wave moved anything the plan's derived half holds, which is not a property of the removal",
        ],
        "revert": "nothing to revert: it is the present state",
    },
    "equality-three": {
        "changes": ["`SNAPSHOT_TESTS` loses the fourth name and the step's sentence says three", "tests/test_waiver_rule_decision.py pins the count of names and the two rules' constants; docs/WAIVER-RULE-DECISION.* is retaken"],
        "then": [_REHEARSE, "a later wave whose plan is behind the tree when the rehearsal runs (the twelfth close's situation) cannot hold, unless the close order takes the plan before the rehearsal"],
        "revert": "restore the name and the sentence; the record taken under three names is then refused by the equality with four and is retaken",
    },
    "three-required-fourth-free": {
        "changes": ["the comparison at the rule's line becomes a floor of three and a ceiling of four; the sentence says so"],
        "then": [_REHEARSE, "the rehearsal no longer says anything about the fourth file, in either direction"],
        "revert": "restore the comparison; a record in which the fourth passed is refused again",
    },
    "subset-of-four": {
        "changes": ["the comparison of files becomes a ceiling of four"],
        "then": [_REHEARSE, "a rehearsal in which no snapshot file fails holds, so long as the three targets fail"],
        "revert": "restore the comparison",
    },
    "equality-with-baseline": {
        "changes": ["`rehearse_removal` runs the four named files in the scratch clone before the removal and records which fail", "the expected set is computed from that and the record carries it; the record gains a field, which its page and the tests of the rehearsal would have to read"],
        "then": [_REHEARSE, "each rehearsal costs one more run of four test files"],
        "revert": "restore the rule's file and its tests; the record is retaken under the restored rule, which cannot hold on a tree where the fourth file passes",
    },
    "equality-with-baseline-by-test": {
        "changes": ["as equality-with-baseline", "the record keeps failing tests by full name in both states; the pattern that reads `FAILED` lines keeps the part after `::`"],
        "then": [_REHEARSE, "a parametrised test's name is part of the record, so renaming a case moves the record"],
        "revert": "as equality-with-baseline",
    },
    "clean-baseline-then-three": {
        "changes": ["`rehearse_removal` runs the four named files in the scratch clone before the removal and refuses unless none fails; after the removal the three must fail and the fourth must pass", "the close order of docs/CLOSE-CHAIN.md moves: the push and the snapshots (its phases 6 and 7) come before the post-delete rehearsal (its phase 4), because on the commit that order rehearses today the snapshots are already behind", "`SNAPSHOT_TESTS` loses the fourth name; the record's schema gains the baseline"],
        "then": [_REHEARSE, "it is the only rule here under which a failure that was already there cannot be counted as the removal's", "the moved order is read from the table of docs/CLOSE-CHAIN.md and has not been run: whether the rehearsal's record leaves the snapshots current is not shown", "a rehearsal on a commit whose snapshots are behind is refused, whatever the removal does"],
        "revert": "restore the four files of the rule and the order; the record is retaken under the restored rule",
    },
    "equality-with-derived-half": {
        "changes": ["`rehearse_removal` stages the dataset and the model in the scratch clone after the removal and asks scripts/hf_publish.py where the plan's derived half differs", "the expected set is computed from that; the record gains a field"],
        "then": [_REHEARSE, "the prediction and the fourth file's first test call the same functions, so the rule checks that pytest reports what the script computes and not a second derivation", "a fourth file that fails for any cause other than the derived half is refused"],
        "revert": "as equality-with-baseline",
    },
    "floor-four-and-counterfactual": {
        "changes": ["the unmerged rule's four files, cut again for this line (docs/WAIVER-RULE-DECISION.md, the plan)"],
        "then": ["it cannot hold on a tree where the fourth file passes: its floor is the four"],
        "revert": "restore the four files as at the integrated head",
    },
    "floor-three-and-counterfactual": {
        "changes": ["the unmerged rule's four files, cut again, with the fourth name out of its floor"],
        "then": [_REHEARSE, "each rehearsal runs the failed files twice more and the failed gates once more", "on a tree where the plan's derived half is behind, restating the snapshots' record of the Space's statistics is not shown to cure the fourth file: no counterfactual has been observed on such a tree"],
        "revert": "restore the four files as at the integrated head",
    },
}


# --- record ----------------------------------------------------------------------------------------


def _is_after_change(root: Path) -> Callable[[str], bool | None]:
    import subprocess

    def ask(commit: str) -> bool | None:
        if subprocess.run(["git", "cat-file", "-e", f"{TEST_CHANGE}^{{commit}}"], cwd=root, capture_output=True, check=False).returncode != 0:
            return None
        return subprocess.run(["git", "merge-base", "--is-ancestor", TEST_CHANGE, commit], cwd=root, capture_output=True, check=False).returncode == 0

    return ask


def build(root: Path, is_after_change: Callable[[str], bool | None] | None = None) -> dict[str, Any]:
    rows = probe_rows(root)
    after = is_after_change or _is_after_change(root)
    for row in rows:
        row["fourth_file_is_since_3f5878d"] = _answer(after(row["commit"])) if not any(o["path"] == FOURTH for o in row["overlays"]) else "no"
    all_runs = run_rows(root, rows)
    base_run = next(r for r in runs(root) if r["id"] == CONTROL_BASE)
    base_obs = _obs(base_run, rows)
    controls = control_rows(base_obs) if base_obs["base_files"] is not None else []
    four_names = [r for r in all_runs if r["named_then"] == len(hwf.SNAPSHOT_TESTS)]
    record: dict[str, Any] = _worded({
        "schema": SCHEMA,
        "decided": False,
        # D221: the name follows the script the rehearsal runs. D211, merged beside this analysis, made the fourth file conditional on a baseline.
        "rule_in_this_checkout": {
            "name": "equality-with-baseline" if tuple(getattr(hwf, "CONDITIONAL_SNAPSHOT_TESTS", ())) == (FOURTH,) else "equality-four",
            "named_gates": GATES,
            "named_test_files": list(hwf.SNAPSHOT_TESTS),
            "fourth": FOURTH,
        },
        "evidence": [{"file": rel, "sha256": hashlib.sha256((root / rel).read_bytes()).hexdigest(), "origin": ORIGINS[rel]} for rel in EVIDENCE],
        "counts": {
            "full_rehearsals_on_file": len(all_runs),
            "run_with_four_names": len(four_names),
            "of_those_the_fourth_failed": sum(1 for r in four_names if r["fourth_failed"]),
            "of_those_the_fourth_passed": sum(1 for r in four_names if not r["fourth_failed"]),
            "probes": len(rows),
            "probes_of_a_commit_as_it_is": sum(1 for r in rows if r["kind"] == "observed"),
            "probes_of_a_constructed_tree": sum(1 for r in rows if r["kind"] == "constructed"),
            "runs_with_a_probe_of_their_commit": sum(1 for r in all_runs if r["probed"]),
        },
        "probes": rows,
        "chain": chain(rows, after),
        "rules": {name: {k: v for k, v in rule.items() if k != "fn"} for name, rule in RULES.items()},
        "runs": all_runs,
        "controls": {"edited_from": CONTROL_BASE, "cases": controls, "scores": scores(controls) if controls else {}},
        "consequences": CONSEQUENCES,
        "does_not_show": [
            "which rule is right: every label of a control is its construction's, written by the author of this module",
            "that any candidate holds on a full rehearsal: none has been run under any of them, and no rule's code is changed",
            "anything about files other than the four named: a probe runs those four and never `make validate`",
            "that a probe of a commit, taken later in another scratch clone, is what the rehearsal of that commit would have observed",
            "that the fourth file can no longer fail for the removal: only that it did not on the trees probed",
        ],
    })  # fmt: skip
    return record


def _worded(value: Any) -> Any:
    """The record holds no JSON boolean: an observation is written `yes` or `no`. The registered-
    boundary gate asks of every boolean under docs/ whether it states a verdict; none here does."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, dict):
        return {k: _worded(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_worded(v) for v in value]
    return value


def text(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=1, ensure_ascii=False) + "\n"


# --- page ------------------------------------------------------------------------------------------


def _tick(items: list[str] | None) -> str:
    return "not run" if items is None else (", ".join(f"`{i}`" for i in items) or "none")


def _short(tests: list[str] | None) -> str:
    return "not run" if tests is None else ("; ".join(f"`{t.split('::', 1)[1]}`" for t in tests) or "none")


def render(record: dict[str, Any]) -> str:  # noqa: C901, PLR0912, PLR0915 - one linear document
    o: list[str] = []
    w = o.append
    c = record["counts"]
    names = list(record["rules"])
    w("# D149's equality rule and the fourth file that passed: an analysis\n")
    w(f"<!-- Rendered by scripts/waiver_equality_rule_analysis.py from {RECORD}. Do not edit: tests/test_waiver_equality_rule_analysis.py fails if this file is not that rendering. -->\n")
    w(
        "**This page decides nothing and changes no rule.** Where it was written, the post-delete rehearsal (`make waiver-followup-rehearse`) held when the test files "
        "that fail on the tree the waiver's removal leaves are exactly the four of `SNAPSHOT_TESTS` in `scripts/history_waiver_followup.py` (D149). "
        "In this checkout that script carries the rule D211 wrote, which the table below calls `equality-with-baseline`, merged beside this analysis by the "
        "fourteenth integration (D221); the readings below are unchanged by that, and where they say \"the rule\" of the rehearsal without a name they mean D149's. "
        f"The fourth is `{record['rule_in_this_checkout']['fourth']}`. This page asks what makes that file fail, puts every full rehearsal on file under D149's "
        "rule and under each corrected rule that could be stated, and says what adopting each would change. `docs/WAIVER-RULE-DECISION.md` is the earlier "
        "package on the unmerged counterfactual rule; this page does not replace it.\n"
    )
    w("## What is on file\n")
    w(f"- Full rehearsals on file: {c['full_rehearsals_on_file']}; run with four names: {c['run_with_four_names']}, of which the fourth file failed in {c['of_those_the_fourth_failed']} and passed in {c['of_those_the_fourth_passed']}.")
    w(f"- Probes: {c['probes']} ({c['probes_of_a_commit_as_it_is']} of a commit as it is, {c['probes_of_a_constructed_tree']} of a constructed tree). Rehearsals whose commit has a probe: {c['runs_with_a_probe_of_their_commit']}.")
    w("- A probe runs the four named files, in a scratch remote and clone, on a commit as committed and on the tree the removal leaves. It is not a rehearsal.\n")

    w("## What makes the fourth file fail: the probes\n")
    w("| probe | tree | fourth file since `3f5878d` | failing files, as committed | failing files, after the removal | fourth file's failing tests, as committed | after the removal | derived half differs, as committed | after the removal |\n|---|---|---|---|---|---|---|---|---|")
    for p in record["probes"]:
        tree = f"`{p['commit'][:7]}`" + ("".join(f" with `{ov['path']}` of `{ov['from_commit'][:7]}`" for ov in p["overlays"]))
        a, b = p["as_committed"], p["after_the_removal"]
        da = "not asked" if a["derived_half_asked"] != "yes" else (_tick(a["derived_half_differs_in"]))
        db = "not asked" if b["derived_half_asked"] != "yes" else (_tick(b["derived_half_differs_in"]))
        w(f"| `{p['id']}` | {tree} | {p['fourth_file_is_since_3f5878d']} | {_tick(a['files_failed'])} | {_tick(b['files_failed'])} | {_short(a['fourth_tests_failed'])} | {_short(b['fourth_tests_failed'])} | {da} | {db} |")
    w("")
    w("Read from those rows. Each statement is computed; one that does not stand is printed as not standing.\n")
    for i, link in enumerate(record["chain"], 1):
        w(f"{i}. {link['statement']}  \n   *Stands:* **{link['stands']}**. *Read from:* {', '.join(f'`{r}`' for r in link['read_from']) or 'no probe'}.")
    w("")

    w("## The rules\n")
    w("| rule | status | what it says | what it needs beyond today's record |\n|---|---|---|---|")
    for name, rule in record["rules"].items():
        w(f"| `{name}` | {rule['status']} | {rule['says']} | {'; '.join(rule['needs']) or 'nothing'} |")
    w("")

    w("## Every full rehearsal, under every rule\n")
    w("`h` holds, `R` does not hold, `?` not decidable (the rule needs something that run did not observe and no probe of its commit supplies). A probe's observations were taken afterwards and are not the run's.\n")
    mark = {HOLDS: "h", REFUSES: "R", UNDECIDABLE: "?"}
    w("| run | said then | fourth failed | not named and failed | " + " | ".join(f"`{n}`" for n in names) + " |\n|---|---|---|---|" + "---|" * len(names))
    for r in record["runs"]:
        w(f"| `{r['id']}`{'' if r['named_then'] == 4 else ' (three names then)'} | {r['said_then']} | {r['fourth_failed']} | {_tick(r['not_named_and_failed'])} | " + " | ".join(mark[r["readings"][n]] for n in names) + " |")
    w("")

    controls = record["controls"]
    w("## Controls: one run, edited\n")
    if not controls["cases"]:
        w(f"Not built: no probe of the commit of `{controls['edited_from']}` is on file.\n")
    else:
        w(
            f"Each case is the observations of `{controls['edited_from']}` and of the probe of its commit with one edit, made by program. They are constructions: "
            "no run on file is one of them, except where a case says so. The label says whether a rehearsal ought to hold there, and it is the construction's, "
            "written by the author of this page; a reader who labels a case otherwise reads the scores otherwise.\n"
        )
        w("| case | label | " + " | ".join(f"`{n}`" for n in names) + " |\n|---|---|" + "---|" * len(names))
        for case in controls["cases"]:
            w(f"| `{case['id']}` | {case['label'] or 'none'} | " + " | ".join(mark[case["readings"][n]] for n in names) + " |")
        w("")
        for case in controls["cases"]:
            w(f"- `{case['id']}`: {case['why']}.")
        w("")
        w("| rule | holds where the label says refuse | refuses where the label says hold | not decidable |\n|---|---|---|---|")
        for name in names:
            s = controls["scores"][name]
            w(f"| `{name}` | {_tick(s['holds_where_it_must_refuse'])} | {_tick(s['refuses_where_it_should_hold'])} | {_tick(s['not_decidable'])} |")
        w("")

    w("## What adopting each rule changes\n")
    for name in names:
        k = record["consequences"][name]
        w(f"### `{name}`\n")
        w("Changes:\n")
        for item in k["changes"]:
            w(f"- {item}")
        w("\nThen:\n")
        for item in k["then"]:
            w(f"- {item}")
        w(f"\nTo go back: {k['revert']}.\n")
    w(
        "Common to every change of rule: the committed record was taken under D149's sentence, and the two waiver test files fail until a rehearsal "
        "is retaken; the rule's change is one decision entry written before that rehearsal, because an entry written after it makes its record stale (D156, D197).\n"
    )

    w("## Evidence files\n")
    w("| file | sha256 | origin |\n|---|---|---|")
    for e in record["evidence"]:
        w(f"| `{e['file']}` | `{e['sha256']}` | {e['origin']} |")
    w("")
    w("## What this does not show\n")
    for item in record["does_not_show"]:
        w(f"- {item}")
    w("")
    w("**NOT DECIDED.** Which rule the rehearsal uses is the owner's decision; no rule's code, name list or test was changed to write this page.\n")
    return "\n".join(o)


def write(root: Path) -> dict[str, Any]:
    record = build(root)
    (root / RECORD).write_text(text(record))
    (root / RENDERING).write_text(render(record))
    return record


def check(root: Path) -> list[str]:
    problems: list[str] = []
    try:
        record = build(root)
    except AnalysisError as error:
        return [str(error)]
    if not (root / RECORD).is_file() or (root / RECORD).read_text() != text(record):
        problems.append(f"{RECORD} is not what the evidence gives now; run `make waiver-equality-rule-analysis`")
    if not (root / RENDERING).is_file() or (root / RENDERING).read_text() != render(record):
        problems.append(f"{RENDERING} is not the rendering of the record")
    if record["decided"] != "no":
        problems.append("the record says a decision was made; this module makes none")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.write:
        record = write(_REPO_ROOT)
        print(f"waiver-equality-rule-analysis: wrote {RECORD} and {RENDERING}: {record['counts']['full_rehearsals_on_file']} rehearsals, {record['counts']['probes']} probes, {len(RULES)} rules; NOT DECIDED")
        return 0
    problems = check(_REPO_ROOT)
    for problem in problems:
        print(f"waiver-equality-rule-analysis: {problem}", file=sys.stderr)
    if not problems:
        print("waiver-equality-rule-analysis: the two files are what the evidence gives now; NOT DECIDED")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
