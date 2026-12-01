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
the tree (D125), which the new decision entry makes stale; and whatever fails must pass once
the snapshots' record of the stale file is rewritten to the tree in the scratch clone (D151).

`docs/HISTORY-WAIVER-FOLLOWUP.json` is the observation; `docs/HISTORY-WAIVER-FOLLOWUP.md` is
rendered from it and from nothing else. Each command rewrites its own section and keeps the
others. No ref of the repository this runs in, and no ref of the remote, is changed: every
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
# The gates that hold docs/AVAILABILITY.json and docs/HF-PUBLISH-PLAN.json to the tree (D125).
# Retaking those snapshots needs the network and a pushed commit, which a scratch remote is not.
SNAPSHOT_GATES = ("check-hf-publish", "check-release-metadata")
# D151. Until D151 this tuple was compared for equality with the test files that failed, so a
# fifth test file that held a snapshot to the tree meant an edit here that made the rehearsal
# accept more (D149 was that edit, for `tests/test_hf_dry_run.py`). It is now a floor and no
# longer a ceiling: each file named here must fail, and what else may fail is not typed
# anywhere. It is decided by `snapshot_counterfactual`: whatever failed has to pass once the
# snapshots' record of the stale files, and nothing else, is brought up to the tree. Adding a
# name here can only make the rehearsal refuse more.
SNAPSHOT_TESTS = (
    "tests/test_check_release_metadata.py",
    "tests/test_hf_dry_run.py",
    "tests/test_hf_publish.py",
    "tests/test_snapshot_freshness.py",
)
_MAKE_FAILED = re.compile(r"^make(?:\[\d+\])?: \*\*\* \[[^\]]*?:\d+: ([\w.-]+)\] Error", re.M)
_PYTEST_SUMMARY = re.compile(r"^=+ (\d[^=]*?) in [\d.]+s(?: \([\d:]+\))? =+$", re.M)
_TEST_FAILED = re.compile(r"^(?:FAILED|ERROR) (tests/[\w./-]+\.py)(?:::(\S+))?", re.M)


def failed_tests(log: str) -> tuple[list[str], list[str]]:
    """The test files with a failure or an error in pytest's short summary, and the test ids.
    An id that holds a space is cut at it; the files are what the rehearsal decides on."""
    found = _TEST_FAILED.findall(log)
    return sorted({path for path, _ in found}), sorted({f"{path}::{test}" if test else path for path, test in found})


_JSON_STYLES: tuple[dict[str, Any], ...] = (
    {"indent": 1, "sort_keys": True},
    {"indent": 1, "sort_keys": True, "ensure_ascii": False},
)


def _restate(node: Any, old: dict[str, Any], new: dict[str, Any]) -> int:
    """Rewrite, in place, each JSON object that records the file `old` describes: one that holds
    its SHA-256 under any key. The digest, and the blob id and size where the same object holds
    the old ones, become the new file's. Returns how many objects were rewritten."""
    count = 0
    if isinstance(node, dict):
        if old["sha256"] in node.values():
            count += 1
            for key, value in list(node.items()):
                if value == old["sha256"]:
                    node[key] = new["sha256"]
                elif (key, value) in (("git_oid", old["git_oid"]), ("size", old["size"])):
                    node[key] = new[key]
        count += sum(_restate(child, old, new) for child in node.values())
    elif isinstance(node, list):
        count += sum(_restate(child, old, new) for child in node)
    return count


