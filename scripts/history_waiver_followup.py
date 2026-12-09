"""What D123 left open about the one history waiver, observed (`docs/DECISIONS.md` D123, D138).

`scripts/history_waiver_cleanup.py` verified from a clone that the waived blob is integrated
and recoverable, and prepared the removal. Its report names three things it did not show. This
script looks at each, and deletes nothing:

    python3 scripts/history_waiver_followup.py clone             # the hand-merged Makefile, judged target by target
    python3 scripts/history_waiver_followup.py github            # NETWORK, read-only: forks, pull requests, the branch, compare
    python3 scripts/history_waiver_followup.py rehearse-removal [--validate]
                                                                 # the whole post-delete path in a scratch remote and clone
    python3 scripts/history_waiver_followup.py render
    python3 scripts/history_waiver_followup.py check             # offline; in `make validate`

`clone` asks, for a Makefile the branch changed and `HEAD` merged by hand, whether every target
the branch defined is defined at `HEAD` and whether every prerequisite it gave a target is
still one. `github` asks GitHub's REST API what `git ls-remote` cannot say: whether the
repository has forks or pull requests, whether the branch is protected, whether the tip is the
head of any other branch, and whether GitHub's own comparison of `HEAD` with the branch agrees
with the clone's. `rehearse-removal` builds a scratch remote holding every ref of this clone,
clones it, runs `apply-removal` where it must refuse, deletes the branch on the scratch remote
only, runs `apply-removal` again, and then runs `make space-stats` on the tree that leaves.
With `--validate` it commits that scratch tree and runs `make -k validate`; without the flag it
stops before both the commit and validation. In a validating run two gates are expected to fail
there and no other: the ones that hold the two dated snapshots to the tree (D125), which the new
decision entry makes stale. Which test files are expected to fail is D211's rule: three always,
and a fourth exactly when it already fails on the commit itself (`expected_test_files`).

`docs/HISTORY-WAIVER-FOLLOWUP.json` is the observation; `docs/HISTORY-WAIVER-FOLLOWUP.md` is
rendered from it and from nothing else. A run without `--validate` is mechanics-only: it does
not run `make validate`, does not claim validation of its head, and if it replaces a
validation-bearing record it may carry that record's validation-only rows only as byte-exact
evidence with the source rehearsal embedded. Each command rewrites its own section and keeps the
others. `check` holds each section to the checkout it is read in (D156): the commit a section
names is in `HEAD`'s history, the clone's half of the GitHub comparison is what this clone
still computes, and the entry the rehearsed removal appended is the next free one in
`docs/DECISIONS.md` as it stands. No ref of the repository this runs in, and no ref of the remote, is changed: every
ref-changing command below has the scratch remote or the scratch clone as its target.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import history_waiver_cleanup as hwc  # noqa: E402
import post_delete_cascade as pdc  # noqa: E402
import secret_scan  # noqa: E402
import validation_log as vlog  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
REPORT_JSON = Path("docs/HISTORY-WAIVER-FOLLOWUP.json")
REPORT_MD = Path("docs/HISTORY-WAIVER-FOLLOWUP.md")
SCHEMA = 1
SECTIONS = ("clone", "github", "removal_rehearsal")

Fetch = Callable[[str], tuple[int, Any]]

REMOVAL_EDIT_PATHS = (
    hwc.SCAN_PATH,
    hwc.PRIVACY_DOC,
    hwc.HANDOFF_DOC,
    hwc.DECISIONS_DOC,
    hwc.REPORT_JSON,
    hwc.REPORT_MD,
    hwc.PATCH_PATH,
)


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def removal_inputs_digest(root: Path) -> str:
    """One provenance digest over the exact patch text `apply-removal` would write.

    The exact text includes unified-diff hunk line numbers. It therefore also moves when an
    unrelated edit above the waiver shifts those line numbers. Records keep this exact digest as
    provenance; staleness comparisons use `removal_inputs_match`, which first authenticates that
    digest against the rehearsal commit and then compares the edit itself."""
    return _sha256(hwc.build_patch(root, secret_scan.HISTORY_WAIVERS))


def patch_change_digest(patch: str) -> str:
    """Digest the removal operation inside a unified patch: its added and removed lines, in order,
    per file. File names and the signalled content are load-bearing; hunk positions and unchanged
    context lines are not. This is the distinction the exact patch digest cannot make."""
    changes: list[dict[str, str]] = []
    path = ""
    for line in patch.splitlines():
        if line.startswith("diff --git a/") and " b/" in line:
            path = line.removeprefix("diff --git a/").split(" b/", 1)[0]
        elif line.startswith(("--- ", "+++ ", "@@")):
            continue
        elif line.startswith(("+", "-")):
            changes.append({"file": path, "line": line})
    return _sha256(json.dumps(changes, separators=(",", ":")))


def _patch_at_commit(root: Path, commit: str) -> str:
    """The patch `apply-removal` would have rendered at `commit`, read through git rather than
    from the work tree. A missing file or an edit input the current remover cannot find is an
    error: it means the record cannot be authenticated as the same edit, not that it is close enough."""

    def read(path: Path) -> str:
        text = hwc._show(root, commit, str(path))
        if text is None:
            raise ValueError(f"{commit}:{path} is not readable")
        return text

    return hwc.render_patch(hwc.removal_edits(read))


def removal_inputs_match(root: Path, recorded_digest: str, recorded_head: str | None) -> bool:
    """Whether a recorded exact patch digest still denotes the removal edit in this checkout.

    Exact equality is the common case and needs no history. Otherwise the comparison is strict
    in the place that matters and tolerant only of unified-diff bookkeeping: the recorded digest
    must be the exact digest of the patch rendered at the rehearsal's own commit, and the added
    and removed lines of that patch must be the added and removed lines now. A forged digest, an
    unreadable rehearsal commit, a missing input, or a real change inside the waiver table or the
    two replacement passages is still a mismatch. Hunk line-number drift caused by an unrelated
    edit elsewhere in `scripts/secret_scan.py` is not."""
    current_patch = hwc.build_patch(root, secret_scan.HISTORY_WAIVERS)
    if recorded_digest == _sha256(current_patch):
        return True
    if not recorded_head or not hwc._exists(root, recorded_head):
        return False
    try:
        rehearsed_patch = _patch_at_commit(root, recorded_head)
    except ValueError:
        return False
    return recorded_digest == _sha256(rehearsed_patch) and patch_change_digest(rehearsed_patch) == patch_change_digest(current_patch)


# --- the hand-merged Makefile, judged ------------------------------------------------------------

_RULE = re.compile(r"^([A-Za-z0-9_.][A-Za-z0-9_.\- ]*?)\s*:(?!=)([^#\n]*)")


def make_rules(text: str) -> dict[str, set[str]]:
    """Target -> prerequisites, for every rule line of a Makefile. Continuation lines are joined;
    recipe lines and assignments are not rules. Enough for this repository's Makefile, which has
    no pattern rules, no conditionals and no includes."""
    rules: dict[str, set[str]] = {}
    for line in text.replace("\\\n", " ").splitlines():
        if line.startswith(("\t", "#")):
            continue
        match = _RULE.match(line)
        if not match:
            continue
        for target in match.group(1).split():
            rules.setdefault(target, set()).update(match.group(2).split())
    return rules


def makefile_judgement(base: str, tip: str, head: str) -> dict[str, Any]:
    """What the branch (`base` -> `tip`) did to the rules, and whether `head` has it."""
    b, t, h = make_rules(base), make_rules(tip), make_rules(head)
    targets = sorted(name for name in t if name not in b)
    prerequisites = sorted((name, dep) for name, deps in t.items() for dep in deps - b.get(name, set()))
    missing_targets = [name for name in targets if name not in h]
    missing_prerequisites = [[name, dep] for name, dep in prerequisites if dep not in h.get(name, set())]
    return {
        "targets_the_branch_defined": targets,
        "targets_not_defined_at_head": missing_targets,
        "prerequisites_the_branch_added": [[name, dep] for name, dep in prerequisites],
        "prerequisites_not_at_head": missing_prerequisites,
        "rules_at_head": not missing_targets and not missing_prerequisites,
    }


def clone_section(root: Path) -> dict[str, Any]:
    waivers = secret_scan.HISTORY_WAIVERS
    head = hwc._git(root, "rev-parse", "HEAD").strip()
    judged: list[dict[str, Any]] = []
    present = bool(waivers) and all(hwc._exists(root, sha) for sha in waivers)
    if present:
        for sha in sorted(waivers):
            for ref in hwc.reachability(root, sha)["refs_reaching_blob"]:
                for tip in ref["tips"]:
                    found = hwc.integration(root, tip)
                    for path in found["hand_merged_paths"]:
                        if Path(path).name != "Makefile":
                            continue
                        texts = [hwc._show(root, rev, path) or "" for rev in (found["merge_base_with_head"], tip, head)]
                        judged.append({"ref": ref["ref"], "tip": tip, "path": path, **makefile_judgement(*texts)})
    return {
        "generated_by": "scripts/history_waiver_followup.py clone",
        "head_commit": head,
        "blob_in_clone": present,
        "makefiles": judged,
        "rules_at_head": present and bool(judged) and all(j["rules_at_head"] for j in judged),
    }


# --- GitHub's REST API, read-only -----------------------------------------------------------------


def github_fetch(slug: str, token: str | None) -> Fetch:
    def fetch(path: str) -> tuple[int, Any]:
        request = urllib.request.Request(  # noqa: S310 - fixed https host
            f"https://api.github.com/repos/{slug}{path}",
            headers={"Accept": "application/vnd.github+json", "User-Agent": "vernier-history-waiver-followup"}
            | ({"Authorization": f"Bearer {token}"} if token else {}),
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
                return response.status, json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            return exc.code, None

    return fetch


def _listed(fetch: Fetch, path: str) -> dict[str, Any]:
    """A list endpoint read to its end, 100 a page."""
    items: list[Any] = []
    page = 1
    while True:
        status, body = fetch(f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
        if status != 200 or not isinstance(body, list):
            return {"status": status, "count": None}
        items.extend(body)
        if len(body) < 100:
            return {"status": status, "count": len(items), "items": items}
        page += 1


def github_section(root: Path, remote: str, fetch: Fetch | None = None, *, authenticated: bool | None = None) -> dict[str, Any]:
    """What the API says about the repository and about each branch that reaches a waived blob.

    The branch facts are compared with what this clone computes for the same tip, so the two
    sources check each other. `HEAD` must be a commit GitHub has for the comparison to run."""
    waivers = secret_scan.HISTORY_WAIVERS
    repository = hwc._public_url(hwc._git(root, "remote", "get-url", remote).strip())
    slug = repository.removeprefix("https://github.com/")
    if fetch is None:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        fetch = github_fetch(slug, token)
        authenticated = bool(token)
    head = hwc._git(root, "rev-parse", "HEAD").strip()
    status, repo = fetch("")
    repo = repo or {}
    forks = _listed(fetch, "/forks")
    pulls = _listed(fetch, "/pulls?state=all")
    listed = hwc.ls_remote(root, remote)
    section: dict[str, Any] = {
        "generated_by": "scripts/history_waiver_followup.py github",
        "observed_at": _now(),
        "repository": repository,
        "authenticated": bool(authenticated),
        "head_commit": head,
        "repository_status": status,
        "visibility": repo.get("visibility"),
        "is_fork": repo.get("fork"),
        "default_branch": repo.get("default_branch"),
        "forks_count_field": repo.get("forks_count"),
        "forks_listed": forks["count"],
        "pull_requests_listed_any_state": pulls["count"],
        "pull_refs_in_ls_remote": sum(ref.startswith("refs/pull/") for ref in listed),
        "refs_in_ls_remote": len(listed),
        "blobs": [],
        "branches": [],
    }
    for sha in sorted(waivers):
        blob_status, blob = fetch(f"/git/blobs/{sha}")
        local = hwc._blob(root, sha)
        section["blobs"].append(
            {
                "blob": sha,
                "served_by_api": blob_status == 200,
                "size_reported": (blob or {}).get("size"),
                "size_in_clone": len(local) if local is not None else None,
            }
        )
        if local is None:
            continue
        for ref in hwc.reachability(root, sha)["refs_reaching_blob"]:
            for tip in ref["tips"]:
                section["branches"].append(_github_branch(root, fetch, ref["ref"], tip, head))
    branches = section["branches"]
    section["verdict"] = {
        "api_answered": status == 200 and forks["count"] is not None and pulls["count"] is not None,
        "no_fork": forks["count"] == 0 and repo.get("forks_count") == 0,
        "no_pull_request": pulls["count"] == 0 and section["pull_refs_in_ls_remote"] == 0,
        "branch_tip_is_the_one_verified": bool(branches) and all(b["tip_on_github"] == b["tip"] for b in branches),
        "tip_is_head_of_no_other_branch": bool(branches) and all(b["branches_where_tip_is_head"] == [b["ref"]] for b in branches),
        "branch_is_not_protected": bool(branches) and all(b["protected"] is False for b in branches),
        "github_compare_agrees_with_clone": bool(branches) and all(b["compare_agrees_with_clone"] for b in branches),
    }
    return section


def _github_branch(root: Path, fetch: Fetch, ref: str, tip: str, head: str) -> dict[str, Any]:
    local = hwc.integration(root, tip)
    _, branch = fetch(f"/branches/{ref}")
    _, where = fetch(f"/commits/{tip}/branches-where-head")
    tip_pulls = _listed(fetch, f"/commits/{tip}/pulls")
    status, compare = fetch(f"/compare/{head}...{tip}")
    entry: dict[str, Any] = {
        "ref": ref,
        "tip": tip,
        "tip_on_github": ((branch or {}).get("commit") or {}).get("sha"),
        "protected": (branch or {}).get("protected"),
        "branches_where_tip_is_head": sorted(b["name"] for b in where or []),
        "pull_requests_holding_tip": tip_pulls["count"],
        "compare_status": status,
    }
    if status != 200 or not compare:
        entry["compare_agrees_with_clone"] = False
        return entry
    theirs = {f["filename"]: f["sha"] for f in compare.get("files", [])}
    ours = {p["path"]: p.get("blob_at_tip") for p in local["paths"]}
    entry |= {
        "compare_ahead_by": compare.get("ahead_by"),
        "compare_behind_by": compare.get("behind_by"),
        "compare_merge_base": (compare.get("merge_base_commit") or {}).get("sha"),
        "compare_commits": [c["sha"] for c in compare.get("commits", [])],
        "compare_files": len(theirs),
        "clone_merge_base": local["merge_base_with_head"],
        "clone_commits_not_in_head": [c["commit"] for c in local["commits_not_in_head"]],
        "clone_paths": len(ours),
    }
    entry["compare_agrees_with_clone"] = (
        entry["compare_merge_base"] == entry["clone_merge_base"]
        and sorted(entry["compare_commits"]) == sorted(entry["clone_commits_not_in_head"])
        and entry["compare_ahead_by"] == len(entry["clone_commits_not_in_head"])
        and theirs == ours
    )
    return entry


# --- the whole post-delete path, in a scratch remote and a scratch clone --------------------------


def _sh(cwd: Path, *argv: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(argv), cwd=cwd, capture_output=True, text=True, check=False, env=env)


SPACE_STATS = "space/public/data/stats.json"
DECISIONS_STEP = "docs/DECISIONS.md"
# The gates that hold docs/AVAILABILITY.json and docs/HF-PUBLISH-PLAN.json to the tree (D125).
# Retaking those snapshots needs the network and a pushed commit, which a scratch remote is not.
SNAPSHOT_GATES = ("check-hf-publish", "check-release-metadata")
# D149: `tests/test_hf_dry_run.py` holds the publish plan's derived half to the checkout (D145),
# so it is the fourth file that fails when the removal's new entry makes the plan stale.
SNAPSHOT_TESTS = (
    "tests/test_check_release_metadata.py",
    "tests/test_hf_dry_run.py",
    "tests/test_hf_publish.py",
    "tests/test_snapshot_freshness.py",
)
# D211: three of the four fail because the removal's entry moves the Space's statistics, which
# both snapshots hash. The fourth compares the plan's dataset and model half with the checkout,
# which the removal does not write to: it fails on the tree the removal leaves exactly when it
# fails on the commit rehearsed, and that is observed before the removal, not typed.
CONDITIONAL_SNAPSHOT_TESTS = ("tests/test_hf_dry_run.py",)
REQUIRED_SNAPSHOT_TESTS = tuple(t for t in SNAPSHOT_TESTS if t not in CONDITIONAL_SNAPSHOT_TESTS)
BASELINE_STEP = "the conditional snapshot test files on the commit itself, before the removal"
COMMIT_STEP = "commit in the scratch clone"
VALIDATE_STEP = "make -k validate on the committed tree the removal leaves"
NARROWED_STEP = "the two snapshot gates and the four snapshot test files on the committed tree the removal leaves"
RULE = "D211: the three required snapshot test files fail; a conditional one fails if and only if it failed before the removal"
CARRIED_VALIDATION = "carried_validation_evidence"
CARRIED_VALIDATION_STEPS = (BASELINE_STEP, COMMIT_STEP, VALIDATE_STEP)
_MAKE_FAILED = re.compile(r"^make(?:\[\d+\])?: \*\*\* \[[^\]]*?:\d+: ([\w.-]+)\] Error", re.M)
_PYTEST_SUMMARY = re.compile(r"^=+ (\d[^=]*?) in [\d.]+s(?: \([\d:]+\))? =+$", re.M)


def expected_test_files(baseline_failed: list[str] | None) -> list[str] | None:
    """D211. The test files that must fail, and no other, on the tree the removal leaves, given
    the conditional files that failed on the commit itself. `None` when the baseline was not
    observed to its end, or a file outside the conditional ones is in it: no expectation exists."""
    if baseline_failed is None or not set(baseline_failed) <= set(CONDITIONAL_SNAPSHOT_TESTS):
        return None
    return sorted({*REQUIRED_SNAPSHOT_TESTS, *baseline_failed})


def baseline_failed_of(observed: Any) -> list[str] | None:
    """What a baseline step's observation says failed, or `None` if the run did not end as a
    pytest run ends (exit 0 or 1, with a summary line) or left the scratch tree changed."""
    if not isinstance(observed, dict) or observed.get("exit") not in (0, 1) or not observed.get("pytest") or observed.get("changed"):
        return None
    failed = observed.get("test_files_failed")
    if not isinstance(failed, list) or (observed["exit"] == 0) != (not failed):
        return None
    return sorted(failed)


def removal_leaves_only_the_snapshots(targets_failed: list[str], test_files_failed: list[str], written: list[str], baseline_failed: list[str] | None) -> bool:
    """The comparison of the step after the removal. Equality on both lists, as D149's was; the
    list of test files is `expected_test_files` of the baseline and not a constant."""
    expected = expected_test_files(baseline_failed)
    return expected is not None and sorted(targets_failed) == sorted((*SNAPSHOT_GATES, "test")) and sorted(test_files_failed) == expected and not written


NO_BASELINE_PROBLEM = "removal rehearsal: it was decided by D149's typed list and observed no baseline; the rule in this checkout is D211's. Run `make waiver-followup-rehearse`"


def rule_problems_in_checkout(rehearsal: dict[str, Any], *, removal_made: bool) -> list[str]:
    """D222, for `check`. `rule_problems`, less one reason in one place: once the removal is made
    (`HISTORY_WAIVERS` is empty) a record with no baseline is not asked to be rehearsed again,
    because it cannot be: `rehearse-removal` writes nothing then and the record "stays as it was
    taken". That is the tree the rehearsal's own `make -k validate` runs on, and the record
    there is the one the rehearsal started from; refusing it for its rule's age made the first
    rehearsal under D211's rule unable to hold whatever the removal left (the run kept as
    docs/observations/waiver-rehearsal/w14-integration-run-1-94ca359.json). Before the removal
    nothing is dropped, and a record whose answer is not the rule's is refused in both places."""
    problems = rule_problems(rehearsal)
    return [p for p in problems if p != NO_BASELINE_PROBLEM] if removal_made else problems


