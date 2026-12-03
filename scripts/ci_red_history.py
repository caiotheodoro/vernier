"""Keep the runs and commits that were not green where a later green run cannot cover them.

An integrated branch is pushed several times before its head passes. Each push is a commit
the workflow ran on, and the runs before the last are red: the tenth integration left four
(46990470155, 47001772776, 47008478802, 47010077933) under one green one. The integration
also made a commit while a gate refused it (`966395d`, `docs/DECISIONS.md` D185) and added
the line the gate wanted in the next. Both were disclosed, the runs as rows of
`docs/CI-RUNS.md` and the commit as a clause of a decision entry, and both disclosures are
easy to lose. A run record is retaken for the next branch with a bounded number of rows and a
branch pushed more often than that loses its oldest; a clause in an entry is not a list. The
wave-10 verifier's item N3 is that the history reads as a chain of green commits when it is
not one.

    python3 scripts/ci_red_history.py --update                 # add the record's red runs to the ledger, rewrite the page
    python3 scripts/ci_red_history.py --render                 # rewrite the page from the ledger
    python3 scripts/ci_red_history.py --check [--strict]       # offline gate
    python3 scripts/ci_red_history.py --reproduce COMMIT       # rerun a listed commit's gate in scratch worktrees, write what it did

`docs/CI-RED-HISTORY.json` is the ledger, in two lists.

`red_runs` is copied by `--update` from `docs/CI-RUNS.json`: every finished run under a named
branch whose conclusion is not `success`, with its jobs and the steps that failed. No row is
typed. An entry is never changed or removed; a run the record later shows under another
attempt gets the attempt added beside it.

`gate_red_commits` is entered by hand, one per commit a decision entry says was made while a
gate refused it. An entry quotes the sentence of the entry that says so, and `--check` fails
unless `docs/DECISIONS.md` holds that sentence under that decision and the sentence names the
commit. `--reproduce` checks the commit and the commit that fixed it out in two scratch
worktrees, runs the gate's command in each, and writes the two exit codes and the last lines;
an entry without that block says the claim is the entry's and was not rerun.

`docs/CI-RED-HISTORY.md` is the rendering of the ledger and of nothing else.

`--check` (in `make test` through `tests/test_ci_red_history.py`, and `make
check-ci-red-history`) holds:

- the page is the rendering of the ledger, and carries the sentences in `REQUIRED_SENTENCES`;
- every run and commit that any committed version of the ledger in this history held is still
  in it, unchanged (append-only; skipped, and said to be, without git history);
- a run in both the ledger and the run record has the same commit, and the same conclusion
  under the same attempt;
- a gate-red commit's quoted sentence is in its decision entry and names the commit; with
  history, the commit and its fix exist, the fix descends from the commit, and both are
  ancestors of the commit checked;
- with `--strict`, the run record is of this head (D195): it names a branch head that is this
  commit, or one this commit follows by commits that change nothing but the files a close or
  this script writes (`RECORD_FOLLOWERS`), with no merge between. A record of an earlier head
  lists none of the runs of the commits pushed since, so "every red run it lists is in the
  ledger" would pass at a head whose own red runs nobody copied (the eleventh integrated head
  passed it with three). Strict then fails and says how far behind the record is;
- with `--strict`, every red run the run record lists is in the ledger. Without it a red run
  not yet in the ledger is printed and passes: `make ci-record-close` commits the retaken
  record and two other files and no more (D140), so the retake cannot also carry the ledger,
  and the red run is on the page `docs/CI-RUNS.md` in the meantime. An integration runs
  `make ci-red-history` once its record is final.

Where the ledger goes in a close. A commit of the ledger is not one of the commits `make
check-ci-record-close` and `make check-privacy-receipt CLOSE=1` admit after the head GitHub
passed, so a head cannot be closed under those two and then gain the ledger's rows. The red
runs of the pushes before the last are therefore copied before the absence record is taken:
`make ci-runs-all`, `make ci-red-history`, both committed, then the close order of
`docs/PRIVACY-COMPARE.md`. If the retake `make ci-record-close` makes lists a red run the
ledger still lacks, strict fails at the closed head and says so, and the three checks cannot
all pass there; the ledger is then updated and the close order starts again.

What this is not. It is not a search: a red run that no committed run record listed is not
here, a commit that was never a pushed head has no hosted run, and only the commits an entry
names are listed. Absence from the ledger is not evidence that a commit was green. Nothing
here reads GitHub.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
LEDGER = "docs/CI-RED-HISTORY.json"
PAGE = "docs/CI-RED-HISTORY.md"
SNAPSHOT = "docs/CI-RUNS.json"
DECISIONS = "docs/DECISIONS.md"
SCHEMA = "vernier.ci_red_history.v1"
WORKFLOW = ".github/workflows/ci.yml"
LAST_LINES = 3

# What may change between the head the run record names and the commit checked, for strict to
# take the record as being of this head: the three files a close writes and the stamp, and the
# two this script writes. Anything else is a commit whose pushes have runs the record lacks.
RECORD_FOLLOWERS = ("docs/CI-RUNS.json", "docs/CI-RUNS.md", "docs/HANDOFF.md", "paper/generated/provenance.tex", LEDGER, PAGE)

NOT_LINEAR_GREEN = (
    "**The history of this repository is not a linear chain of green commits, and a green run at "
    "the head of a branch does not make it one.**"
)
NOT_A_SEARCH = "**This page is not a search, and absence from it is not evidence that a commit was green.**"
NOTHING_REMOVED = "**Nothing is removed from this page.**"
REQUIRED_SENTENCES = (NOT_LINEAR_GREEN, NOT_A_SEARCH, NOTHING_REMOVED)
NOT_RERUN = "The claim is the decision entry's; the gate was not rerun on the commit for this page."

_SHA = re.compile(r"[0-9a-f]{40}")
_DECISION = re.compile(r"D\d+")


class LedgerError(Exception):
    pass


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)


def history_available(root: Path) -> str | None:
    """None when history can be read; otherwise why not."""
    if _git(root, "rev-parse", "--verify", "-q", "HEAD").returncode != 0:
        return "no git history here"
    if _git(root, "rev-parse", "--is-shallow-repository").stdout.strip() == "true":
        return "the clone is shallow"
    return None


def empty_ledger() -> dict[str, Any]:
    return {"schema": SCHEMA, "red_runs": [], "gate_red_commits": []}


def load(root: Path) -> dict[str, Any]:
    path = root / LEDGER
    if not path.is_file():
        raise LedgerError(f"{LEDGER} is missing")
    ledger = json.loads(path.read_text())
    if not isinstance(ledger, dict) or ledger.get("schema") != SCHEMA:
        raise LedgerError(f"{LEDGER}: schema is not {SCHEMA}")
    for key in ("red_runs", "gate_red_commits"):
        if not isinstance(ledger.get(key), list):
            raise LedgerError(f"{LEDGER}: `{key}` is not a list")
    return ledger


def dump(ledger: dict[str, Any]) -> str:
    return json.dumps(ledger, indent=2, sort_keys=True) + "\n"


# --- runs ---------------------------------------------------------------------------------


def is_red(run: dict[str, Any]) -> bool:
    """A finished run that did not conclude `success`. An unfinished run is not red yet."""
    return run.get("status") == "completed" and run.get("conclusion") != "success"


def _entry(branch: str, run: dict[str, Any], observed_at: str) -> dict[str, Any]:
    jobs = None
    if run.get("jobs") is not None:
        jobs = [
            {
                "name": job["name"],
                "conclusion": job.get("conclusion"),
                "failed_steps": [step["name"] for step in job.get("steps") or [] if step.get("conclusion") == "failure"],
            }
            for job in run["jobs"]
        ]
    return {
        "run_id": int(run["id"]),
        "branch": branch,
        "head_sha": str(run["head_sha"]),
        "event": run.get("event"),
        "attempt": run.get("attempt"),
        "conclusion": run.get("conclusion"),
        "created_at": run.get("created_at"),
        "url": run.get("url"),
        "jobs": jobs,
        "recorded_from_observation_of": observed_at,
    }


def red_runs_of(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """The red runs the run record lists under its named branches, as ledger entries."""
    observed_at = str(snapshot.get("observed_at"))
    return [
        _entry(branch, run, observed_at)
        for branch, record in (snapshot.get("branches") or {}).items()
        for run in record.get("runs") or []
        if is_red(run)
    ]


def _sorted_runs(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(runs, key=lambda r: (str(r["branch"]), -int(r["run_id"])))


def update(ledger: dict[str, Any], snapshot: dict[str, Any]) -> list[int]:
    """Add the record's red runs the ledger lacks. Returns the ids added. Changes no entry,
    except to note beside it an attempt of the same run the record shows and the entry does not."""
    held = {int(r["run_id"]): r for r in ledger["red_runs"]}
    added = []
    observed_at = str(snapshot.get("observed_at"))
    for branch, record in (snapshot.get("branches") or {}).items():
        for run in record.get("runs") or []:
            have = held.get(int(run["id"]))
            if have is None:
                if is_red(run):
                    held[int(run["id"])] = _entry(branch, run, observed_at)
                    ledger["red_runs"].append(held[int(run["id"])])
                    added.append(int(run["id"]))
            elif run.get("status") == "completed" and have.get("attempt") != run.get("attempt"):
                # The run was run again. The red attempt stays; the other is written beside it, green or not.
                others = have.setdefault("other_attempts", [])
                if run.get("attempt") not in [o["attempt"] for o in others]:
                    others.append({"attempt": run.get("attempt"), "conclusion": run.get("conclusion"), "recorded_from_observation_of": observed_at})
    ledger["red_runs"] = _sorted_runs(ledger["red_runs"])
    return added


def snapshot_errors(ledger: dict[str, Any], snapshot: dict[str, Any]) -> tuple[list[str], list[str]]:
    """(contradictions between ledger and run record, red runs of the record not in the ledger)."""
    held = {int(r["run_id"]): r for r in ledger["red_runs"]}
    errors, missing = [], []
    for branch, record in (snapshot.get("branches") or {}).items():
        for run in record.get("runs") or []:
            have = held.get(int(run["id"]))
            if have is None:
                if is_red(run):
                    missing.append(f"run {run['id']} on {str(run['head_sha'])[:12]} ({branch}, {run.get('conclusion')})")
                continue
            if have["head_sha"] != run["head_sha"]:
                errors.append(f"run {run['id']}: the ledger says commit {have['head_sha'][:12]}, {SNAPSHOT} says {str(run['head_sha'])[:12]}")
            attempts = {have.get("attempt"): have.get("conclusion"), **{o["attempt"]: o["conclusion"] for o in have.get("other_attempts", [])}}
            if run.get("attempt") in attempts and run.get("status") == "completed" and attempts[run.get("attempt")] != run.get("conclusion"):
                errors.append(
                    f"run {run['id']}, attempt {run.get('attempt')}: the ledger says `{attempts[run.get('attempt')]}`, {SNAPSHOT} says `{run.get('conclusion')}`"
                )
    return errors, missing


# --- gate-red commits ----------------------------------------------------------------------


def record_coverage_errors(root: Path, snapshot: dict[str, Any], head: str | None) -> list[str]:
    """Why the run record cannot speak for the commit checked (strict only). Empty when the
    record names a branch head that is `head`, or that `head` follows by commits changing
    `RECORD_FOLLOWERS` alone with no merge. Reads git and the record; nothing else."""
    named = (snapshot.get("remote_heads") or {}).get("contained_in") or {}
    sha, branch = str(named.get("head_sha") or ""), str(named.get("branch") or "")
    again = "retake it with `make ci-runs-all`, then `make ci-red-history`"
    if not _SHA.fullmatch(sha) or not branch:
        return [f"{SNAPSHOT} names no branch head it was taken for, so it cannot be placed against this commit; {again}"]
    if head is None:
        return [f"{SNAPSHOT} is of {sha[:12]} ({branch}) and this checkout has no history to place it in"]
    if _git(root, "cat-file", "-e", f"{sha}^{{commit}}").returncode != 0:
        return [f"{SNAPSHOT} is of {sha[:12]} ({branch}), which is not a commit of this clone"]
    if _git(root, "merge-base", "--is-ancestor", sha, head).returncode != 0:
        return [f"{SNAPSHOT} is of {sha[:12]} ({branch}), which this commit does not descend from"]
    listed = [line.split() for line in _git(root, "rev-list", "--parents", f"{sha}..{head}").stdout.splitlines() if line]
    merges = [c for c, *parents in listed if len(parents) != 1]
    other: list[str] = []
    for commit, *parents in listed:
        if len(parents) != 1:
            continue
        touched = [p for p in _git(root, "diff-tree", "--no-commit-id", "--name-only", "-r", "-z", commit).stdout.split("\0") if p]
        if any(p not in RECORD_FOLLOWERS for p in touched):
            other.append(commit)
    if not merges and not other:
        return []
    return [
        f"{SNAPSHOT} is of {sha[:12]} ({branch}); {len(listed)} commit(s) lie between it and this one, {len(merges)} of them "
        f"merge(s) and {len(other)} changing files no close writes. The record lists no run of a push made since, "
        f"so strict cannot say their red runs are kept; {again}"
    ]


def decision_body(decisions: str, number: str) -> str | None:
    """The text of one decision entry, heading to the next heading."""
    match = re.search(rf"^## {re.escape(number)} — .*?(?=^## D\d+ — |\Z)", decisions, flags=re.M | re.S)
    return match.group(0) if match else None


def gate_red_errors(root: Path, ledger: dict[str, Any], *, head: str | None) -> list[str]:
    errors: list[str] = []
    decisions_path = root / DECISIONS
    decisions = decisions_path.read_text() if decisions_path.is_file() else ""
    seen: set[str] = set()
    for entry in ledger["gate_red_commits"]:
        commit = str(entry.get("commit", ""))
        where = f"{LEDGER}: gate-red commit {commit[:12] or '?'}"
        for key in ("commit", "fixed_by"):
            if not _SHA.fullmatch(str(entry.get(key, ""))):
                errors.append(f"{where}: `{key}` is not a full commit id")
        for key in ("subject", "gate", "command", "decision", "disclosure"):
            if not isinstance(entry.get(key), str) or not entry[key].strip():
                errors.append(f"{where}: `{key}` is missing")
        if commit in seen:
            errors.append(f"{where}: listed twice")
        seen.add(commit)
        number, quote = str(entry.get("decision", "")), str(entry.get("disclosure", ""))
        if not _DECISION.fullmatch(number):
            errors.append(f"{where}: `decision` is not a decision number")
            continue
        body = decision_body(decisions, number)
        if body is None:
            errors.append(f"{where}: {DECISIONS} has no entry {number}")
        elif quote and quote not in body:
            errors.append(f"{where}: {number} does not hold the sentence quoted as its disclosure")
        if quote and commit[:7] not in quote:
            errors.append(f"{where}: the quoted disclosure does not name the commit ({commit[:7]})")
        if head is None or errors:
            continue
        for key in ("commit", "fixed_by"):
            if _git(root, "cat-file", "-e", f"{entry[key]}^{{commit}}").returncode != 0:
                errors.append(f"{where}: `{key}` {entry[key][:12]} is not a commit of this history")
            elif _git(root, "merge-base", "--is-ancestor", entry[key], head).returncode != 0:
                errors.append(f"{where}: `{key}` {entry[key][:12]} is not an ancestor of {head[:12]}")
        if errors:
            continue
        if entry["commit"] == entry["fixed_by"] or _git(root, "merge-base", "--is-ancestor", entry["commit"], entry["fixed_by"]).returncode != 0:
            errors.append(f"{where}: `fixed_by` does not descend from the commit")
        subject = _git(root, "log", "-1", "--format=%s", entry["commit"]).stdout.strip()
        if subject != entry["subject"]:
            errors.append(f"{where}: its subject is {subject!r}, not the one recorded")
        reproduction = entry.get("reproduction")
        if reproduction is not None:
            if reproduction.get("command") != entry["command"]:
                errors.append(f"{where}: the reproduction ran another command than the one recorded")
            if reproduction.get("at_commit", {}).get("exit_code") in (0, None):
                errors.append(f"{where}: the reproduction does not show the gate refusing the commit")
            if reproduction.get("at_fixed_by", {}).get("exit_code") != 0:
                errors.append(f"{where}: the reproduction does not show the gate passing at `fixed_by`")
    return errors


def _run_gate(root: Path, commit: str, command: str, scratch: Path) -> dict[str, Any]:
    tree = scratch / commit[:12]
    added = _git(root, "worktree", "add", "--detach", str(tree), commit)
    if added.returncode != 0:
        raise LedgerError(f"git worktree add failed for {commit[:12]}: {added.stderr.strip()}")
    try:
        proc = subprocess.run(shlex.split(command), cwd=tree, capture_output=True, text=True, check=False)
    finally:
        _git(root, "worktree", "remove", "--force", str(tree))
    lines = [line for line in (proc.stdout + proc.stderr).splitlines() if line.strip()]
    return {"exit_code": proc.returncode, "last_lines": lines[-LAST_LINES:]}


def reproduce(root: Path, commit: str, *, now: str | None = None) -> dict[str, Any]:
    """Run a listed commit's gate at the commit and at its fix, each in a scratch worktree,
    and write what happened into the entry. Writes whatever the gate did, refusal or not."""
    ledger = load(root)
    matches = [e for e in ledger["gate_red_commits"] if str(e["commit"]).startswith(commit)]
    if len(matches) != 1:
        raise LedgerError(f"{commit}: names {len(matches)} gate-red commits of {LEDGER}")
    entry = matches[0]
    with tempfile.TemporaryDirectory(prefix="ci-red-history-") as tmp:
        scratch = Path(tmp)
        entry["reproduction"] = {
            "utc": now or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "command": entry["command"],
            "where": "a detached scratch worktree of each commit, removed afterwards",
            "at_commit": _run_gate(root, entry["commit"], entry["command"], scratch),
            "at_fixed_by": _run_gate(root, entry["fixed_by"], entry["command"], scratch),
        }
    (root / LEDGER).write_text(dump(ledger))
    (root / PAGE).write_text(render(ledger))
    result: dict[str, Any] = entry["reproduction"]
    return result


# --- append-only ---------------------------------------------------------------------------


def _identity(ledger: dict[str, Any]) -> dict[str, Any]:
    """What an entry may never lose: a run's commit, attempt and conclusion; a commit's decision."""
    runs = {f"run {r['run_id']}": (r["head_sha"], r["attempt"], r["conclusion"], r["branch"]) for r in ledger.get("red_runs", [])}
    commits = {f"commit {c['commit'][:12]}": (c["commit"], c["fixed_by"], c["decision"], c["disclosure"]) for c in ledger.get("gate_red_commits", [])}
    return {**runs, **commits}


def append_only_errors(root: Path, ledger: dict[str, Any], head: str) -> tuple[list[str], int]:
    """Every entry of every committed version of the ledger reachable from `head` is in `ledger`."""
    log = _git(root, "log", "--format=%H", head, "--", LEDGER)
    if log.returncode != 0:
        raise LedgerError(f"git log failed: {log.stderr.strip()}")
    now = _identity(ledger)
    errors: list[str] = []
    versions = log.stdout.split()
    for commit in versions:
        shown = _git(root, "show", f"{commit}:{LEDGER}")
        if shown.returncode != 0:
            continue  # the commit removed the file; the versions before it are still read
        try:
            then = _identity(json.loads(shown.stdout))
        except (ValueError, KeyError, TypeError):
            errors.append(f"{LEDGER} at {commit[:12]} cannot be read as a ledger")
            continue
        for key, value in then.items():
            if key not in now:
                errors.append(f"{key}: in {LEDGER} at {commit[:12]} and no longer in it. Nothing is removed from the ledger")
            elif now[key] != value:
                errors.append(f"{key}: {LEDGER} at {commit[:12]} said {value}, it now says {now[key]}. An entry is not changed")
    return sorted(set(errors)), len(versions)


# --- the page ------------------------------------------------------------------------------


def _jobs_cell(run: dict[str, Any]) -> str:
    if run.get("jobs") is None:
        return "jobs not read"
    parts = []
    for job in run["jobs"]:
        if job.get("conclusion") == "success":
            continue
        steps = "; ".join(job["failed_steps"])
        parts.append(f"`{job['name']}`: `{job.get('conclusion')}`" + (f" at {steps}" if steps else ""))
    return "<br>".join(parts).replace("|", "\\|") if parts else "none"


def render(ledger: dict[str, Any]) -> str:
    runs, commits = _sorted_runs(ledger["red_runs"]), ledger["gate_red_commits"]
    branches: dict[str, list[dict[str, Any]]] = {}
    for run in runs:
        branches.setdefault(run["branch"], []).append(run)
    lines = [
        "# Runs and commits that were not green",
        "",
        "<!-- GENERATED by scripts/ci_red_history.py from docs/CI-RED-HISTORY.json. Do not edit:",
        "     `make check-ci-red-history` fails if this file is not the rendering of that one. -->",
        "",
        NOT_LINEAR_GREEN,
        f"This page keeps {len(runs)} hosted run(s) of `{WORKFLOW}`, on {len(branches)} branch(es), that finished with a conclusion other than",
        f"`success`, and {len(commits)} commit(s) that a decision entry says were made while a gate refused them. Each run",
        "ran on a commit that was pushed; a checkout of an intermediate commit, a bisect or a reading of the",
        "Actions tab can land on any of them. `docs/CI-RUNS.md` is the dated record of what GitHub ran; this",
        "page is what stays when that record is retaken and stops listing a run.",
        "",
        NOT_A_SEARCH,
        "A run is copied here from `docs/CI-RUNS.json` by `make ci-red-history`, so a red run that no committed",
        "record listed is not here. A commit that was never the pushed head of a branch has no hosted run, and",
        "of those only the commits a decision entry names are listed. No commit between two pushed heads was",
        "tested for this page unless it is listed below.",
        "",
        NOTHING_REMOVED,
        "`make check-ci-red-history` fails when a run or a commit that any committed version of the ledger held",
        "is missing or changed, when a quoted disclosure is not in the decision entry it is quoted from, and",
        "when this page is not the rendering of the ledger.",
        "",
        "## Hosted runs that did not conclude `success`",
        "",
    ]
    if not runs:
        lines += ["None is recorded.", ""]
    for branch, held in branches.items():
        lines += [
            f"### `{branch}`",
            "",
            f"{len(held)} run(s). Newest first.",
            "",
            "| Run | Commit | Event | Attempt | Conclusion | Jobs that did not succeed, and the steps that failed | Created | Copied from the record observed |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for run in held:
            others = "".join(f"; attempt {o['attempt']}: `{o['conclusion']}`" for o in run.get("other_attempts", []))
            lines.append(
                f"| [{run['run_id']}]({run['url']}) | `{run['head_sha'][:12]}` | `{run['event']}` | {run['attempt']} | `{run['conclusion']}`{others} | "
                f"{_jobs_cell(run)} | {run['created_at']} | {run['recorded_from_observation_of']} |"
            )
        lines.append("")
    lines += ["## Commits made while a gate refused them", ""]
    if not commits:
        lines += ["None is recorded.", ""]
    for entry in commits:
        lines += [
            f"### `{entry['commit'][:12]}`",
            "",
            f"- Commit: `{entry['commit']}`, \"{entry['subject']}\".",
            f"- Gate: {entry['gate']} (`{entry['command']}`).",
            f"- Fixed by: `{entry['fixed_by'][:12]}`, a later commit of the same history. No commit between the two, if there is one, was run for this page.",
            f"- Disclosed in `{DECISIONS}` {entry['decision']}, in these words:",
            "",
            f"  > {entry['disclosure']}",
            "",
        ]
        reproduction = entry.get("reproduction")
        if reproduction is None:
            lines += [f"- {NOT_RERUN}", ""]
            continue
        lines += [
            f"- Rerun {reproduction['utc']} by `scripts/ci_red_history.py --reproduce`, in {reproduction['where']}:",
            "",
        ]
        for key, commit in (("at_commit", entry["commit"]), ("at_fixed_by", entry["fixed_by"])):
            lines += [f"  At `{commit[:12]}`, exit code {reproduction[key]['exit_code']}; the last lines printed:", "", "  ```"]
            lines += [f"  {line}" for line in reproduction[key]["last_lines"]]
            lines += ["  ```", ""]
    return "\n".join(lines).rstrip("\n") + "\n"


# --- the gate ------------------------------------------------------------------------------


def check(root: Path, *, strict: bool = False) -> tuple[list[str], list[str]]:
    """(errors, notes)."""
    try:
        ledger = load(root)
    except (LedgerError, ValueError) as exc:
        return [str(exc)], []
    errors: list[str] = []
    notes: list[str] = []
    ids = [r.get("run_id") for r in ledger["red_runs"]]
    if len(ids) != len(set(ids)):
        errors.append(f"{LEDGER}: a run is listed twice")
    for run in ledger["red_runs"]:
        if run.get("conclusion") == "success":
            errors.append(f"{LEDGER}: run {run.get('run_id')} concluded `success` and is not a red run")
        if not _SHA.fullmatch(str(run.get("head_sha", ""))):
            errors.append(f"{LEDGER}: run {run.get('run_id')} names no full commit id")
    if errors:
        return errors, notes
    page = root / PAGE
    try:
        expected = render(ledger)
    except (KeyError, TypeError) as exc:
        return [f"{LEDGER} cannot be rendered: {exc!r}"], notes
    if not page.is_file() or page.read_text() != expected:
        errors.append(f"{PAGE} is not the rendering of {LEDGER}: run `python3 scripts/ci_red_history.py --render`")
    errors += [f"{PAGE}: the rendering lacks the sentence {sentence!r}" for sentence in REQUIRED_SENTENCES if sentence not in expected]
    snapshot_path = root / SNAPSHOT
    if snapshot_path.is_file():
        contradictions, missing = snapshot_errors(ledger, json.loads(snapshot_path.read_text()))
        errors += contradictions
        if missing and strict:
            errors += [f"{SNAPSHOT} lists a red run the ledger does not hold: {m}. Run `make ci-red-history`" for m in missing]
        elif missing:
            notes.append(f"NOT CURRENT: {len(missing)} red run(s) of {SNAPSHOT} are not in the ledger yet ({'; '.join(missing)}). Run `make ci-red-history`")
    else:
        notes.append(f"{SNAPSHOT} is absent: the ledger was compared with no run record")
    why_not = history_available(root)
    head = None if why_not else _git(root, "rev-parse", "HEAD").stdout.strip()
    if strict and snapshot_path.is_file():
        errors += record_coverage_errors(root, json.loads(snapshot_path.read_text()), head)
    elif strict:
        errors.append(f"{SNAPSHOT} is absent: strict has no run record to hold the ledger to")
    errors += gate_red_errors(root, ledger, head=head)
    if head is None:
        notes.append(f"NOT compared with earlier versions of the ledger, and no commit looked up: {why_not}")
    else:
        lost, versions = append_only_errors(root, ledger, head)
        errors += lost
        notes.append(f"{versions} committed version(s) of the ledger read: none held an entry the ledger lacks" if not lost else f"{versions} committed version(s) read")
    notes.append(
        f"{len(ledger['red_runs'])} red run(s) on {len({r['branch'] for r in ledger['red_runs']})} branch(es) and "
        f"{len(ledger['gate_red_commits'])} gate-red commit(s) are kept, and {PAGE} says so"
    )
    return errors, notes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--update", action="store_true", help=f"add the red runs of {SNAPSHOT} to the ledger and rewrite the page")
    mode.add_argument("--render", action="store_true", help="rewrite the page from the ledger")
    mode.add_argument("--check", action="store_true", help="offline gate")
    mode.add_argument("--reproduce", metavar="COMMIT", help="rerun a listed gate-red commit's gate at the commit and at its fix, in scratch worktrees")
    parser.add_argument("--strict", action="store_true", help=f"with --check: fail when {SNAPSHOT} is not of this head, or lists a red run the ledger lacks")
    parser.add_argument("--root", type=Path, default=_ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    root: Path = args.root
    try:
        if args.check:
            errors, notes = check(root, strict=args.strict)
            for note in notes:
                print(f"check-ci-red-history: {note}")
            for error in errors:
                print(f"check-ci-red-history: {error}", file=sys.stderr)
            if errors:
                print(f"check-ci-red-history: REFUSING, {len(errors)} finding(s).", file=sys.stderr)
            return 1 if errors else 0
        if args.reproduce:
            result = reproduce(root, args.reproduce)
            print(f"ci-red-history: at the commit, exit code {result['at_commit']['exit_code']}; at its fix, {result['at_fixed_by']['exit_code']}")
            return 0
        ledger = load(root) if (root / LEDGER).is_file() else empty_ledger()
        if args.update:
            added = update(ledger, json.loads((root / SNAPSHOT).read_text()))
            (root / LEDGER).write_text(dump(ledger))
            print(f"ci-red-history: {len(added)} run(s) added, {len(ledger['red_runs'])} kept")
        (root / PAGE).write_text(render(ledger))
        return 0
    except LedgerError as exc:
        print(f"ci-red-history: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