def snapshot_counterfactual(work: Path, stale: list[str], test_files: list[str], targets: list[str], env: dict[str, str]) -> dict[str, Any]:
    """Would what failed pass if the snapshots described the tree? Asked in the scratch clone.

    `stale` are the files `scripts/snapshot_freshness.py` named: files both snapshots hashed and
    the removal changed. For each, the snapshots' record of it (digest, blob id, size) is
    rewritten to the file as committed in the scratch clone, in the two `.json` files by
    structure and in their two renderings by text. Nothing else in the tree is touched. The
    failed test files are then run whole, and the failed targets other than `test` are made.
    The four snapshot files are restored afterwards.

    This is not a retake. A retake asks the hosts, and names a new commit and time; here the
    far side of each comparison stays as it was observed. What it shows is narrower and is the
    thing the rehearsal needs: each failure depends on the snapshots' record of those files and
    on nothing else the removal did. A failure with another cause is still a failure here.
    """
    import snapshot_freshness as sf  # noqa: PLC0415 - the scratch clone's paths, this checkout's module

    rewritten: dict[str, int] = {}
    for path in stale:
        was = subprocess.run(["git", "show", f"HEAD~1:{path}"], cwd=work, capture_output=True, check=True).stdout
        now = (work / path).read_bytes()
        old: dict[str, Any] = {"sha256": hashlib.sha256(was).hexdigest(), "git_oid": hwc._git(work, "rev-parse", f"HEAD~1:{path}").strip(), "size": len(was)}
        new: dict[str, Any] = {"sha256": hashlib.sha256(now).hexdigest(), "git_oid": hwc._git(work, "rev-parse", f"HEAD:{path}").strip(), "size": len(now)}
        for name in sf.SNAPSHOT_FILES:
            target = work / name
            if name.endswith(".json"):
                text = target.read_text()
                document = json.loads(text)
                style = next((k for k in _JSON_STYLES if json.dumps(document, **k) + "\n" == text), None)
                if style is None:
                    raise RuntimeError(f"{name} is not serialised in a way this rehearsal knows how to write back")
                n = _restate(document, old, new)
                if n:
                    target.write_text(json.dumps(document, **style) + "\n")
            else:
                text = target.read_text()
                n = text.count(old["sha256"]) + text.count(old["git_oid"])
                if n:
                    target.write_text(text.replace(old["sha256"], new["sha256"]).replace(old["git_oid"], new["git_oid"]))
            rewritten[name] = rewritten.get(name, 0) + n
    touched = sorted(line[3:] for line in hwc._git(work, "status", "--porcelain").splitlines())
    fresh = _sh(work, sys.executable, str(work / "scripts" / "snapshot_freshness.py"), env=env)
    tests = _sh(work, sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *test_files, env=env) if test_files else None
    gates = _sh(work, "make", "-k", *targets, env=env) if targets else None
    observed: dict[str, Any] = {
        "records_rewritten": rewritten,
        "files_touched": touched,
        "snapshot_freshness_exit": fresh.returncode,
        "pytest_exit": tests.returncode if tests else None,
        "pytest": _PYTEST_SUMMARY.findall(tests.stdout) if tests else [],
        "test_files_still_failing": failed_tests(tests.stdout + tests.stderr)[0] if tests else [],
        "make_exit": gates.returncode if gates else None,
        "targets_still_failing": sorted(set(_MAKE_FAILED.findall(gates.stdout + gates.stderr))) if gates else [],
    }
    hwc._git(work, "checkout", "--", *sf.SNAPSHOT_FILES)
    observed["restored"] = hwc._git(work, "status", "--porcelain").strip() == ""
    observed["holds"] = bool(
        stale
        and set(touched) <= set(sf.SNAPSHOT_FILES)
        and fresh.returncode == 0
        and tests is not None and tests.returncode == 0
        and gates is not None and gates.returncode == 0
        and observed["restored"]
    )  # fmt: skip
    return observed


def validate_verdict(targets_failed: list[str], test_files_failed: list[str], written: list[str], counterfactual: dict[str, Any] | None) -> dict[str, bool]:
    """The rule for the `make -k validate` step, as four statements that must all hold (D151).

    No list of failures that are allowed is typed. `SNAPSHOT_GATES` and `SNAPSHOT_TESTS` say
    what must fail, because each holds a snapshot to the tree and the removal makes the
    snapshots stale; one of them passing is a gate that stopped looking. Whether anything else
    that failed is the same kind of failure is the counterfactual's answer, not a name's."""
    return {
        "every_snapshot_gate_failed": set(SNAPSHOT_GATES) <= set(targets_failed) and "test" in targets_failed,
        "every_named_snapshot_test_file_failed": set(SNAPSHOT_TESTS) <= set(test_files_failed),
        "every_failure_passes_once_the_snapshots_describe_the_tree": bool(counterfactual and counterfactual["holds"]),
        "no_tracked_file_written": not written,
    }


