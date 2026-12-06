"""The records a waiver change makes stale, the order to retake them in, and a run that can be
resumed (`docs/DECISIONS.md` D138, D156, D168; `docs/WAIVER-REHEARSAL-CHAIN.md`).

An entry appended to `docs/DECISIONS.md` makes the post-delete rehearsal stale (D156), the
Space's counts stale, and through them the two dated snapshots and the paper's stamp (D125,
D111). The post-delete rehearsal and the runbook rehearsal each read the other's record
(`scripts/history_waiver_owner.py`, `retake_order`). Which of these is stale was asked by six
separate commands and the order was kept in the head of whoever ran them. This script asks all
of them, and holds the order as data:

    python3 scripts/waiver_rehearsal_chain.py status [--deep] [--json]   # offline, writes nothing
    python3 scripts/waiver_rehearsal_chain.py plan [--deep]              # offline, writes nothing
    python3 scripts/waiver_rehearsal_chain.py run [--slow] [--network] [--commit] [--only KEY]
    python3 scripts/waiver_rehearsal_chain.py narrow                     # offline, minutes, writes no tracked file

`status` exits 0 when nothing is stale, 1 when something is, 2 when no order exists. `plan`
prints what `run` would do. `run` executes the first stale step whose prerequisites are of this
checkout and then asks again; it stops, with the reason and the line that resumes it, at a step
that needs a flag it was not given, a clean work tree, or a pushed commit. What is stale is
always recomputed from the checkout, so a run that was interrupted is resumed by running it
again: a step whose record is already of this checkout is not run twice. The journal under
`.tmp/` exists for one thing the checkout cannot say: that a step is still running. `run`
never pushes, never deletes a ref and never runs `make validate`; `--slow` is what lets it start
the two rehearsals. `narrow` runs the post-delete path in a scratch remote and clone as far as
the commit and then only the waiver's own test files, to find in minutes a failure the long
rehearsal would find at its end. It is a probe, not a rehearsal: it writes no record.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import history_waiver_cleanup as hwc  # noqa: E402
import history_waiver_followup as hwf  # noqa: E402
import history_waiver_owner as hwo  # noqa: E402
import owner_decision_dossier as odd  # noqa: E402
import secret_scan  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
JOURNAL = Path(".tmp/waiver-rehearsal-chain/journal.json")
STATS = "space/public/data/stats.json"


@dataclass(frozen=True)
class Step:
    key: str
    command: str
    writes: tuple[str, ...]
    after: tuple[str, ...] = ()  # steps whose record must be of this checkout before this one runs
    slow: bool = False
    network: bool = False  # reads the remote; HEAD must be a commit the remote has
    clean: bool = False  # tests HEAD as committed, or hashes tracked files: the work tree must be clean
    what: str = ""


POST_DELETE, RUNBOOK = "post-delete-rehearsal", "runbook-rehearsal"
_FOLLOWUP = (str(hwf.REPORT_JSON), str(hwf.REPORT_MD))
# In the order they are retaken. `after` is what makes that order necessary and not a habit; a
# test holds every `after` to an earlier position.
STEPS: tuple[Step, ...] = (
    Step("space-stats", "make space-stats", (STATS,), what="the Space counts decision entries and tests (D102)"),
    Step("removal-patch", "python3 scripts/history_waiver_cleanup.py patch --write", (str(hwc.PATCH_PATH),), what="the removal edit as a patch; both rehearsals carry its digest"),
    Step("cleanup-evidence", "make waiver-cleanup-observe", (str(hwc.REPORT_JSON), str(hwc.REPORT_MD)), network=True, what="the evidence the runbook is printed from (D123)"),
    Step("followup-clone", "make waiver-followup-clone", _FOLLOWUP, what="the hand-merged Makefile, judged by rule (D138)"),
    Step("followup-github", "make waiver-followup-github", _FOLLOWUP, network=True, what="GitHub beyond the ref listing (D138); one dated reading"),
    Step(
        POST_DELETE, "make waiver-followup-rehearse", _FOLLOWUP, after=("removal-patch",), slow=True, clean=True,
        what="the removal, then `make -k validate`, in a scratch remote and clone (D138, D156)",
    ),  # fmt: skip
    Step(
        RUNBOOK, "make waiver-runbook-rehearse", (str(hwo.REPORT_JSON), str(hwo.REPORT_MD)),
        after=("removal-patch", "cleanup-evidence", "followup-clone", "followup-github", POST_DELETE), slow=True, clean=True,
        what="the runbook's lines pasted as printed; its step 1 is the preflight, which needs every record above",
    ),  # fmt: skip
    Step(
        "owner-decision-dossier", "make owner-decision-dossier", (odd.RECORD, odd.RENDERED),
        after=(POST_DELETE, RUNBOOK), clean=True,
        what="the dossier byte-hashes the rehearsal, cleanup, runbook and snapshot evidence; retaken again if the snapshots move it",
    ),  # fmt: skip
    Step("hf-plan", "make hf-plan", ("docs/HF-PUBLISH-PLAN.json", "docs/HF-PUBLISH-PLAN.md"), after=("space-stats",), network=True, clean=True, what="dated snapshot (D125); build the Space first"),
    Step("availability", "make availability", ("docs/AVAILABILITY.json", "docs/AVAILABILITY.md"), after=("space-stats", "hf-plan"), network=True, clean=True, what="dated snapshot (D125)"),
    Step(
        "hf-plan-continuity", "make hf-plan-continuity", ("docs/HF-PLAN-CONTINUITY.json", "docs/HF-PLAN-CONTINUITY.md"), after=("hf-plan",), clean=True,
        what="what the retaken plan changed, file by file, read from the commit that holds it (D190); offline",
    ),  # fmt: skip
    Step("paper-stamp", "make paper-tables", ("paper/generated/provenance.tex",), after=("availability", "hf-plan-continuity"), clean=True, what="the stamp names the content commit (D111); commit it alone, last"),
)
BY_KEY = {s.key: s for s in STEPS}
# The post-delete rehearsal runs the suite on the tree the removal leaves, and there the suite
# asks of the runbook record that it exists and holds no failed step (`hwo.retake_order`).
NEEDS_USABLE = {POST_DELETE: RUNBOOK}
# The two dated snapshots are taken on one pushed head and committed together (D125:
# `snapshot_freshness.SNAPSHOT_FILES`; `scripts/close_chain.py`, control
# `plan-committed-before-availability`). Each probe reads the remote for HEAD; a commit of the
# plan between them makes HEAD a commit no remote has, and the push that cures it is one more
# head whose hosted run is red. So for these two steps the other's uncommitted files are not
# dirt, and `--commit` holds the plan's commit until the availability snapshot is taken too.
SNAPSHOT_PAIR = ("hf-plan", "availability")
SNAPSHOT_FILES = tuple(path for key in SNAPSHOT_PAIR for path in BY_KEY[key].writes)
# Validate gates a decision entry or a merge leaves stale and one command retakes. The long
# rehearsal fails at its end on any gate but the snapshots', so `run` asks these first.
CHEAP_GATES = ("check-ci-runs-status", "check-paper-rc-status", "check-registered-boundaries", "check-evidence-archive")
NARROW_COMMAND = "python3 scripts/waiver_rehearsal_chain.py narrow"
NARROW_TESTS = ("tests/test_history_waiver_cleanup.py", "tests/test_history_waiver_followup.py", "tests/test_history_waiver_owner.py", "tests/test_waiver_rehearsal_chain.py")

# A reason that starts with this is not a stale record: the question could not be put (a module
# the checking script imports is not installed). Retaking the record would not cure it, so
# `order` holds the step as blocked and `status` exits 2.
CANNOT_ASK = "could not be asked"

Problems = dict[str, list[str]]
Runner = Callable[[Path, str, Path], int]


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _py(root: Path, *argv: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, *argv], cwd=root, capture_output=True, text=True, check=False)


def _last_line(done: subprocess.CompletedProcess[str]) -> str:
    lines = [line.strip() for line in (done.stderr + done.stdout).splitlines() if line.strip()]
    return lines[-1][:300] if lines else f"exit {done.returncode}"


_STATS_PROBE = (
    "import json, sys; sys.path.insert(0, 'scripts'); import export_space_data as e; "
    "old = e._previous_stats(); frames = json.loads((e._OUT_DIR / 'frames.json').read_text()); "
    "new = e.build_stats(frames, old); "
    "keys = sorted(k for k in set(old or {}) | set(new) if (old or {}).get(k) != new.get(k)); "
    "print(' '.join(keys)); sys.exit(1 if keys else 0)"
)


def _reason(done: subprocess.CompletedProcess[str], what: str) -> str:
    """One line for a check that did not exit 0: the record is stale, or the check never got as
    far as reading it."""
    missing = re.search(r"^(?:ModuleNotFoundError|ImportError): (.*)$", done.stderr, re.M)
    if missing:
        return f"{CANNOT_ASK}: {what} did not start in this interpreter ({missing.group(1)[:120]}); use the environment `make setup` builds"
    return f"{what} exits {done.returncode}: {_last_line(done)}"


def _ancestor(root: Path, commit: str | None) -> bool:
    return bool(commit) and hwc._exists(root, str(commit)) and hwc._run(root, "merge-base", "--is-ancestor", str(commit), "HEAD").returncode == 0


def detect(root: Path, *, deep: bool = False) -> tuple[Problems, set[str]]:  # noqa: C901, PLR0912 - one question per step
    """Why each step's record is not of this checkout, and which records are not usable at all
    (missing, or holding a failed step). Offline; writes nothing. Every comparison is the one the
    step's own `check` makes: none is restated here with a different rule."""
    waivers = secret_scan.HISTORY_WAIVERS
    problems: Problems = {s.key: [] for s in STEPS}
    unusable: set[str] = set()

    stats = _py(root, "-c", _STATS_PROBE)
    if stats.returncode != 0:
        differs = stats.stdout.strip()
        problems["space-stats"].append(f"{STATS} is not what `make space-stats` writes now (differs in: {differs})" if differs else _reason(stats, "the Space statistics probe"))
    for key, script in (("hf-plan", "hf_publish.py"), ("availability", "check_release_metadata.py")):
        args = ("--check",) if key == "hf-plan" else ()
        done = _py(root, f"scripts/{script}", *args)
        if done.returncode != 0:
            problems[key].append(_reason(done, f"`python3 scripts/{script}{''.join(' ' + a for a in args)}`"))
    continuity = _py(root, "scripts/hf_plan_continuity.py", "--check", "--fresh")
    if continuity.returncode != 0:
        problems["hf-plan-continuity"].append(_reason(continuity, "`make check-hf-plan-continuity FRESH=1`"))
    stamp = _py(root, "scripts/export_paper_tables.py", "--check-stamp")
    if stamp.returncode != 0:
        problems["paper-stamp"].append(_reason(stamp, "`make check-paper-stamp`"))

    dossier = _py(root, "scripts/owner_decision_dossier.py", "--check")
    if dossier.returncode != 0:
        problems["owner-decision-dossier"].append(_reason(dossier, "`make check-owner-decision-dossier`"))

    if not waivers:
        return problems, unusable  # the waiver is removed: the four records are what was observed before
    patch = root / hwc.PATCH_PATH
    if not patch.exists() or patch.read_text() != hwc.build_patch(root, waivers):
        problems["removal-patch"].append(f"{hwc.PATCH_PATH} is not the removal edit as it stands")

    cleanup_path = root / hwc.REPORT_JSON
    cleanup = json.loads(cleanup_path.read_text()) if cleanup_path.exists() else None
    if cleanup is None:
        problems["cleanup-evidence"].append("not recorded")
    else:
        if (root / hwc.REPORT_MD).read_text() != hwc.render(cleanup):
            problems["cleanup-evidence"].append(f"{hwc.REPORT_MD} is not the rendering of {hwc.REPORT_JSON}")
        if not _ancestor(root, cleanup.get("head_commit")):
            problems["cleanup-evidence"].append("it was observed on a commit that is not in HEAD's history")
        if deep and hwo._quiet(hwc.check, root, waivers)[0] != 0:
            problems["cleanup-evidence"].append("`make waiver-cleanup-check` does not pass")

    followup = hwf.load(root)
    holds_branch = all(hwc._exists(root, sha) for sha in waivers)
    clone, gh = followup.get("clone"), followup.get("github")
    if not clone:
        problems["followup-clone"].append("not recorded")
    else:
        if not clone["rules_at_head"]:
            problems["followup-clone"].append("a rule the branch added is not at HEAD")
        if holds_branch and hwf.clone_section(root)["makefiles"] != clone["makefiles"]:
            problems["followup-clone"].append("the committed judgement is not what this clone shows")
        if holds_branch and not _ancestor(root, clone["head_commit"]):
            problems["followup-clone"].append("it was observed on a commit that is not in HEAD's history")
    if not gh:
        problems["followup-github"].append("not recorded")
    else:
        problems["followup-github"].extend(f"{k} does not hold" for k, val in gh["verdict"].items() if not val)
        if holds_branch:
            problems["followup-github"].extend(hwf.github_clone_half_problems(root, gh))
            if not _ancestor(root, gh["head_commit"]):
                problems["followup-github"].append("it was observed on a commit that is not in HEAD's history")
    if (root / hwf.REPORT_MD).read_text() != hwf.render(followup):
        problems["followup-clone"].append(f"{hwf.REPORT_MD} is not the rendering of {hwf.REPORT_JSON}; `python3 scripts/history_waiver_followup.py render`")

    problems[POST_DELETE] = hwo.post_delete_rehearsal_problems(root)
    problems[RUNBOOK] = hwo.runbook_rehearsal_problems(root)
    for key, reasons in ((POST_DELETE, problems[POST_DELETE]), (RUNBOOK, problems[RUNBOOK])):
        if any(r == "not recorded" or r.startswith("step '") for r in reasons):
            unusable.add(key)
    return problems, unusable


