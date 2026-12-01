"""Offline gate over the CI reports committed under `docs/observations/ci-runs/<run id>/`.

`docs/CI-RUNS.md` says which runs GitHub has and how they concluded. It does not hold what a
run measured: the runner's CPU, the largest float difference the DINOv2 checks saw, the digest
of every artifact in the tree the run validated. Those are in the `ci-provenance` artifact a
run uploads, which GitHub deletes after its retention period. A run whose reports are cited as
evidence has them committed here, unedited, and this gate (`make check-ci-observations`, in
`make validate`; `docs/DECISIONS.md` D130) holds them to what else is committed:

1. **The run is one GitHub was seen to have.** The directory's run id is in
   `docs/CI-RUNS.json`, for the commit `provenance.json` names; every report in the directory
   names the same run and commit.
2. **The digests are the commit's.** Each artifact digest in `provenance.json` is the SHA-256
   of that path at that commit, read with `git show`. A report copied from another run, or a
   provenance file edited to match a tree it did not see, fails here. In a checkout without
   git history (an exported archive) or a shallow one, this check cannot run and says so.
3. **The tolerances come from the measurements.** `FEATURE_ABS_TOL` and `PROBA_ABS_TOL` in
   `scripts/check_dinov2_reextraction.py` must each sit between `HEADROOM_MIN` and
   `HEADROOM_MAX` times the largest difference any committed runner report shows. A
   measurement committed later that comes within `HEADROOM_MIN` of a tolerance fails this gate
   until a dated entry resets the value; a tolerance loosened without a measurement fails it
   too. `REPLAY_ABS_TOL` is D129's and is not reset here: a replay difference within
   `REPLAY_NEAR` of it, or any class change in any report, fails, which is D129's own
   condition for reopening.

It reads files and git objects. It never contacts GitHub; `scripts/observe_ci_runs.py` does.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
RUNS_DIR = "docs/observations/ci-runs"
DRIFT_DIR = "docs/observations/dinov2-reextraction"
SNAPSHOT = "docs/CI-RUNS.json"
TOLERANCE_SOURCE = "scripts/check_dinov2_reextraction.py"
PROVENANCE = "provenance.json"
REEXTRACTION = "dinov2-reextraction.json"
REPLAY = "h6-predictions-replay.json"
KNOWN_REPORTS = (PROVENANCE, REEXTRACTION, REPLAY)
# A tolerance is at least twice and at most ten times the largest difference measured on a runner.
HEADROOM_MIN = 2.0
HEADROOM_MAX = 10.0
# D129: "a difference near the bound" reopens the entry. Near is within two orders of magnitude.
REPLAY_NEAR = 1e-2


def tolerances(root: Path) -> dict[str, float]:
    """The three module-level constants, read from the source without importing torch."""
    wanted = {"FEATURE_ABS_TOL", "PROBA_ABS_TOL", "REPLAY_ABS_TOL"}
    found: dict[str, float] = {}
    for node in ast.parse((root / TOLERANCE_SOURCE).read_text()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in wanted:
                found[name] = float(ast.literal_eval(node.value))
    missing = sorted(wanted - set(found))
    if missing:
        raise ValueError(f"{TOLERANCE_SOURCE} no longer defines {', '.join(missing)} as a literal")
    return found


def observed_runs(snapshot: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """run id -> {head_sha, conclusion}, from every place the snapshot lists a run."""
    runs: dict[str, dict[str, Any]] = {}
    for record in snapshot.get("branches", {}).values():
        for run in record.get("runs") or []:
            runs[str(run["id"])] = {"head_sha": run.get("head_sha"), "conclusion": run.get("conclusion")}
    for head in snapshot.get("remote_heads", {}).get("heads", []):
        for run in head.get("runs_for_head") or []:
            runs.setdefault(str(run["id"]), {"head_sha": head.get("head_sha"), "conclusion": run.get("conclusion")})
    return runs


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)


def history_available(root: Path) -> str | None:
    """None if `git show <commit>:<path>` can be trusted here, else why not."""
    inside = _git(root, "rev-parse", "--show-toplevel")
    if inside.returncode != 0 or Path(inside.stdout.decode().strip()).resolve() != root.resolve():
        return "this checkout has no git history of its own"
    if _git(root, "rev-parse", "--is-shallow-repository").stdout.decode().strip() == "true":
        return "this clone is shallow"
    return None


def check_digests(root: Path, run_id: str, provenance: dict[str, Any]) -> tuple[list[str], str]:
    """Every artifact digest in the provenance record against the bytes at its commit."""
    commit = str(provenance.get("git", {}).get("commit"))
    if _git(root, "cat-file", "-e", f"{commit}^{{commit}}").returncode != 0:
        return [f"run {run_id}: commit {commit[:12]} is not in this clone, though the clone has full history"], "not readable"
    findings: list[str] = []
    checked = matched = 0
    for path, digest in sorted(provenance.get("artifacts", {}).items()):
        blob = _git(root, "show", f"{commit}:{path}")
        if blob.returncode != 0:
            findings.append(f"run {run_id}: {path} is in the provenance record and not in commit {commit[:12]}")
            continue
        checked += 1
        if hashlib.sha256(blob.stdout).hexdigest() == digest:
            matched += 1
        else:
            findings.append(f"run {run_id}: {path} at {commit[:12]} does not have the digest the run recorded")
    if not checked:
        findings.append(f"run {run_id}: the provenance record lists no artifact")
    return findings, f"{matched} of {len(provenance.get('artifacts', {}))} match"


def _prediction_blocks(report: dict[str, Any], key: str) -> list[tuple[str, dict[str, Any]]]:
    return sorted((report.get(key) or {}).items())


def check_run(root: Path, directory: Path, runs: dict[str, dict[str, Any]], *, with_history: bool) -> tuple[list[str], dict[str, Any]]:
    run_id = directory.name
    findings: list[str] = []
    facts: dict[str, Any] = {"run": run_id, "feature": [], "confidence": [], "replay": [], "digests_checked": None}
    unknown = sorted(p.name for p in directory.iterdir() if p.name not in KNOWN_REPORTS)
    if unknown:
        findings.append(f"run {run_id}: unexpected file(s) {', '.join(unknown)}")
    provenance_path = directory / PROVENANCE
    if not provenance_path.is_file():
        return [*findings, f"run {run_id}: no {PROVENANCE}, so nothing says which commit the reports are about"], facts
    provenance = json.loads(provenance_path.read_text())
    commit = str(provenance.get("git", {}).get("commit"))
    facts["commit"] = commit
    listed = runs.get(run_id)
    if listed is None:
        findings.append(f"run {run_id}: not in {SNAPSHOT}; observe the branch it ran on before committing its reports")
    else:
        facts["conclusion"] = listed["conclusion"]
        if listed["head_sha"] != commit:
            findings.append(f"run {run_id}: {SNAPSHOT} has it on {str(listed['head_sha'])[:12]}, its provenance record names {commit[:12]}")
    if with_history:
        digest_findings, facts["digests_checked"] = check_digests(root, run_id, provenance)
        findings += digest_findings

    for name in (REEXTRACTION, REPLAY):
        path = directory / name
        if not path.is_file():
            continue
        report = json.loads(path.read_text())
        env = report.get("environment", {})
        if str(env.get("github_run_id")) != run_id or env.get("github_sha") != commit:
            findings.append(f"run {run_id}: {name} names run {env.get('github_run_id')} at {str(env.get('github_sha'))[:12]}")
        facts.setdefault("cpu", env.get("cpu", {}).get("model_name"))
        for label, block in [*_prediction_blocks(report, "predictions_from_frozen_features"), *_prediction_blocks(report, "predictions_from_fresh_features")]:
            if block.get("n_class_changed"):
                findings.append(f"run {run_id}: {name} shows {block['n_class_changed']} predicted class(es) changed in {label}")
        for _, block in _prediction_blocks(report, "predictions_from_frozen_features"):
            facts["replay"].append(float(block["max_abs_confidence_diff"]))
        if name == REEXTRACTION:
            facts["feature"].append(float(report["features"]["max_abs_diff"]))
            for _, block in _prediction_blocks(report, "predictions_from_fresh_features"):
                facts["confidence"].append(float(block["max_abs_confidence_diff"]))
    return findings, facts


def drift_confidences(root: Path) -> list[float]:
    """D126's kept drift reports: a runner's fresh extraction against the committed confidences."""
    values: list[float] = []
    for path in sorted((root / DRIFT_DIR).glob("ci-run-*-drift.json")):
        for entry in json.loads(path.read_text()).get("files", {}).values():
            largest = entry.get("size", {}).get("largest_float_difference")
            if largest is not None:
                values.append(float(largest))
    return values


def check_headroom(name: str, tolerance: float, measured: list[float]) -> list[str]:
    if not measured:
        return [f"{name} = {tolerance:g} rests on no committed runner measurement"]
    largest = max(measured)
    if largest <= 0:
        return [f"{name}: the largest committed runner measurement is {largest:g}; a tolerance cannot be set from it"]
    ratio = tolerance / largest
    if ratio < HEADROOM_MIN:
        return [f"{name} = {tolerance:g} is {ratio:.2f}x the largest runner measurement {largest:.3e}, under {HEADROOM_MIN:g}x: reset it in a dated entry"]
    if ratio > HEADROOM_MAX:
        return [f"{name} = {tolerance:g} is {ratio:.2f}x the largest runner measurement {largest:.3e}, over {HEADROOM_MAX:g}x: it is looser than the measurements support"]
    return []


def check(root: Path) -> tuple[list[str], list[str]]:
    """(findings, lines to print)."""
    findings: list[str] = []
    notes: list[str] = []
    runs_dir = root / RUNS_DIR
    directories = sorted(p for p in runs_dir.iterdir() if p.is_dir()) if runs_dir.is_dir() else []
    if not directories:
        return [f"{RUNS_DIR}/ holds no run: the tolerances would rest on nothing committed"], notes
    snapshot_path = root / SNAPSHOT
    runs = observed_runs(json.loads(snapshot_path.read_text())) if snapshot_path.is_file() else {}
    why_not = history_available(root)
    if why_not:
        notes.append(f"artifact digests NOT checked against their commits: {why_not}")
    feature: list[float] = []
    confidence: list[float] = drift_confidences(root)
    replay: list[float] = []
    for directory in directories:
        run_findings, facts = check_run(root, directory, runs, with_history=why_not is None)
        findings += run_findings
        feature += facts["feature"]
        confidence += facts["confidence"]
        replay += facts["replay"]
        digests = facts["digests_checked"] or "not checked"
        notes.append(
            f"run {facts['run']} on {str(facts.get('commit'))[:12]}: recorded conclusion {facts.get('conclusion')}; "
            f"runner CPU {facts.get('cpu')}; artifact digests {digests}"
        )
    tol = tolerances(root)
    findings += check_headroom("FEATURE_ABS_TOL", tol["FEATURE_ABS_TOL"], feature)
    findings += check_headroom("PROBA_ABS_TOL", tol["PROBA_ABS_TOL"], confidence)
    if replay and max(replay) > tol["REPLAY_ABS_TOL"] * REPLAY_NEAR:
        findings.append(
            f"a committed replay report shows {max(replay):.3e}, within {REPLAY_NEAR:g} of REPLAY_ABS_TOL = {tol['REPLAY_ABS_TOL']:g}: D129 is to be reopened, not the bound raised"
        )
    for name, measured in (("FEATURE_ABS_TOL", feature), ("PROBA_ABS_TOL", confidence), ("REPLAY_ABS_TOL", replay)):
        if measured and max(measured) > 0:
            notes.append(f"{name} = {tol[name]:g}; largest committed runner measurement {max(measured):.3e} ({len(measured)} value(s)); ratio {tol[name] / max(measured):.3g}")
    return findings, notes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    args = parser.parse_args(argv)
    findings, notes = check(args.root.resolve())
    for note in notes:
        print(f"check-ci-observations: {note}")
    if findings:
        for finding in findings:
            print(f"check-ci-observations: {finding}", file=sys.stderr)
        print(f"check-ci-observations: REFUSING, {len(findings)} finding(s).", file=sys.stderr)
        return 1
    print(f"check-ci-observations: the committed CI reports agree with {SNAPSHOT}, with their commits and with the tolerances set from them.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