def rehearse_removal(root: Path, *, validate: bool, keep_log: Path | None = None) -> dict[str, Any]:  # noqa: PLR0915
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
            "docs/DECISIONS.md",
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
        if validate:
            # The runbook commits before it validates: two gates compare the work tree with HEAD
            # and read the list of tracked files, and the removal deletes a tracked file.
            hwc._git(work, "add", "-A")
            commit = _sh(work, "git", "commit", "-q", "-m", "secret-scan: remove the history waiver; its branch is deleted", env=env)
            clean = hwc._git(work, "status", "--porcelain").strip() == ""
            step("commit in the scratch clone", "the tree is clean afterwards", {"exit": commit.returncode, "clean": clean}, commit.returncode == 0 and clean)
            run = _sh(work, "make", "-k", "validate", env=env)
            log = run.stdout + run.stderr
            if keep_log is not None:
                keep_log.write_text(log)
            summaries = _PYTEST_SUMMARY.findall(run.stdout)
            failed = sorted(set(_MAKE_FAILED.findall(log)))
            tests_failed, test_ids = failed_tests(log)
            written = sorted(line[3:] for line in hwc._git(work, "status", "--porcelain").splitlines())
            other_targets = [t for t in failed if t != "test"]
            counterfactual = None if written else snapshot_counterfactual(work, named, tests_failed, other_targets, env)
            verdict = validate_verdict(failed, tests_failed, written, counterfactual)
            step(
                "make -k validate on the committed tree the removal leaves",
                "the two snapshot gates and the test suite fail, and each test file named as holding a snapshot has a failure; "
                "whatever failed, named or not, passes when the snapshots' record of the files the snapshot check named is "
                "rewritten to the tree and nothing else is changed (D151); no tracked file is written",
                {
                    "exit": run.returncode, "pytest": summaries, "targets_failed": failed, "test_files_failed": tests_failed,
                    "tests_failed": test_ids, "must_fail": {"targets": sorted((*SNAPSHOT_GATES, "test")), "test_files": list(SNAPSHOT_TESTS)},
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
            "has, so what it holds is narrower: after the commit, those two gates and the tests that hold the same "
            "snapshots fail, the snapshot check names that file alone, and everything that failed passes once the "
            "snapshots' record of that file is rewritten to the tree in the scratch clone (D151). No list of test "
            "files that may fail is typed: the named ones must fail, and a failure the rewrite does not cure fails "
            "the rehearsal whatever file it is in. The rewrite is not a retake and proves nothing about the hosts. "
            "A first rehearsal validated "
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
    return "\n".join(o)


def check(root: Path) -> int:
    """Offline. The page is the rendering; no recorded check failed; the rehearsal is of the
    removal edit as it stands; a section that needs the branch agrees with a recomputation
    where the clone holds it."""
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
        if waivers and reh["removal_inputs_sha256"] != removal_inputs_digest(root):
            problems.append("removal rehearsal: the removal edit changed since it was rehearsed; run `make waiver-followup-rehearse`")
    if waivers and clone and all(hwc._exists(root, sha) for sha in waivers):
        fresh = clone_section(root)
        if fresh["makefiles"] != clone["makefiles"]:
            problems.append("clone: the committed judgement is not what this clone shows")
    for p in problems:
        print(f"history-waiver-followup: {p}", file=sys.stderr)
    if problems:
        return 1
    have = [k for k in SECTIONS if report.get(k)]
    print(f"history-waiver-followup: {len(have)} of {len(SECTIONS)} sections recorded ({', '.join(have) or 'none'}); none has a failed check.")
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