def rule_problems(rehearsal: dict[str, Any]) -> list[str]:
    """D211, for `check`: a record that ran `make validate` is read again by the rule in this
    checkout, from its own observations. A record decided by a typed list of four carries no
    baseline and is refused; so is one whose recorded answer is not the rule's."""
    if not rehearsal.get("validate_ran"):
        return []
    by_name = {s["step"]: s for s in rehearsal["steps"]}
    after = by_name.get(VALIDATE_STEP)
    if after is None:
        return [f"removal rehearsal: it says `make validate` ran and has no step '{VALIDATE_STEP}'"]
    if BASELINE_STEP not in by_name:
        return [NO_BASELINE_PROBLEM]
    baseline = baseline_failed_of(by_name[BASELINE_STEP]["observed"])
    seen = after["observed"]
    now = removal_leaves_only_the_snapshots(seen["targets_failed"], seen["test_files_failed"], seen["also_changed"], baseline)
    problems = []
    if seen.get("expected_test_files") != expected_test_files(baseline):
        problems.append("removal rehearsal: the test files it expected to fail are not the ones D211 gives for its own baseline")
    if bool(after["ok"]) != now:
        problems.append(f"removal rehearsal: its validate step is recorded as {'held' if after['ok'] else 'not held'} and D211's rule, on the same observations, says {'holds' if now else 'does not hold'}")
    return problems


