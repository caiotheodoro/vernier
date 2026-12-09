"""The owner's side of the waiver removal, checked by a program (`docs/DECISIONS.md` D123, D138, D168).

`docs/HISTORY-WAIVER-CLEANUP.md` ends in a runbook whose third step deletes a branch and is the
owner's alone. D123 verified the evidence and D138 rehearsed the steps after the deletion by
calling the functions behind them. Two things were still left to the owner's reading: whether
everything the runbook rests on still holds on the day, and whether the command lines the page
prints do what the page says when they are typed. This script takes both, and deletes nothing:

    python3 scripts/history_waiver_owner.py preflight [--offline] [--bundle FILE] [--record]
                                                  # before step 3: GO or NO-GO, each check named
    python3 scripts/history_waiver_owner.py bundle FILE  # after step 2: can the branch be put back from this file
    python3 scripts/history_waiver_owner.py postdelete [--offline]
                                                  # after step 4: is the removal whole, what is left
    python3 scripts/history_waiver_owner.py rehearse-runbook
                                                  # the runbook's command lines, as printed, in a scratch remote and clone
    python3 scripts/history_waiver_owner.py order # offline, writes nothing: which rehearsal to rerun, and in which order
    python3 scripts/history_waiver_owner.py render
    python3 scripts/history_waiver_owner.py check # offline; in `make validate` through the tests

`preflight` and `postdelete` read and write nothing unless `--record` is given, which stores the
preflight's result in `docs/HISTORY-WAIVER-OWNER-CHECK.json`. Their network use is one
`git ls-remote` and GET requests to GitHub's REST API. `rehearse-runbook` reads the command lines
out of the rendered runbook, so what it runs is what an owner would paste; every one of them runs
in a scratch clone whose only remote is a scratch bare repository, with git restricted to the
`file` transport. The one command line here that deletes a ref is the runbook's own step 3, and
its target is that scratch remote.

`docs/HISTORY-WAIVER-OWNER-CHECK.md` is rendered from the JSON and from nothing else.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import history_waiver_cleanup as hwc  # noqa: E402
import history_waiver_followup as hwf  # noqa: E402
import post_delete_cascade as pdc  # noqa: E402
import secret_scan  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
REPORT_JSON = Path("docs/HISTORY-WAIVER-OWNER-CHECK.json")
REPORT_MD = Path("docs/HISTORY-WAIVER-OWNER-CHECK.md")
SCHEMA = 1
SECTIONS = ("preflight", "runbook_rehearsal")
NOT_GITHUB = "(not a GitHub URL)"


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _porcelain(root: Path) -> list[str]:
    return sorted(line[3:] for line in hwc._git(root, "status", "--porcelain").splitlines())


def _is_ancestor(root: Path, commit: str) -> bool | None:
    """None when the clone does not hold the commit (a shallow clone)."""
    if not hwc._exists(root, commit):
        return None
    return hwc._run(root, "merge-base", "--is-ancestor", commit, "HEAD").returncode == 0


# --- the runbook, as printed -----------------------------------------------------------------------

_STEP = re.compile(r"^(\d+)\. ")
RESTORE = "restore"
NOT_RUN = "6"  # reads GitHub and the Hub for a commit GitHub has; its lines are in the digest, not in the record


def runbook_commands(page: str) -> dict[str, list[str]]:
    """Step number -> the command lines of its code block, from the rendered cleanup page.

    The block under "Putting the branch back" is keyed `restore`. Lines are returned as printed,
    trailing comment included: `expected_in` reads the comment, `bash` ignores it."""
    found: dict[str, list[str]] = {}
    key: str | None = None
    inside = in_runbook = False
    for raw in page.splitlines():
        if raw.startswith("## "):
            in_runbook = raw.strip() == "## Owner runbook"
            key = None
            continue
        if not in_runbook:
            continue
        line = raw.strip()
        if line.startswith("### "):
            key = RESTORE if line == "### Putting the branch back" else None
            continue
        if line == "```":
            inside = not inside
            continue
        match = _STEP.match(raw)
        if match and not inside:
            key = match.group(1)
            continue
        if inside and key is not None and line:
            found.setdefault(key, []).append(line)
    return found


def expected_in(line: str) -> str | None:
    """The value a `# expect <value>` comment names."""
    match = re.search(r"#\s*expect\s+(\S+)", line)
    return match.group(1) if match else None


def current_runbook(root: Path) -> dict[str, list[str]]:
    path = root / hwc.REPORT_MD
    return runbook_commands(path.read_text()) if path.exists() else {}


def runbook_digest(commands: dict[str, list[str]]) -> str:
    return _sha256(json.dumps(commands, sort_keys=True))


# --- preflight: before the deletion ----------------------------------------------------------------


def _quiet(call: Any, *args: Any) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = int(call(*args))
    return code, out.getvalue().strip()


def _validate_gates(root: Path, rev: str) -> list[str] | None:
    text = hwc._show(root, rev, "Makefile")
    return None if text is None else sorted(hwf.make_rules(text).get("validate", set()))


def verify_bundle(root: Path, bundle: Path, waivers: hwc.Waivers) -> dict[str, Any]:
    """Is `bundle` a copy the branch can be put back from. A scratch repository is given `HEAD`
    and nothing else, shown not to hold the waived blob, and then fetched into from the bundle."""
    verify = hwc._run(root, "bundle", "verify", str(bundle))
    heads = hwc._run(root, "bundle", "list-heads", str(bundle)).stdout.decode(errors="replace")
    tips = sorted({line.split()[0] for line in heads.splitlines() if line.strip()})
    wanted = sorted({tip for sha in waivers for ref in hwc.reachability(root, sha)["refs_reaching_blob"] for tip in ref["tips"]})
    result: dict[str, Any] = {
        "bundle_verify_exit": verify.returncode,
        "tips_in_bundle": tips,
        "tips_wanted": wanted,
        "blobs": [],
    }
    with tempfile.TemporaryDirectory(prefix="vernier-waiver-bundle-") as tmp:
        scratch = Path(tmp) / "scratch.git"
        subprocess.run(["git", "init", "-q", "--bare", str(scratch)], check=True, capture_output=True)
        hwc.quiet_background_maintenance(scratch)
        hwc._git(scratch, "fetch", "-q", "--no-tags", root.resolve().as_uri(), "+HEAD:refs/heads/head-only")
        absent_before = not any(hwc._exists(scratch, sha) for sha in waivers)
        fetched = hwc._run(scratch, "fetch", "-q", "--no-tags", str(bundle.resolve()), "+refs/*:refs/restored/*")
        for sha, waiver in sorted(waivers.items()):
            data = hwc._blob(scratch, sha)
            result["blobs"].append({"blob": sha, "restored": data is not None, "sha256_as_pinned": data is not None and hashlib.sha256(data).hexdigest() == waiver.blob_sha256})
        result |= {"blob_absent_before_the_fetch": absent_before, "fetch_exit": fetched.returncode}
    result["ok"] = (
        verify.returncode == 0
        and tips == wanted
        and bool(wanted)
        and absent_before
        and fetched.returncode == 0
        and all(b["restored"] and b["sha256_as_pinned"] for b in result["blobs"])
    )
    return result


def preflight(  # noqa: C901, PLR0912, PLR0915 - one linear list of checks
    root: Path, remote: str | None, *, bundle: Path | None = None, fetch: hwf.Fetch | None = None, rerun_evidence: bool = True
) -> dict[str, Any]:
    """Everything the runbook's steps 2 and 3 rest on, asked again. `remote=None` is offline:
    the checks that need the remote are then listed as not asked, and the answer is NO-GO."""
    waivers = secret_scan.HISTORY_WAIVERS
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool | None, observed: Any, *, required: bool = True) -> None:
        checks.append({"check": name, "ok": ok, "required": required, "observed": observed})

    head = hwc._git(root, "rev-parse", "HEAD").strip()
    add("the waiver table holds an entry, so there is something to remove", bool(waivers), sorted(waivers))
    dirty = _porcelain(root)
    add("the work tree is clean: step 5 commits with `git add -A`", not dirty, dirty[:10])

    cleanup = json.loads((root / hwc.REPORT_JSON).read_text()) if (root / hwc.REPORT_JSON).exists() else {}
    followup = hwf.load(root)
    own = load(root)
    if rerun_evidence:
        code, said = _quiet(hwc.check, root, waivers)
        add("the cleanup evidence recomputed in this clone equals the committed report, and its rehearsal passes", code == 0, {"exit": code, "said": said[-300:]})
    else:
        add("the cleanup evidence recomputed in this clone equals the committed report, and its rehearsal passes", None, "not rerun")
    code, said = _quiet(hwf.check, root)
    add("the follow-up record is rendered from its JSON and holds no failed check", code == 0, {"exit": code, "said": said[-300:]})
    have = [k for k in hwf.SECTIONS if followup.get(k)]
    add("the follow-up record has all three sections", len(have) == len(hwf.SECTIONS), have)

    recorded = {
        "cleanup evidence": cleanup.get("head_commit"),
        **{f"follow-up {k}": (followup.get(k) or {}).get("head_commit") for k in hwf.SECTIONS},
    }
    lineage = {name: (None if commit is None else _is_ancestor(root, commit)) for name, commit in recorded.items()}
    add("every record is of a commit `HEAD` descends from", all(v is True for v in lineage.values()), {k: (recorded[k] or "none")[:12] for k, v in lineage.items() if v is not True})

    reh = followup.get("removal_rehearsal") or {}
    add(
        "the removal edit is the one the post-delete rehearsal ran, and that rehearsal included `make validate`",
        bool(reh) and hwf.removal_inputs_match(root, str(reh.get("removal_inputs_sha256")), reh.get("head_commit")) and bool(reh.get("validate_ran")) and bool(reh.get("all_ok")),
        {"validate_ran": reh.get("validate_ran"), "all_ok": reh.get("all_ok")},
    )
    then = _validate_gates(root, reh["head_commit"]) if reh.get("head_commit") and hwc._exists(root, reh["head_commit"]) else None
    now = _validate_gates(root, "HEAD")
    add(
        "`make validate` runs the gates it ran when the post-delete path was rehearsed",
        then is not None and then == now,
        {"added_since": sorted(set(now or []) - set(then or [])), "dropped_since": sorted(set(then or []) - set(now or []))},
    )
    # Not required: step 1 of the runbook is this command, and the rehearsal pastes step 1. A
    # check the rehearsal's own record had to pass would keep a stale record from being renewed.
    # `check`, in `make validate`, is what fails on a stale or failed record.
    mine = own.get("runbook_rehearsal") or {}
    add(
        "the runbook's command lines are the ones rehearsed as printed, with the same removal edit",
        (
            bool(mine.get("all_ok"))
            and mine.get("runbook_sha256") == runbook_digest(current_runbook(root))
            and hwf.removal_inputs_match(root, str(mine.get("removal_inputs_sha256")), mine.get("head_commit"))
        )
        if mine
        else None,
        None if mine else "no rehearsal recorded",
        required=False,
    )

    tips = sorted({tip for sha in waivers if hwc._exists(root, sha) for ref in hwc.reachability(root, sha)["refs_reaching_blob"] for tip in ref["tips"]})
    names = sorted({ref["ref"] for sha in waivers if hwc._exists(root, sha) for ref in hwc.reachability(root, sha)["refs_reaching_blob"]})
    remote_seen: dict[str, Any] | None = None
    github_seen: dict[str, Any] | None = None
    if remote is None:
        add("the remote was read", False, "not asked (--offline)")
    else:
        remote_seen = hwc.remote_observation(root, remote, waivers)
        reaching = remote_seen["refs_reaching_a_waived_blob"]
        add(
            "on the remote, the branch the evidence names is the only ref that reaches the blob, at the tip the evidence was computed for",
            [r["ref"] for r in reaching] == [f"refs/heads/{n}" for n in names] and sorted(r["tip"] for r in reaching) == tips and bool(tips),
            reaching,
        )
        add(
            "this clone holds every tip the remote lists and no tracking ref is stale (`git fetch origin --prune` was run)",
            not remote_seen["refs_whose_tip_this_clone_lacks"] and not remote_seen["tracking_refs_not_matching_remote"],
            {"tips_lacking": remote_seen["refs_whose_tip_this_clone_lacks"], "stale_tracking_refs": remote_seen["tracking_refs_not_matching_remote"]},
        )
        if fetch is None and remote_seen["repository"] == NOT_GITHUB:
            add("GitHub's API: forks, pull requests, branch protection, compare", None, "not asked: the remote is not a GitHub repository", required=False)
        else:
            github_seen = hwf.github_section(root, remote, fetch, authenticated=None if fetch is None else False)
            for key, value in github_seen["verdict"].items():
                add(f"GitHub's API: {key.replace('_', ' ')}", bool(value), github_seen.get("repository_status") if key == "api_answered" else None)

    bundle_seen: dict[str, Any] | None = None
    if bundle is not None:
        bundle_seen = verify_bundle(root, bundle, waivers)
        add("the bundle verifies, holds the tip, and gives the waived blob back to a repository that lacked it", bundle_seen["ok"], {k: v for k, v in bundle_seen.items() if k != "ok"})

    asked_remote = remote is not None
    go = all(c["ok"] is True for c in checks if c["required"])
    since: dict[str, Any] = {}
    if reh.get("head_commit") and hwc._exists(root, reh["head_commit"]):
        changed = [p for p in hwc._git(root, "diff", "--name-only", reh["head_commit"], "HEAD").splitlines() if p]
        since = {
            "commits": int(hwc._git(root, "rev-list", "--count", f"{reh['head_commit']}..HEAD").strip()),
            "files_changed": len(changed),
            "of_which_code_or_gates": sorted(p for p in changed if p.startswith(("scripts/", "tests/", "src/", ".github/")) or p in ("Makefile", "pyproject.toml", "constraints.txt")),
        }
    return {
        "generated_by": "scripts/history_waiver_owner.py preflight" + ("" if remote else " --offline") + (" --bundle" if bundle else ""),
        "observed_at": _now(),
        "head_commit": head,
        "remote_read": asked_remote,
        "repository": remote_seen["repository"] if remote_seen else None,
        "remote_refs_listed": remote_seen["refs_listed"] if remote_seen else None,
        "remote_listing_sha256": remote_seen["listing_sha256"] if remote_seen else None,
        "github_authenticated": github_seen["authenticated"] if github_seen else None,
        "branches": names,
        "tips": tips,
        "checks": checks,
        "checks_failed": [c["check"] for c in checks if c["required"] and c["ok"] is not True],
        "checks_not_required": [c["check"] for c in checks if not c["required"]],
        "since_the_post_delete_rehearsal": since,
        "bundle_checked": bundle is not None,
        "go": bool(go),
    }


def print_preflight(result: dict[str, Any], commands: dict[str, list[str]]) -> None:
    for c in result["checks"]:
        mark = {True: "ok  ", False: "FAIL", None: "--  "}[c["ok"]]
        tail = "" if c["ok"] is True or c["observed"] in (None, [], {}) else f"  [{json.dumps(c['observed'])[:400]}]"
        print(f"  {mark} {c['check']}{'' if c['required'] else ' (not required for a GO)'}{tail}")
    since = result["since_the_post_delete_rehearsal"]
    if since:
        print(
            f"  note: HEAD is {since['commits']} commit(s) past the commit the post-delete path was rehearsed on; "
            f"{since['files_changed']} file(s) differ, {len(since['of_which_code_or_gates'])} of them code or gate configuration."
        )
    if result["go"]:
        print("history-waiver-owner: GO. Every check holds. This command deleted nothing; the next steps are the owner's:")
        for step in ("2", "3"):
            for line in commands.get(step, []):
                print(f"    {line}")
        print(f"  then steps 4 to 6 of {hwc.REPORT_MD}.")
    else:
        print(f"history-waiver-owner: NO-GO, {len(result['checks_failed'])} required check(s) do not hold. Do not delete the branch.", file=sys.stderr)


# --- postdelete: after `make waiver-removal` ------------------------------------------------------


def postdelete(root: Path, remote: str | None, *, fetch: hwf.Fetch | None = None) -> dict[str, Any]:  # noqa: PLR0915
    """Is the removal whole, and which of the runbook's later steps are still to do.

    Reads the files at `root`, not the imported scan table: this is run in the tree the removal
    left, and by the rehearsal on a scratch clone."""
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool | None, observed: Any) -> None:
        checks.append({"check": name, "ok": ok, "observed": observed})

    scan_text = (root / hwc.SCAN_PATH).read_text()
    emptied = hwc.waiver_table_is_empty(scan_text)
    add("`HISTORY_WAIVERS` in scripts/secret_scan.py is empty", emptied, None)
    report = json.loads((root / hwc.REPORT_JSON).read_text()) if (root / hwc.REPORT_JSON).exists() else {}
    post = report.get("post_delete") or {}
    add("the cleanup report holds the removal's own observation and is rendered from its JSON", bool(post) and (root / hwc.REPORT_MD).read_text() == hwc.render(report), None)
    blobs = sorted(post.get("waivers_removed", []))
    add("the report names the blob the waiver was for", bool(blobs), blobs)
    refs = hwc._refs(root)
    reaching = sorted(ref for ref, tip in refs.items() if any(hwc._exists(root, sha) and sha in hwc._objects(root, tip) for sha in blobs))
    add("no ref in this clone reaches that blob", not reaching, reaching)
    remote_reaching: list[str] | None = None
    lacking: list[str] | None = None
    if remote is None:
        add("no ref on the remote reaches that blob", None, "not asked (--offline)")
    else:
        listed = hwc.ls_remote(root, remote)
        lacking = sorted(ref for ref, tip in listed.items() if not hwc._exists(root, tip))
        remote_reaching = sorted(ref for ref, tip in listed.items() if hwc._exists(root, tip) and any(sha in hwc._objects(root, tip) for sha in blobs))
        add("no ref on the remote reaches that blob, and this clone holds every tip the remote lists", not remote_reaching and not lacking, {"reaching": remote_reaching, "tips_lacking": lacking})
    findings, n_blobs, _ = secret_scan.scan_history(root, {})
    work, _ = secret_scan.scan_worktree(root)
    add("the history scan with no waiver reports nothing, and neither does the work tree", not findings and not work, {"text_blobs": n_blobs, "findings": len(findings) + len(work)})
    add("the spent patch file is gone", not (root / hwc.PATCH_PATH).exists(), None)
    decisions = (root / hwc.DECISIONS_DOC).read_text() if (root / hwc.DECISIONS_DOC).exists() else ""
    entry = post.get("decision")
    add("the decision entry the removal wrote is in docs/DECISIONS.md", bool(entry) and re.search(rf"^## {entry} — The history waiver is removed", decisions, re.M) is not None, entry)
    privacy = (root / hwc.PRIVACY_DOC).read_text() if (root / hwc.PRIVACY_DOC).exists() else ""
    add("docs/PRIVACY-CI.md no longer describes a branch that needs a waiver", "## History waivers and the branch that needs one" not in privacy and "## History waivers" in privacy, None)

    served: bool | None = None
    repository = hwc._public_url(hwc._git(root, "remote", "get-url", remote).strip()) if remote else None
    if remote and (fetch is not None or repository != NOT_GITHUB):
        ask = fetch or hwf.github_fetch((repository or "").removeprefix("https://github.com/"), os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"))
        served = any(ask(f"/git/blobs/{sha}")[0] == 200 for sha in blobs)

    dirty = _porcelain(root)
    freshness = root / "scripts" / "snapshot_freshness.py"
    stale: bool | None = None
    if freshness.exists():
        stale = subprocess.run([sys.executable, str(freshness)], cwd=root, capture_output=True, check=False).returncode != 0
    left = []
    if dirty:
        left.append("step 5: `make space-stats`, commit, push (the work tree has uncommitted changes)")
    if stale or stale is None or dirty:
        left.append("step 6: retake the two dated snapshots on the pushed commit, commit them, `make validate`")
    required = [c for c in checks if c["ok"] is not None]
    return {
        "generated_by": "scripts/history_waiver_owner.py postdelete" + ("" if remote else " --offline"),
        "observed_at": _now(),
        "head_commit": hwc._git(root, "rev-parse", "HEAD").strip(),
        "remote_read": remote is not None,
        "checks": checks,
        "checks_failed": [c["check"] for c in checks if c["ok"] is False],
        "uncommitted_paths": len(dirty),
        "snapshots_stale": stale,
        "blob_still_served_by_github_api": served,
        "steps_left": left,
        "removal_whole": emptied and all(c["ok"] for c in required),
    }


def print_postdelete(result: dict[str, Any]) -> None:
    for c in result["checks"]:
        mark = {True: "ok  ", False: "FAIL", None: "--  "}[c["ok"]]
        tail = "" if c["ok"] is True or c["observed"] in (None, [], {}) else f"  [{json.dumps(c['observed'])[:400]}]"
        print(f"  {mark} {c['check']}{tail}")
    if result["blob_still_served_by_github_api"] is not None:
        print(f"  note: GitHub's API still serves the blob by id: {'yes' if result['blob_still_served_by_github_api'] else 'no'} (not a check; see the limits in {hwc.REPORT_MD}).")
    if result["removal_whole"]:
        print("history-waiver-owner: the removal is whole" + ("." if result["remote_read"] else " as far as this clone shows; the remote was not read."))
        for item in result["steps_left"]:
            print(f"  still to do: {item}")
        if not result["steps_left"]:
            print("  nothing left: the tree is committed and the snapshots describe it.")
    else:
        print(f"history-waiver-owner: the removal is NOT whole, {len(result['checks_failed'])} check(s) fail.", file=sys.stderr)


# --- the runbook's command lines, run as printed, in a scratch remote and clone --------------------


_MAKE_INHERITED = ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "MAKEOVERRIDES", "MAKE_TERMOUT", "MAKE_TERMERR")


def _scratch_env() -> dict[str, str]:
    env = {**os.environ, "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ.get('PATH', '')}"}
    # A pasted command is judged as the owner types it in a shell, not as a recursive recipe of
    # whichever make invocation happened to run the tests. GNU make otherwise inherits MAKELEVEL
    # or -w through MAKEFLAGS and prints Entering/Leaving lines carrying the scratch path.
    for name in ("GITHUB_TOKEN", "GH_TOKEN", "HF_TOKEN", *_MAKE_INHERITED):
        env.pop(name, None)
    return env | {
        "GIT_AUTHOR_NAME": "rehearsal", "GIT_AUTHOR_EMAIL": "rehearsal@example.invalid",
        "GIT_COMMITTER_NAME": "rehearsal", "GIT_COMMITTER_EMAIL": "rehearsal@example.invalid",
        # Nothing below can reach a network remote: git may use the file transport and no other.
        "GIT_ALLOW_PROTOCOL": "file", "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
    }  # fmt: skip


SCRATCH_PATH_PLACEHOLDER = "<scratch>"


def _portable_output(text: str, scratch: Path) -> str:
    """Captured output with the rehearsal's ephemeral directory replaced by a stable label.

    The path is where the scratch happened to be, not part of what the pasted line means. Git and
    make spell it differently (remote URL, working directory, bundle error), so exact replacement
    is done before any output is recorded rather than each consumer guessing at tool formatting.
    """
    for path in dict.fromkeys((str(scratch), str(scratch.resolve()))):
        text = text.replace(path, SCRATCH_PATH_PLACEHOLDER)
    return text


def _only_remote_is(work: Path, bare: Path) -> bool:
    """The guard every pasted line runs behind: the scratch clone has one remote, it is the
    scratch bare repository, and it has no separate push URL."""
    remotes = hwc._git(work, "remote").split()
    if remotes != ["origin"]:
        return False
    url = hwc._git(work, "remote", "get-url", "origin").strip()
    push = hwc._git(work, "remote", "get-url", "--push", "origin").strip()
    return Path(url).resolve() == bare.resolve() and push == url


def rehearse_runbook(root: Path) -> dict[str, Any]:  # noqa: PLR0915 - one linear script
    """Paste the runbook's steps 1 to 5 and its way back into a scratch clone, line by line.

    Step 6 is not run: it reads GitHub and the Hub for a commit GitHub has, and a scratch remote
    is not GitHub. The tree under test is `HEAD` as committed."""
    waivers = secret_scan.HISTORY_WAIVERS
    commands = current_runbook(root)
    steps: list[dict[str, Any]] = []

    def step(name: str, expect: str, observed: Any, ok: bool) -> None:
        steps.append({"step": name, "expect": expect, "observed": observed, "ok": bool(ok)})

    record: dict[str, Any] = {
        "generated_by": "scripts/history_waiver_owner.py rehearse-runbook",
        "observed_at": _now(),
        "head_commit": hwc._git(root, "rev-parse", "HEAD").strip(),
        "worktree_clean": hwc._git(root, "status", "--porcelain").strip() == "",
        "removal_inputs_sha256": hwf.removal_inputs_digest(root),
        "runbook_sha256": runbook_digest(commands),
        "commands": {key: lines for key, lines in commands.items() if key != NOT_RUN},
        "python": ".".join(str(n) for n in sys.version_info[:3]),
        "git": subprocess.run(["git", "--version"], capture_output=True, text=True, check=True).stdout.strip().removeprefix("git version "),
        "output_path_normalization": (
            f"exact occurrences of the scratch temporary directory are recorded as {SCRATCH_PATH_PLACEHOLDER}"
        ),
    }
    env = _scratch_env()
    with tempfile.TemporaryDirectory(prefix="vernier-waiver-runbook-") as tmp:
        bare, work = Path(tmp) / "remote.git", Path(tmp) / "work"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "scratch-unused", str(bare)], check=True, capture_output=True)
        hwc.quiet_background_maintenance(bare)
        specs: dict[str, str] = {}
        source = hwc._refs(root)
        for ref in sorted(source, key=lambda r: (not r.startswith("refs/remotes/"), r)):
            dest = ref if ref.startswith("refs/tags/") else f"refs/heads/{hwc.short_ref(ref)}"
            specs.setdefault(dest, ref)
        hwc._git(bare, "fetch", "-q", "--no-tags", root.resolve().as_uri(), *[f"+{src}:{dest}" for dest, src in sorted(specs.items())])
        hwc._git(bare, "fetch", "-q", "--no-tags", root.resolve().as_uri(), "+HEAD:refs/heads/under-test")
        hwc._git(bare, "symbolic-ref", "HEAD", "refs/heads/under-test")
        doomed = {ref: tip for ref, tip in hwc._refs(bare).items() if any(sha in hwc._objects(bare, tip) for sha in waivers)}
        record["scratch_remote_refs"] = len(hwc._refs(bare))
        record["refs_reaching_the_blob_on_the_scratch_remote"] = [hwc.short_ref(ref) for ref in sorted(doomed)]
        subprocess.run(["git", "clone", "-q", "--no-local", str(bare), str(work)], check=True, capture_output=True, env=env)
        hwc.quiet_background_maintenance(work)

        def paste(key: str) -> list[int]:
            """Run the step's lines in order, each through bash, in the scratch clone."""
            if not _only_remote_is(work, bare):
                raise RuntimeError("the scratch clone's remote is not the scratch repository; nothing was run")
            codes = []
            for line in commands.get(key, []):
                done = subprocess.run(["bash", "-c", line], cwd=work, capture_output=True, text=True, check=False, env=env)
                outputs[key].append(_portable_output(done.stdout + done.stderr, Path(tmp)))
                codes.append(done.returncode)
            return codes

        outputs: dict[str, list[str]] = {k: [] for k in commands}
        scan = [sys.executable, str(work / hwc.SCAN_PATH), "--history"]

        def reaching(repo: Path) -> list[str]:
            return sorted(hwc.short_ref(ref) for ref, tip in hwc._refs(repo).items() if any(hwc._exists(repo, sha) and sha in hwc._objects(repo, tip) for sha in waivers))

        codes = paste("1")
        wanted = next((expected_in(line) for line in commands.get("1", []) if expected_in(line)), None)
        printed = outputs["1"][-1].strip() if outputs.get("1") else ""
        step(
            "step 1 as printed", "every line exits 0 and the last prints the tip the page expects",
            {"exits": codes, "tip_as_expected": printed == wanted, "said": "\n".join(outputs["1"])[-1200:]},
            bool(codes) and not any(codes) and wanted is not None and printed == wanted,
        )

        codes = paste("2")
        bundles = sorted(p.name for p in Path(tmp).glob("*.bundle"))
        heads = hwc._run(work, "bundle", "list-heads", str(Path(tmp) / bundles[0])).stdout.decode().split() if bundles else []
        step(
            "step 2 as printed",
            "every line exits 0; one bundle file beside the clone, holding the tip under the name the way back fetches",
            {"exits": codes, "bundle": bundles, "heads": heads},
            bool(codes) and not any(codes) and len(bundles) == 1 and heads[:1] == [wanted] and len(heads) == 2 and any(heads[1] in line for line in commands.get(RESTORE, [])),
        )

        early = paste("4")
        step("step 4 pasted before step 3", "refused: a non-zero exit and no file changed", {"exits": early, "changed": _porcelain(work)}, bool(early) and all(early) and not _porcelain(work))

        # The lease: move the branch on the scratch remote, as a push by someone else would.
        ref, tip = next(iter(doomed.items())) if len(doomed) == 1 else ("", "")
        moved = hwc._git(bare, "rev-parse", f"{tip}~1").strip() if tip else ""
        if tip:
            hwc._git(bare, "update-ref", ref, moved)
        delete_line, *after = commands.get("3", [""])
        refused = subprocess.run(["bash", "-c", delete_line], cwd=work, capture_output=True, text=True, check=False, env=env) if tip and _only_remote_is(work, bare) else None
        still = hwc._refs(bare).get(ref)
        step(
            "step 3's delete, pasted after the branch moved on the scratch remote",
            "refused by the lease: a non-zero exit and the branch still there",
            {"exit": refused.returncode if refused else None, "branch_still_on_the_scratch_remote": still == moved and bool(moved), "said_stale": bool(refused) and "stale info" in (refused.stderr if refused else "")},
            refused is not None and refused.returncode != 0 and still == moved,
        )
        if tip:
            hwc._git(bare, "update-ref", ref, tip)

        codes = paste("3")
        step(
            "step 3 as printed",
            "every line exits 0; no ref of the scratch remote or of the scratch clone reaches the blob",
            {"exits": codes, "scratch_remote": reaching(bare), "scratch_clone": reaching(work)},
            len(codes) == 1 + len(after) and not any(codes) and not reaching(bare) and not reaching(work),
        )

        removal_files = sorted(str(p) for p in (hwc.SCAN_PATH, hwc.PRIVACY_DOC, hwc.HANDOFF_DOC, hwc.DECISIONS_DOC, hwc.REPORT_JSON, hwc.REPORT_MD, hwc.PATCH_PATH))
        cascade_before = pdc.output_hashes(work)
        codes = paste("4")
        cascade_after = pdc.output_hashes(work)
        changed = _porcelain(work)
        shape = pdc.post_removal_file_shape(changed, removal_files, cascade_before, cascade_after)
        step(
            "step 4 as printed",
            "every line exits 0; every removal-edit file changes, no unrelated file changes, cascade outputs move exactly when their bytes differ, and the postdelete check passes on the tree it leaves",
            {"exits": codes, "changed": changed, "shape": shape, "table_empty": hwc.waiver_table_is_empty((work / hwc.SCAN_PATH).read_text())},
            bool(codes) and not any(codes) and shape["ok"] and hwc.waiver_table_is_empty((work / hwc.SCAN_PATH).read_text()),
        )
        after_removal = postdelete(work, "origin")
        step(
            "postdelete, called on the tree step 4 leaves",
            "the removal is whole; steps 5 and 6 are listed as still to do",
            {"removal_whole": after_removal["removal_whole"], "checks_failed": after_removal["checks_failed"], "steps_left": len(after_removal["steps_left"])},
            after_removal["removal_whole"] and len(after_removal["steps_left"]) == 2,
        )

        codes = paste("5")
        pushed = hwc._refs(bare).get("refs/heads/under-test") == hwc._git(work, "rev-parse", "HEAD").strip()
        step(
            "step 5 as printed",
            "every line exits 0; the scan prints no WAIVED line; the work tree is clean and the scratch remote has the commit",
            {"exits": codes, "waived_lines": outputs["5"][0].count("WAIVED") if outputs.get("5") else None, "clean": not _porcelain(work), "pushed": pushed},
            bool(codes) and not any(codes) and "WAIVED" not in outputs["5"][0] and not _porcelain(work) and pushed,
        )
        committed = postdelete(work, "origin")
        step(
            "postdelete, called after step 5",
            "the removal is whole; only step 6 is left, because the dated snapshots no longer describe the tree",
            {"removal_whole": committed["removal_whole"], "snapshots_stale": committed["snapshots_stale"], "steps_left": len(committed["steps_left"])},
            committed["removal_whole"] and committed["snapshots_stale"] is True and len(committed["steps_left"]) == 1,
        )

        codes = paste(RESTORE)
        back = hwc._refs(bare).get(ref)
        data = {sha: hwc._blob(bare, sha) for sha in waivers}
        same = all(d is not None and hashlib.sha256(d).hexdigest() == waivers[sha].blob_sha256 for sha, d in data.items())
        step(
            "\"Putting the branch back\" as printed, from the bundle step 2 wrote",
            "every line exits 0; the scratch remote has the branch at the same tip and the blob with the pinned SHA-256",
            {"exits": codes, "same_tip": back == tip and bool(tip), "blob_as_pinned": same},
            bool(codes) and not any(codes) and back == tip and bool(tip) and same,
        )
        refuses = subprocess.run(scan, cwd=work, capture_output=True, text=True, check=False, env=env)
        step("the scan once the branch is back and the table is empty", "exit 1: it refuses the blob again", {"exit": refuses.returncode}, refuses.returncode == 1)
        hwc._git(work, "checkout", "-q", "HEAD~1", "--", str(hwc.SCAN_PATH))
        passes = subprocess.run(scan, cwd=work, capture_output=True, text=True, check=False, env=env)
        step(
            "the scan with the table restored from the commit before the removal",
            "exit 0, the waived finding printed as WAIVED",
            {"exit": passes.returncode, "waived": passes.stdout.count("WAIVED") > 0},
            passes.returncode == 0 and "WAIVED" in passes.stdout,
        )
    record["steps"] = steps
    record["all_ok"] = all(s["ok"] for s in steps)
    return record


