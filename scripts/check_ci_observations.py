"""Offline gate over the CI reports committed under `docs/observations/ci-runs/<run id>/`.

`docs/CI-RUNS.md` says which runs GitHub has and how they concluded. It does not hold what a
run measured: the runner's CPU, the largest float difference the DINOv2 checks saw, the digest
of every artifact in the tree the run validated. Those are in the `ci-provenance` artifact a
run uploads, which GitHub deletes after its retention period. A run whose reports are cited as
evidence has them committed here, unedited, and this gate (`make check-ci-observations`, in
`make validate`; `docs/DECISIONS.md` D131) holds them to what else is committed:

1. **The run is one GitHub was seen to have.** The directory's run id is in
   `docs/CI-RUNS.json`, for the commit `provenance.json` names; every report in the directory
   names the same run and commit.
2. **The digests are the commit's.** Each artifact digest in `provenance.json` is the SHA-256
   of that path at that commit, read with `git show`. A report copied from another run, or a
   provenance file edited to match a tree it did not see, fails here. In a checkout without
   git history (an exported archive) or a shallow one, this check cannot run and says so.
3. **The tolerances come from the measurements.** `FEATURE_ABS_TOL` and `PROBA_ABS_TOL` in
   `scripts/check_dinov2_reextraction.py` must each sit between `HEADROOM_MIN` and
   `HEADROOM_MAX` times the largest difference any committed observation shows, and
   `REPLAY_ABS_TOL` (D129's, not reset here) between the replay differences and the backbone
   drifts. The rule, its factors and the list of observations are
   `scripts/dinov2_observations.py`'s and are written nowhere else (D141):
   `tests/test_dinov2_tolerances.py` calls the same functions. A measurement committed later
   that comes within `HEADROOM_MIN` of a tolerance fails this gate until a dated entry resets
   the value; a tolerance loosened without a measurement fails it too; a replay difference
   near D129's bound, or any class change in any report, fails, which is D129's own condition
   for reopening.
4. **An observation is committed once.** No two files with content under `docs/observations/`
   have the same bytes (zero-byte captures carry no bytes to duplicate and are out of the
   comparison, D324), and a run's uploaded report is not filed under
   `docs/observations/dinov2-reextraction/`, where no provenance record ties it to a commit.
5. **A committed log excerpt is of a run the record lists** (D153). Each directory under
   `docs/observations/ci-logs/<run id>/` holds `excerpt.json` and the file it names. The run id
   is the directory's and is in `docs/CI-RUNS.json` for the commit the record names, and the
   excerpt's bytes have the SHA-256 the record gives. It does not show that the lines are
   GitHub's: the full log is not committed, and its digest in the record is what the download
   had, which nothing offline can recompute.

6. **A report the rule refuses is held, not hidden** (D164). A run's reports with which rule 3
   answers "the rule itself is to be reopened in a dated entry" may be committed under
   `docs/observations/ci-runs-held/<run id>/` until that entry exists. Rule 3 does not read
   that directory and is unchanged. A held run is held to rules 1 and 2 like any other; with
   the held reports counted, rule 3 must raise the reopening finding and no other (a tolerance
   outside its band with them counted is refused here); if rule 3 no longer refuses them they
   are refused where they are, until filed under `ci-runs/`; and `held.json` beside them must
   be what `--write-held-record` computes. `--admit-held` applies rule 3 to everything
   committed, and exits 1 for as long as a report is held. The gate's last line says so on
   every run.

It reads files and git objects. It never contacts GitHub; `scripts/observe_ci_runs.py` does.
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

import dinov2_observations as obs  # noqa: E402

# The gate's callers name these here; each is the shared module's, not a second definition.
RUNS_DIR = obs.RUNS_DIR
DRIFT_DIR = obs.DRIFT_DIR
TOLERANCE_SOURCE = obs.TOLERANCE_SOURCE
REEXTRACTION = obs.REEXTRACTION
REPLAY = obs.REPLAY
HEADROOM_MIN = obs.HEADROOM_MIN
HEADROOM_MAX = obs.HEADROOM_MAX
tolerances = obs.tolerances
HELD_DIR = obs.HELD_DIR
HELD_RECORD = obs.HELD_RECORD
SNAPSHOT = "docs/CI-RUNS.json"
PROVENANCE = obs.PROVENANCE
KNOWN_REPORTS = (PROVENANCE, REEXTRACTION, REPLAY)
LOGS_DIR = "docs/observations/ci-logs"
EXCERPT_RECORD = "excerpt.json"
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
    facts: dict[str, Any] = {"run": run_id, "digests_checked": None}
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
    return findings, facts


def check_log_excerpts(root: Path, runs: dict[str, dict[str, Any]]) -> tuple[list[str], list[str]]:
    """(findings, lines to print) for the job-log excerpts under `LOGS_DIR` (rule 5)."""
    findings: list[str] = []
    notes: list[str] = []
    logs_dir = root / LOGS_DIR
    for directory in sorted(p for p in logs_dir.iterdir() if p.is_dir()) if logs_dir.is_dir() else []:
        rel = f"{LOGS_DIR}/{directory.name}"
        record_path = directory / EXCERPT_RECORD
        if not record_path.is_file():
            findings.append(f"{rel}/ has no {EXCERPT_RECORD}: nothing says which run and job its lines are of")
            continue
        record = json.loads(record_path.read_text())
        excerpt = record.get("excerpt") or {}
        name = str(excerpt.get("file") or "")
        extra = sorted(p.name for p in directory.iterdir() if p.name not in (EXCERPT_RECORD, name))
        if extra:
            findings.append(f"{rel}/ holds {', '.join(extra)}, which its {EXCERPT_RECORD} does not name")
        if str(record.get("run_id")) != directory.name:
            findings.append(f"{rel}/{EXCERPT_RECORD} names run {record.get('run_id')}, not the run it is filed under")
        seen = runs.get(directory.name)
        if seen is None:
            findings.append(f"{rel}: run {directory.name} is not in {SNAPSHOT}; an excerpt of a run nobody observed is not evidence")
        elif seen.get("head_sha") != record.get("head_sha"):
            findings.append(
                f"{rel}: {SNAPSHOT} has run {directory.name} on {str(seen.get('head_sha'))[:12]}, "
                f"its {EXCERPT_RECORD} names {str(record.get('head_sha'))[:12]}"
            )
        path = directory / name
        if not name or "/" in name or not path.is_file():
            findings.append(f"{rel}/{EXCERPT_RECORD} names the file {name!r}, which is not beside it")
            continue
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != excerpt.get("sha256") or len(data) != excerpt.get("bytes"):
            findings.append(f"{rel}/{name} is not the bytes its {EXCERPT_RECORD} records: an excerpt is committed as downloaded or not at all")
        notes.append(
            f"log excerpt of run {directory.name}, job {record.get('job')}, on {str(record.get('head_sha'))[:12]}: "
            f"recorded conclusion {(seen or {}).get('conclusion')}; {len(data.splitlines())} line(s), digest as recorded"
        )
    return findings, notes


def _held_directories(root: Path) -> tuple[list[Path], list[str]]:
    """The run directories under `HELD_DIR`, and a finding for anything else filed there."""
    held_dir = root / HELD_DIR
    if not held_dir.is_dir():
        return [], []
    stray = sorted(p.name for p in held_dir.iterdir() if not p.is_dir() and p.name != HELD_RECORD)
    findings = [f"{HELD_DIR}/ holds {', '.join(stray)}: it holds run directories and {HELD_RECORD}, nothing else"] if stray else []
    return sorted(p for p in held_dir.iterdir() if p.is_dir()), findings


def check(root: Path, *, admit_held: bool = False) -> tuple[list[str], list[str]]:
    """(findings, lines to print).

    `admit_held` reads the reports under `HELD_DIR` as if they were filed under `RUNS_DIR`: the
    rule as it stands, on everything committed. It refuses for as long as anything is held."""
    findings: list[str] = []
    notes: list[str] = []
    runs_dir = root / RUNS_DIR
    directories = sorted(p for p in runs_dir.iterdir() if p.is_dir()) if runs_dir.is_dir() else []
    if not directories:
        return [f"{RUNS_DIR}/ holds no run: the tolerances would rest on nothing committed"], notes
    held_directories, held_findings = _held_directories(root)
    findings += held_findings
    snapshot_path = root / SNAPSHOT
    runs = observed_runs(json.loads(snapshot_path.read_text())) if snapshot_path.is_file() else {}
    why_not = history_available(root)
    if why_not:
        notes.append(f"artifact digests NOT checked against their commits: {why_not}")
    for directory in [*directories, *held_directories]:
        run_findings, facts = check_run(root, directory, runs, with_history=why_not is None)
        findings += run_findings
        digests = facts["digests_checked"] or "not checked"
        notes.append(
            f"{'HELD ' if directory in held_directories else ''}run {facts['run']} on {str(facts.get('commit'))[:12]}: recorded conclusion {facts.get('conclusion')}; "
            f"runner CPU {facts.get('cpu')}; artifact digests {digests}"
        )
    excerpt_findings, excerpt_notes = check_log_excerpts(root, runs)
    findings += excerpt_findings
    notes += excerpt_notes
    observed = obs.collect(root)
    if admit_held:
        observed = observed + obs.collect_held(root)
        notes.append(f"--admit-held: the reports under {HELD_DIR}/ are read as if filed under {RUNS_DIR}/")
        findings += obs.check_tolerances(root, observed)
    else:
        findings += obs.check_tolerances(root, observed)
        held_rule_findings, held_notes = obs.check_held(root, observed)
        findings += held_rule_findings
    findings += obs.duplicates(root)
    findings += obs.misfiled(root)
    notes += obs.describe(root, observed)
    if not admit_held:
        notes += held_notes
    return findings, notes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument(
        "--admit-held",
        action="store_true",
        help=f"apply the rule to the reports under {HELD_DIR}/ as well; refuses while any is held (D164)",
    )
    parser.add_argument(
        "--write-held-record",
        action="store_true",
        help=f"write {HELD_DIR}/{HELD_RECORD} from the committed reports and the rule, then check",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.write_held_record:
        if not obs.held_runs(root):
            print(f"check-ci-observations: no run is filed under {HELD_DIR}/; nothing to record", file=sys.stderr)
            return 1
        (root / HELD_DIR / HELD_RECORD).write_text(obs.render_held_record(obs.held_record(root)))
        print(f"check-ci-observations: wrote {HELD_DIR}/{HELD_RECORD}")
    findings, notes = check(root, admit_held=args.admit_held)
    for note in notes:
        print(f"check-ci-observations: {note}")
    if findings:
        for finding in findings:
            print(f"check-ci-observations: {finding}", file=sys.stderr)
        print(f"check-ci-observations: REFUSING, {len(findings)} finding(s).", file=sys.stderr)
        return 1
    print(f"check-ci-observations: the committed CI reports agree with {SNAPSHOT}, with their commits and with the tolerances set from them.")
    held = obs.held_runs(root)
    if held:
        print(
            f"check-ci-observations: NOT CLOSED: the reports of run(s) {', '.join(held)} are held under {HELD_DIR}/ because the "
            f"rule refuses them; `--admit-held` shows the refusal, {HELD_DIR}/{HELD_RECORD} records it, and the dated entry it asks for is the owner's (D164)."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