def _pytest_files(work: Path, files: tuple[str, ...], env: dict[str, str]) -> dict[str, Any]:
    run = _sh(work, sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *files, env=env)
    log = run.stdout + run.stderr
    return {
        "exit": run.returncode,
        "pytest": re.findall(r"^=*\s*(\d+ (?:passed|failed|skipped|error)[^=\n]*?) in [\d.]+s", run.stdout, re.M),
        "test_files_failed": sorted(set(re.findall(r"^(?:FAILED|ERROR) (tests/[\w.]+)", log, re.M))),
        "log_sha256": _sha256(log),
    }


def rehearse_removal(root: Path, *, validate: bool, keep_log: Path | None = None, narrow: bool = False) -> dict[str, Any]:  # noqa: C901, PLR0912, PLR0915
    """Run the runbook's steps 3 to 5 against a scratch remote, and record each expectation.

    The scratch remote is a bare repository holding every ref of `root` as a branch or tag; the
    scratch clone is cloned from it through git's transport and stands for the owner's clone.
    The work tree under test is `HEAD` as committed: uncommitted changes in `root` are not in it."""
    waivers = secret_scan.HISTORY_WAIVERS
    steps: list[dict[str, Any]] = []

    def step(name: str, expect: str, observed: Any, ok: bool) -> None:
        steps.append({"step": name, "expect": expect, "observed": observed, "ok": bool(ok)})

    head = hwc._git(root, "rev-parse", "HEAD").strip()
    record: dict[str, Any] = {
        "generated_by": "scripts/history_waiver_followup.py rehearse-removal" + (" --validate" if validate else ""),
        "observed_at": _now(),
        "head_commit": head,
        "worktree_clean": hwc._git(root, "status", "--porcelain").strip() == "",
        "removal_inputs_sha256": removal_inputs_digest(root),
        "python": ".".join(str(n) for n in sys.version_info[:3]),
        "validate_requested": validate,
    }
    if narrow:
        record["validate_narrowed_to"] = {"targets": list(SNAPSHOT_GATES), "test_files": list(SNAPSHOT_TESTS)}
    env = {**os.environ, "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ.get('PATH', '')}"}
    env |= {
        "GIT_AUTHOR_NAME": "rehearsal", "GIT_AUTHOR_EMAIL": "rehearsal@example.invalid",
        "GIT_COMMITTER_NAME": "rehearsal", "GIT_COMMITTER_EMAIL": "rehearsal@example.invalid",
    }  # fmt: skip
    with tempfile.TemporaryDirectory(prefix="vernier-waiver-removal-") as tmp:
        bare, work = Path(tmp) / "remote.git", Path(tmp) / "work"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "scratch-unused", str(bare)], check=True, capture_output=True)
        specs: dict[str, str] = {}
        source = hwc._refs(root)
        for ref in sorted(source, key=lambda r: (not r.startswith("refs/remotes/"), r)):
            dest = ref if ref.startswith("refs/tags/") else f"refs/heads/{hwc.short_ref(ref)}"
            specs.setdefault(dest, ref)
        hwc._git(bare, "fetch", "-q", "--no-tags", root.resolve().as_uri(), *[f"+{src}:{dest}" for dest, src in sorted(specs.items())])
        # HEAD is fetched by name: an unpushed commit is on no remote-tracking ref.
        hwc._git(bare, "fetch", "-q", "--no-tags", root.resolve().as_uri(), "+HEAD:refs/heads/under-test")
        hwc._git(bare, "symbolic-ref", "HEAD", "refs/heads/under-test")
        doomed = sorted(ref for ref, tip in hwc._refs(bare).items() if any(sha in hwc._objects(bare, tip) for sha in waivers))
        record["scratch_remote_refs"] = len(hwc._refs(bare))
        record["refs_deleted_on_the_scratch_remote"] = [hwc.short_ref(ref) for ref in doomed]
        subprocess.run(["git", "clone", "-q", "--no-local", str(bare), str(work)], check=True, capture_output=True)
        cleanup = str(work / "scripts" / "history_waiver_cleanup.py")
        tracked = list(REMOVAL_EDIT_PATHS[:-1])
        before = {p: (work / p).read_text() for p in tracked}

        baseline: list[str] | None = None
        if validate or narrow:
            present = tuple(t for t in CONDITIONAL_SNAPSHOT_TESTS if (work / t).exists())
            seen = _pytest_files(work, present, env) if present else {"exit": 0, "pytest": ["no conditional file exists"], "test_files_failed": [], "log_sha256": _sha256("")}
            seen["changed"] = hwc._git(work, "status", "--porcelain").splitlines()
            baseline = baseline_failed_of(seen)
            step(
                BASELINE_STEP,
                "the run ends as a pytest run ends, fails in no file but those asked, and leaves the scratch clone unchanged; whether each fails is the observation D211's rule reads, and either answer is as expected",
                {"asked": list(present), **seen},
                expected_test_files(baseline) is not None,
            )

        early = _sh(work, sys.executable, cleanup, "apply-removal", env=env)
        step(
            "apply-removal while the branch exists",
            "exit 1, REFUSING, no file changed",
            {"exit": early.returncode, "changed": hwc._git(work, "status", "--porcelain").splitlines()},
            early.returncode == 1 and "REFUSING" in early.stderr and not hwc._git(work, "status", "--porcelain").strip(),
        )

        for ref in doomed:
            hwc._git(bare, "update-ref", "-d", ref)
        hwc._git(work, "fetch", "-q", "--prune", "origin")
        left = sorted(ref for ref, tip in hwc._refs(work).items() if any(sha in hwc._objects(work, tip) for sha in waivers))
        step("branch deleted on the scratch remote, scratch clone fetched with --prune", "no ref of the clone reaches a waived blob", left, not left)

        cascade_before = pdc.output_hashes(work)
        late = _sh(work, sys.executable, cleanup, "apply-removal", env=env)
        cascade_after = pdc.output_hashes(work)
        changed = sorted(line[3:] for line in hwc._git(work, "status", "--porcelain").splitlines())
        removal_files = sorted(str(p) for p in REMOVAL_EDIT_PATHS)
        shape = pdc.post_removal_file_shape(changed, removal_files, cascade_before, cascade_after)
        step(
            "apply-removal after the deletion",
            "exit 0; every removal-edit file changes, no unrelated file changes, and a cascade output is moved exactly when its bytes differ",
            {"exit": late.returncode, "changed": changed, "shape": shape, "said": (late.stdout + late.stderr).strip()[-300:]},
            late.returncode == 0 and shape["ok"],
        )
        decisions = (work / hwc.DECISIONS_DOC).read_text()
        entry = re.findall(r"^## (D\d{3}) — The history waiver is removed", decisions, re.M)
        step(
            DECISIONS_STEP,
            "the text before is a prefix of the text after; one entry appended, numbered next",
            {"appended": entry},
            decisions.startswith(before[hwc.DECISIONS_DOC].rstrip("\n"))
            and entry == [f"D{hwc._next_decision(before[hwc.DECISIONS_DOC]):03d}"],
        )
        emptied = hwc.waiver_table_is_empty((work / hwc.SCAN_PATH).read_text())
        report = json.loads((work / hwc.REPORT_JSON).read_text())
        kept = report.get("clone") == json.loads(before[hwc.REPORT_JSON]).get("clone")
        step(
            "scripts/secret_scan.py and the cleanup report",
            "the table is empty; the report gains post_delete and keeps the evidence taken before",
            {"table_empty": emptied, "post_delete": bool(report.get("post_delete")), "evidence_kept": kept},
            emptied and bool(report.get("post_delete")) and kept,
        )
        by_patch = {p: new for p, (_, new) in hwc.removal_edits(lambda p: before[p] if p in before else (root / p).read_text()).items()}
        same = all((work / p).read_text() == new for p, new in by_patch.items())
        step("the three files the patch covers", "byte-identical to what docs/patches/history-waiver-removal.patch produces", same, same and len(by_patch) == 3)

        scan = _sh(work, sys.executable, str(work / hwc.SCAN_PATH), "--history", env=env)
        step("scripts/secret_scan.py --history", "exit 0, no WAIVED line", {"exit": scan.returncode, "waived_lines": scan.stdout.count("WAIVED")}, scan.returncode == 0 and "WAIVED" not in scan.stdout)
        check = _sh(work, sys.executable, cleanup, "verify", "--check", env=env)
        step("history_waiver_cleanup.py verify --check", "exit 0: the report is the record of the removal", {"exit": check.returncode}, check.returncode == 0)
        cascade = _sh(work, sys.executable, str(work / "scripts" / "post_delete_cascade.py"), "--check", env=env)
        step(
            "post-delete cascade",
            "the removal regenerated every artifact the cascade model declares; every declared output exists and is current, whether its bytes moved or were byte-identical",
            {
                "exit": cascade.returncode,
                "apply_removal_exit": late.returncode,
                "files": shape["cascade_moved"],
                "byte_identical": shape["cascade_byte_identical"],
                "declared": shape["cascade_declared"],
                "missing_outputs": shape["cascade_missing_outputs"],
                "status_mismatch": sorted(shape["cascade_moved_not_in_status"] + shape["cascade_unmoved_in_status"]),
                "said": (cascade.stdout + cascade.stderr).strip()[-300:],
            },
            late.returncode == 0 and cascade.returncode == 0 and shape["cascade_ok"],
        )
        again = _sh(work, sys.executable, cleanup, "apply-removal", env=env)
        unchanged = sorted(line[3:] for line in hwc._git(work, "status", "--porcelain").splitlines()) == changed
        step("apply-removal a second time", "exit 0, nothing written twice", {"exit": again.returncode}, again.returncode == 0 and unchanged and (work / hwc.DECISIONS_DOC).read_text() == decisions)

        stats = _sh(work, "make", "space-stats", env=env)
        after_stats = sorted(line[3:] for line in hwc._git(work, "status", "--porcelain").splitlines())
        step("make space-stats", "exit 0", {"exit": stats.returncode, "also_changed": sorted(set(after_stats) - set(changed))}, stats.returncode == 0)
        stale = _sh(work, sys.executable, str(work / "scripts" / "snapshot_freshness.py"), env=env)
        named = sorted(set(re.findall(r"`(space/[^`]+|docs/[^`]+|paper/[^`]+|data/[^`]+)` (?:\(|has changed)", stale.stdout + stale.stderr)))
        step(
            "scripts/snapshot_freshness.py after make space-stats",
            "exit 1, naming space/public/data/stats.json alone: the new decision entry changes the Space's statistics, which both dated snapshots hash (D125)",
            {"exit": stale.returncode, "files_named": named},
            stale.returncode == 1 and named == [SPACE_STATS],
        )
        if validate:
            # The runbook commits before it validates: two gates compare the work tree with HEAD
            # and read the list of tracked files, and the removal deletes a tracked file.
            hwc._git(work, "add", "-A")
            commit = _sh(work, "git", "commit", "-q", "-m", "secret-scan: remove the history waiver; its branch is deleted", env=env)
            clean = hwc._git(work, "status", "--porcelain").strip() == ""
            step("commit in the scratch clone", "the tree is clean afterwards", {"exit": commit.returncode, "clean": clean}, commit.returncode == 0 and clean)
            validate_started = vlog.utc_now()
            validate_header = vlog.provenance_header(["make", "-k", "validate"], work, started_at=validate_started)
            run = _sh(work, "make", "-k", "validate", env=env)
            log = vlog.wrap_captured_output(
                ["make", "-k", "validate"],
                work,
                run.stdout + run.stderr,
                run.returncode,
                started_at=validate_started,
                header_line=validate_header,
            )
            if keep_log is not None:
                keep_log.write_text(log)
            summaries = _PYTEST_SUMMARY.findall(run.stdout)
            failed = sorted(set(_MAKE_FAILED.findall(log)))
            tests_failed = sorted(set(re.findall(r"^FAILED (tests/[\w.]+)::", log, re.M)))
            written = sorted(line[3:] for line in hwc._git(work, "status", "--porcelain").splitlines())
            step(
                VALIDATE_STEP,
                "the only targets that fail are the two snapshot gates and the test suite; the only test files with a failure are the three that hold the snapshots to the Space's statistics, and the fourth if and only if it failed before the removal (D211); no tracked file is written",
                {
                    "exit": run.returncode, "pytest": summaries, "targets_failed": failed, "test_files_failed": tests_failed, "also_changed": written,
                    "baseline_test_files_failed": baseline, "expected_test_files": expected_test_files(baseline), "rule": RULE, "log_sha256": _sha256(log),
                },
                removal_leaves_only_the_snapshots(failed, tests_failed, written, baseline),
            )  # fmt: skip
        elif narrow:
            # A probe, not a rehearsal: the named gates and files only. It says nothing of the
            # rest of `make validate`, and its record is never the committed one.
            hwc._git(work, "add", "-A")
            commit = _sh(work, "git", "commit", "-q", "-m", "narrowed probe: the tree the removal leaves", env=env)
            step("commit in the scratch clone", "the tree is clean afterwards", {"exit": commit.returncode}, commit.returncode == 0 and not hwc._git(work, "status", "--porcelain").strip())
            gates_started = vlog.utc_now()
            gates_command = ["make", "-k", *SNAPSHOT_GATES]
            gates_header = vlog.provenance_header(gates_command, work, started_at=gates_started)
            gates = _sh(work, "make", "-k", *SNAPSHOT_GATES, env=env)
            gate_log = vlog.wrap_captured_output(
                gates_command,
                work,
                gates.stdout + gates.stderr,
                gates.returncode,
                started_at=gates_started,
                header_line=gates_header,
            )
            suite = _pytest_files(work, SNAPSHOT_TESTS, env)
            if keep_log is not None:
                keep_log.write_text(gate_log)
            failed = sorted({*_MAKE_FAILED.findall(gate_log), *(["test"] if suite["exit"] == 1 else [])})
            written = sorted(line[3:] for line in hwc._git(work, "status", "--porcelain").splitlines())
            step(
                NARROWED_STEP,
                "both gates fail; the three required files fail, and the fourth if and only if it failed before the removal (D211); no tracked file is written. Narrowed: no other gate and no other test file was run",
                {
                    "gates_exit": gates.returncode, "pytest_exit": suite["exit"], "pytest": suite["pytest"], "targets_failed": failed, "test_files_failed": suite["test_files_failed"],
                    "also_changed": written, "baseline_test_files_failed": baseline, "expected_test_files": expected_test_files(baseline), "rule": RULE,
                },
                removal_leaves_only_the_snapshots(failed, suite["test_files_failed"], written, baseline),
            )  # fmt: skip
    record["steps"] = steps
    record["all_ok"] = all(s["ok"] for s in steps)
    record["validate_ran"] = validate
    return record