# --- the two rehearsals, and the order they can be retaken in ----------------------------------------

POST_DELETE, RUNBOOK = "make waiver-followup-rehearse", "make waiver-runbook-rehearse"


def post_delete_rehearsal_problems(root: Path) -> list[str]:
    """Why the post-delete rehearsal (`docs/HISTORY-WAIVER-FOLLOWUP.md`, section 3) is not of this
    checkout. The comparisons are `history_waiver_followup.check`'s own, restricted to that section."""
    reh = hwf.load(root).get("removal_rehearsal")
    if not reh:
        return ["not recorded"]
    problems = [f"step '{s['step']}' was not as expected" for s in reh["steps"] if not s["ok"]]
    if not reh.get("validate_ran"):
        problems.append("`make validate` was not part of the run")
    if secret_scan.HISTORY_WAIVERS:
        if not hwf.removal_inputs_match(root, reh["removal_inputs_sha256"], reh.get("head_commit")):
            problems.append("the removal edit changed since it was rehearsed")
        problems.extend(hwf.rehearsed_entry_problems(root, reh))
        if _is_ancestor(root, reh["head_commit"]) is False:
            problems.append("it was observed on a commit that is not in HEAD's history")
    return problems


def runbook_rehearsal_problems(root: Path) -> list[str]:
    """Why the runbook rehearsal (section 2 of this script's page) is not of this checkout."""
    reh = load(root).get("runbook_rehearsal")
    if not reh:
        return ["not recorded"]
    problems = [f"step '{s['step']}' was not as expected" for s in reh["steps"] if not s["ok"]]
    if secret_scan.HISTORY_WAIVERS:
        if reh["runbook_sha256"] != runbook_digest(current_runbook(root)):
            problems.append("the runbook prints other command lines than the ones rehearsed")
        if not hwf.removal_inputs_match(root, reh["removal_inputs_sha256"], reh.get("head_commit")):
            problems.append("the removal edit changed since it was rehearsed")
        if _is_ancestor(root, reh["head_commit"]) is False:
            problems.append("it was observed on a commit that is not in HEAD's history")
    return problems


