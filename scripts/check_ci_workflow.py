"""CI-coverage gate: the workflow still runs the real validation path, on the branches that
carry results, and nothing in it can turn a failing gate into a green run.

`.github/workflows/ci.yml` is the only place the history-wide privacy and secret scans, the
base-anchored freeze gate and the slow determinism gate run. Until D110 it was triggered by
`main`, `sprint/**` and pull requests, so an integration branch (`hillclimb/**`) that never
became a pull request was validated by nobody, and one test checked that six strings appear
somewhere in the file. This reads the workflow as YAML and fails on each way coverage can be
lost without a gate being deleted:

- a trigger is dropped, or narrowed with `paths`, `paths-ignore`, `branches-ignore` or a
  `branches` filter on pull requests;
- a branch that must be validated on push no longer matches the push filter;
- a required gate step is missing, out of order, moved behind `if:`, or made non-fatal
  (`continue-on-error`, `|| true`, `set +e`);
- the token gains a permission, credentials are persisted, the clone goes shallow, an action
  is referenced by tag, a job loses its timeout, or `pull_request_target` appears.

It does not run the workflow and cannot see GitHub's own settings (required status checks,
branch protection, whether Actions is enabled): `docs/CI-COVERAGE.md` says what was observed.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
WORKFLOW = ".github/workflows/ci.yml"

# Branch names that must start a run when pushed, with no pull request open. One per family
# this repository has used (`main`, `sprint/`, `hillclimb/`), plus two reserved for the same
# purpose (`integration/`, `release/`) so that a renamed integration branch is still covered.
MUST_RUN_ON_PUSH: tuple[str, ...] = (
    "main",
    "sprint/v21-v30-refinement",
    "hillclimb/w1-integrated-vernier",
    "hillclimb/w2/vernier-ci-coverage",
    "hillclimb/w2-integrated-vernier",
    "hillclimb/w3/vernier-ci-green-close",
    "hillclimb/w3-integrated-vernier",
    "hillclimb/w4/vernier-ci-green-close",
    "hillclimb/w4-integrated-vernier",
    "integration/next",
    "release/paper-v2.1",
)
REQUIRED_EVENTS: tuple[str, ...] = ("push", "pull_request", "workflow_dispatch")
FORBIDDEN_EVENTS: tuple[str, ...] = ("pull_request_target", "workflow_run")
NARROWING_FILTERS: tuple[str, ...] = ("paths", "paths-ignore", "branches-ignore", "tags", "tags-ignore")

# job -> the commands its steps must run, in this order. A substring of the step's `run`.
REQUIRED_STEPS: dict[str, tuple[str, ...]] = {
    "history": (
        "python scripts/privacy_gate.py --require-history",
        "python scripts/secret_scan.py --history",
    ),
    "validate": (
        "pip install -e \".[dev,data,stats,probes,judges,cloud]\" -c constraints.txt",
        "python scripts/ci_freeze_base.py",
        "make validate",
        "python scripts/check_deterministic_artifacts.py --slow --require-claimed-python",
        "git diff --exit-code",
        "python scripts/ci_provenance.py",
    ),
    "space": (
        "npm ci",
        "npm run build",
        "python scripts/check_release_hygiene.py",
        "python scripts/check_space_build.py",
        # D145: the package is rebuilt, verified, dry-run and loaded on the runner's own build.
        "python scripts/hf_publish.py --rebuild-package hf/package",
        "python scripts/hf_publish.py --verify-package hf/package",
        "python scripts/hf_publish.py --dry-run-upload hf/package",
        "python scripts/hf_publish.py --load-check --verify --from-package hf/package",
    ),
}
# The freeze step resolves a base and must then use it; the manifest-only form is the fallback.
FREEZE_STEP_MUST_CONTAIN: tuple[str, ...] = (
    'check_frozen.py --base "$base"',
    "python scripts/check_frozen.py",
    # D121: registered result records are held against the same base as the frozen inputs.
    'check_registered_boundaries.py --base "$base"',
    "python scripts/check_registered_boundaries.py",
)
# Steps that may carry `if:`, and the only values allowed: they run on failure too, never less.
ALWAYS_STEPS: tuple[str, ...] = (
    "python scripts/ci_provenance.py", "actions/upload-artifact", "python scripts/secret_scan.py --history",
)
ALWAYS_CONDITIONS: tuple[str, ...] = ("always()", "${{ always() }}", "!cancelled()", "${{ !cancelled() }}")
FULL_HISTORY_JOBS: tuple[str, ...] = ("history", "validate")
_NON_FATAL = re.compile(r"\|\|\s*(true|:|exit 0|echo)\b|\bset \+e\b|\bset \+o errexit\b")
_PINNED = re.compile(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}")


def branch_filter_regex(pattern: str) -> re.Pattern[str]:
    """GitHub's branch filter, for the subset this gate can verify: literals, `*` and `**`.

    `*` matches within a path segment and `**` across segments. Anything else GitHub gives a
    meaning to (`?`, `+`, `[`, `]`, a leading `!`) raises: a filter this function cannot read
    is reported, not assumed to match.
    """
    if not pattern or pattern.startswith("!") or any(c in pattern for c in "?+[]"):
        raise ValueError(f"branch filter {pattern!r} uses syntax this gate does not verify")
    out = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out))


def push_matches(branch: str, patterns: list[str] | None) -> bool:
    """True if a push to `branch` starts the workflow. No `branches` filter means every branch."""
    if patterns is None:
        return True
    return any(branch_filter_regex(p).fullmatch(branch) for p in patterns)


def _events(doc: dict[Any, Any]) -> dict[str, Any] | None:
    # YAML 1.1 reads the bare key `on` as the boolean true.
    raw = doc.get("on", doc.get(True))
    if isinstance(raw, str):
        return {raw: None}
    if isinstance(raw, list):
        return {str(e): None for e in raw}
    if isinstance(raw, dict):
        return {str(k): v for k, v in raw.items()}
    return None


def _steps(job: Any) -> list[dict[str, Any]]:
    steps = job.get("steps") if isinstance(job, dict) else None
    return [s for s in steps if isinstance(s, dict)] if isinstance(steps, list) else []


def check_triggers(doc: dict[Any, Any]) -> list[str]:
    events = _events(doc)
    if events is None:
        return ["`on:` is missing or unreadable: the workflow has no triggers"]
    findings = []
    for name in REQUIRED_EVENTS:
        if name not in events:
            findings.append(f"trigger `{name}` is gone")
    for name in FORBIDDEN_EVENTS:
        if name in events:
            findings.append(f"trigger `{name}` runs with the base repository's token on code it did not review")
    for name in ("push", "pull_request"):
        config = events.get(name)
        if isinstance(config, dict):
            for key in NARROWING_FILTERS:
                if key in config:
                    findings.append(f"`{name}` is narrowed by `{key}`: some changes would start no run")
    pull = events.get("pull_request")
    if isinstance(pull, dict) and ("branches" in pull or "types" in pull):
        findings.append("`pull_request` is restricted by `branches`/`types`: every pull request must run")
    push = events.get("push")
    if "push" in events:
        patterns = push.get("branches") if isinstance(push, dict) else None
        if patterns is not None and not (isinstance(patterns, list) and all(isinstance(p, str) for p in patterns)):
            findings.append("`push.branches` is not a list of strings")
        else:
            for branch in MUST_RUN_ON_PUSH:
                try:
                    if not push_matches(branch, patterns):
                        findings.append(f"a push to `{branch}` starts no run: no `push.branches` filter matches it")
                except ValueError as exc:
                    findings.append(str(exc))
                    break
    return findings


def check_hardening(doc: dict[Any, Any], text: str) -> list[str]:
    findings = []
    if doc.get("permissions") != {"contents": "read"}:
        findings.append("top-level `permissions` is not exactly `contents: read`")
    if "pull_request_target" in text:
        findings.append("`pull_request_target` appears in the file")
    jobs = doc.get("jobs")
    if not isinstance(jobs, dict):
        return [*findings, "`jobs:` is missing"]
    for name, job in jobs.items():
        if not isinstance(job, dict):
            findings.append(f"job `{name}` is unreadable")
            continue
        if "permissions" in job and job["permissions"] not in ({"contents": "read"}, {}):
            findings.append(f"job `{name}` widens the token's permissions")
        if not isinstance(job.get("timeout-minutes"), int):
            findings.append(f"job `{name}` has no `timeout-minutes`")
        if name in REQUIRED_STEPS:
            for key in ("if", "continue-on-error", "needs"):
                if key in job:
                    findings.append(f"job `{name}` carries `{key}`: a required job must always run and always count")
        for index, step in enumerate(_steps(job), start=1):
            label = f"job `{name}` step {index}"
            if step.get("continue-on-error") not in (None, False):
                findings.append(f"{label} is `continue-on-error`: its failure would not fail the run")
            uses = step.get("uses")
            run = step.get("run")
            if isinstance(uses, str):
                if not _PINNED.fullmatch(uses):
                    findings.append(f"{label}: `{uses}` is not pinned to a commit SHA")
                if uses.startswith("actions/checkout@"):
                    raw_with = step.get("with")
                    with_: dict[str, Any] = raw_with if isinstance(raw_with, dict) else {}
                    if with_.get("persist-credentials") is not False:
                        findings.append(f"{label}: checkout persists the token (`persist-credentials: false` is missing)")
                    if name in FULL_HISTORY_JOBS and with_.get("fetch-depth") != 0:
                        findings.append(f"{label}: checkout is shallow, so the history gates and the freeze base have nothing to read")
            swallowed = _NON_FATAL.search(run) if isinstance(run, str) else None
            if swallowed:
                findings.append(f"{label}: `run` swallows a failure ({swallowed.group(0)!r})")
            if "if" in step:
                marker = uses if isinstance(uses, str) else run if isinstance(run, str) else ""
                always = any(m in marker for m in ALWAYS_STEPS)
                if not always or str(step["if"]).strip() not in ALWAYS_CONDITIONS:
                    findings.append(
                        f"{label} is conditional (`if: {step['if']}`): only the provenance steps and the "
                        "history secret scan may be, and only to run after a failure too"
                    )
    return findings


def check_required_steps(doc: dict[Any, Any]) -> list[str]:
    findings = []
    raw_jobs = doc.get("jobs")
    jobs: dict[Any, Any] = raw_jobs if isinstance(raw_jobs, dict) else {}
    for name, required in REQUIRED_STEPS.items():
        if name not in jobs:
            findings.append(f"job `{name}` is gone")
            continue
        runs = [s["run"] for s in _steps(jobs[name]) if isinstance(s.get("run"), str)]
        position = -1
        for command in required:
            found = next((i for i, run in enumerate(runs) if command in run), None)
            if found is None:
                findings.append(f"job `{name}` no longer runs `{command}`")
            elif found < position:
                findings.append(f"job `{name}` runs `{command}` before a gate it must follow")
            else:
                position = found
        if name == "validate":
            freeze = next((run for run in runs if "ci_freeze_base.py" in run), "")
            for needle in FREEZE_STEP_MUST_CONTAIN:
                if freeze and needle not in freeze:
                    findings.append(f"the freeze step resolves a base but does not run `{needle}`")
    return findings


def check_concurrency(doc: dict[Any, Any]) -> list[str]:
    concurrency = doc.get("concurrency")
    if concurrency is None:
        return []
    cancel = concurrency.get("cancel-in-progress") if isinstance(concurrency, dict) else None
    if cancel in (None, False):
        return _check_concurrency_group(concurrency)
    findings = []
    # A push whose run is cancelled is a commit range no run ever reported on.
    if cancel is True or "pull_request" not in str(cancel):
        findings.append("`concurrency.cancel-in-progress` cancels runs for pushed branches: only a pull request's superseded run may be cancelled")
    return [*findings, *_check_concurrency_group(concurrency)]


def _check_concurrency_group(concurrency: Any) -> list[str]:
    """A group shared by every push to a branch drops runs without `cancel-in-progress`.

    GitHub holds at most one pending run per concurrency group: a third run arriving while one
    runs and one waits cancels the waiting one. Keyed by commit, a push is alone in its group
    and nothing displaces it. A workflow with no `concurrency` at all has no such group.
    """
    group = concurrency.get("group") if isinstance(concurrency, dict) else concurrency
    if "github.sha" not in str(group):
        return ["`concurrency.group` is not keyed by `github.sha` for pushes: a pending run is cancelled when a newer push to the same branch queues behind it"]
    return []


def check(text: str) -> list[str]:
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return [f"not valid YAML: {str(exc).splitlines()[0]}"]
    if not isinstance(doc, dict):
        return ["not a YAML mapping"]
    return [*check_triggers(doc), *check_hardening(doc, text), *check_required_steps(doc), *check_concurrency(doc)]


def push_patterns(text: str) -> list[str] | None:
    events = _events(yaml.safe_load(text)) or {}
    push = events.get("push")
    return list(push["branches"]) if isinstance(push, dict) and isinstance(push.get("branches"), list) else None


def remote_branches(root: Path) -> list[str]:
    proc = subprocess.run(
        ["git", "-C", str(root), "for-each-ref", "--format=%(refname)", "refs/remotes/origin"],
        capture_output=True, text=True, check=False,
    )
    prefix = "refs/remotes/origin/"
    names = (line[len(prefix):] for line in proc.stdout.splitlines() if line.startswith(prefix))
    return sorted(n for n in names if n and n != "HEAD")


def check_runs_record(root: Path) -> list[str]:
    """`docs/CI-RUNS.md` is the rendering of `docs/CI-RUNS.json`, if an observation is committed."""
    import json

    import observe_ci_runs

    snapshot_path = root / "docs" / "CI-RUNS.json"
    rendered_path = root / "docs" / "CI-RUNS.md"
    if not snapshot_path.is_file() and not rendered_path.is_file():
        return []
    if not snapshot_path.is_file() or not rendered_path.is_file():
        return ["docs/CI-RUNS.json and docs/CI-RUNS.md must both exist or neither"]
    try:
        expected = observe_ci_runs.render(json.loads(snapshot_path.read_text()))
    except (ValueError, KeyError, TypeError) as exc:
        return [f"docs/CI-RUNS.json cannot be rendered: {exc!r}"]
    if rendered_path.read_text() != expected:
        return ["docs/CI-RUNS.md is not the rendering of docs/CI-RUNS.json: run `python3 scripts/observe_ci_runs.py --render`"]
    return []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--list-branches", action="store_true", help="also say, per remote branch in this clone, whether a push to it starts a run")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    path = root / WORKFLOW
    if not path.is_file():
        print(f"check-ci-workflow: REFUSING, {WORKFLOW} is missing: nothing runs the gates.", file=sys.stderr)
        return 1
    text = path.read_text()
    findings = [*check(text), *check_runs_record(root)]
    if findings:
        for finding in findings:
            print(f"check-ci-workflow: {finding}", file=sys.stderr)
        print(f"check-ci-workflow: REFUSING, {len(findings)} finding(s) in {WORKFLOW}.", file=sys.stderr)
        return 1
    if args.list_branches:
        patterns = push_patterns(text)
        for branch in remote_branches(root):
            print(f"check-ci-workflow: {'runs on push' if push_matches(branch, patterns) else 'NO RUN on push'}  {branch}")
    steps = sum(len(v) for v in REQUIRED_STEPS.values())
    print(
        f"check-ci-workflow: {WORKFLOW} triggers on {', '.join(REQUIRED_EVENTS)}; "
        f"{len(MUST_RUN_ON_PUSH)} named branches start a run on push; {steps} required steps present, in order, none skippable or non-fatal."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