def order(problems: Mapping[str, list[str]], unusable: set[str] | frozenset[str] = frozenset()) -> dict[str, Any]:
    """Pure. Which stale steps can be run, in which order, which cannot be reached, and which
    steps that are current now come after one that is about to be retaken (`recheck`).

    A stale step is ready when every step it comes `after` is of this checkout or is itself
    ordered before it. A step is blocked when a record it needs to exist does not, and that
    record's own step comes after it: that is a circle with no way in, and everything that
    comes after a blocked step is blocked with it. A step whose question could not be put
    (`CANNOT_ASK`) is blocked too: its record may be current, and no retake would say."""
    stale = [s.key for s in STEPS if problems.get(s.key)]
    blocked: dict[str, str] = {}
    for key in stale:
        unasked = [r for r in problems[key] if r.startswith(CANNOT_ASK)]
        if unasked:
            blocked[key] = unasked[0]
            continue
        needs = NEEDS_USABLE.get(key)
        if needs in unusable:
            blocked[key] = (
                f"`{BY_KEY[key].command}` runs the suite, which needs a `{needs}` record with no failed step, and "
                f"`{BY_KEY[str(needs)].command}` needs this record to be of the checkout first. Go back to a commit where "
                f"this record was current, run `{BY_KEY[str(needs)].command}` there, commit its record, and bring the later commits on top"
            )
            continue
        behind = [dep for dep in BY_KEY[key].after if dep in blocked]
        if behind:
            blocked[key] = f"comes after {', '.join(f'`{d}`' for d in behind)}, which cannot be retaken"
    ready = [key for key in stale if key not in blocked]
    moved: set[str] = set(ready)
    recheck = [s.key for s in STEPS if s.key not in stale and (moved & set(s.after)) and not moved.add(s.key)]  # type: ignore[func-returns-value]
    return {"stale": stale, "order": ready, "blocked": blocked, "recheck": recheck}