def retake_order(post_delete: list[str], runbook: list[str]) -> dict[str, Any]:
    """Which rehearsal to rerun, and in which order (D168).

    Each rehearsal reads the other's record, and they do not read it the same way. The runbook
    rehearsal pastes step 1, the preflight, whose GO needs the post-delete rehearsal to be of the
    removal edit and of `docs/DECISIONS.md` as they stand. The post-delete rehearsal runs the
    test suite on the tree the removal leaves; there the waiver table is empty, so the suite asks
    of the runbook record only that it exists and holds no failed step, not that its digests are
    current. So a runbook record that is merely stale does not block the post-delete rehearsal,
    and the post-delete rehearsal goes first whenever both are stale. The one state with no order
    is a stale post-delete record with no usable runbook record at all: neither can pass first."""
    usable = not runbook or all(p.startswith(("the runbook prints", "the removal edit", "it was observed")) for p in runbook)
    if not post_delete and not runbook:
        order: list[str] = []
        why = "both records are of this checkout"
    elif not post_delete:
        order = [RUNBOOK]
        why = "the post-delete record is of this checkout, so the preflight the runbook's step 1 pastes can answer GO"
    elif usable:
        order = [POST_DELETE] + ([RUNBOOK] if runbook else [])
        why = "the runbook record exists and holds no failed step, which is all the suite asks of it on the tree the removal leaves"
    else:
        order = []
        why = (
            "no order: the post-delete rehearsal's test suite needs a runbook record with no failed step, and the runbook "
            "rehearsal's preflight needs a current post-delete record. Go back to a commit where the post-delete record "
            f"was current, run `{RUNBOOK}` there, commit its record, and bring the later commits on top"
        )
    return {"post_delete_problems": post_delete, "runbook_problems": runbook, "order": order, "blocked": bool(post_delete) and not usable, "why": why}