def _without_carried_validation(rehearsal: dict[str, Any]) -> dict[str, Any]:
    """A validation-bearing rehearsal with no nested carry: the evidence object, not its own predecessor."""
    source = copy.deepcopy(rehearsal)
    source.pop(CARRIED_VALIDATION, None)
    return source


def carried_validation(rehearsal: dict[str, Any]) -> dict[str, Any] | None:
    """The validation evidence a mechanics-only retake carries forward, if it carries one."""
    carried = rehearsal.get(CARRIED_VALIDATION)
    return carried if isinstance(carried, dict) else None


def _validation_source_for_carry(previous: dict[str, Any]) -> dict[str, Any] | None:
    """The original validation-bearing rehearsal a retake may carry, or `None`.

    The predecessor may itself be a mechanics-only composite. In that case the source is the
    validation-bearing rehearsal embedded in its carry, never a nested copy of the composite;
    a corrupted or unprovenanced carry is not propagated.
    """
    if previous.get("validate_ran"):
        return _without_carried_validation(previous)
    if carried_validation_problems(previous):
        return None
    carried = carried_validation(previous)
    if not carried:
        return None
    source = carried.get("source_rehearsal")
    if not isinstance(source, dict) or not source.get("validate_ran"):
        return None
    return _without_carried_validation(source)