# --- the journal: only what the checkout cannot say -------------------------------------------------


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def journal_read(root: Path) -> list[dict[str, Any]]:
    path = root / JOURNAL
    events: list[dict[str, Any]] = json.loads(path.read_text()) if path.exists() else []
    return events


def journal_write(root: Path, events: list[dict[str, Any]]) -> None:
    path = root / JOURNAL
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_suffix(".tmp")
    scratch.write_text(json.dumps(events, indent=1) + "\n")
    scratch.replace(path)


def still_running(events: list[dict[str, Any]], alive: Callable[[int], bool] = _alive) -> dict[str, Any] | None:
    """The last event, if it was started and never finished and its process is still there."""
    last = events[-1] if events else None
    return last if last and last.get("exit") is None and alive(int(last["pid"])) else None


# --- run ------------------------------------------------------------------------------------------


def _porcelain(root: Path) -> list[str]:
    return sorted(line[3:] for line in hwc._git(root, "status", "--porcelain", "--untracked-files=no").splitlines())


def head_is_on_a_remote(root: Path) -> bool:
    """Offline: some remote-tracking ref of this clone contains HEAD. It says what the last
    fetch or push saw, which is what a command that reads the remote for HEAD needs."""
    return bool(hwc._git(root, "branch", "-r", "--contains", "HEAD").strip())