def print_order(result: dict[str, Any]) -> None:
    for name, key in (("post-delete rehearsal", "post_delete_problems"), ("runbook rehearsal", "runbook_problems")):
        print(f"  {name}: {'; '.join(result[key]) or 'of this checkout'}")
    if result["blocked"]:
        print(f"history-waiver-owner: {result['why']}.", file=sys.stderr)
    elif result["order"]:
        print(f"history-waiver-owner: rerun, in this order, committing each record before the next: {', then '.join(f'`{c}`' for c in result['order'])} ({result['why']}).")
    else:
        print(f"history-waiver-owner: nothing to rerun: {result['why']}.")


# --- record, rendering, offline check ---------------------------------------------------------------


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
    return "not asked" if value is None else "yes" if value else "**no**"


def _cell(value: Any) -> str:
    return "" if value in (None, [], {}) else f"`{json.dumps(value)}`"


def render(report: dict[str, Any]) -> str:
    o: list[str] = []
    w = o.append
    w("# History waiver: the owner's steps, checked by a program\n")
    w(
        "<!-- Rendered by scripts/history_waiver_owner.py from docs/HISTORY-WAIVER-OWNER-CHECK.json. Do not edit: "
        "tests/test_history_waiver_owner.py fails if this file is not that rendering. -->\n"
    )
    w(
        "`docs/HISTORY-WAIVER-CLEANUP.md` has the runbook; `docs/HISTORY-WAIVER-FOLLOWUP.md` has the steps after the "
        "deletion run through `make validate`. This page holds two further records. No branch was deleted and no "
        "history was rewritten to produce either: the deletion is the owner's (step 3 of the runbook), and the one "
        "delete this page reports was of a branch of a scratch repository made for the purpose.\n"
    )

    pre = report.get("preflight")
    w("## 1. Preflight: is it safe to delete today\n")
    if not pre:
        w("Not recorded. `make waiver-owner-preflight` prints it; `python3 scripts/history_waiver_owner.py preflight --record` stores it.\n")
    else:
        w(
            f"`{pre['generated_by']}` at {pre['observed_at']} on commit `{pre['head_commit']}`"
            + (f", against {pre['repository']} ({pre['remote_refs_listed']} refs listed, listing SHA-256 `{pre['remote_listing_sha256']}`)" if pre["remote_read"] else ", offline")
            + ". It wrote nothing but this record.\n"
        )
        w("| Check | Holds | Observed where it does not |\n|---|---|---|")
        for c in pre["checks"]:
            w(f"| {c['check']}{'' if c['required'] else ' (not required for a GO)'} | {_yes(c['ok'])} | {'' if c['ok'] is True else _cell(c['observed'])} |")
        w("")
        w(f"Answer: **{'GO' if pre['go'] else 'NO-GO'}**. Branch: {', '.join(f'`{b}`' for b in pre['branches']) or 'none'}, tip {', '.join(f'`{t}`' for t in pre['tips']) or 'none'}.\n")
        since = pre["since_the_post_delete_rehearsal"]
        if since:
            w(
                f"The commit this ran on is {since['commits']} commit(s) past the one the post-delete path was "
                f"rehearsed on (`docs/HISTORY-WAIVER-FOLLOWUP.md`, section 3); {since['files_changed']} file(s) differ, "
                f"{len(since['of_which_code_or_gates'])} of them code or gate configuration"
                + (": " + ", ".join(f"`{p}`" for p in since["of_which_code_or_gates"]) if since["of_which_code_or_gates"] else "")
                + ".\n"
            )
        w(
            "What a GO means. On that day, at that commit: the evidence recomputes, the records are of this history, "
            "`make validate` has the gates the rehearsal saw, the page's command lines are the rehearsed ones, the "
            "remote has the branch at the verified tip and nothing else reaching the blob, and GitHub lists no fork "
            "and no pull request. It is a reading, not a lock: a fork made a minute later is not in it, which is why "
            "step 1 of the runbook runs it again and step 3 carries a lease. A GO recorded here goes stale with the "
            "next commit; the owner's own run is the one that counts.\n"
        )

    reh = report.get("runbook_rehearsal")
    w("## 2. The runbook's command lines, pasted as printed\n")
    if not reh:
        w("Not run. `make waiver-runbook-rehearse` runs it (offline; several minutes).\n")
    else:
        w(
            f"Run at {reh['observed_at']} on commit `{reh['head_commit']}` (work tree clean: "
            f"{'yes' if reh['worktree_clean'] else 'no'}), Python {reh['python']}, git {reh['git']}, by `{reh['generated_by']}`. "
            f"The command lines were read out of the rendered runbook and run one by one through `bash` in a scratch "
            f"clone whose only remote was a scratch bare repository of {reh['scratch_remote_refs']} refs; git was "
            "restricted to the `file` transport. Reaching the blob there before step 3: "
            f"{', '.join(f'`{r}`' for r in reh['refs_reaching_the_blob_on_the_scratch_remote']) or 'nothing'}.\n"
        )
        if reh.get("output_path_normalization"):
            w(f"Captured command output is normalized before it is recorded: {reh['output_path_normalization']}.\n")
        w("| Step | Expected | Observed | OK |\n|---|---|---|---|")
        for s in reh["steps"]:
            w(f"| {s['step']} | {s['expect']} | `{json.dumps(s['observed'])}` | {_yes(s['ok'])} |")
        w("")
        w(f"Every step as expected: {_yes(reh['all_ok'])}.\n")
        w("The lines that were run:\n")
        for key in sorted(reh["commands"], key=lambda k: (k == RESTORE, k)):
            w(f"- {'the way back' if key == RESTORE else f'step {key}'}:\n")
            w("  ```")
            o.extend(f"  {line}" for line in reh["commands"][key])
            w("  ```")
        w("")
        w(
            f"Digest of the runbook's command lines, step {NOT_RUN}'s included: `{reh['runbook_sha256']}`; of the removal edit: `{reh['removal_inputs_sha256']}`. "
            "`make validate` fails if the runbook prints other lines, or the removal edit changes, and this record "
            "does not.\n"
        )
        w(
            "Limits. A scratch bare repository is not GitHub: it has no branch protection, no pull-request refs and "
            "no credentials, so what step 3 was shown to do is delete under a lease and refuse when the lease is "
            "stale, in git itself. Step 6 was not run. `make validate` was not run here; section 3 of "
            "`docs/HISTORY-WAIVER-FOLLOWUP.md` is the run that includes it. The last two rows put the table back by "
            "checking the file out of the previous commit, which is one way to do what the runbook asks; the "
            "decision entry a real reversal needs was not written. The run is of one commit.\n"
        )
    return "\n".join(o)