def with_carried_validation(rehearsal: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    """Compose a mechanics-only retake with the validation evidence of the record it replaces.

    The composition is explicit, not a claim that `make validate` ran in the new rehearsal: the
    three validation-only steps are copied byte-for-byte from the original validation-bearing
    record, and that rehearsal is embedded as their provenance. When the immediate predecessor
    is itself a mechanics-only composite, the same original source is carried forward rather
    than nesting one carry inside another. A full retake (`--validate`) never uses this path.
    A record with no validation-bearing predecessor gains nothing here.
    """
    if rehearsal.get("validate_ran") or not previous:
        return rehearsal
    source = _validation_source_for_carry(previous)
    if source is None:
        return rehearsal
    by_name = {s.get("step"): s for s in source.get("steps") or []}
    if any(name not in by_name for name in CARRIED_VALIDATION_STEPS):
        return rehearsal
    carried_steps = {name: copy.deepcopy(by_name[name]) for name in CARRIED_VALIDATION_STEPS}
    combined = copy.deepcopy(rehearsal)
    combined["steps"] = [carried_steps[BASELINE_STEP], *combined["steps"], carried_steps[COMMIT_STEP], carried_steps[VALIDATE_STEP]]
    combined["all_ok"] = all(s["ok"] for s in combined["steps"])
    combined[CARRIED_VALIDATION] = {
        "what": (
            "validation-only steps carried byte-for-byte from the validation-bearing record this mechanics-only retake replaced; "
            "they are evidence about the source rehearsal's commit, not about this rehearsal's head_commit"
        ),
        "step_names": list(CARRIED_VALIDATION_STEPS),
        "source_head_commit": source["head_commit"],
        "source_observed_at": source["observed_at"],
        "source_removal_inputs_sha256": source["removal_inputs_sha256"],
        "source_generated_by": source["generated_by"],
        "source_validate_ran": bool(source.get("validate_ran")),
        "source_all_ok": bool(source.get("all_ok")),
        "source_rehearsal": source,
        "not_validation_of_head_commit": rehearsal["head_commit"],
    }
    return combined


def carried_validation_problems(rehearsal: dict[str, Any]) -> list[str]:
    """Hold a carried validation chain to its provenance. Carried steps must be exact copies of
    the embedded source rehearsal and must not be mistaken for a validation of the new run."""
    carried = carried_validation(rehearsal)
    names = {s.get("step") for s in rehearsal.get("steps") or []}
    validate_steps_present = bool({BASELINE_STEP, COMMIT_STEP, VALIDATE_STEP} & names)
    if carried is None:
        if not rehearsal.get("validate_ran") and validate_steps_present:
            return ["removal rehearsal: validation-only steps are present without carried-validation provenance"]
        return []
    problems: list[str] = []
    if rehearsal.get("validate_ran"):
        problems.append("removal rehearsal: a run whose validate_ran is true also carries validation evidence forward")
    source = carried.get("source_rehearsal")
    if not isinstance(source, dict):
        return ["removal rehearsal: carried validation evidence has no source rehearsal"]
    for key, source_key in (("source_head_commit", "head_commit"), ("source_observed_at", "observed_at"), ("source_removal_inputs_sha256", "removal_inputs_sha256"), ("source_generated_by", "generated_by")):
        if carried.get(key) != source.get(source_key):
            problems.append(f"removal rehearsal: carried validation field {key} does not match its source rehearsal")
    if not source.get("validate_ran") or carried.get("source_validate_ran") is not True:
        problems.append("removal rehearsal: carried validation evidence comes from a rehearsal whose validate_ran is not true")
    if carried.get("source_all_ok") != bool(source.get("all_ok")):
        problems.append("removal rehearsal: carried validation field source_all_ok does not match its source rehearsal")
    if carried.get("not_validation_of_head_commit") != rehearsal.get("head_commit"):
        problems.append("removal rehearsal: carried validation evidence does not name the head it is not validation of")
    wanted = list(CARRIED_VALIDATION_STEPS)
    if carried.get("step_names") != wanted:
        problems.append("removal rehearsal: carried validation evidence does not name the validation-only steps exactly")
    source_by_name = {s.get("step"): s for s in source.get("steps") or []}
    outer_by_name = {s.get("step"): s for s in rehearsal.get("steps") or []}
    for name in wanted:
        if outer_by_name.get(name) != source_by_name.get(name):
            problems.append(f"removal rehearsal: carried step '{name}' is not byte-for-byte the source rehearsal's step")
    if CARRIED_VALIDATION in source:
        problems.append("removal rehearsal: carried validation evidence nests another carry instead of naming the original source")
    return problems


# --- report ---------------------------------------------------------------------------------------


def load(root: Path) -> dict[str, Any]:
    path = root / REPORT_JSON
    if path.exists():
        loaded: dict[str, Any] = json.loads(path.read_text())
        return loaded
    return {"schema": SCHEMA, **dict.fromkeys(SECTIONS)}


def write(root: Path, report: dict[str, Any]) -> None:
    (root / REPORT_JSON).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    (root / REPORT_MD).write_text(render(report))


def _yes(value: Any) -> str:
    return "yes" if value else "**no**"


def render(report: dict[str, Any]) -> str:  # noqa: C901, PLR0912, PLR0915 - one linear document
    o: list[str] = []
    w = o.append
    w("# History waiver: what the cleanup report left open, observed\n")
    w(
        "<!-- Rendered by scripts/history_waiver_followup.py from docs/HISTORY-WAIVER-FOLLOWUP.json. Do not edit: "
        "tests/test_history_waiver_followup.py fails if this file is not that rendering. -->\n"
    )
    w(
        "`docs/HISTORY-WAIVER-CLEANUP.md` ends with what it does not establish. This page takes three of those "
        "items: the hand-merged lines it listed and did not judge, what GitHub says beyond a ref listing, and "
        "what `make validate` says about the tree that `make waiver-removal` leaves. No branch was deleted and no "
        "history was rewritten to produce it; the deletion is still the owner's "
        "(`docs/HISTORY-WAIVER-CLEANUP.md`, step 3).\n"
    )

    clone = report.get("clone")
    w("## 1. The hand-merged Makefile, judged by rule\n")
    if not clone:
        w("Not computed. `make waiver-followup-clone` computes it in a clone that holds the branch.\n")
    elif not clone["blob_in_clone"]:
        w(f"The clone this ran in (commit `{clone['head_commit']}`) did not hold the waived blob.\n")
    else:
        w(
            f"Computed against commit `{clone['head_commit']}`. The cleanup report compares lines; a line that was "
            "reworded at `HEAD` counts there as absent. This compares rules: a target the branch defined must be "
            "defined at `HEAD`, and a prerequisite the branch gave a target must still be one of that target's.\n"
        )
        for j in clone["makefiles"]:
            w(f"`{j['path']}` on `{j['ref']}` (`{j['tip'][:12]}`):\n")
            w("| | Count | Missing at `HEAD` |\n|---|---|---|")
            w(
                f"| Targets the branch defined: {', '.join(f'`{t}`' for t in j['targets_the_branch_defined']) or 'none'} | "
                f"{len(j['targets_the_branch_defined'])} | {', '.join(f'`{t}`' for t in j['targets_not_defined_at_head']) or 'none'} |"
            )
            w(
                f"| Prerequisites the branch added: {', '.join(f'`{t}: {d}`' for t, d in j['prerequisites_the_branch_added']) or 'none'} | "
                f"{len(j['prerequisites_the_branch_added'])} | {', '.join(f'`{t}: {d}`' for t, d in j['prerequisites_not_at_head']) or 'none'} |"
            )
            w("")
        w(f"Every rule the branch added to a hand-merged Makefile is at `HEAD`: {_yes(clone['rules_at_head'])}.\n")
        w(
            "Limit: rules only. Help text after `##` and comments are not compared, and a recipe is compared by the "
            "cleanup report's line check, not here.\n"
        )
        w(
            "Held to the checkout: `make validate` re-makes the judgement from the recorded tip in any clone that "
            "holds the branch's commits — the judgement is of commit contents, not of which refs a clone happens "
            "to hold — and fails if the table above is not what it finds, if a ref of the clone reaches the waived "
            "blob at a tip the record does not judge, or if the commit named above is not in `HEAD`'s "
            "history (D156).\n"
        )

    gh = report.get("github")
    w("## 2. GitHub, beyond the ref listing\n")
    if not gh:
        w("Not read. `make waiver-followup-github` reads it (network, read-only).\n")
    else:
        v = gh["verdict"]
        w(
            f"GitHub's REST API for {gh['repository']} at {gh['observed_at']} "
            f"({'authenticated' if gh['authenticated'] else 'anonymous'}), compared with the clone at commit "
            f"`{gh['head_commit']}`. The repository is {gh['visibility']}; its default branch is `{gh['default_branch']}`.\n"
        )
        w("| Check | Holds | Observed |\n|---|---|---|")
        rows = [
            ("The API answered every repository-level request", v["api_answered"], f"status {gh['repository_status']}"),
            ("No fork", v["no_fork"], f"{gh['forks_listed']} listed; `forks_count` {gh['forks_count_field']}"),
            (
                "No pull request, open or closed, and no `refs/pull/*`",
                v["no_pull_request"],
                f"{gh['pull_requests_listed_any_state']} listed; {gh['pull_refs_in_ls_remote']} of {gh['refs_in_ls_remote']} refs in `git ls-remote`",
            ),
            ("The branch's tip on GitHub is the tip the evidence was computed for", v["branch_tip_is_the_one_verified"], "; ".join(f"`{b['tip_on_github']}`" for b in gh["branches"]) or "no branch"),
            (
                "That tip is the head of no other branch",
                v["tip_is_head_of_no_other_branch"],
                "; ".join(", ".join(f"`{n}`" for n in b["branches_where_tip_is_head"]) for b in gh["branches"]) or "no branch",
            ),
            ("The branch is not protected, so the deletion in step 3 is not refused for that", v["branch_is_not_protected"], "; ".join(f"protected: {json.dumps(b['protected'])}" for b in gh["branches"]) or "no branch"),
            ("GitHub's comparison of `HEAD` with the branch agrees with the clone's", v["github_compare_agrees_with_clone"], "below"),
        ]
        for label, ok, seen in rows:
            w(f"| {label} | {_yes(ok)} | {seen} |")
        w("")
        for b in gh["branches"]:
            if b["compare_status"] != 200:
                w(f"`compare/{gh['head_commit'][:12]}...{b['tip'][:12]}` returned status {b['compare_status']}: `HEAD` must be pushed for GitHub to compare it.\n")
                continue
            w(
                f"`compare/{gh['head_commit'][:12]}...{b['tip'][:12]}`: ahead by {b['compare_ahead_by']}, behind by "
                f"{b['compare_behind_by']}, merge base `{b['compare_merge_base']}`, {b['compare_files']} files. The clone: "
                f"{len(b['clone_commits_not_in_head'])} commits `HEAD` lacks, merge base `{b['clone_merge_base']}`, "
                f"{b['clone_paths']} paths. Commit ids, merge base, and the blob id of every file are "
                f"{'the same' if b['compare_agrees_with_clone'] else '**not the same**'} in both. "
                f"Pull requests holding the tip: {b['pull_requests_holding_tip']}.\n"
            )
        for blob in gh["blobs"]:
            w(
                f"Blob `{blob['blob']}`: served by the API now: {'yes' if blob['served_by_api'] else 'no'} "
                f"({blob['size_reported']} bytes reported, {blob['size_in_clone']} in the clone). It is expected to be "
                "served while the branch exists; ask again after the deletion.\n"
            )
        w(
            "Limits. The API lists public forks and the pull requests of this repository. It does not list a clone "
            "on someone's disk, a mirror on another host, or a private copy. It says nothing about how long GitHub "
            "serves an unreferenced commit by id after a branch is deleted. One reading, dated; a fork or a pull "
            "request opened afterwards is not in it, so step 1 of the runbook reads it again.\n"
        )
        w(
            "Held to the checkout, in part: what GitHub answered cannot be asked again offline. The clone's half of "
            "the comparison can: `make validate`, in a clone that holds the branch, fails if the merge base, the "
            "commits `HEAD` lacks or the number of paths is no longer what is written above, or if the commit "
            "named above is not in `HEAD`'s history (D156).\n"
        )

    reh = report.get("removal_rehearsal")
    w("## 3. The whole post-delete path, rehearsed\n")
    if not reh:
        w("Not run. `make waiver-followup-rehearse` runs it (several minutes; offline).\n")
    else:
        w(
            f"Run at {reh['observed_at']} on commit `{reh['head_commit']}` (work tree clean: "
            f"{'yes' if reh['worktree_clean'] else 'no'}), Python {reh['python']}, by `{reh['generated_by']}`. "
            f"A scratch bare repository stood for the remote, with {reh['scratch_remote_refs']} refs: every ref of the "
            "clone, and one more for the commit under test. A clone of it stood for the owner's. "
            f"Deleted, on the scratch remote only: {', '.join(f'`{r}`' for r in reh['refs_deleted_on_the_scratch_remote'])}. "
            "The steps are the runbook's 3 to 5.\n"
        )
        w("| Step | Expected | Observed | OK |\n|---|---|---|---|")
        carried = carried_validation(reh) if not reh["validate_ran"] else None
        carried_names = set(carried["step_names"]) if carried else set()
        for s in reh["steps"]:
            label = f"{s['step']} (carried forward; not run here)" if s["step"] in carried_names else s["step"]
            w(f"| {label} | {s['expect']} | `{json.dumps(s['observed'])}` | {_yes(s['ok'])} |")
        w("")
        if carried:
            w(
                f"Every step row as expected: {_yes(reh['all_ok'])}. For rows marked carried forward, 'as expected' "
                "is a fact about the embedded source rehearsal named below, not about this mechanics-only retake.\n"
            )
        else:
            w(f"Every step as expected: {_yes(reh['all_ok'])}.\n")
        if not reh["validate_ran"]:
            w("`make validate` was not part of this run.\n")
            if carried:
                names = ", ".join(f"`{name}`" for name in carried["step_names"])
                w(
                    f"The rows named {names} are carried byte-for-byte from the validation-bearing record this mechanics-only "
                    f"retake replaced. They were observed at {carried['source_observed_at']} on commit "
                    f"`{carried['source_head_commit']}` with removal-input digest `{carried['source_removal_inputs_sha256']}`; "
                    f"that source rehearsal's `all_ok` was {'yes' if carried['source_all_ok'] else '**no**'}. They are not "
                    f"validation of this rehearsal's commit `{carried['not_validation_of_head_commit']}`. Carrying them preserves "
                    "the validation evidence the retake would otherwise make invisible; it does not make that evidence current, "
                    "and it does not overwrite the completed negative rehearsal records under `docs/observations/waiver-rehearsal/`.\n"
                )
        if any(s["step"] == BASELINE_STEP for s in reh["steps"]):
            baseline_provenance = "which the carried source rehearsal's first step observed" if carried else "which the first step observed"
            w(
                "The rule the validate step was read by (`docs/DECISIONS.md` D211): "
                + ", ".join(f"`{t}`" for t in REQUIRED_SNAPSHOT_TESTS)
                + " must fail; "
                + ", ".join(f"`{t}`" for t in CONDITIONAL_SNAPSHOT_TESTS)
                + " must fail if and only if it failed on the commit itself before the removal, "
                + baseline_provenance
                + "; no other test file may fail. `make validate` reads the record again by that rule.\n"
            )
        w(
            f"The removal edit this rehearsed has SHA-256 `{reh['removal_inputs_sha256']}` (the text of "
            "`docs/patches/history-waiver-removal.patch`). `make validate` fails if the patch changes and this "
            "record does not.\n"
        )
        w(
            "What this found. The runbook used to end with `make validate` straight after `make space-stats`. "
            "That fails: the decision entry `make waiver-removal` appends changes `" + SPACE_STATS + "`, and "
            "`docs/AVAILABILITY.json` and `docs/HF-PUBLISH-PLAN.json` both hash that file (D125). The runbook in "
            "`docs/HISTORY-WAIVER-CLEANUP.md` now commits and pushes first, retakes the two snapshots, and "
            "validates after. The rehearsal cannot retake them, since that needs the network and a commit GitHub "
            "has, so what it holds is narrower: after the commit, those two gates and the tests that hold the same "
            "snapshots are all that fails, and the snapshot check names that file alone. A first rehearsal validated "
            "before committing and two more things failed, `check-deterministic` and two tests that read the list "
            "of tracked files, both because the removal deletes a tracked file; that is why step 5 commits first.\n"
        )
        w(
            "Limits. The scratch remote is a local repository, not GitHub: branch protection, the push itself, the "
            "snapshot retake and CI are not exercised. The decision entry the rehearsal wrote names the scratch "
            "remote and is discarded with it. The run is of one commit; a later commit that changes a gate, or "
            "adds a file that cites the waiver, is not covered until this is run again. `make validate` in the "
            "scratch clone reads the same installed dependencies as the checkout it was started from.\n"
        )
        w(
            "The entry number in the table is the next free one in `docs/DECISIONS.md` at the commit rehearsed. "
            "The removal numbers its entry when it runs, so an entry appended since then would move it; "
            "`make validate` fails when the number above is no longer the next free one, or when the commit "
            "rehearsed is not in `HEAD`'s history, until this is run again (D156).\n"
        )
    return "\n".join(o)


def rehearsed_entry(rehearsal: dict[str, Any]) -> list[str] | None:
    """The decision entries the rehearsed removal appended, as its step recorded them."""
    for s in rehearsal["steps"]:
        if s["step"] == DECISIONS_STEP and isinstance(s["observed"], dict):
            appended = s["observed"].get("appended")
            return list(appended) if isinstance(appended, list) else None
    return None


def rehearsed_entry_problems(root: Path, rehearsal: dict[str, Any]) -> list[str]:
    """D156. The removal numbers its entry when it runs. The record names the number it took at
    the commit rehearsed, and that is the number a reader takes the removal to append, so it has
    to be the next free one in `docs/DECISIONS.md` as it stands: equality, as for the patch."""
    appended = rehearsed_entry(rehearsal)
    if appended is None:
        return [f"removal rehearsal: no step '{DECISIONS_STEP}' recording the entry the removal appended"]
    path = root / hwc.DECISIONS_DOC
    if not path.exists():
        return [f"removal rehearsal: {hwc.DECISIONS_DOC} is missing, so the entry the removal appended ({', '.join(appended) or 'none'}) cannot be compared"]
    expected = [f"D{hwc._next_decision(path.read_text()):03d}"]
    if appended != expected:
        return [
            f"removal rehearsal: it appended {', '.join(appended) or 'no entry'}, and the next free entry in "
            f"{hwc.DECISIONS_DOC} is now {expected[0]}; run `make waiver-followup-rehearse`"
        ]
    return []


def github_clone_half_problems(root: Path, gh: dict[str, Any]) -> list[str]:
    """D156. GitHub's comparison was found equal to the clone's when it was read. The clone's
    half is recomputed here, so the agreement recorded is with what this checkout still shows."""
    problems: list[str] = []
    for b in gh["branches"]:
        if b.get("compare_status") != 200:
            continue
        if not hwc._exists(root, b["tip"]):
            problems.append(f"github: the tip `{b['tip'][:12]}` of `{b['ref']}` is not in this clone")
            continue
        fresh = hwc.integration(root, b["tip"])
        now = {
            "clone_merge_base": fresh["merge_base_with_head"],
            "clone_commits_not_in_head": [c["commit"] for c in fresh["commits_not_in_head"]],
            "clone_paths": len(fresh["paths"]),
        }
        problems.extend(
            f"github: `{b['ref']}`: {key} is recorded as {json.dumps(b.get(key))} and this clone computes {json.dumps(value)}; run `make waiver-followup-github`"
            for key, value in now.items()
            if b.get(key) != value
        )
    return problems


JUDGEMENT_KEYS = (
    "targets_the_branch_defined",
    "targets_not_defined_at_head",
    "prerequisites_the_branch_added",
    "prerequisites_not_at_head",
    "rules_at_head",
)


def clone_section_problems(root: Path, clone: dict[str, Any]) -> list[str]:
    """D156, held to commit contents rather than to this clone's ref enumeration. The judgement
    of a hand-merged Makefile is a pure function of three file texts: the file at the merge base
    of the recorded tip with `HEAD`, at the tip, and at `HEAD`. None of that depends on which
    refs a clone happens to hold, so the check re-makes it from the tips the record names. A
    clone that holds the objects but reaches the blob through other refs, or through none — a
    partial clone, a mirror, a fresh clone whose fetch did not take the branch — still verifies
    the record; the partial-verifier-clone shape (objects present, the branch ref absent) is not
    a failure. Refs are how `make waiver-followup-clone` discovers the tips when the evidence is
    taken, and they stay in the record as evidence of that discovery; they are not part of what
    is re-verified. What enumeration still owes the record: a tip the refs of this clone reach a
    waived blob with that the record does not judge — the branch moved, or a carrier the
    observation did not see — is reported, and the evidence is to be taken again."""
    problems: list[str] = []
    head = hwc._git(root, "rev-parse", "HEAD").strip()
    recorded: set[str] = set()
    for j in clone["makefiles"]:
        tip, path = j["tip"], j["path"]
        recorded.add(tip)
        if not hwc._exists(root, tip):
            problems.append(
                f"clone: the tip `{tip[:12]}` whose `{path}` was judged is not an object of this clone, so the "
                "judgement cannot be re-made here; use a clone that holds the branch's commits"
            )
            continue
        found = hwc.integration(root, tip)
        texts = [hwc._show(root, rev, path) or "" for rev in (found["merge_base_with_head"], tip, head)]
        fresh = makefile_judgement(*texts)
        problems.extend(
            f"clone: `{path}` at `{tip[:12]}`: {key} is recorded as {json.dumps(j.get(key))} and this clone computes "
            f"{json.dumps(fresh[key])}; run `make waiver-followup-clone`"
            for key in JUDGEMENT_KEYS
            if fresh[key] != j.get(key)
        )
    for sha in sorted(secret_scan.HISTORY_WAIVERS):
        if not hwc._exists(root, sha):
            continue
        for ref in hwc.reachability(root, sha)["refs_reaching_blob"]:
            for tip in ref["tips"]:
                if tip not in recorded:
                    problems.append(
                        f"clone: `{ref['ref']}` reaches the waived blob at `{tip[:12]}`, a tip the record does not "
                        "judge; run `make waiver-followup-clone`"
                    )
    return problems


_RETAKE = {"clone": "waiver-followup-clone", "github": "waiver-followup-github", "removal_rehearsal": "waiver-followup-rehearse"}


def not_in_history_problems(root: Path, report: dict[str, Any]) -> list[str]:
    """D156. Each section names the commit it was observed on. A section observed on a commit
    that `HEAD` does not descend from (a worker's commit that was not merged, a branch since
    rebased) describes another tree. Only asked in a clone that holds the waived branch, which
    is a clone with history."""
    problems: list[str] = []
    for key in SECTIONS:
        section = report.get(key)
        if not section:
            continue
        commit = section["head_commit"]
        if hwc._run(root, "merge-base", "--is-ancestor", commit, "HEAD").returncode != 0:
            problems.append(f"{key}: it was observed on `{commit[:12]}`, which is not in HEAD's history; run `make {_RETAKE[key]}`")
    return problems


def check(root: Path) -> int:
    """Offline. The page is the rendering; no recorded check failed; the rehearsal is of the
    removal edit as it stands and appended the entry number that is still the next free one; a
    section that needs the branch agrees with a recomputation where the clone holds it, and
    was observed on a commit in `HEAD`'s history."""
    report = load(root)
    problems: list[str] = []
    if not (root / REPORT_MD).exists() or (root / REPORT_MD).read_text() != render(report):
        problems.append(f"{REPORT_MD} is not the rendering of {REPORT_JSON}")
    waivers = secret_scan.HISTORY_WAIVERS
    clone, gh, reh = (report.get(k) for k in SECTIONS)
    if clone and not clone["rules_at_head"]:
        problems.append("clone: a rule the branch added is not at HEAD")
    if gh:
        problems.extend(f"github: {k} does not hold" for k, val in gh["verdict"].items() if not val)
    if reh:
        problems.extend(f"removal rehearsal: step '{s['step']}' was not as expected" for s in reh["steps"] if not s["ok"])
        problems.extend(carried_validation_problems(reh))
        if waivers and not removal_inputs_match(root, reh["removal_inputs_sha256"], reh.get("head_commit")):
            problems.append("removal rehearsal: the removal edit changed since it was rehearsed; run `make waiver-followup-rehearse`")
        if waivers:
            problems.extend(rehearsed_entry_problems(root, reh))
        if reh.get("validate_narrowed_to"):
            problems.append("removal rehearsal: the record is a narrowed probe, not a rehearsal; run `make waiver-followup-rehearse`")
        problems.extend(rule_problems_in_checkout(reh, removal_made=not waivers))
    holds_branch = bool(waivers) and all(hwc._exists(root, sha) for sha in waivers)
    if holds_branch and clone:
        problems.extend(clone_section_problems(root, clone))
    if holds_branch and gh:
        problems.extend(github_clone_half_problems(root, gh))
    if holds_branch:
        problems.extend(not_in_history_problems(root, report))
    for p in problems:
        print(f"history-waiver-followup: {p}", file=sys.stderr)
    if problems:
        return 1
    have = [k for k in SECTIONS if report.get(k)]
    print(f"history-waiver-followup: {len(have)} of {len(SECTIONS)} sections recorded ({', '.join(have) or 'none'}); none has a failed check.")
    if not waivers:
        print("history-waiver-followup: HISTORY_WAIVERS is empty, so the record is not compared with this checkout: it is what was observed before the removal.")
        if reh and NO_BASELINE_PROBLEM in rule_problems(reh):
            print("history-waiver-followup: that record was decided by D149's typed list and observed no baseline; it is not a record of D211's rule, and with the removal made it cannot be taken again (D222).")
    elif not holds_branch:
        print("history-waiver-followup: this clone does not hold the waived branch, so the clone and github sections were not compared with it.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("clone", help="judge the hand-merged Makefile rule by rule")
    github = sub.add_parser("github", help="NETWORK, read-only: what GitHub's API says")
    github.add_argument("--remote", default="origin")
    rehearse = sub.add_parser("rehearse-removal", help="the post-delete path in a scratch remote and clone")
    rehearse.add_argument("--validate", action="store_true", help="also run `make validate` on the tree the removal leaves")
    rehearse.add_argument("--keep-log", type=Path, default=None, help="write the `make validate` output here (not committed)")
    rehearse.add_argument("--narrow", type=Path, default=None, metavar="OUT", help="a probe, not a rehearsal: the two snapshot gates and the four snapshot test files only; the run is written to OUT and the record is not touched")
    sub.add_parser("render", help="re-render the .md from the committed .json")
    sub.add_parser("check", help="offline consistency of the committed record")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        if args.command == "check":
            return check(root)
        report = load(root)
        if args.command == "render":
            (root / REPORT_MD).write_text(render(report))
            return 0
        if not secret_scan.HISTORY_WAIVERS:
            print("history-waiver-followup: HISTORY_WAIVERS is empty; the record stays as it was taken.")
            return 0
        if args.command == "clone":
            report["clone"] = clone_section(root)
            ok = report["clone"]["rules_at_head"]
        elif args.command == "github":
            report["github"] = github_section(root, args.remote)
            ok = all(report["github"]["verdict"].values())
        elif args.narrow is not None:
            if args.validate:
                raise ValueError("--narrow and --validate are two runs; ask for one")
            if args.narrow.resolve() in ((root / REPORT_JSON).resolve(), (root / REPORT_MD).resolve()):
                raise ValueError("a narrowed probe is not written where the record is")
            probe = rehearse_removal(root, validate=False, keep_log=args.keep_log, narrow=True)
            args.narrow.write_text(json.dumps(probe, indent=2, ensure_ascii=False) + "\n")
            print(f"history-waiver-followup: wrote {args.narrow}; narrowed probe (not a rehearsal; the record is untouched): {'holds' if probe['all_ok'] else 'DOES NOT HOLD'}.")
            return 0 if probe["all_ok"] else 1
        else:
            previous = report.get("removal_rehearsal")
            report["removal_rehearsal"] = rehearse_removal(root, validate=args.validate, keep_log=args.keep_log)
            if not args.validate:
                report["removal_rehearsal"] = with_carried_validation(report["removal_rehearsal"], previous)
            ok = report["removal_rehearsal"]["all_ok"]
        write(root, report)
        print(f"history-waiver-followup: wrote {REPORT_JSON} and {REPORT_MD}; {args.command}: {'holds' if ok else 'DOES NOT HOLD'}.")
        return 0 if ok else 1
    except (RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"history-waiver-followup: could not run: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