def _shell(root: Path, command: str, log: Path) -> int:
    with log.open("w") as out:
        return subprocess.run(["bash", "-c", command], cwd=root, stdout=out, stderr=subprocess.STDOUT, check=False).returncode


def gates_failing(root: Path, runner: Runner, logs: Path) -> list[str]:
    return [gate for gate in CHEAP_GATES if runner(root, f"make {gate}", logs / f"gate-{gate}.log") != 0]


def run(  # noqa: C901, PLR0911, PLR0912, PLR0913 - one loop, one reason per stop
    root: Path,
    *,
    slow: bool = False,
    network: bool = False,
    commit: bool = False,
    only: str | None = None,
    deep: bool = False,
    runner: Runner = _shell,
    detector: Callable[..., tuple[Problems, set[str]]] = detect,
    say: Callable[[str], None] = print,
    max_steps: int = len(STEPS),
) -> int:
    """0: nothing stale. 1: a step failed. 2: no order exists. 3: stopped at a step that needs
    something this call was not given; the message says what. 4: a step is still running."""
    resume = "python3 scripts/waiver_rehearsal_chain.py run" + (" --slow" if slow else "") + (" --network" if network else "") + (" --commit" if commit else "")
    logs = root / JOURNAL.parent
    logs.mkdir(parents=True, exist_ok=True)
    events = journal_read(root)
    running = still_running(events)
    if running:
        say(f"waiver-chain: `{running['command']}` was started at {running['started_at']} (pid {running['pid']}) and is still running; log {running['log']}. Nothing started.")
        return 4
    if events and events[-1].get("exit") is None:
        events[-1] |= {"exit": "interrupted", "finished_at": _now()}
        journal_write(root, events)
        say(f"waiver-chain: `{events[-1]['command']}` was interrupted before it finished; it wrote its record only at its end, so it is asked again below.")
    done: list[str] = []
    for _ in range(max_steps + 1):
        problems, unusable = detector(root, deep=deep)
        found = order(problems, unusable)
        todo = [k for k in found["order"] if only in (None, k)]
        if not todo:
            for key, why in found["blocked"].items():
                say(f"waiver-chain: BLOCKED `{key}`: {why}.")
            if found["blocked"]:
                return 2
            left = [k for k in found["stale"] if k != only]
            say(f"waiver-chain: {'nothing is stale' if not found['stale'] else 'done with `' + str(only) + '`; still stale: ' + ', '.join(left)}. Ran: {', '.join(done) or 'nothing'}.")
            return 0 if not found["stale"] else 3
        step = BY_KEY[todo[0]]
        if step.key in done:
            say(f"waiver-chain: `{step.command}` exited 0 and `{step.key}` is still not of this checkout: {'; '.join(problems[step.key])}. Stopping.")
            return 1
        waiting = [dep for dep in step.after if problems.get(dep)]
        carried = [p for p in _porcelain(root) if step.key in SNAPSHOT_PAIR and p in SNAPSHOT_FILES]
        dirty = [p for p in _porcelain(root) if p not in carried]
        if dirty and (step.clean or commit):
            why = "reads HEAD as committed" if step.clean else "would be committed with files it did not write"
            say(f"waiver-chain: `{step.key}` {why}, and the work tree has changes ({', '.join(dirty[:6])}). Commit them, then: {resume}")
            return 3
        if waiting:
            say(f"waiver-chain: `{step.key}` comes after {', '.join(waiting)}, not yet of this checkout. Stopping.")
            return 3
        if step.slow and not slow:
            say(f"waiver-chain: next is `{step.command}` ({step.what}); it is slow and was not started. To start it: {resume} --slow")
            return 3
        if step.network and not network:
            say(f"waiver-chain: next is `{step.command}` ({step.what}); it reads the network and was not started. To start it: {resume} --network")
            return 3
        if step.network and not head_is_on_a_remote(root):
            say(f"waiver-chain: `{step.command}` reads the remote for HEAD, and no remote-tracking ref of this clone holds HEAD. Push, then: {resume}")
            return 3
        if step.slow:
            failing = gates_failing(root, runner, logs)
            if failing:
                say(f"waiver-chain: before `{step.command}`: {', '.join(f'`make {g}`' for g in failing)} fail(s) on this tree, and the rehearsal's `make validate` would fail on the same. Not started. Logs under {JOURNAL.parent}.")
                return 1
        if step.key == POST_DELETE and runner(root, NARROW_COMMAND, logs / "gate-narrow.log") != 0:
            say(f"waiver-chain: before `{step.command}`: `{NARROW_COMMAND}` fails: a waiver test does not pass on the tree the removal leaves, and the rehearsal would report it at its end. Not started. See {JOURNAL.parent}/gate-narrow.log.")
            return 1
        log = logs / f"{len(events):03d}-{step.key}.log"
        head = hwc._git(root, "rev-parse", "HEAD").strip()
        events.append({"step": step.key, "command": step.command, "head": head, "started_at": _now(), "pid": os.getpid(), "log": str(log.relative_to(root)), "exit": None})
        journal_write(root, events)
        say(f"waiver-chain: running `{step.command}` on {head[:12]} (log {log.relative_to(root)})")
        code = runner(root, step.command, log)
        events[-1] |= {"exit": code, "finished_at": _now()}
        journal_write(root, events)
        if code != 0:
            say(f"waiver-chain: `{step.command}` exited {code}; see {log.relative_to(root)}. Its record is as it left it; nothing was committed.")
            return 1
        done.append(step.key)
        changed = _porcelain(root)
        stray = [p for p in changed if p not in step.writes and p not in carried]
        if stray:
            say(f"waiver-chain: `{step.command}` changed {', '.join(stray)}, which it is not declared to write. Nothing committed; look before going on.")
            return 1
        if step.key == SNAPSHOT_PAIR[0] and changed and detector(root, deep=deep)[0].get(SNAPSHOT_PAIR[1]):
            say(f"waiver-chain: {', '.join(changed)} left uncommitted: `{BY_KEY[SNAPSHOT_PAIR[1]].command}` is taken on this same pushed head, and the two are committed together.")
            continue
        if changed and commit:
            hwc._git(root, "add", "--", *changed)
            hwc._git(root, "commit", "-q", "-m", f"{step.key}: retaken by `{step.command}` on {head[:12]} (scripts/waiver_rehearsal_chain.py)")
            say(f"waiver-chain: committed {', '.join(changed)}.")
    return 1