def check(root: Path) -> int:
    """Offline. The page is the rendering; no recorded step failed; a recorded preflight that
    read the remote said GO; the rehearsal is of the runbook and the removal edit as they stand."""
    report = load(root)
    problems: list[str] = []
    if not (root / REPORT_MD).exists() or (root / REPORT_MD).read_text() != render(report):
        problems.append(f"{REPORT_MD} is not the rendering of {REPORT_JSON}")
    pre, reh = (report.get(k) for k in SECTIONS)
    if pre:
        problems.extend(f"preflight: '{name}' did not hold" for name in pre["checks_failed"])
        if pre["go"] != all(c["ok"] is True for c in pre["checks"] if c["required"]):
            problems.append("preflight: the recorded answer does not follow from the recorded checks")
    if reh:
        problems.extend(f"runbook rehearsal: step '{s['step']}' was not as expected" for s in reh["steps"] if not s["ok"])
        if reh["all_ok"] != all(s["ok"] for s in reh["steps"]):
            problems.append("runbook rehearsal: all_ok does not follow from the steps")
        if not hwc.waiver_table_is_empty((root / hwc.SCAN_PATH).read_text()):
            if reh["runbook_sha256"] != runbook_digest(current_runbook(root)):
                problems.append("runbook rehearsal: the runbook prints other command lines than the ones rehearsed; run `make waiver-runbook-rehearse`")
            if not hwf.removal_inputs_match(root, reh["removal_inputs_sha256"], reh.get("head_commit")):
                problems.append("runbook rehearsal: the removal edit changed since it was rehearsed; run `make waiver-runbook-rehearse`")
    for p in problems:
        print(f"history-waiver-owner: {p}", file=sys.stderr)
    if problems:
        return 1
    have = [k for k in SECTIONS if report.get(k)]
    print(f"history-waiver-owner: {len(have)} of {len(SECTIONS)} sections recorded ({', '.join(have) or 'none'}); none has a failed check.")
    return 0


