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
only, runs `apply-removal` again, and then runs `make space-stats` and `make -k validate` on
the tree that leaves. Two gates must fail there, the ones that hold the two dated snapshots to
the tree (D125), which the new decision entry makes stale. Whatever fails, those two and the
test files with a failure, must fail again when run alone and pass once the snapshots' record
of the stale file is restated to the tree in the scratch clone (D171). No list of failures
that are allowed is typed.

`docs/HISTORY-WAIVER-FOLLOWUP.json` is the observation; `docs/HISTORY-WAIVER-FOLLOWUP.md` is
rendered from it and from nothing else. Each command rewrites its own section and keeps the
others. `check` holds each section to the checkout it is read in (D156): the commit a section
names is in `HEAD`'s history, the clone's half of the GitHub comparison is what this clone
still computes, and the entry the rehearsed removal appended is the next free one in
`docs/DECISIONS.md` as it stands. No ref of the repository this runs in, and no ref of the remote, is changed: every
ref-changing command below has the scratch remote or the scratch clone as its target.
"""

from __future__ import annotations

import argparse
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
import secret_scan  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
REPORT_JSON = Path("docs/HISTORY-WAIVER-FOLLOWUP.json")
REPORT_MD = Path("docs/HISTORY-WAIVER-FOLLOWUP.md")
SCHEMA = 1
SECTIONS = ("clone", "github", "removal_rehearsal")

Fetch = Callable[[str], tuple[int, Any]]


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def removal_inputs_digest(root: Path) -> str:
    """One digest over the edit `apply-removal` would make: the patch text. It moves when the
    scan's table, the two doc passages or the removal's own wording move."""
    return _sha256(hwc.build_patch(root, secret_scan.HISTORY_WAIVERS))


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
# D171. Until D171 this tuple was compared for equality with the test files that failed, so a
# further test file that held a snapshot to the tree meant an edit here that made the rehearsal
# accept more (D149 was that edit, for `tests/test_hf_dry_run.py`). It is now a floor and not a
# ceiling: each file named here must fail, and what else may fail is typed nowhere. That is
# decided by `snapshot_counterfactual`: whatever failed has to pass once the snapshots' record
# of the stale files, and what the snapshots derive from it, is brought up to the tree. Adding
# a name here can only make the rehearsal refuse more.
SNAPSHOT_TESTS = (
    "tests/test_check_release_metadata.py",
    "tests/test_hf_dry_run.py",
    "tests/test_hf_publish.py",
    "tests/test_snapshot_freshness.py",
)
_MAKE_FAILED = re.compile(r"^make(?:\[\d+\])?: \*\*\* \[[^\]]*?:\d+: ([\w.-]+)\] Error", re.M)
_PYTEST_SUMMARY = re.compile(r"^=+ (\d[^=]*?) in [\d.]+s(?: \([\d:]+\))? =+$", re.M)
_PYTEST_QUIET_SUMMARY = re.compile(r"^(\d+ [a-z]+(?:, \d+ [a-z]+)*) in [\d.]+s(?: \([\d:]+\))?$", re.M)
_TEST_FAILED = re.compile(r"^(?:FAILED|ERROR) (tests/[\w./-]+\.py)(?:::(\S+))?", re.M)
VALIDATE_STEP = "make -k validate on the committed tree the removal leaves"
VALIDATE_NOT_RUN_STEP = "make -k validate not run: an earlier step was not as expected"
VERDICT_KEYS = (
    "every_snapshot_gate_failed",
    "every_named_snapshot_test_file_failed",
    "every_failure_passes_once_the_snapshots_describe_the_tree",
    "no_tracked_file_written",
)


def failed_tests(log: str) -> tuple[list[str], list[str]]:
    """The test files with a failure or an error in pytest's short summary, and the test ids.
    An id that holds a space is cut at it; the files are what the rehearsal decides on."""
    found = _TEST_FAILED.findall(log)
    return sorted({path for path, _ in found}), sorted({f"{path}::{test}" if test else path for path, test in found})


def _pytest_counts(out: str) -> list[str]:
    return _PYTEST_SUMMARY.findall(out) or _PYTEST_QUIET_SUMMARY.findall(out)


def restate_snapshots(work: Path, stale: list[str]) -> dict[str, list[str]]:
    """Bring the two snapshots' record of the files in `stale` up to the tree at `work` (D171).

    Not a retake: nothing is asked of a host, and the commit, the time and every reading of the
    far side stay as they were observed. What is restated is what a snapshot says about this
    repository's own bytes of a stale file, and what the snapshot derives from that by its own
    rule:

    - `docs/AVAILABILITY.json`: the `repo_sha256` of each compared file whose `repo_path` is
      stale. `identical` is the comparison of that digest with the Hub's; if restating would
      change it, that is a new observation and this refuses.
    - `docs/HF-PUBLISH-PLAN.json`: the staged Space entry (digest, blob id, size) of each path
      whose tracked source is stale, and then `package_digest`, which is one digest over every
      staged file's `sha256sum` line and so moves with any of them. The `.md` is rendered again
      from the `.json`. The sixth wave's attempt restated the entry and not the digest over it,
      which is why `check-hf-publish` stayed red there.

    Both are found by the structure `scripts/snapshot_freshness.py` reads, with the functions
    `scripts/hf_publish.py` writes a plan with. Returns, per snapshot, the paths restated."""
    import hf_publish  # noqa: PLC0415 - heavy to import; only the rehearsal needs it
    import snapshot_freshness as sf  # noqa: PLC0415

    restated: dict[str, list[str]] = {sf.AVAILABILITY: [], sf.PLAN: []}
    digests = {path: hashlib.sha256((work / path).read_bytes()).hexdigest() for path in stale}

    text = (work / sf.AVAILABILITY).read_text()
    snap = json.loads(text)
    if json.dumps(snap, indent=1, sort_keys=True, ensure_ascii=False) + "\n" != text:
        raise RuntimeError(f"{sf.AVAILABILITY} is not serialised the way `make availability` writes it")
    for repo in ("dataset", "model", "space"):
        for entry in snap["hub"][repo].get("files", {}).values():
            now = digests.get(entry["repo_path"])
            if now is None or entry["repo_sha256"] == now:
                continue
            if entry.get("identical") is not None and entry["identical"] != (entry.get("hub_sha256") == now):
                raise RuntimeError(f"{sf.AVAILABILITY}: restating `{entry['repo_path']}` would change its comparison with the Hub's copy; that needs a retake")
            entry["repo_sha256"] = now
            restated[sf.AVAILABILITY].append(entry["repo_path"])
    if restated[sf.AVAILABILITY]:
        (work / sf.AVAILABILITY).write_text(json.dumps(snap, indent=1, sort_keys=True, ensure_ascii=False) + "\n")

    text = (work / sf.PLAN).read_text()
    plan = json.loads(text)
    if hf_publish.plan_text(plan) != text:
        raise RuntimeError(f"{sf.PLAN} is not serialised the way `make hf-plan` writes it")
    for path, entry in plan["targets"]["space"]["staged"].items():
        source = sf._space_source(work, path)
        rel = source.relative_to(work).as_posix() if source is not None else None
        if rel is None or rel not in digests or entry["sha256"] == digests[rel]:
            continue
        data = (work / rel).read_bytes()
        entry.update({"sha256": digests[rel], "git_oid": hf_publish.git_blob_oid(data), "size": len(data)})
        restated[sf.PLAN].append(rel)
    if restated[sf.PLAN]:
        plan["package_digest"] = hf_publish.package_digest(plan)
        (work / sf.PLAN).write_text(hf_publish.plan_text(plan))
        (work / sf.PLAN).with_suffix(".md").write_text(hf_publish.render(plan))
    return {name: sorted(paths) for name, paths in restated.items()}


def counterfactual_holds(observed: dict[str, Any]) -> bool:
    """Whether a counterfactual's observations say every failure was the snapshots'. A function
    of the record alone, so `check` asks it again of the committed one."""
    import snapshot_freshness as sf  # noqa: PLC0415

    control, treated = observed.get("alone_before_the_restatement") or {}, observed.get("after_the_restatement") or {}
    files = observed.get("test_files_rerun") or []
    return bool(
        observed.get("stale_files")
        and files
        and observed.get("targets_rerun")
        # the control: each file that failed in the suite fails when run alone, so the failure
        # is not one that needs the rest of the suite to happen
        and control.get("test_files_failing") == files
        and all(observed.get("records_restated", {}).get(name) for name in (sf.AVAILABILITY, sf.PLAN))
        and observed.get("files_touched")
        and set(observed["files_touched"]) <= set(sf.SNAPSHOT_FILES)
        and treated.get("snapshot_freshness_exit") == 0
        and treated.get("pytest_exit") == 0
        and treated.get("test_files_failing") == []
        and treated.get("make_exit") == 0
        and treated.get("targets_failing") == []
        and observed.get("restored") is True
    )


def snapshot_counterfactual(work: Path, stale: list[str], test_files: list[str], targets: list[str], env: dict[str, str]) -> dict[str, Any]:
    """Would what failed pass if the snapshots described the tree? Asked in the scratch clone.

    `stale` are the files `scripts/snapshot_freshness.py` named: files both snapshots hashed and
    the removal changed. The failed test files are first run alone on the tree as committed
    (the control: a failure that only happens inside the whole suite is not shown to be the
    snapshots'). Then `restate_snapshots` rewrites the snapshots' record of those files, and
    nothing else in the tree is touched; the snapshot check, the failed test files and the
    failed targets other than `test` are run again. The four snapshot files are restored.

    What this shows is narrow and is what the rehearsal needs: each failure depends on the
    snapshots' record of those files and on nothing else the removal did. A failure with
    another cause is still a failure after the restatement. It proves nothing about the hosts."""
    import snapshot_freshness as sf  # noqa: PLC0415

    def pytest_run() -> dict[str, Any]:
        if not test_files:
            return {"pytest_exit": None, "pytest": [], "test_files_failing": []}
        # Exactly the files named: options from the environment (a narrowed run sets them) are not passed on.
        alone = {k: v for k, v in env.items() if k != "PYTEST_ADDOPTS"}
        run = _sh(work, sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *test_files, env=alone)
        return {"pytest_exit": run.returncode, "pytest": _pytest_counts(run.stdout), "test_files_failing": failed_tests(run.stdout + run.stderr)[0]}

    observed: dict[str, Any] = {"stale_files": sorted(stale), "test_files_rerun": sorted(test_files), "targets_rerun": sorted(targets)}
    observed["alone_before_the_restatement"] = pytest_run()
    try:
        observed["records_restated"] = restate_snapshots(work, stale)
        observed["files_touched"] = sorted(line[3:] for line in hwc._git(work, "status", "--porcelain").splitlines())
        fresh = _sh(work, sys.executable, str(work / "scripts" / "snapshot_freshness.py"), env=env)
        treated: dict[str, Any] = {"snapshot_freshness_exit": fresh.returncode, **pytest_run()}
        gates = _sh(work, "make", "-k", *targets, env=env) if targets else None
        treated["make_exit"] = gates.returncode if gates else None
        treated["targets_failing"] = sorted(set(_MAKE_FAILED.findall(gates.stdout + gates.stderr))) if gates else []
        observed["after_the_restatement"] = treated
    finally:
        hwc._git(work, "checkout", "--", *sf.SNAPSHOT_FILES)
    observed["restored"] = hwc._git(work, "status", "--porcelain").strip() == ""
    observed["holds"] = counterfactual_holds(observed)
    return observed


def validate_verdict(targets_failed: list[str], test_files_failed: list[str], written: list[str], counterfactual: dict[str, Any] | None) -> dict[str, bool]:
    """The rule for the `make -k validate` step, as four statements that must all hold (D171).

    No list of failures that are allowed is typed. `SNAPSHOT_GATES` and `SNAPSHOT_TESTS` say
    what must fail, because each holds a snapshot to the tree and the removal makes the
    snapshots stale; one of them passing is a gate that stopped looking. Whether anything
    that failed, named or not, is that kind of failure is the counterfactual's answer."""
    return {
        "every_snapshot_gate_failed": set(SNAPSHOT_GATES) <= set(targets_failed) and "test" in targets_failed,
        "every_named_snapshot_test_file_failed": set(SNAPSHOT_TESTS) <= set(test_files_failed),
        "every_failure_passes_once_the_snapshots_describe_the_tree": bool(
            counterfactual
            and counterfactual_holds(counterfactual)
            and counterfactual.get("test_files_rerun") == sorted(test_files_failed)
            and counterfactual.get("targets_rerun") == sorted(t for t in targets_failed if t != "test")
        ),
        "no_tracked_file_written": not written,
    }


def validate_step_problems(rehearsal: dict[str, Any], *, can_be_retaken: bool = True) -> list[str]:
    """D171. A record whose rehearsal ran `make validate` is held to the rule as it stands: the
    step carries the counterfactual and the verdict, and both are what the recorded
    observations give when the rule is applied to them again.

    `can_be_retaken` is false once `HISTORY_WAIVERS` is empty: the rehearsal command then
    writes nothing, so a record of the earlier rule cannot be replaced and is what was
    observed before the removal, as the other comparisons with the checkout already treat it.
    Without this the rehearsal could never hold on a tree whose committed record is of the
    earlier rule: the scratch clone has the waiver removed, the check there (run by
    `tests/test_history_waiver_followup.py`) refused the record, and no restatement of a
    snapshot cures that. A narrowed record, and a record of this rule whose verdict is not
    what its observations give, are refused either way."""
    if rehearsal.get("validate_narrowed_to"):
        return ["removal rehearsal: a narrowed run (`--narrow-to`) is a trial of the rule and not a record of `make validate`; run `make waiver-followup-rehearse`"]
    if not rehearsal.get("validate_ran"):
        return []
    step = next((s for s in rehearsal["steps"] if s["step"] == VALIDATE_STEP), None)
    if step is None:
        return [f"removal rehearsal: `make validate` is recorded as run and there is no step '{VALIDATE_STEP}'"]
    observed = step["observed"] if isinstance(step["observed"], dict) else {}
    if "verdict" not in observed or "counterfactual" not in observed:
        if not can_be_retaken:
            return []
        return [
            (
                "removal rehearsal: the validate step was decided by the rule before D171 (the failing test files equal "
                "to a typed list, D149) and holds no counterfactual; run `make waiver-followup-rehearse`"
            )
        ]
    again = validate_verdict(observed.get("targets_failed", []), observed.get("test_files_failed", []), observed.get("also_changed", []), observed["counterfactual"])
    problems = [f"removal rehearsal: the validate step's verdict `{key}` does not hold" for key in VERDICT_KEYS if not again[key]]
    if observed["verdict"] != again or bool(step["ok"]) != all(again.values()):
        problems.append("removal rehearsal: the validate step's recorded verdict is not what its recorded observations give")
    if (observed["counterfactual"] or {}).get("holds") != counterfactual_holds(observed["counterfactual"] or {}):
        problems.append("removal rehearsal: the counterfactual's recorded `holds` is not what its recorded observations give")
    return problems


def rehearse_removal(root: Path, *, validate: bool, keep_log: Path | None = None, narrow: list[str] | None = None) -> dict[str, Any]:  # noqa: PLR0915
    """Run the runbook's steps 3 to 5 against a scratch remote, and record each expectation.

    `narrow` (D171) is for trying the validate step's rule without the cost of `make validate`:
    only the snapshot gates are made and only the test files given are run. Such a run is
    marked, is never written to the committed record, and `check` refuses it as one.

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
    if narrow is not None:
        record["validate_narrowed_to"] = {"targets": sorted((*SNAPSHOT_GATES, "test")), "test_files": sorted(narrow)}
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
        tracked = [hwc.SCAN_PATH, hwc.PRIVACY_DOC, hwc.HANDOFF_DOC, hwc.DECISIONS_DOC, hwc.REPORT_JSON, hwc.REPORT_MD]
        before = {p: (work / p).read_text() for p in tracked}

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

        late = _sh(work, sys.executable, cleanup, "apply-removal", env=env)
        changed = sorted(line[3:] for line in hwc._git(work, "status", "--porcelain").splitlines())
        expected = sorted(str(p) for p in [*tracked, hwc.PATCH_PATH])
        step("apply-removal after the deletion", "exit 0; exactly the seven files it names change", {"exit": late.returncode, "changed": changed}, late.returncode == 0 and changed == expected)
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
        # D171. `make -k validate` is read as what the removal leaves, and that reading needs every
        # step before it: where `make space-stats` fails (an environment without one of its imports
        # is enough) the statistics are not rewritten, the snapshots are not stale, and a snapshot
        # gate passes for a reason that says nothing about the gate. So it is not run then.
        not_as_expected = [s["step"] for s in steps if not s["ok"]]
        if validate and not_as_expected:
            step(
                VALIDATE_NOT_RUN_STEP,
                "every step before it is as expected, so that what fails in `make -k validate` can be read as what the removal leaves",
                {"not_as_expected": not_as_expected},
                False,
            )
            validate = False
        if validate:
            # The runbook commits before it validates: two gates compare the work tree with HEAD
            # and read the list of tracked files, and the removal deletes a tracked file.
            hwc._git(work, "add", "-A")
            commit = _sh(work, "git", "commit", "-q", "-m", "secret-scan: remove the history waiver; its branch is deleted", env=env)
            clean = hwc._git(work, "status", "--porcelain").strip() == ""
            step("commit in the scratch clone", "the tree is clean afterwards", {"exit": commit.returncode, "clean": clean}, commit.returncode == 0 and clean)
            if narrow is None:
                run = _sh(work, "make", "-k", "validate", env=env)
            else:
                run = _sh(work, "make", "-k", *SNAPSHOT_GATES, "test", env={**env, "PYTEST_ADDOPTS": " ".join(sorted(narrow))})
            log = run.stdout + run.stderr
            if keep_log is not None:
                keep_log.write_text(log)
            summaries = _PYTEST_SUMMARY.findall(run.stdout)
            failed = sorted(set(_MAKE_FAILED.findall(log)))
            tests_failed, test_ids = failed_tests(log)
            written = sorted(line[3:] for line in hwc._git(work, "status", "--porcelain").splitlines())
            other_targets = [t for t in failed if t != "test"]
            # Not asked of a tree the run wrote to: the restatement must be the only difference.
            counterfactual = None if written else snapshot_counterfactual(work, named, tests_failed, other_targets, env)
            verdict = validate_verdict(failed, tests_failed, written, counterfactual)
            step(
                VALIDATE_STEP,
                "the two snapshot gates and the test suite fail, and each test file named as holding a snapshot has a failure; "
                "whatever failed, named or not, fails again when run alone and passes once the snapshots' record of the file the "
                "snapshot check named is restated to the tree and nothing else is changed (D171); no tracked file is written",
                {
                    "exit": run.returncode, "pytest": summaries, "targets_failed": failed, "test_files_failed": tests_failed, "tests_failed": test_ids,
                    "must_fail": {"targets": sorted((*SNAPSHOT_GATES, "test")), "test_files": list(SNAPSHOT_TESTS)},
                    "not_named_and_failed": sorted((set(failed) - {*SNAPSHOT_GATES, "test"}) | (set(tests_failed) - set(SNAPSHOT_TESTS))),
                    "counterfactual": counterfactual, "verdict": verdict, "also_changed": written, "log_sha256": _sha256(log),
                },  # fmt: skip
                all(verdict.values()),
            )
    record["steps"] = steps
    record["all_ok"] = all(s["ok"] for s in steps)
    record["validate_ran"] = validate
    return record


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
            "Held to the checkout: `make validate` judges the Makefile again in a clone that holds the branch and "
            "fails if the table above is not what it finds, or if the commit named above is not in `HEAD`'s "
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
        for s in reh["steps"]:
            w(f"| {s['step']} | {s['expect']} | `{json.dumps(s['observed'])}` | {_yes(s['ok'])} |")
        w("")
        w(f"Every step as expected: {_yes(reh['all_ok'])}.\n")
        if not reh["validate_ran"]:
            w("`make validate` was not part of this run.\n")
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
            "has, so what it holds is narrower"
            + (
                ": after the commit, those two gates and the tests that hold the same snapshots fail, the snapshot "
                "check names that file alone, and everything that failed fails again when run alone and passes once "
                "the snapshots' record of that file is restated to the tree in the scratch clone (D171). No list of "
                "test files that may fail is typed: the named ones must fail, and a failure the restatement does not "
                "cure fails the rehearsal whatever file it is in. The restatement is not a retake and says nothing "
                "about the hosts. "
                if _decided_by_counterfactual(reh)
                else ": after the commit, those two gates and the tests that hold the same "
                "snapshots are all that fails, and the snapshot check names that file alone. "
            )
            + "A first rehearsal validated "
            "before committing and two more things failed, `check-deterministic` and two tests that read the list "
            "of tracked files, both because the removal deletes a tracked file; that is why step 5 commits first.\n"
        )
        if reh["validate_ran"] and not _decided_by_counterfactual(reh):
            w(
                "This run is of the rule before D171: the test files with a failure were compared for equality with "
                "a typed list of four (D149), and no counterfactual was run. The rule has changed since, and "
                "`make validate` refuses this record until `make waiver-followup-rehearse` is run again.\n"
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


def _decided_by_counterfactual(rehearsal: dict[str, Any]) -> bool:
    step = next((s for s in rehearsal["steps"] if s["step"] == VALIDATE_STEP), None)
    return bool(step and isinstance(step["observed"], dict) and "verdict" in step["observed"])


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
    """Offline. The page is the rendering; no recorded check failed; the rehearsal's validate
    step was decided by the rule as it stands (D171) and its verdict is what its observations
    give; the rehearsal is of the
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
        problems.extend(validate_step_problems(reh, can_be_retaken=bool(waivers)))
        if waivers and reh["removal_inputs_sha256"] != removal_inputs_digest(root):
            problems.append("removal rehearsal: the removal edit changed since it was rehearsed; run `make waiver-followup-rehearse`")
        if waivers:
            problems.extend(rehearsed_entry_problems(root, reh))
    holds_branch = bool(waivers) and all(hwc._exists(root, sha) for sha in waivers)
    if holds_branch and clone:
        fresh = clone_section(root)
        if fresh["makefiles"] != clone["makefiles"]:
            problems.append("clone: the committed judgement is not what this clone shows")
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
    rehearse.add_argument("--narrow-to", nargs="+", default=None, metavar="TEST_FILE", help="with --validate and --out: make the snapshot gates only and run these test files only (D171); not a record")
    rehearse.add_argument("--out", type=Path, default=None, help="where a narrowed run is written; the committed record is not touched")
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
        elif args.narrow_to is not None:
            if not args.validate or args.out is None or args.out.resolve() in ((root / REPORT_JSON).resolve(), (root / REPORT_MD).resolve()):
                raise ValueError("--narrow-to needs --validate and an --out that is not the committed record")
            narrowed = rehearse_removal(root, validate=True, keep_log=args.keep_log, narrow=args.narrow_to)
            args.out.write_text(json.dumps(narrowed, indent=2, ensure_ascii=False) + "\n")
            print(f"history-waiver-followup: narrowed rehearsal written to {args.out}; {'holds' if narrowed['all_ok'] else 'DOES NOT HOLD'}. The committed record is unchanged.")
            return 0 if narrowed["all_ok"] else 1
        else:
            report["removal_rehearsal"] = rehearse_removal(root, validate=args.validate, keep_log=args.keep_log)
            ok = report["removal_rehearsal"]["all_ok"]
        write(root, report)
        print(f"history-waiver-followup: wrote {REPORT_JSON} and {REPORT_MD}; {args.command}: {'holds' if ok else 'DOES NOT HOLD'}.")
        return 0 if ok else 1
    except (RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"history-waiver-followup: could not run: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