# --- the narrow probe -----------------------------------------------------------------------------


def narrow(root: Path, tests: tuple[str, ...] = NARROW_TESTS) -> dict[str, Any]:
    """The post-delete path as far as the commit, in a scratch remote and clone, and then only
    `tests`. What it can find: a waiver test that fails on the tree the removal leaves, which the
    post-delete rehearsal would report after its whole `make validate`. What it cannot: any other
    gate. Deletes a branch of the scratch remote only; in `root` it writes the suite's output
    under the ignored `.tmp/` and nothing else."""
    waivers = secret_scan.HISTORY_WAIVERS
    env = hwo._scratch_env()
    with tempfile.TemporaryDirectory(prefix="vernier-waiver-narrow-") as tmp:
        bare, work = Path(tmp) / "remote.git", Path(tmp) / "work"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "scratch-unused", str(bare)], check=True, capture_output=True)
        hwc.quiet_background_maintenance(bare)
        specs: dict[str, str] = {}
        for ref in sorted(hwc._refs(root), key=lambda r: (not r.startswith("refs/remotes/"), r)):
            specs.setdefault(ref if ref.startswith("refs/tags/") else f"refs/heads/{hwc.short_ref(ref)}", ref)
        hwc._git(bare, "fetch", "-q", "--no-tags", root.resolve().as_uri(), *[f"+{src}:{dest}" for dest, src in sorted(specs.items())])
        hwc._git(bare, "fetch", "-q", "--no-tags", root.resolve().as_uri(), "+HEAD:refs/heads/under-test")
        hwc._git(bare, "symbolic-ref", "HEAD", "refs/heads/under-test")
        doomed = sorted(ref for ref, tip in hwc._refs(bare).items() if any(sha in hwc._objects(bare, tip) for sha in waivers))
        subprocess.run(["git", "clone", "-q", "--no-local", str(bare), str(work)], check=True, capture_output=True, env=env)
        hwc.quiet_background_maintenance(work)
        if not hwo._only_remote_is(work, bare):
            raise RuntimeError("the scratch clone's remote is not the scratch repository; nothing was run")
        for ref in doomed:
            hwc._git(bare, "update-ref", "-d", ref)
        subprocess.run(["git", "fetch", "-q", "--prune", "origin"], cwd=work, check=True, capture_output=True, env=env)
        removal = subprocess.run([sys.executable, "scripts/history_waiver_cleanup.py", "apply-removal"], cwd=work, capture_output=True, text=True, check=False, env=env)
        stats = subprocess.run(["make", "space-stats"], cwd=work, capture_output=True, text=True, check=False, env=env)
        subprocess.run(["git", "add", "-A"], cwd=work, check=True, capture_output=True, env=env)
        committed = subprocess.run(["git", "commit", "-q", "-m", "narrow probe: the tree the removal leaves"], cwd=work, capture_output=True, text=True, check=False, env=env)
        present = [t for t in tests if (work / t).exists()]
        # The package under test is the scratch clone's, whatever the interpreter has installed.
        suite = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *present],
            cwd=work, capture_output=True, text=True, check=False, env=env | {"PYTHONPATH": str(work / "src")},
        )  # fmt: skip
        failed = sorted(set(re.findall(r"^FAILED (tests/[\w./]+::\w+)", suite.stdout, re.M)))
        summary = re.findall(r"^=*\s*(\d+ (?:passed|failed|skipped|error)[^=\n]*?) in [\d.]+s", suite.stdout, re.M)
        log = root / JOURNAL.parent / "narrow-pytest.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(suite.stdout + suite.stderr)
    return {
        "head_commit": hwc._git(root, "rev-parse", "HEAD").strip(),
        "refs_deleted_on_the_scratch_remote": [hwc.short_ref(r) for r in doomed],
        "apply_removal_exit": removal.returncode,
        "space_stats_exit": stats.returncode,
        "commit_exit": committed.returncode,
        "tests": present,
        "pytest_exit": suite.returncode,
        "pytest": summary,
        "failed": failed,
        "log": str(JOURNAL.parent / "narrow-pytest.log"),
        "ok": removal.returncode == 0 and stats.returncode == 0 and committed.returncode == 0 and suite.returncode == 0,
    }


