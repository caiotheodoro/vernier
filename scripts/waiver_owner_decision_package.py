"""The owner decision between D149's equality and D211's conditional-baseline rule, as a package.

The waiver rehearsal's rule was named the owner's in D157. D211 changed it on the integration's
authority, not the owner's; D212 ends NOT DECIDED; the fourteenth verifier's nonblocking item 1
carries the question. This module changes no rule and decides nothing. It deepens the owner
decision package for exactly the two options on the table:

- **affirm-d211**: the owner adopts the conditional-baseline rule the checkout already carries.
- **restore-d149**: the owner reverses D211 (and D222 with it) back to the typed equality of four.

It writes `docs/WAIVER-OWNER-D149-D211.{json,md}`:

- **runs**: every rehearsal on file, the current committed record among them, read under both
  rules. D211's rule needs a baseline; the record's own baseline step is used where a run carries
  one, a probe of the same commit supplies one where it can (labelled: a probe ran later, in
  another scratch clone, on four files only), and where neither exists the reading is not
  decidable and says so.
- **implementation_check**: the committed record and the fourteenth integration's first run read
  again by the code of `scripts/history_waiver_followup.py` itself (`rule_problems`,
  `rule_problems_in_checkout`), not by a reimplementation: what the gate in this checkout answers.
- **consequences**: for each option, what adopting it changes, stated as computed statements
  wherever the tree or the runs can answer (each prints `yes`, `no` or `not observed` and what it
  was read from), what it costs, and how it is reverted.
- **readiness**: what each option's implementation already has in this tree or in its history,
  computed from the files, and what each still lacks.

    python3 scripts/waiver_owner_decision_package.py --write | --check

Offline apart from git questions of this clone's own history, not part of `make validate`;
tests/test_waiver_owner_decision_package.py holds the two files inside `make test`. The page ends
with NOT DECIDED: the rule is the owner's.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import history_waiver_followup as hwf  # noqa: E402
import waiver_equality_rule_analysis as wera  # noqa: E402
import waiver_rule_decision as wrd  # noqa: E402

RECORD = "docs/WAIVER-OWNER-D149-D211.json"
RENDERING = "docs/WAIVER-OWNER-D149-D211.md"
SCHEMA = "vernier.waiver_owner_decision_package/1"
DIR = wrd.EVIDENCE_DIR
LIVE_RECORD = "docs/HISTORY-WAIVER-FOLLOWUP.json"
W14_RUN = f"{DIR}/w14-integration-run-1-94ca359.json"
W14_COMMITTED = f"{DIR}/w14-committed-record-b98baf3.json"
W14_PROBE = f"{DIR}/w14-narrowed-probe-25ca148.json"
W19_FAILED = wrd.W19_NEGATIVE
W21_FAILED = wrd.W21_NEGATIVE
W22_FAILED = wrd.W22_NEGATIVE
W23_FAILED = wrd.W23_NEGATIVE
EVIDENCE = (LIVE_RECORD, W14_COMMITTED, W14_RUN, W14_PROBE, W19_FAILED, W21_FAILED, W22_FAILED, W23_FAILED, wera.W12_RECORD, *wera.W13_RUNS, wrd.RECORD_HISTORY, wera.PROBES)


def live_origin(rehearsal: dict[str, Any]) -> str:
    """Provenance of the committed rehearsal record, computed from that record."""
    commit = str(rehearsal.get("head_commit") or "unrecorded")
    observed = rehearsal.get("observed_at") or "an unrecorded time"
    carried = hwf.carried_validation(rehearsal)
    if carried and not rehearsal.get("validate_ran"):
        source_commit = str(carried.get("source_head_commit") or "unrecorded")
        source_observed = carried.get("source_observed_at") or "an unrecorded time"
        return (
            f"the committed record of the waiver rehearsal: a mechanics-only retake observed at {observed} on {commit[:7]}, "
            f"carrying validation evidence observed at {source_observed} on {source_commit[:7]} without making it current"
        )
    return f"the committed record of the waiver rehearsal: observed at {observed} on {commit[:7]} and read live"


ORIGINS = {
    LIVE_RECORD: "the committed record of the waiver rehearsal, read live from this checkout; the run row below carries its rehearsed commit",
    W14_COMMITTED: "byte for byte `git show ae298e0402c44ee7416a7252ac1b7d8e779166a3:docs/HISTORY-WAIVER-FOLLOWUP.json`: the fourteenth close's rehearsal record, kept because the committed record has since been retaken",
    W14_RUN: "byte for byte the record the fourteenth integration's first rehearsal wrote and did not commit (D222 keeps it)",
    W14_PROBE: "byte for byte the narrowed probe D211's branch ran on 25ca148: two gates and four files, not a rehearsal",
    W19_FAILED: "byte for byte the wave-19 integrator checkout's uncommitted record after a completed full rehearsal that did not hold; preserved so the negative evidence cannot vanish with the dirty checkout",
    W21_FAILED: "byte for byte the uncommitted record after the completed first wave-21 integration rehearsal that did not hold; preserved beside the live committed record so negative evidence cannot vanish into a pending retake",
    W22_FAILED: "byte for byte the uncommitted record after the completed wave-22 post-delete rehearsal retake that did not hold; preserved with its rendered page and detailed validation log so the negative evidence cannot vanish or be read as success",
    W23_FAILED: "byte for byte the copied record after the completed wave-23 repaired post-delete rehearsal retake that did not hold; preserved with its rendered page and detailed validation log as the newest negative evidence, not success evidence",
    wera.W12_RECORD: wera.ORIGINS[wera.W12_RECORD],
    wera.W13_RUNS[0]: wera.ORIGINS[wera.W13_RUNS[0]],
    wera.W13_RUNS[1]: wera.ORIGINS[wera.W13_RUNS[1]],
    wrd.RECORD_HISTORY: "written by scripts/waiver_rule_decision.py harvest from git history (D187's package); ends at the twelfth wave's records and does not hold the current committed rehearsal, which is read live",
    wera.PROBES: wera.ORIGINS[wera.PROBES],
}

FOURTH = wera.FOURTH
HOLDS, REFUSES, UNDECIDABLE = wrd.HOLDS, wrd.REFUSES, wrd.UNDECIDABLE
YES, NO, NOT_OBSERVED = wrd.YES, wrd.NO, wrd.NOT_OBSERVED

# The commits a restoration of D149 reverts, named in the entries. Read from the log at build
# time; the page prints what was found and the tests pin what the entries say.
D211_CODE_COMMIT = "e15c7c9"  # the baseline rule, the narrowed probe, the scratch walk (merged under 323e824)
D222_COMMIT = "cb99daf"  # check no longer asks for a baseline on the tree the removal leaves


class PackageError(Exception):
    """Evidence that is missing or cannot be read."""


def _load(root: Path, rel: str) -> dict[str, Any]:
    path = root / rel
    if not path.is_file():
        raise PackageError(f"{rel} is missing")
    loaded: dict[str, Any] = json.loads(path.read_text())
    return loaded


# --- the two rules, as functions of a run's observations ------------------------------------------


def d149_reading(targets: list[str], files: list[str], written: list[str] | None) -> dict[str, Any]:
    """D149: what failed is exactly the typed list of four files and the three targets."""
    return wrd.equality_reading(targets, files, written)


def d211_reading(targets: list[str], files: list[str], written: list[str] | None, baseline: list[str] | None) -> dict[str, Any]:
    """D211: the three required files fail; the fourth fails if and only if it failed on the
    commit itself, which the baseline step observes. Not decidable without a baseline."""
    expected = hwf.expected_test_files(baseline)
    statements = {
        "targets_failed_equal_the_snapshot_gates_and_test": wrd._word(sorted(targets) == sorted((*hwf.SNAPSHOT_GATES, "test"))),
        "files_equal_the_three_and_what_failed_before_the_removal": wrd._word(None if expected is None else sorted(files) == sorted(expected)),
        "no_tracked_file_written": wrd._word(None if written is None else not written),
    }
    return {"statements": statements, "reading": wrd._reading(statements)}


# --- runs ------------------------------------------------------------------------------------------


def _baseline_step(rehearsal: dict[str, Any]) -> dict[str, Any] | None:
    for step in rehearsal.get("steps") or []:
        if step.get("step") == hwf.BASELINE_STEP:
            found: dict[str, Any] = step
            return found
    return None


def _carried_baseline(rehearsal: dict[str, Any]) -> list[str] | None:
    step = _baseline_step(rehearsal)
    if step is None:
        return None
    return hwf.baseline_failed_of(step.get("observed"))


def _validation_evidence(rehearsal: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """The rehearsal a validate step is evidence of. A mechanics-only committed record may carry
    such a step byte-for-byte from an earlier validation-bearing record; read the source, never
    the mechanics record, as the run the validation describes."""
    carried = hwf.carried_validation(rehearsal)
    if carried and not rehearsal.get("validate_ran"):
        source = carried.get("source_rehearsal")
        if isinstance(source, dict) and source.get("validate_ran"):
            return source, True
    return rehearsal, False


def _parse_full_run(rehearsal: dict[str, Any]) -> dict[str, Any]:
    evidence, carried_forward = _validation_evidence(rehearsal)
    # Read the validate row actually present in this record. In a composite record that row is a
    # byte-exact copy; reading it here (rather than only the embedded source) keeps hypothetical
    # copies and corrupted carries visible to the rule readers.
    step = wrd._validate_step(rehearsal)
    if step is None:
        raise PackageError("a full run holds no validate step")
    validate_index = next(i for i, candidate in enumerate(rehearsal.get("steps") or []) if candidate is step)
    failed_steps = [str(s.get("step")) for s in rehearsal.get("steps") or [] if not s.get("ok")]
    return {
        "rehearsed_commit": evidence["head_commit"],
        "said_then": HOLDS if step["ok"] else REFUSES,
        "carried_baseline": _carried_baseline(rehearsal),
        "all_ok": bool(rehearsal.get("all_ok")),
        "validation_carried_forward": "yes" if carried_forward else "no",
        "failed_steps": failed_steps,
        "failed_steps_before_validate": [str(s.get("step")) for i, s in enumerate(rehearsal.get("steps") or []) if i < validate_index and not s.get("ok")],
        **wrd._case_from_step(step),
    }


def runs(root: Path) -> list[dict[str, Any]]:
    """Every full rehearsal on file, plus the narrowed probe listed as what it is."""
    out: list[dict[str, Any]] = []
    for case in wera.runs(root):
        out.append({
            "id": case["id"],
            "what": case["what"],
            "source": case["source"],
            "rehearsed_commit": case["rehearsed_commit"],
            "said_then": case["said_then"],
            "narrowed": False,
            "carried_baseline": None,
            "targets_failed": case["targets_failed"],
            "test_files_failed": case["test_files_failed"],
            "tracked_files_written": case.get("tracked_files_written"),
            "pytest": case.get("pytest"),
        })
    for rel, ident, what in (
        (W14_COMMITTED, "committed-record-b98baf3", "the fourteenth close's rehearsal; its record is kept byte for byte here because the committed record has since been retaken"),
        (W14_RUN, "not-held-run-94ca359", "the fourteenth integration's first full rehearsal; its record was not committed (D222)"),
        (W19_FAILED, "not-held-run-9ab0a65", "the wave-19 integration's completed full rehearsal; it did not hold, so its record was not committed and is kept byte for byte here"),
        (W21_FAILED, "not-held-run-6469fa7", "the first wave-21 integration's completed full rehearsal; it did not hold, so its record was not committed and is kept byte for byte here"),
        (W22_FAILED, "not-held-run-6af3dc8", "the wave-22 post-delete rehearsal retake; it completed and did not hold, with post-delete shape failures before validation as well as validation failures, so its record was not committed and is kept byte for byte here"),
        (W23_FAILED, "not-held-run-172c797", "the wave-23 repaired post-delete rehearsal retake; it completed and did not hold, with the repaired pre-validation shape rows holding and validation failures remaining, so its record was not committed and is kept byte for byte here"),
    ):
        parsed = _parse_full_run(_load(root, rel)["removal_rehearsal"])
        out.append({"id": ident, "what": what, "source": rel, "narrowed": False, **parsed})
    live = _load(root, LIVE_RECORD)["removal_rehearsal"]
    parsed = _parse_full_run(live)
    out.append({
        "id": f"committed-record-{parsed['rehearsed_commit'][:7]}",
        "what": (
            "the validation evidence carried byte-for-byte by the committed mechanics-only record; not validation of that record's head"
            if parsed["validation_carried_forward"] == "yes"
            else "the rehearsal whose record is the committed one today"
        ),
        "source": LIVE_RECORD,
        "narrowed": False,
        **parsed,
    })
    probe_file = _load(root, W14_PROBE)
    probe = probe_file.get("removal_rehearsal", probe_file)
    step = wrd._validate_step(probe)
    if step is None:
        step = next((s for s in probe.get("steps") or [] if str(s.get("step", "")).startswith("the two snapshot gates and the four snapshot test files")), None)
    if step is not None:
        out.append({
            "id": "narrowed-probe-25ca148",
            "what": "a narrowed run: two gates and four test files only; not a rehearsal and never the record",
            "source": W14_PROBE,
            "narrowed": True,
            "rehearsed_commit": probe["head_commit"],
            "said_then": HOLDS if step["ok"] else REFUSES,
            "carried_baseline": _carried_baseline(probe),
            **wrd._case_from_step(step),
        })
    seen: set[str] = set()
    return [r for r in out if not (r["id"] in seen or seen.add(r["id"]))]  # type: ignore[func-returns-value]


def _probe_baseline(rows: list[dict[str, Any]], commit: str) -> tuple[list[str] | None, str | None]:
    """A probe of the same commit says which of the four named files failed before any removal.
    D211's baseline step asks only the conditional file, so the probe's answer is read down to
    the same question. Labelled: the probe ran later, in another scratch clone."""
    probe_row = wera._probe_of(rows, commit)
    if probe_row is None:
        return None, None
    failed = probe_row["as_committed"]["files_failed"]
    if failed is None:
        return None, probe_row["id"]
    return sorted(set(failed) & set(hwf.CONDITIONAL_SNAPSHOT_TESTS)), probe_row["id"]


def run_rows(root: Path, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for run in runs(root):
        targets, files, written = run["targets_failed"], run["test_files_failed"], run.get("tracked_files_written")
        baseline, baseline_source = run.get("carried_baseline"), None
        if baseline is not None:
            baseline_source = "carried by the run's own baseline step"
        else:
            probe_baseline, probe_id = _probe_baseline(rows, run["rehearsed_commit"])
            if probe_baseline is not None:
                baseline, baseline_source = probe_baseline, f"inferred from {probe_id}: a probe of the commit taken later, in another scratch clone, on the four files only"
        d149 = d149_reading(targets, files, written)
        d211 = d211_reading(targets, files, written, baseline)
        out.append({
            "id": run["id"], "what": run["what"], "source": run["source"], "narrowed": run["narrowed"],
            "rehearsed_commit": run["rehearsed_commit"], "said_then": run["said_then"], "pytest": run.get("pytest"),
            "all_ok": run.get("all_ok"), "validation_carried_forward": run.get("validation_carried_forward"),
            "targets_failed": targets, "test_files_failed": files,
            "failed_steps": run.get("failed_steps"),
            "failed_steps_before_validate": run.get("failed_steps_before_validate"),
            "fourth_failed": FOURTH in files,
            "not_named_and_failed": wrd.not_named(targets, files),
            "baseline": {"failed": baseline, "source": baseline_source},
            "readings": {"d149-equality": d149["reading"], "d211-conditional-baseline": d211["reading"]},
            "statements": {"d149-equality": d149["statements"], "d211-conditional-baseline": d211["statements"]},
            "the_two_rules": ("differ" if d149["reading"] != d211["reading"] else "agree") if UNDECIDABLE not in (d149["reading"], d211["reading"]) else "cannot be compared: one is not decidable",
        })
    return out


# --- what the checkout's own gate answers ------------------------------------------------------------


def implementation_check(root: Path) -> dict[str, Any]:
    """The runs read again by `scripts/history_waiver_followup.py` itself: not a reimplementation.
    `rule_problems` is what `check` asks before the removal (this checkout); the `removal_made`
    variant is what it asks on the tree the removal leaves (D222)."""
    out: dict[str, Any] = {}
    for rel, ident in ((LIVE_RECORD, "the committed record"), (W14_RUN, "the fourteenth integration's first run"), (W19_FAILED, "the wave-19 integration's completed not-held run"), (W21_FAILED, "the first wave-21 integration's completed not-held run"), (W22_FAILED, "the wave-22 completed not-held retake"), (W23_FAILED, "the wave-23 completed not-held repaired retake"), (wera.W12_RECORD, "the twelfth close's record"), (wera.W13_RUNS[1], "the thirteenth integration's second run")):
        rehearsal = _load(root, rel)["removal_rehearsal"]
        carried = hwf.carried_validation(rehearsal)
        out[ident] = {
            "file": rel,
            "validate_ran": "yes" if rehearsal.get("validate_ran") else "no",
            "carries_validation_forward": "yes" if carried else "no",
            "rule_problems_before_the_removal": hwf.rule_problems(rehearsal),
            "rule_problems_on_the_tree_the_removal_leaves": hwf.rule_problems_in_checkout(rehearsal, removal_made=True),
        }
    return out


# --- readiness, computed from the tree -------------------------------------------------------------


def readiness(root: Path) -> dict[str, Any]:
    source = (root / "scripts" / "history_waiver_followup.py").read_text()
    tests = {
        "tests/test_waiver_rule_baseline.py": (root / "tests" / "test_waiver_rule_baseline.py").is_file(),
        "tests/test_history_waiver_followup.py": (root / "tests" / "test_history_waiver_followup.py").is_file(),
        "tests/test_history_waiver_owner.py": (root / "tests" / "test_history_waiver_owner.py").is_file(),
        "tests/test_waiver_rule_decision.py": (root / "tests" / "test_waiver_rule_decision.py").is_file(),
        "tests/test_waiver_equality_rule_analysis.py": (root / "tests" / "test_waiver_equality_rule_analysis.py").is_file(),
    }

    def commit_present(prefix: str) -> bool | None:
        if not (root / ".git").exists():
            return None
        return subprocess.run(["git", "cat-file", "-e", f"{prefix}^{{commit}}"], cwd=root, capture_output=True, check=False).returncode == 0

    d211_has = {
        "the rule is implemented in scripts/history_waiver_followup.py": "CONDITIONAL_SNAPSHOT_TESTS" in source and "expected_test_files" in source,
        "the baseline step is part of the rehearsal": "BASELINE_STEP" in source,
        "check reads a committed record again by the rule and refuses one with no baseline": "NO_BASELINE_PROBLEM" in source,
        "a narrowed probe exists that is never the record": "--narrow" in source,
        "D222's variant for the tree the removal leaves is implemented": "rule_problems_in_checkout" in source,
    }
    d149_has = {
        "the typed equality of four is implemented in this checkout": "tests_failed == list(SNAPSHOT_TESTS)" in source,
        "D211's code commit is in this clone's history and reverts in one step": commit_present(D211_CODE_COMMIT),
        "D222's commit is in this clone's history and reverts in one step": commit_present(D222_COMMIT),
    }
    return {
        "affirm-d211": {"in_the_tree": d211_has, "test_files": tests},
        "restore-d149": {"in_the_tree": d149_has},
    }


# --- the consequences, as computed statements ------------------------------------------------------


def statements(rows: list[dict[str, Any]], impl: dict[str, Any], probe_rows: list[dict[str, Any]], ready: dict[str, Any]) -> list[dict[str, Any]]:
    live = next((r for r in rows if r["source"] == LIVE_RECORD), None)
    if live is None:
        raise PackageError("the committed record is not among the runs")

    def link(statement: str, stands: bool | None, read_from: str, seen: Any) -> dict[str, Any]:
        return {"statement": statement, "stands": wera._answer(stands), "read_from": read_from, "observed": seen}

    out = []
    validation_of = "the validation evidence carried by the committed record" if live.get("validation_carried_forward") == "yes" else "the committed record"
    out.append(link(
        f"Under D149's typed equality of four {validation_of} does not hold: three files failed on the tree the removal left, not four.",
        live["readings"]["d149-equality"] == REFUSES,
        f"{LIVE_RECORD}, read by wrd.equality_reading",
        {"reading": live["readings"]["d149-equality"], "files": live["test_files_failed"], "validation_carried_forward": live.get("validation_carried_forward")},
    ))
    out.append(link(
        f"Under D211's conditional-baseline rule {validation_of} does not hold: its baseline failed in no test file, but the post-removal validation failed files beyond the three required snapshot files and that baseline.",
        live["readings"]["d211-conditional-baseline"] == REFUSES,
        f"{LIVE_RECORD}, read by the rule with the record's own baseline step",
        {"reading": live["readings"]["d211-conditional-baseline"], "baseline": live["baseline"], "files": live["test_files_failed"], "validation_carried_forward": live.get("validation_carried_forward")},
    ))
    committed_impl = impl["the committed record"]
    problems = committed_impl["rule_problems_before_the_removal"]
    mechanics_only = committed_impl.get("validate_ran") == "no" and committed_impl.get("carries_validation_forward") == "yes"
    out.append(link(
        (
            "The checkout's own rule-consistency check returns no problem for the committed mechanics-only record; because `validate_ran` is no, this is the absence of a new validation claim to re-read, not validation of the current head."
            if mechanics_only
            else "The checkout's own `check` accepts the committed record on this tree: `rule_problems` returns nothing for it."
        ),
        problems == [],
        "scripts/history_waiver_followup.py rule_problems, run on the committed record",
        {"problems": problems, "validate_ran": committed_impl.get("validate_ran"), "carries_validation_forward": committed_impl.get("carries_validation_forward")},
    ))
    restorable = ready["restore-d149"]["in_the_tree"]
    both_present = (
        restorable.get("D211's code commit is in this clone's history and reverts in one step") is True
        and restorable.get("D222's commit is in this clone's history and reverts in one step") is True
        and restorable.get("the typed equality of four is implemented in this checkout") is False
    )
    out.append(link(
        "Restoring D149 is two reverts of commits this clone holds (D211's code commit and D222's), and the typed equality is not in the tree today.",
        both_present if all(v is not None for v in restorable.values()) else None,
        "git cat-file of the two commits; the source of scripts/history_waiver_followup.py",
        restorable,
    ))
    w14_close = next((r for r in rows if r["source"] == W14_COMMITTED), None)
    out.append(link(
        "If D149 is restored, the fourteenth close's own record is refused by the restored check — the close of the fourteenth head unwinds, the waiver test files fail again, and no rehearsal can hold until one ends with the fourth file failing.",
        None if w14_close is None else w14_close["readings"]["d149-equality"] == REFUSES,
        f"{W14_COMMITTED}, read by wrd.equality_reading",
        None if w14_close is None else {"reading": w14_close["readings"]["d149-equality"], "files": w14_close["test_files_failed"]},
    ))
    w14 = next((r for r in rows if r["id"] == "not-held-run-94ca359"), None)
    out.append(link(
        "The fourteenth integration's first full rehearsal does not hold under either rule, for a failure that is neither rule's: tests/test_history_waiver_followup.py failed on the tree the removal left, because the record the rehearsal started from was the twelfth close's.",
        None if w14 is None else (w14["readings"]["d149-equality"] == REFUSES and w14["readings"]["d211-conditional-baseline"] == REFUSES and "tests/test_history_waiver_followup.py" in w14["test_files_failed"]),
        f"{W14_RUN}, read under both rules",
        None if w14 is None else {"d149": w14["readings"]["d149-equality"], "d211": w14["readings"]["d211-conditional-baseline"], "files": w14["test_files_failed"]},
    ))
    late_probes = [p for p in probe_rows if p["kind"] == "observed" and p["removal_applied"] and p["fourth_file_is_since_3f5878d"] == "yes"]
    out.append(link(
        "On every probed commit that carries the fourth file as it is since 3f5878d, the removal adds no failing test to the fourth file: the tests of it that fail before the removal are the tests that fail after it.",
        all(p["as_committed"]["fourth_tests_failed"] == p["after_the_removal"]["fourth_tests_failed"] for p in late_probes) if late_probes else None,
        f"{wera.PROBES}, the chain of docs/WAIVER-EQUALITY-RULE-ANALYSIS.md",
        {p["id"]: {"before": p["as_committed"]["fourth_tests_failed"], "after": p["after_the_removal"]["fourth_tests_failed"]} for p in late_probes},
    ))
    clean_probes = [p for p in late_probes if not p["as_committed"]["fourth_tests_failed"]]
    out.append(link(
        "On the probed commits where none of the fourth file's tests fails before the removal (the thirteenth wave's rehearsals and head), none fails after it either: on such trees no rehearsal can end with the four files D149 names. On the twelfth close's commit the file failed in both states, which is the only shape in which D149 can still hold — for a failure that is not the removal's.",
        bool(clean_probes) and all(not p["after_the_removal"]["fourth_tests_failed"] for p in clean_probes) if late_probes else None,
        f"{wera.PROBES}, the same probes",
        {p["id"]: {"before": p["as_committed"]["fourth_tests_failed"], "after": p["after_the_removal"]["fourth_tests_failed"]} for p in late_probes},
    ))
    divergent = [r["id"] for r in rows if not r["narrowed"] and r["the_two_rules"] == "differ"]
    out.append(link(
        "On file there is at least one full run the two rules read differently, so the choice between them is not empty.",
        bool(divergent),
        "the readings of every full run on file",
        {"divergent": divergent},
    ))
    return out


# --- consequences and reversal, as text keyed by what is computed ----------------------------------


def options(record_rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "affirm-d211": {
            "what_it_is": "the owner writes a dated entry adopting the conditional-baseline rule D211 implemented: the three required files must fail, the fourth fails if and only if it failed on the commit itself, observed by the rehearsal's baseline step. No code changes: it is the rule the checkout already carries.",
            "exact_consequences": [
                "the fourteenth close's preserved record stays readable as holding under the adopted rule; the current committed negative rehearsal stays negative and gives no close-order admission, so a full validation retake of current content remains separate close-order work",
                "D222's disclosed one-place loosening stands with it: on the tree the removal leaves, a record taken under D149's list is not refused for having no baseline, because it cannot be rehearsed again there",
                "a failure of the conditional file that was already there before the removal is counted as expected and cannot be told from the removal's own work at file granularity: the rule reads files, not tests (the by-test variant of docs/WAIVER-EQUALITY-RULE-ANALYSIS.md is not adopted)",
                "the baseline is observed by the rehearsal itself, in its own scratch clone, on the same machine: a baseline that did not end as a pytest run ends, or that left the clone changed, gives no expectation and the step does not hold",
                "the thirteenth wave's first not-held run stays not held under it, as under D149: a gate and test files of the commit's own failed. The second reads differently: with a baseline inferred from the probe of its commit it reads holds, where D149 refused it — it was never committed, and the inference is a probe's, not what the rehearsal observed",
            ],
            "what_it_accepts_that_d149_refuses": "a rehearsal of a wave that moves nothing the publish plan's derived half holds, where the fourth file passes before and after the removal — the fourteenth wave's case, and by the probes every wave on a tree like this one",
            "what_it_refuses_that_d149_accepts": [
                "a rehearsal where the fourth file fails only after the removal without having failed before it (D149 could not tell this case either: its equality is blind to direction, but it never faces the case because it requires the failure)",
                "a rehearsal where the fourth file failed before the removal and passes after it: the file stopped looking, and D211 alone of the two refuses it",
            ],
            "reversal_path": "the owner's later entry reversing the adoption; then the reversal of D211 below. Until one is written the checkout does not move.",
        },
        "restore-d149": {
            "what_it_is": "the owner writes a dated entry reversing D211, then reverts D211's code commit and D222's commit. `SNAPSHOT_TESTS` is again compared for equality with the typed four; the baseline step, the narrowed probe and the scratch walk go.",
            "exact_consequences": [
                "the fourteenth close's preserved validation evidence — three files failing, no fourth — is refused by the restored equality: tests/test_history_waiver_followup.py and tests/test_history_waiver_owner.py fail again, the close of the fourteenth head unwinds, and the head is red as the thirteenth was; the current committed negative rehearsal is refused under either rule and supplies no close evidence in both readings",
                "no new rehearsal can hold on a tree where the fourth file passes before the removal and after it, which the probes say is every probed commit of this tree since 3f5878d: the close stays blocked until a wave moves a file the publish plan's derived half holds — a property of the wave, not of the removal, which is the impossibility D212 states",
                "D222's loosening goes with D222: nothing is loosened, and nothing can hold either",
                "the kept runs under docs/observations/waiver-rehearsal/ stay; they are observations",
            ],
            "what_it_costs": "the fourteenth close, redone from phase 4 once a rehearsal can hold; the twelfth close's record pattern, in which the fourth file's failure was a retake that was due and not the removal's, becomes the only shape of a holding rehearsal again",
            "reversal_path": "reverting the reverts restores D211 exactly as it is; the entries stay, as the record that the choice was made and unmade.",
        },
        "neither": {
            "what_it_is": "no entry is written: the rule the checkout carries stays D211's, adopted on the integration's authority and openly reversible, and the question stays on the owner's list. This is the state the fourteenth verifier's N1 describes.",
            "exact_consequences": ["as affirm-d211 in the tree, with the authority question open", "every later wave rehearses under a rule the owner has not spoken on"],
            "reversal_path": "nothing to reverse: no entry was written and the tree is as the integration left it. The question stays open until the owner writes one of the two entries above.",
        },
    }


# --- record ----------------------------------------------------------------------------------------


def build(root: Path) -> dict[str, Any]:
    rows_probes = wera.probe_rows(root)
    after = wera._is_after_change(root)
    for row in rows_probes:
        row["fourth_file_is_since_3f5878d"] = wera._answer(after(row["commit"])) if not any(o["path"] == FOURTH for o in row["overlays"]) else "no"
    rows = run_rows(root, rows_probes)
    impl = implementation_check(root)
    ready = readiness(root)
    record: dict[str, Any] = wera._worded({
        "schema": SCHEMA,
        "decided": False,
        "question": "which rule reads the waiver rehearsal: D149's typed equality of four, or D211's conditional baseline, the rule the checkout carries since the fourteenth integration changed it without the owner",
        "the_rule_in_this_checkout": {
            "name": "equality-with-baseline" if tuple(getattr(hwf, "CONDITIONAL_SNAPSHOT_TESTS", ())) == (FOURTH,) else "equality-four",
            "whose": "the owner's since D157; changed on the integration's authority in D211, openly reversible, not adjudicated",
        },
        "evidence": [
            {
                "file": rel,
                "sha256": hashlib.sha256((root / rel).read_bytes()).hexdigest(),
                "origin": live_origin(_load(root, LIVE_RECORD)["removal_rehearsal"]) if rel == LIVE_RECORD else ORIGINS[rel],
            }
            for rel in EVIDENCE
        ],
        "runs": rows,
        "counts": {
            "runs_on_file": len(rows),
            "full_rehearsals": sum(1 for r in rows if not r["narrowed"]),
            "narrowed_probes": sum(1 for r in rows if r["narrowed"]),
            "runs_carrying_a_baseline": sum(1 for r in rows if r["baseline"]["source"] == "carried by the run's own baseline step"),
            "runs_with_a_probe_inferred_baseline": sum(1 for r in rows if r["baseline"]["source"] is not None and str(r["baseline"]["source"]).startswith("inferred")),
            "runs_not_decidable_under_d211": sum(1 for r in rows if r["readings"]["d211-conditional-baseline"] == UNDECIDABLE),
            "runs_where_the_two_rules_differ": sum(1 for r in rows if r["the_two_rules"] == "differ"),
            "full_runs_holding_under_d149": sum(1 for r in rows if not r["narrowed"] and r["readings"]["d149-equality"] == HOLDS),
            "full_runs_holding_under_d211": sum(1 for r in rows if not r["narrowed"] and r["readings"]["d211-conditional-baseline"] == HOLDS),
        },
        "implementation_check": impl,
        "readiness": ready,
        "statements": statements(rows, impl, rows_probes, ready),
        "options": options(rows),
        "does_not_show": [
            "which option is right: the rule is the owner's, and this page reads runs and code, nothing else",
            "that a probe-inferred baseline is what the rehearsal of that commit would have observed: the probe ran later, in another scratch clone, on four files and no gate",
            "that a rehearsal under a restored D149 can never hold again: only that it cannot on the trees probed, and that whether the fourth file fails is a property of the wave, not of the removal",
            "anything about the floor-and-counterfactual rule of the ninth and tenth waves or the other candidates of docs/WAIVER-EQUALITY-RULE-ANALYSIS.md: they are not the question the owner is asked, and those pages carry them",
            "that the narrowed probe is a rehearsal: it runs two gates and four files and cannot see a fifth file or another gate failing",
            "that validation evidence carried forward by a mechanics-only committed record is validation of that record's head: the carried source commit and observation are named, and the full retake remains owed",
        ],
    })
    return record


# --- rendering -------------------------------------------------------------------------------------


def _bullet(lines: list[str]) -> str:
    return "\n".join(f"- {line}" for line in lines)


def render(record: dict[str, Any]) -> str:
    out: list[str] = []
    out.append("# The waiver rehearsal's rule: D149 against D211, the owner's decision as a package\n")
    out.append("<!-- Rendered by scripts/waiver_owner_decision_package.py from docs/WAIVER-OWNER-D149-D211.json. Do not edit: tests/test_waiver_owner_decision_package.py fails if this file is not that rendering. -->\n")
    out.append("**This page decides nothing.** The waiver rehearsal's rule is the owner's (D157). The fourteenth integration changed it on its own authority (D211, D222) and said so; the fourteenth verifier carried the owner question as its nonblocking item 1. This page puts the two options side by side: every run on file read under both rules, the checkout's own check run on the records, the exact consequences of each option, and what each one's implementation already is. It does not delete the waiver branch, it does not edit `scripts/history_waiver_followup.py`, and no rule is chosen anywhere in it.\n")
    out.append(f"Rule in this checkout: **{record['the_rule_in_this_checkout']['name']}** — {record['the_rule_in_this_checkout']['whose']}.\n")

    out.append("## What is on file\n")
    c = record["counts"]
    out.append(_bullet([
        f"Runs on file: {c['runs_on_file']}, of which {c['full_rehearsals']} full rehearsals and {c['narrowed_probes']} narrowed probe (not a rehearsal).",
        f"Runs carrying their own baseline step: {c['runs_carrying_a_baseline']}; runs whose baseline is inferred from a probe of the commit: {c['runs_with_a_probe_inferred_baseline']}; runs not decidable under D211 for want of any baseline: {c['runs_not_decidable_under_d211']}.",
        f"Full runs holding under D149's equality: {c['full_runs_holding_under_d149']}; under D211's conditional baseline: {c['full_runs_holding_under_d211']}.",
        f"Runs the two rules read differently: {c['runs_where_the_two_rules_differ']}.",
        "Survivorship: a rehearsal's record is committed as the record only when it holds; the ones that did not hold are kept as observations or are in docs/DECISIONS.md as prose.",
    ]))
    out.append("\n## Every run, under both rules\n")
    out.append("| run | rehearsed | said then | fourth failed | baseline | D149 equality | D211 conditional | the two |")
    out.append("|---|---|---|---|---|---|---|---|")
    for r in record["runs"]:
        baseline = r["baseline"]["failed"]
        base_words = "none observed" if baseline is None and r["baseline"]["source"] is None else ("nothing failed" if baseline == [] else ", ".join(baseline))
        if r["baseline"]["source"] and str(r["baseline"]["source"]).startswith("inferred"):
            base_words += " (probe-inferred)"
        out.append(f"| `{r['id']}` | `{r['rehearsed_commit'][:7]}` | {r['said_then']} | {r['fourth_failed']} | {base_words} | {r['readings']['d149-equality']} | {r['readings']['d211-conditional-baseline']} | {r['the_two_rules']} |")
    out.append("")
    for r in record["runs"]:
        extra = f" Not named and failed: {', '.join(r['not_named_and_failed'])}." if r["not_named_and_failed"] else ""
        if r.get("failed_steps_before_validate"):
            extra += f" Failed before the validation step: {', '.join(r['failed_steps_before_validate'])}."
        out.append(f"- `{r['id']}`: {r['what']}. Source: {r['source']}.{extra}")

    out.append("\n## The checkout's own check, run on the records\n")
    out.append("Not a reimplementation: `rule_problems` and its `removal_made` variant of `scripts/history_waiver_followup.py`, called on each record as committed. What is asked is consistency, not success: a problem is a record whose stated answer is not the one D211's rule gives on the same observations, a record with no baseline, or a record of a narrowed probe. A run that did not hold and said so is consistent and draws no problem.\n")
    for ident in sorted(record["implementation_check"]):
        found = record["implementation_check"][ident]
        before = found["rule_problems_before_the_removal"]
        after = found["rule_problems_on_the_tree_the_removal_leaves"]
        out.append(f"- **{ident}** ({found['file']}): before the removal the check answers {len(before)} problem(s){':' if before else ''}")
        out.extend(f"  - {p}" for p in before)
        out.append(f"  on the tree the removal leaves it answers {len(after)} problem(s){':' if after else ''}")
        out.extend(f"  - {p}" for p in after)

    out.append("\n## Statements this page stands on\n")
    out.append("Each computed; a statement that does not stand is printed as not standing.\n")
    for i, s in enumerate(record["statements"], 1):
        out.append(f"{i}. {s['statement']}  ")
        out.append(f"   *Read from* {s['read_from']}. *Stands:* {s['stands']}. *Observed:* `{json.dumps(s['observed'], sort_keys=True)}`")

    out.append("\n## The options\n")
    for name in ("affirm-d211", "restore-d149", "neither"):
        opt = record["options"][name]
        out.append(f"### {name}\n")
        out.append(opt["what_it_is"] + "\n")
        out.append("**Exact consequences.**")
        out.append(_bullet(opt["exact_consequences"]))
        if opt.get("what_it_accepts_that_d149_refuses"):
            out.append(f"\n**What it accepts that D149 refuses.** {opt['what_it_accepts_that_d149_refuses']}")
        if opt.get("what_it_refuses_that_d149_accepts"):
            out.append("\n**What it refuses that D149 accepts.**")
            out.append(_bullet(opt["what_it_refuses_that_d149_accepts"]))
        if opt.get("what_it_costs"):
            out.append(f"\n**What it costs.** {opt['what_it_costs']}")
        out.append(f"\n**Reversal.** {opt['reversal_path']}\n")

    out.append("## Implementation readiness\n")
    ready = record["readiness"]
    out.append("**affirm-d211** — in the tree today, each computed from the files:")
    out.append(_bullet(["{}: {}".format(k, ready["affirm-d211"]["in_the_tree"][k]) for k in sorted(ready["affirm-d211"]["in_the_tree"])]))
    out.append("\nTest files that hold it:")
    out.append(_bullet(["{}: {}".format(k, {"yes": "present", "no": "missing"}.get(ready["affirm-d211"]["test_files"][k], ready["affirm-d211"]["test_files"][k])) for k in sorted(ready["affirm-d211"]["test_files"])]))
    out.append("\n**restore-d149** — what the restoration needs, computed from the tree and the clone's history:")
    out.append(_bullet(["{}: {}".format(k, ready["restore-d149"]["in_the_tree"][k]) for k in sorted(ready["restore-d149"]["in_the_tree"])]))
    out.append("")
    out.append("Neither option needs new machinery for the decision itself: the owner's word in this repository is a dated entry in docs/DECISIONS.md. What no entry can supply is the rehearsal a restoration requires: one full run of `make waiver-followup-rehearse` on the integrated head, under whichever rule stands, holding.\n")

    out.append("## What this page does not show\n")
    out.append(_bullet(record["does_not_show"]))
    out.append("\n**NOT DECIDED.** The choice between D149's equality and D211's conditional baseline is the owner's. Nothing in this page or its record moves it; the waiver branch is not deleted and no rule is edited. This sentence is the last sentence of the page.")
    return "\n".join(out) + "\n"


def text(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


# --- io --------------------------------------------------------------------------------------------


def write(root: Path) -> None:
    record = build(root)
    (root / RECORD).write_text(text(record))
    (root / RENDERING).write_text(render(record))


def check(root: Path) -> list[str]:
    problems = []
    record = build(root)
    for rel, expected in ((RECORD, text(record)), (RENDERING, render(record))):
        path = root / rel
        if not path.is_file():
            problems.append(f"{rel} is missing")
        elif path.read_text() != expected:
            problems.append(f"{rel} is not what the evidence gives; run `make waiver-owner-d149-d211`")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    root = _REPO_ROOT
    if args.write:
        write(root)
        print(f"wrote {RECORD} and {RENDERING}; NOT DECIDED")
        return 0
    problems = check(root)
    for problem in problems:
        print(problem)
    if problems:
        return 1
    print(f"{RENDERING}: the page is what the evidence gives; NOT DECIDED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