def main(argv: list[str] | None = None) -> int:  # noqa: PLR0911
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    sub = parser.add_subparsers(dest="command", required=True)
    pre = sub.add_parser("preflight", help="before step 3: GO or NO-GO; deletes nothing")
    post = sub.add_parser("postdelete", help="after step 4: is the removal whole; writes nothing")
    for p in (pre, post):
        p.add_argument("--remote", default="origin")
        p.add_argument("--offline", action="store_true", help="do not read the remote; preflight then answers NO-GO")
    pre.add_argument("--bundle", type=Path, default=None, help="also verify the bundle step 2 wrote")
    pre.add_argument("--record", action="store_true", help=f"store the result in {REPORT_JSON}")
    bundle = sub.add_parser("bundle", help="after step 2: verify the bundle gives the branch and the blob back; writes nothing")
    bundle.add_argument("file", type=Path)
    sub.add_parser("rehearse-runbook", help="paste the runbook's command lines into a scratch remote and clone")
    sub.add_parser("order", help="offline, writes nothing: which rehearsal is stale and the order to rerun them in")
    sub.add_parser("render", help="re-render the .md from the committed .json")
    sub.add_parser("check", help="offline consistency of the committed record")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        if args.command == "check":
            return check(root)
        if args.command == "order":
            result = retake_order(post_delete_rehearsal_problems(root), runbook_rehearsal_problems(root))
            print_order(result)
            return 2 if result["blocked"] else 1 if result["order"] else 0
        if args.command == "postdelete":
            after = postdelete(root, None if args.offline else args.remote)
            print_postdelete(after)
            return 0 if after["removal_whole"] else 1
        report = load(root)
        if args.command == "render":
            (root / REPORT_MD).write_text(render(report))
            return 0
        if not secret_scan.HISTORY_WAIVERS:
            print("history-waiver-owner: HISTORY_WAIVERS is empty; there is nothing left to delete. `postdelete` checks the removal.")
            return 0
        if args.command == "bundle":
            seen = verify_bundle(root, args.file, secret_scan.HISTORY_WAIVERS)
            print(f"history-waiver-owner: bundle {'holds the branch and gives the waived blob back' if seen['ok'] else 'DOES NOT VERIFY'}: {json.dumps({k: v for k, v in seen.items() if k != 'ok'})}")
            return 0 if seen["ok"] else 1
        if args.command == "preflight":
            result = preflight(root, None if args.offline else args.remote, bundle=args.bundle)
            print_preflight(result, current_runbook(root))
            if args.record:
                report["preflight"] = result
                write(root, report)
                print(f"history-waiver-owner: wrote {REPORT_JSON} and {REPORT_MD}.")
            return 0 if result["go"] else 1
        report["runbook_rehearsal"] = rehearse_runbook(root)
        write(root, report)
        ok = report["runbook_rehearsal"]["all_ok"]
        print(f"history-waiver-owner: wrote {REPORT_JSON} and {REPORT_MD}; the runbook as printed: {'holds' if ok else 'DOES NOT HOLD'}.")
        return 0 if ok else 1
    except (RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"history-waiver-owner: could not run: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