# --- printing -------------------------------------------------------------------------------------


def print_status(problems: Mapping[str, list[str]], found: dict[str, Any], *, deep: bool) -> None:
    for s in STEPS:
        print(f"  {s.key}: {'; '.join(problems.get(s.key, [])) or 'of this checkout'}")
    if not deep and secret_scan.HISTORY_WAIVERS:
        print("  (cleanup-evidence: rendering and commit only; --deep reruns `make waiver-cleanup-check`, minutes)")
    print("  (hf-plan, availability, paper-stamp: asked of the tree as it stands; every commit above them moves them, so ask again after each; hf-plan-continuity moves only when the plan is retaken)")


def print_plan(found: dict[str, Any]) -> None:
    for n, key in enumerate(found["order"], 1):
        s = BY_KEY[key]
        flags = ", ".join(f for f, on in (("slow", s.slow), ("network, HEAD pushed", s.network), ("clean work tree", s.clean)) if on)
        print(f"  {n}. `{s.command}`{' [' + flags + ']' if flags else ''}; then commit {', '.join(s.writes)}")
    for key, why in found["blocked"].items():
        print(f"  BLOCKED `{key}`: {why}.")
    if found["recheck"]:
        print(f"  then ask again: {', '.join(found['recheck'])} come(s) after a step above and is of this checkout only until that step is committed.")
    if not found["stale"]:
        print("waiver-chain: nothing to retake: every record is of this checkout.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("status", "plan"):
        p = sub.add_parser(name)
        p.add_argument("--deep", action="store_true", help="also rerun `make waiver-cleanup-check` (minutes)")
        p.add_argument("--json", action="store_true")
    r = sub.add_parser("run")
    r.add_argument("--slow", action="store_true", help="allow the two rehearsals to be started")
    r.add_argument("--network", action="store_true", help="allow the steps that read the remote")
    r.add_argument("--commit", action="store_true", help="commit each step's own files after it; never pushes")
    r.add_argument("--only", choices=sorted(BY_KEY), default=None)
    r.add_argument("--deep", action="store_true")
    sub.add_parser("narrow")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        if args.command == "run":
            return run(root, slow=args.slow, network=args.network, commit=args.commit, only=args.only, deep=args.deep)
        if args.command == "narrow":
            if not secret_scan.HISTORY_WAIVERS:
                print("waiver-chain: HISTORY_WAIVERS is empty; there is no removal to probe.")
                return 0
            result = narrow(root)
            print(json.dumps(result, indent=1))
            return 0 if result["ok"] else 1
        problems, unusable = detect(root, deep=args.deep)
        found = order(problems, unusable)
        if args.json:
            print(json.dumps({"problems": problems, "unusable": sorted(unusable), **found}, indent=1))
        elif args.command == "status":
            print_status(problems, found, deep=args.deep)
        if not args.json:
            print_plan(found)
        return 2 if found["blocked"] else 1 if found["stale"] else 0
    except (RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"waiver-chain: could not run: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
