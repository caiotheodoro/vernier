"""Evidence, runbook and removal patch for the one history waiver (`docs/DECISIONS.md` D109, D123).

`scripts/secret_scan.py --history` passes only because `HISTORY_WAIVERS` names one blob that a
single side branch reaches. D109 said the branch's content is integrated and that the waiver
goes when the owner deletes the branch. This script checks the first statement without relying
on the test that D109 wrote, rehearses the deletion in a scratch clone, and prepares the second:

    python3 scripts/history_waiver_cleanup.py verify            # recompute from this clone, write the report
    python3 scripts/history_waiver_cleanup.py verify --remote   # the same, plus what `git ls-remote` shows now
    python3 scripts/history_waiver_cleanup.py verify --check    # recompute and compare with the committed report
    python3 scripts/history_waiver_cleanup.py render            # re-render the .md from the committed .json
    python3 scripts/history_waiver_cleanup.py patch [--write]   # the waiver-removal patch
    python3 scripts/history_waiver_cleanup.py apply-removal [--dry-run]

Nothing here deletes a branch, rewrites history, pushes, or changes a ref of the repository it
reads. The rehearsal runs in a throwaway clone under a temporary directory. `apply-removal`
edits tracked files in the work tree, and refuses to unless the waived blob is already
unreachable from every ref this clone and the remote have: the deletion is the owner's step.

`docs/HISTORY-WAIVER-CLEANUP.json` is the observation; `docs/HISTORY-WAIVER-CLEANUP.md` is
rendered from it and from nothing else. The `clone` part of the report is a function of the
refs the clone holds, not of the clock; `remote_observation` and `post_delete` are dated.
"""

from __future__ import annotations

import argparse
import ast
import collections
import difflib
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import post_delete_cascade as pdc  # noqa: E402
import secret_scan  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
REPORT_JSON = Path("docs/HISTORY-WAIVER-CLEANUP.json")
REPORT_MD = Path("docs/HISTORY-WAIVER-CLEANUP.md")
PATCH_PATH = Path("docs/patches/history-waiver-removal.patch")
SCAN_PATH = Path("scripts/secret_scan.py")
PRIVACY_DOC = Path("docs/PRIVACY-CI.md")
HANDOFF_DOC = Path("docs/HANDOFF.md")
DECISIONS_DOC = Path("docs/DECISIONS.md")
SCHEMA = 1

Waivers = Mapping[str, secret_scan.HistoryWaiver]


# --- git, read-only ------------------------------------------------------------------------------


def _run(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)


def _git(root: Path, *args: str) -> str:
    proc = _run(root, *args)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {proc.stderr.decode(errors='replace').strip()}")
    return proc.stdout.decode(errors="replace")


def _refs(root: Path) -> dict[str, str]:
    """Full ref name -> commit it peels to. Symbolic refs (`origin/HEAD`) are left out."""
    out = _git(root, "for-each-ref", "--format=%(refname) %(objectname) %(*objectname) %(symref)")
    refs: dict[str, str] = {}
    for line in out.splitlines():
        parts = line.split(" ")
        if len(parts) > 3 and parts[3]:
            continue
        refs[parts[0]] = parts[2] if len(parts) > 2 and parts[2] else parts[1]
    return refs


def short_ref(ref: str) -> str:
    """`refs/heads/x` and `refs/remotes/<remote>/x` are both branch `x`; a tag stays `tags/x`."""
    if ref.startswith("refs/heads/"):
        return ref[len("refs/heads/") :]
    if ref.startswith("refs/remotes/"):
        return ref.split("/", 3)[3]
    return ref[len("refs/") :] if ref.startswith("refs/") else ref


_OBJECTS_CACHE: dict[tuple[str, tuple[str, ...]], dict[str, str]] = {}


def _objects(root: Path, *revs: str) -> dict[str, str]:
    """Object id -> one path it sits at, for everything `revs` reach (commits have path '').

    Cached when every rev is a full commit id: what a commit reaches never changes."""
    if not revs:
        return {}
    key = (str(root), revs)
    if key in _OBJECTS_CACHE:
        return _OBJECTS_CACHE[key]
    found: dict[str, str] = {}
    for line in _git(root, "rev-list", "--objects", *revs).splitlines():
        sha, _, path = line.partition(" ")
        found.setdefault(sha, path)
    if all(re.fullmatch(r"[0-9a-f]{40}", rev) for rev in revs):
        _OBJECTS_CACHE[key] = found
    return found


def _blob(root: Path, sha: str) -> bytes | None:
    proc = _run(root, "cat-file", "blob", sha)
    return proc.stdout if proc.returncode == 0 else None


def _exists(root: Path, sha: str) -> bool:
    return _run(root, "cat-file", "-e", sha).returncode == 0


def _show(root: Path, rev: str, path: str) -> str | None:
    proc = _run(root, "show", f"{rev}:{path}")
    return proc.stdout.decode(errors="replace") if proc.returncode == 0 else None


# --- what the clone says about one waiver -------------------------------------------------------


def blob_facts(root: Path, sha: str, waiver: secret_scan.HistoryWaiver) -> dict[str, Any]:
    """Re-read the waived blob. Every field is recomputed from the bytes; none is copied from the
    waiver, so `pins_hold` is a comparison and not a restatement."""
    data = _blob(root, sha)
    if data is None:
        return {"present": False}
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()
    findings = list(secret_scan.scan_text(text, "blob"))
    target = lines[waiver.line - 1] if 0 < waiver.line <= len(lines) else ""
    match = secret_scan.RULES[waiver.rule].search(target)
    closes = match is not None and target[match.end() : match.end() + 1] in ('"', "'")
    git_id = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324 - git's object id
    sha256 = hashlib.sha256(data).hexdigest()
    return {
        "present": True,
        "bytes": len(data),
        "lines": len(lines),
        "git_blob_id_recomputed": git_id,
        "sha256": sha256,
        "findings": [{"rule": f.rule, "line": f.line, "digest": f.digest} for f in findings],
        "header_closed_by_its_own_quote": closes,
        "key_footer_lines": sum("-----END " in line for line in lines),
        "key_body_lines": sum(re.fullmatch(r"\s*[A-Za-z0-9+/=]{40,}\s*", line) is not None for line in lines),
        "pins_hold": (
            git_id == sha
            and sha256 == waiver.blob_sha256
            and [(f.rule, f.line, f.digest) for f in findings] == [(waiver.rule, waiver.line, waiver.digest)]
        ),
    }


def integration(root: Path, tip: str, head: str = "HEAD") -> dict[str, Any]:
    """Is what `tip` changed since it left `head`'s history now in `head`'s history?

    A path the branch added counts as integrated only if the exact blob at `tip` was committed
    at that path somewhere in `head`'s history. A path the branch modified is a hand merge:
    each line it added is looked up in the file as it stands at `head`, and the absent ones are
    listed rather than judged.
    """
    base = _git(root, "merge-base", tip, head).strip()
    commits = [
        {"commit": line.split(" ", 1)[0], "subject": line.split(" ", 1)[1]}
        for line in _git(root, "log", "--format=%H %s", f"{base}..{tip}").splitlines()
    ]
    paths: list[dict[str, Any]] = []
    carriers: collections.Counter[str] = collections.Counter()
    for line in _git(root, "diff", "--name-status", "--no-renames", base, tip).splitlines():
        status, path = line.split("\t", 1)
        entry: dict[str, Any] = {"path": path, "status": status}
        if status == "D":
            entry["absent_at_head"] = _show(root, head, path) is None
            paths.append(entry)
            continue
        blob = _git(root, "rev-parse", f"{tip}:{path}").strip()
        entry["blob_at_tip"] = blob
        found = _git(root, "log", "--format=%H", f"--find-object={blob}", head, "--", path).split()
        entry["byte_identical_in_head_history"] = bool(found)
        if found:
            entry["first_commit_in_head_history"] = found[-1]
            carriers[found[-1]] += 1
        head_blob = _run(root, "rev-parse", "--verify", "-q", f"{head}:{path}").stdout.decode().strip()
        entry["byte_identical_at_head"] = head_blob == blob
        if not found:
            added = [
                ln[1:].strip()
                for ln in _git(root, "diff", "-U0", "--no-renames", base, tip, "--", path).splitlines()
                if ln.startswith("+") and not ln.startswith("+++") and ln[1:].strip()
            ]
            at_head = {ln.strip() for ln in (_show(root, head, path) or "").splitlines()}
            absent = [ln for ln in added if ln not in at_head]
            entry["lines_added_by_branch"] = len(added)
            entry["lines_added_present_at_head"] = len(added) - len(absent)
            entry["lines_added_absent_at_head"] = absent
        paths.append(entry)
    added_paths = [p for p in paths if p["status"] == "A"]
    return {
        "tip": tip,
        "merge_base_with_head": base,
        "commits_not_in_head": commits,
        "carrying_commit": carriers.most_common(1)[0][0] if carriers else None,
        "paths": paths,
        "added_paths": len(added_paths),
        "added_paths_byte_identical_in_head_history": sum(p["byte_identical_in_head_history"] for p in added_paths),
        "hand_merged_paths": [p["path"] for p in paths if p.get("byte_identical_in_head_history") is False],
        "every_added_path_is_in_head_history": bool(added_paths)
        and all(p["byte_identical_in_head_history"] for p in added_paths),
    }


def reachability(root: Path, sha: str, head: str = "HEAD") -> dict[str, Any]:
    """Which refs reach the blob, and exactly which objects only those refs reach."""
    refs = _refs(root)
    reaching = {ref: tip for ref, tip in refs.items() if sha in _objects(root, tip)}
    head_objects = _objects(root, head)
    kept = _objects(root, head, *sorted({tip for ref, tip in refs.items() if ref not in reaching}))
    gone = {obj: path for tip in sorted(set(reaching.values())) for obj, path in _objects(root, tip).items()}
    only: list[dict[str, Any]] = []
    for obj, path in gone.items():
        if obj in kept:
            continue
        kind = _git(root, "cat-file", "-t", obj).strip()
        item: dict[str, Any] = {"object": obj, "type": kind}
        if kind == "blob":
            data = _blob(root, obj) or b""
            text = data.decode("utf-8", errors="replace")
            item |= {
                "path": path,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "scan_findings": [f.rule for f in secret_scan.scan_text(text, path)],
            }
        elif kind == "tree":
            item["path"] = path or "."
        only.append(item)
    only.sort(key=lambda i: (("commit", "blob", "tree").index(i["type"]), i.get("path", ""), i["object"]))
    by_name: dict[str, set[str]] = collections.defaultdict(set)
    for ref, tip in reaching.items():
        by_name[short_ref(ref)].add(tip)
    return {
        "head_reaches_blob": sha in head_objects,
        "refs_reaching_blob": [{"ref": name, "tips": sorted(tips)} for name, tips in sorted(by_name.items())],
        "refs_in_clone": len(refs),
        "objects_only_these_refs_reach": only,
        "only_reached_counts": dict(sorted(collections.Counter(i["type"] for i in only).items())),
        "findings_among_only_reached_blobs": sum(len(i.get("scan_findings", [])) for i in only),
    }


# --- the rehearsal: a throwaway clone, never the repository itself ------------------------------


def _strict(root: Path) -> list[tuple[str, str]]:
    """(rule, 12-hex blob prefix) for every history finding with no waiver applied."""
    findings, _, _ = secret_scan.scan_history(root, {})
    return sorted((f.rule, f.where.split()[1]) for f in findings)


# A fetch ends by starting `git maintenance run --auto --detach`. In a clone that is about to
# be deleted, that detached process can still be writing under `objects/pack` when the
# temporary directory is removed, and the removal then fails with "Directory not empty: 'pack'"
# (run 46542515439 on GitHub, D131). The rehearsal's own `git gc --prune=now` is explicit and
# is not affected by these settings.
BACKGROUND_MAINTENANCE_OFF: tuple[tuple[str, str], ...] = (
    ("maintenance.auto", "false"),
    ("gc.auto", "0"),
    ("gc.autoDetach", "false"),
    ("maintenance.autoDetach", "false"),
)


def quiet_background_maintenance(clone: Path) -> None:
    """Stop git from starting detached maintenance in a throwaway clone."""
    for key, value in BACKGROUND_MAINTENANCE_OFF:
        _git(clone, "config", key, value)


def rehearse(root: Path, sha: str, waiver: secret_scan.HistoryWaiver, reach: dict[str, Any]) -> dict[str, Any]:
    """Do the owner's steps in a scratch clone and record what each one showed.

    The clone goes through git's transport (`--no-local`), so it holds exactly what the refs
    reach and shares no object store with `root`. Paths are not recorded: the report must not
    depend on where the temporary directory was.
    """
    steps: list[dict[str, Any]] = []

    def step(name: str, expect: str, observed: Any, ok: bool) -> None:
        steps.append({"step": name, "expect": expect, "observed": observed, "ok": bool(ok)})

    with tempfile.TemporaryDirectory(prefix="vernier-waiver-rehearsal-") as tmp:
        scratch = Path(tmp) / "clone"
        subprocess.run(["git", "init", "-q", "-b", "scratch-unused", str(scratch)], check=True, capture_output=True)
        quiet_background_maintenance(scratch)
        # Every ref of `root` as a branch or tag of the scratch clone: the remote, as the owner
        # sees it. A tracking ref whose name a local branch already has at another commit is
        # kept beside it rather than dropped.
        specs: dict[str, str] = {}
        source = _refs(root)
        for ref in sorted(source, key=lambda r: (not r.startswith("refs/heads/"), r)):
            dest = ref if ref.startswith("refs/tags/") else f"refs/heads/{short_ref(ref)}"
            if dest in specs and source[specs[dest]] != source[ref]:
                dest = "refs/heads/_other/" + ref[len("refs/") :]
            specs.setdefault(dest, ref)
        head = _git(root, "rev-parse", "HEAD").strip()
        uri = root.resolve().as_uri()
        _git(scratch, "fetch", "-q", "--no-tags", uri, head, *[f"+{src}:{dest}" for dest, src in sorted(specs.items())])
        _git(scratch, "checkout", "-q", "--detach", head)
        doomed = sorted(ref for ref, tip in _refs(scratch).items() if sha in _objects(scratch, tip))
        base = _git(scratch, "merge-base", head, *doomed).strip()

        before = _strict(scratch)
        step(
            "strict scan before deletion",
            "exactly the waived finding",
            [list(f) for f in before],
            before == [(waiver.rule, sha[:12])],
        )

        bundle = Path(tmp) / "branch.bundle"
        _git(scratch, "bundle", "create", "-q", str(bundle), *doomed, f"^{base}")
        verified = _run(scratch, "bundle", "verify", "-q", str(bundle)).returncode == 0
        heads = sorted(_git(scratch, "bundle", "list-heads", str(bundle)).split("\n"))
        step("recovery bundle created and verified", "git bundle verify exits 0", [h for h in heads if h], verified)

        tips = {ref: _git(scratch, "rev-parse", ref).strip() for ref in doomed}
        for ref in doomed:
            _git(scratch, "update-ref", "-d", ref)
        _git(scratch, "reflog", "expire", "--expire=now", "--all")
        _git(scratch, "gc", "-q", "--prune=now")
        step("branch deleted, clone pruned", "the waived blob is no longer in the clone", _exists(scratch, sha), not _exists(scratch, sha))
        survivors = [i["object"] for i in reach["objects_only_these_refs_reach"] if _exists(scratch, i["object"])]
        step("objects only that branch reached", "none survives the prune", len(survivors), not survivors)

        patch = build_patch(scratch, {sha: waiver})
        patch_file = Path(tmp) / "removal.patch"
        patch_file.write_text(patch)
        applied = _run(scratch, "apply", "--index", str(patch_file)).returncode == 0
        step("removal patch applies to HEAD", "git apply exits 0", applied, applied)
        cli = subprocess.run(
            [sys.executable, str(scratch / SCAN_PATH), "--root", str(scratch), "--history"], capture_output=True, text=True, check=False
        )
        step(
            "patched scripts/secret_scan.py --history (no waiver left, so a strict scan)",
            "exit 0, no finding, no WAIVED line",
            {"exit": cli.returncode, "waived_lines": cli.stdout.count("WAIVED")},
            cli.returncode == 0 and "WAIVED" not in cli.stdout,
        )

        for ref in doomed:
            _git(scratch, "fetch", "-q", str(bundle), f"{ref}:{ref}")
        restored = {ref: _git(scratch, "rev-parse", ref).strip() for ref in doomed}
        data = _blob(scratch, sha)
        step(
            "branch restored from the bundle",
            "same tip, same blob bytes",
            {short_ref(ref): tip for ref, tip in restored.items()},
            restored == tips and data is not None and hashlib.sha256(data).hexdigest() == waiver.blob_sha256,
        )
        again = subprocess.run(
            [sys.executable, str(scratch / SCAN_PATH), "--root", str(scratch), "--history"], capture_output=True, text=True, check=False
        )
        step(
            "patched scan once the branch is back",
            "exit 1: with the waiver gone the scan refuses the blob again",
            {"exit": again.returncode},
            again.returncode == 1,
        )
    return {"bundle_prerequisite": base, "steps": steps, "all_ok": all(s["ok"] for s in steps)}


def clone_evidence(root: Path, waivers: Waivers, *, with_rehearsal: bool = True) -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    for sha, waiver in sorted(waivers.items()):
        entry: dict[str, Any] = {
            "blob": sha,
            "waiver": {"rule": waiver.rule, "line": waiver.line, "digest": waiver.digest, "blob_sha256": waiver.blob_sha256},
            "blob_facts": blob_facts(root, sha, waiver),
        }
        if entry["blob_facts"]["present"]:
            reach = reachability(root, sha)
            entry["reachability"] = reach
            entry["integration"] = [
                {"ref": r["ref"], **integration(root, tip)} for r in reach["refs_reaching_blob"] for tip in r["tips"]
            ]
            if with_rehearsal and reach["refs_reaching_blob"]:
                entry["rehearsal"] = rehearse(root, sha, waiver, reach)
        entries.append(entry)
    return {"waivers": entries, "verdict": _verdict(entries)}


def _verdict(entries: list[dict[str, Any]]) -> dict[str, Any]:
    def every(pred: Any) -> bool:
        return bool(entries) and all(pred(e) for e in entries)

    present = every(lambda e: e["blob_facts"]["present"])
    if not present:
        return {"blob_in_clone": False}
    return {
        "blob_in_clone": True,
        "pins_hold": every(lambda e: e["blob_facts"]["pins_hold"]),
        "no_key_material": every(
            lambda e: e["blob_facts"]["header_closed_by_its_own_quote"]
            and e["blob_facts"]["key_footer_lines"] == 0
            and e["blob_facts"]["key_body_lines"] == 0
        ),
        "head_does_not_reach_blob": every(lambda e: not e["reachability"]["head_reaches_blob"]),
        "single_ref_reaches_blob": every(lambda e: len(e["reachability"]["refs_reaching_blob"]) == 1),
        "every_added_path_is_in_head_history": every(
            lambda e: e["integration"] and all(i["every_added_path_is_in_head_history"] for i in e["integration"])
        ),
        "hand_merged_lines_absent_at_head": sum(
            len(p.get("lines_added_absent_at_head", [])) for e in entries for i in e["integration"] for p in i["paths"]
        ),
        "waived_finding_is_the_only_finding_deletion_removes": every(
            lambda e: e["reachability"]["findings_among_only_reached_blobs"] == 1
        ),
        "rehearsal_all_ok": every(lambda e: e.get("rehearsal", {}).get("all_ok") is True),
    }


# --- the remote, read-only ----------------------------------------------------------------------


def _public_url(url: str) -> str:
    match = re.search(r"github\.com[/:]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
    return f"https://github.com/{match.group(1)}" if match else "(not a GitHub URL)"


def ls_remote(root: Path, remote: str) -> dict[str, str]:
    """Ref -> commit (a tag peeled) from `git ls-remote`. One read-only request."""
    listed: dict[str, str] = {}
    for line in _git(root, "ls-remote", remote).splitlines():
        sha, _, ref = line.partition("\t")
        if ref == "HEAD":
            continue
        if ref.endswith("^{}"):
            listed[ref[:-3]] = sha
        else:
            listed.setdefault(ref, sha)
    return listed


def remote_observation(root: Path, remote: str, waivers: Waivers) -> dict[str, Any]:
    listed = ls_remote(root, remote)
    unknown = sorted(ref for ref, tip in listed.items() if not _exists(root, tip))
    reaching = sorted(
        ref
        for ref, tip in listed.items()
        if _exists(root, tip) and any(sha in _objects(root, tip) for sha in waivers)
    )
    local = _refs(root)
    stale = sorted(
        ref
        for ref, tip in local.items()
        if ref.startswith(f"refs/remotes/{remote}/") and listed.get("refs/heads/" + short_ref(ref)) != tip
    )
    kinds = collections.Counter(ref.split("/")[1] if ref.count("/") >= 2 else ref for ref in listed)
    return {
        "observed_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repository": _public_url(_git(root, "remote", "get-url", remote).strip()),
        "refs_listed": len(listed),
        "refs_by_kind": dict(sorted(kinds.items())),
        "listing_sha256": hashlib.sha256("".join(f"{t} {r}\n" for r, t in sorted(listed.items())).encode()).hexdigest(),
        "refs_reaching_a_waived_blob": [{"ref": ref, "tip": listed[ref]} for ref in reaching],
        "refs_whose_tip_this_clone_lacks": unknown,
        "tracking_refs_not_matching_remote": stale,
    }


# --- the removal edit: pure functions of file text -----------------------------------------------

_WAIVERS_BLOCK = re.compile(
    r"# Full blob id -> waiver\. Applied by `--history` only; every use is printed\.\n"
    r"HISTORY_WAIVERS: dict\[str, HistoryWaiver\] = \{\n.*?\n\}\n",
    re.S,
)
_WAIVERS_EMPTY = (
    "# Full blob id -> waiver. Applied by `--history` only; every use is printed. Empty: the one\n"
    "# entry D109 added was removed once the branch it was for was deleted\n"
    "# (docs/HISTORY-WAIVER-CLEANUP.md).\n"
    "HISTORY_WAIVERS: dict[str, HistoryWaiver] = {}\n"
)
_PRIVACY_SECTION = re.compile(r"## History waivers and the branch that needs one\n.*?(?=\n## )", re.S)
_PRIVACY_AFTER = """## History waivers

`scripts/secret_scan.py --history` reads every blob any ref reaches. `HISTORY_WAIVERS` is
empty. It held one entry, for a key header with no key under it in a test fixture that only
`hillclimb/w1/vernier-artifact-release` reached (`docs/DECISIONS.md` D107, D109); the entry
was removed after the owner deleted that branch. `docs/HISTORY-WAIVER-CLEANUP.md` has what was
verified before the deletion, what was observed after it, and how to restore the branch;
`docs/HISTORY-WAIVER-FOLLOWUP.md` has what GitHub's API showed and the rehearsal of the removal
(D138).

An entry names the full blob id, the rule, the line, the match digest and the SHA-256 of the
blob, and applies only when all agree. The scan prints every waiver it applies.
`python3 scripts/secret_scan.py --history --no-waivers` ignores the table.
"""
_HANDOFF_BEFORE = (
    "so on this branch the scan prints the waiver and\n"
    "  passes, and `--no-waivers` still refuses (D117). The waiver is removed when the owner\n"
    "  deletes that branch: `docs/HISTORY-WAIVER-CLEANUP.md` has the evidence, the steps and the\n"
    "  removal patch (D123).\n"
)
_HANDOFF_AFTER = (
    "so while that branch existed the scan printed the\n"
    "  waiver and passed, and `--no-waivers` still refused (D117). The owner has since deleted\n"
    "  the branch and the waiver is removed: `docs/HISTORY-WAIVER-CLEANUP.md` has the evidence\n"
    "  taken before and what was observed after (D123).\n"
)


def waiver_table_is_empty(source: str) -> bool:
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == "HISTORY_WAIVERS":
            return isinstance(node.value, ast.Dict) and not node.value.keys
    raise ValueError("scripts/secret_scan.py has no HISTORY_WAIVERS table")


def removal_edits(read: Any) -> dict[Path, tuple[str, str]]:
    """Path -> (text now, text after removal), for every tracked file the removal touches.

    `read(path)` returns the current text. A file that no longer has the text this expects is
    an error, not a silent skip: a stale patch must fail where it is built.
    """
    edits: dict[Path, tuple[str, str]] = {}
    scan = read(SCAN_PATH)
    if not waiver_table_is_empty(scan):
        new_scan, n = _WAIVERS_BLOCK.subn(lambda _m: _WAIVERS_EMPTY, scan)
        if n != 1 or not waiver_table_is_empty(new_scan):
            raise ValueError(f"{SCAN_PATH}: the HISTORY_WAIVERS block is not where the removal expects it")
        edits[SCAN_PATH] = (scan, new_scan)
        privacy = read(PRIVACY_DOC)
        new_privacy, n = _PRIVACY_SECTION.subn(lambda _m: _PRIVACY_AFTER, privacy)
        if n != 1:
            raise ValueError(f"{PRIVACY_DOC}: the history-waiver section is not where the removal expects it")
        edits[PRIVACY_DOC] = (privacy, new_privacy)
        handoff = read(HANDOFF_DOC)
        if handoff.count(_HANDOFF_BEFORE) != 1:
            raise ValueError(f"{HANDOFF_DOC}: the waiver sentence is not where the removal expects it")
        edits[HANDOFF_DOC] = (handoff, handoff.replace(_HANDOFF_BEFORE, _HANDOFF_AFTER))
    return edits


def render_patch(edits: Mapping[Path, tuple[str, str]]) -> str:
    """The `git apply`-able rendering of `removal_edits`, factored so a caller that reads the
    same files at another commit renders exactly the patch the removal would have written there."""
    out: list[str] = []
    for path, (old, new) in sorted(edits.items()):
        diff = list(
            difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True), f"a/{path}", f"b/{path}")
        )
        out.append(f"diff --git a/{path} b/{path}\n")
        out.extend(diff)
    return "".join(out)


def build_patch(root: Path, waivers: Waivers) -> str:
    """A `git apply`-able patch that empties the table and updates the two docs. Empty when the
    table at `root` is already empty."""
    del waivers  # the edit removes the whole table; the argument documents what the caller holds
    return render_patch(removal_edits(lambda p: (root / p).read_text()))


# --- post-delete: preconditions, then the edit --------------------------------------------------


def removal_blockers(root: Path, waivers: Waivers, remote_refs: Mapping[str, str] | None) -> list[str]:
    """Why the waiver cannot be removed yet. Empty means: no ref, here or on the remote, reaches
    a waived blob, and the scan passes with the table ignored."""
    blockers: list[str] = []
    for sha in sorted(waivers):
        if _exists(root, sha):
            for ref, tip in sorted(_refs(root).items()):
                if sha in _objects(root, tip):
                    blockers.append(f"ref {ref} in this clone still reaches blob {sha[:12]} (git fetch --prune after the deletion)")
            if sha in _objects(root, "HEAD"):
                blockers.append(f"HEAD reaches blob {sha[:12]}")
    if remote_refs is None:
        blockers.append("the remote was not read: run without --offline")
    else:
        for ref, tip in sorted(remote_refs.items()):
            if not _exists(root, tip):
                blockers.append(f"remote ref {ref} points at {tip[:12]}, which this clone lacks (git fetch first)")
            elif any(sha in _objects(root, tip) for sha in waivers):
                blockers.append(f"remote ref {ref} still reaches a waived blob")
    if not blockers:
        strict = _strict(root)
        work, _ = secret_scan.scan_worktree(root)
        blockers.extend(f"strict history scan finding: {rule} in blob {blob}" for rule, blob in strict)
        blockers.extend(f"work-tree finding: {f.render()}" for f in work)
    return blockers


def _next_decision(text: str) -> int:
    return max(int(n) for n in re.findall(r"^## D(\d{3}) ", text, re.M)) + 1


def decision_entry(number: int, post: dict[str, Any], waivers: Waivers) -> str:
    blobs = ", ".join(f"`{sha}`" for sha in sorted(waivers))
    day = post["observed_at"][:10]
    return (
        f"\n---\n\n## D{number:03d} — The history waiver is removed: the branch it was for is gone ({day} UTC)\n\n"
        "This entry types no result; no measurement, frozen file or committed label changed. It was written by "
        "`scripts/history_waiver_cleanup.py apply-removal` from what that run observed.\n\n"
        f"**Observed at {post['observed_at']}.** `git ls-remote` on {post['repository']} listed "
        f"{post['remote_refs_listed']} refs (listing SHA-256 `{post['remote_listing_sha256']}`); none reaches "
        f"{blobs}, and no ref in the clone the command ran in does. With no waiver applied, the history scan read "
        f"{post['strict_scan_text_blobs']} text blobs and reported no finding.\n\n"
        "**What changed.** `HISTORY_WAIVERS` in `scripts/secret_scan.py` is empty; `docs/PRIVACY-CI.md` and "
        "`docs/HANDOFF.md` say so. `docs/HISTORY-WAIVER-CLEANUP.json` keeps what was verified before the deletion "
        "and adds this observation.\n\n"
        "**Limit.** The deletion was the owner's and is not shown here beyond the listing. A fork, another clone, "
        "or GitHub's own storage may still hold the commits.\n\n"
        "**Reversal.** Restore the branch from the tip or the bundle named in `docs/HISTORY-WAIVER-CLEANUP.md`; "
        "the scan then refuses until the entry D109 wrote is put back.\n"
    )


def apply_removal(root: Path, waivers: Waivers, remote: str | None, *, dry_run: bool) -> int:
    if not waivers:
        print("history-waiver-cleanup: HISTORY_WAIVERS is already empty; nothing to remove.")
        return 0
    remote_refs = ls_remote(root, remote) if remote else None
    blockers = removal_blockers(root, waivers, remote_refs)
    if blockers:
        for b in blockers:
            print(f"history-waiver-cleanup: {b}", file=sys.stderr)
        print(
            f"history-waiver-cleanup: REFUSING, {len(blockers)} blocker(s). The waiver stays until the branch is "
            f"deleted; deleting it is the owner's step ({REPORT_MD}).",
            file=sys.stderr,
        )
        return 1
    assert remote is not None and remote_refs is not None
    _, n_blobs, _ = secret_scan.scan_history(root, {})
    post = {
        "observed_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repository": _public_url(_git(root, "remote", "get-url", remote).strip()),
        "remote_refs_listed": len(remote_refs),
        "remote_listing_sha256": hashlib.sha256(
            "".join(f"{t} {r}\n" for r, t in sorted(remote_refs.items())).encode()
        ).hexdigest(),
        "refs_reaching_a_waived_blob": 0,
        "strict_scan_text_blobs": n_blobs,
        "strict_scan_findings": 0,
        "waivers_removed": sorted(waivers),
    }
    edits = removal_edits(lambda p: (root / p).read_text())
    if dry_run:
        print(build_patch(root, waivers), end="")
        print("history-waiver-cleanup: preconditions hold; --dry-run wrote nothing.", file=sys.stderr)
        return 0
    for path, (_, new) in edits.items():
        (root / path).write_text(new)
    decisions = (root / DECISIONS_DOC).read_text()
    number = _next_decision(decisions)
    post["decision"] = f"D{number:03d}"
    (root / DECISIONS_DOC).write_text(decisions.rstrip("\n") + "\n" + decision_entry(number, post, waivers))
    report = json.loads((root / REPORT_JSON).read_text())
    report["post_delete"] = post
    _write_report(root, report)
    spent = root / PATCH_PATH
    if spent.exists():
        spent.unlink()
    cascade = pdc.retake(root)
    if not cascade["ok"]:
        failed = [row["key"] for row in cascade["artifacts"] if not row["ok"]]
        details = []
        for row in cascade["artifacts"]:
            if row["ok"]:
                continue
            reason = row.get("error") or "; ".join(row.get("check_after_write") or []) or "missing " + ", ".join(row.get("missing") or [])
            details.append(f"{row['key']}: {reason}")
        print(
            f"history-waiver-cleanup: waiver removed and {post['decision']} appended, but the post-delete cascade failed for "
            f"{', '.join(failed)} ({' | '.join(details)}). Repair that artifact and rerun `python3 scripts/post_delete_cascade.py --write` before validating.",
            file=sys.stderr,
        )
        return 2
    moved = [path for row in cascade["artifacts"] for path in row["changed"]]
    byte_identical = [path for row in cascade["artifacts"] for path in row.get("byte_identical", [])]
    print(
        f"history-waiver-cleanup: waiver removed; {post['decision']} appended; post-delete cascade regenerated "
        f"{len(pdc.WRITES)} declared output(s): {len(moved)} moved, {len(byte_identical)} byte-identical. "
        f"Next: steps 5 and 6 of {REPORT_MD}."
    )
    return 0


# --- report and rendering ------------------------------------------------------------------------


def _write_report(root: Path, report: dict[str, Any]) -> None:
    (root / REPORT_JSON).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    (root / REPORT_MD).write_text(render(report))


def _yes(value: Any) -> str:
    return "yes" if value else "**no**"


def render(report: dict[str, Any]) -> str:  # noqa: C901, PLR0912, PLR0915 - one linear document
    v = report["clone"]["verdict"]
    post = report.get("post_delete")
    remote = report.get("remote_observation")
    o: list[str] = []
    w = o.append
    w("# History waiver cleanup: evidence, owner runbook, removal patch\n")
    w(
        "<!-- Rendered by scripts/history_waiver_cleanup.py from docs/HISTORY-WAIVER-CLEANUP.json. Do not edit: "
        "tests/test_history_waiver_cleanup.py fails if this file is not that rendering. -->\n"
    )
    w(
        "`scripts/secret_scan.py --history` reads every blob any ref reaches. One waiver lets it pass "
        "(`docs/DECISIONS.md` D109). This page is what a clone showed about the blob that waiver names, the steps "
        "that would let the waiver go, and the patch that removes it. The steps that delete are the owner's. "
        "Nothing in this repository runs them, and none had been run when this was written.\n"
    )
    if post:
        w("## State: branch deleted, waiver removed\n")
        w(
            f"Observed {post['observed_at']} on {post['repository']}: {post['remote_refs_listed']} refs listed "
            f"(listing SHA-256 `{post['remote_listing_sha256']}`), {post['refs_reaching_a_waived_blob']} reaching a "
            f"waived blob. With no waiver applied the history scan read {post['strict_scan_text_blobs']} text blobs "
            f"and reported {post['strict_scan_findings']} findings. Recorded as `docs/DECISIONS.md` "
            f"{post['decision']}. What follows is the evidence taken before the deletion.\n"
        )
    else:
        w("## State: branch not deleted, waiver in place\n")
    w(f"Evidence computed against commit `{report['head_commit']}` by `{report['generated_by']}`.\n")
    if not v["blob_in_clone"]:
        w(
            "The clone this was generated in did not hold the waived blob, so only the pins could be read. "
            "Fetch every branch and run `make waiver-cleanup-observe`.\n"
        )
        return "\n".join(o)

    w("## Verdict\n")
    w("| Check | Holds |\n|---|---|")
    rows = [
        ("The blob id, SHA-256, rule, line and match digest in the waiver equal the ones recomputed from the blob", v["pins_hold"]),
        ("The match is a header closed by the quote of its own literal; no key body, no key footer", v["no_key_material"]),
        ("`HEAD` does not reach the blob", v["head_does_not_reach_blob"]),
        ("Exactly one branch reaches the blob", v["single_ref_reaches_blob"]),
        ("Every file that branch added is byte-identical somewhere in `HEAD`'s history", v["every_added_path_is_in_head_history"]),
        ("Among the blobs only that branch reaches, the waived finding is the only finding", v["waived_finding_is_the_only_finding_deletion_removes"]),
        ("Rehearsal in a scratch clone: bundle, delete, prune, strict scan, patch, restore", v["rehearsal_all_ok"]),
    ]
    for label, ok in rows:
        w(f"| {label} | {_yes(ok)} |")
    w("")
    w(
        f"Lines the branch added to files it modified, and that `HEAD` does not have verbatim: "
        f"{v['hand_merged_lines_absent_at_head']}. They are listed below, not judged.\n"
    )

    for e in report["clone"]["waivers"]:
        f, r = e["blob_facts"], e["reachability"]
        w(f"## Blob `{e['blob']}`\n")
        w(
            f"{f['bytes']} bytes, {f['lines']} lines, SHA-256 `{f['sha256']}`. Findings by the scan's own rules: "
            + ", ".join(f"`{x['rule']}` at line {x['line']} (match digest `{x['digest']}`)" for x in f["findings"])
            + f". Key footer lines: {f['key_footer_lines']}. Lines that look like key body: {f['key_body_lines']}.\n"
        )
        w(f"Refs in the clone: {r['refs_in_clone']}. Reaching the blob:\n")
        for ref in r["refs_reaching_blob"]:
            w(f"- `{ref['ref']}` at " + ", ".join(f"`{t}`" for t in ref["tips"]))
        w("")
        for i in e["integration"]:
            w(f"### Is `{i['ref']}` integrated?\n")
            w(f"Merge base with `HEAD`: `{i['merge_base_with_head']}`. Commits `HEAD` does not have:\n")
            for c in i["commits_not_in_head"]:
                w(f"- `{c['commit']}` {c['subject']}")
            w("")
            w("| Path | Change | Blob at tip | Same bytes in `HEAD` history | First commit there | Same bytes at `HEAD` now |\n|---|---|---|---|---|---|")
            for p in i["paths"]:
                if p["status"] == "D":
                    w(f"| `{p['path']}` | deleted | | | | absent: {_yes(p['absent_at_head'])} |")
                    continue
                first = p.get("first_commit_in_head_history")
                w(
                    f"| `{p['path']}` | {'added' if p['status'] == 'A' else 'modified'} | `{p['blob_at_tip'][:12]}` | "
                    f"{_yes(p['byte_identical_in_head_history'])} | {f'`{first[:12]}`' if first else ''} | "
                    f"{'yes' if p['byte_identical_at_head'] else 'no'} |"
                )
            w("")
            w(
                f"{i['added_paths_byte_identical_in_head_history']} of {i['added_paths']} added files are in "
                f"`HEAD`'s history byte for byte"
                + (f", first in `{i['carrying_commit']}`" if i["carrying_commit"] else "")
                + ". A file that changed at `HEAD` afterwards changed there, in commits `HEAD` has.\n"
            )
            for p in i["paths"]:
                if p.get("byte_identical_in_head_history") is False:
                    w(
                        f"`{p['path']}` was merged by hand: {p['lines_added_present_at_head']} of "
                        f"{p['lines_added_by_branch']} lines the branch added are in the file at `HEAD` verbatim."
                        + (" Absent:\n" if p["lines_added_absent_at_head"] else "\n")
                    )
                    if p["lines_added_absent_at_head"]:
                        w("```")
                        o.extend(p["lines_added_absent_at_head"])
                        w("```\n")
        w("### What deleting the branch removes\n")
        counts = r["only_reached_counts"]
        w(
            "Objects no other ref and not `HEAD` reaches: "
            + ", ".join(f"{n} {k}{'s' if n != 1 else ''}" for k, n in counts.items())
            + ". The blobs:\n"
        )
        w("| Blob | Path | Bytes | Scan findings |\n|---|---|---|---|")
        for item in r["objects_only_these_refs_reach"]:
            if item["type"] == "blob":
                w(f"| `{item['object'][:12]}` | `{item['path']}` | {item['bytes']} | {', '.join(item['scan_findings']) or 'none'} |")
        w("")
        if "rehearsal" in e:
            w("### Rehearsal\n")
            w(
                "Run in a throwaway clone made through git's transport, holding every ref of the clone above "
                "as a branch or tag. No ref of this repository or of the remote was changed.\n"
            )
            w("| Step | Expected | Observed | OK |\n|---|---|---|---|")
            for s in e["rehearsal"]["steps"]:
                w(f"| {s['step']} | {s['expect']} | `{json.dumps(s['observed'])}` | {_yes(s['ok'])} |")
            w("")

    w("## The remote\n")
    if remote:
        kinds = ", ".join(f"{n} under `refs/{k}`" for k, n in remote["refs_by_kind"].items())
        w(
            f"`git ls-remote` on {remote['repository']} at {remote['observed_at']}: {remote['refs_listed']} refs "
            f"({kinds}); listing SHA-256 `{remote['listing_sha256']}`. Reaching a waived blob:\n"
        )
        for ref in remote["refs_reaching_a_waived_blob"]:
            w(f"- `{ref['ref']}` at `{ref['tip']}`")
        if not remote["refs_reaching_a_waived_blob"]:
            w("- none")
        w("")
        w(
            f"Remote refs whose tip the clone lacked, and so could not be checked: "
            f"{len(remote['refs_whose_tip_this_clone_lacks'])}. Tracking refs that did not match the remote: "
            f"{len(remote['tracking_refs_not_matching_remote'])}.\n"
        )
        for ref in remote["refs_whose_tip_this_clone_lacks"]:
            w(f"- not checked: `{ref}`")
        if remote["refs_whose_tip_this_clone_lacks"]:
            w("")
    else:
        w("Not read in this run. `make waiver-cleanup-observe` reads it.\n")

    w("## Owner runbook\n")
    w(
        "Order matters. If the waiver is removed while the branch exists, the `history` job in CI fails on every "
        "branch. If the branch is deleted and the waiver stays, nothing fails: the entry names one blob and is "
        "inert. So: delete first, remove second.\n"
    )
    n = 0
    for e in report["clone"]["waivers"]:
        for i in e["integration"]:
            ref, tip, base = i["ref"], i["tip"], e.get("rehearsal", {}).get("bundle_prerequisite", i["merge_base_with_head"])
            bundle = f"../{ref.rsplit('/', 1)[-1]}-{tip[:7]}.bundle"
            steps = [
                (
                    "Refresh and re-verify. The preflight must end in GO and the tip must still be the one this page was computed for. "
                    "The preflight reruns `make waiver-cleanup-check`, reads the remote and GitHub's API again, and writes nothing "
                    "(`docs/HISTORY-WAIVER-OWNER-CHECK.md`).",
                    f"git fetch origin --prune\nmake waiver-owner-preflight\ngit rev-parse origin/{ref}   # expect {tip}",
                ),
                (
                    "Keep a copy outside the repository. A bundle is a file, not a ref, so no scan reads it. Do not tag the tip: a tag is a ref. "
                    "The last command fetches the bundle into a scratch repository that lacks the branch and checks the blob it gets back.",
                    f"git bundle create {bundle} origin/{ref} ^{base}\ngit bundle verify {bundle}\nsha256sum {bundle}\n"
                    f"python3 scripts/history_waiver_owner.py bundle {bundle}",
                ),
                (
                    "Delete the branch. This is the only step that changes the remote, and the only one that is the owner's alone. "
                    "`--force-with-lease` makes it fail if the branch moved since step 1.",
                    f"git push origin --delete --force-with-lease=refs/heads/{ref}:{tip} refs/heads/{ref}\ngit fetch origin --prune",
                ),
                (
                    "Remove the waiver. The command refuses unless no ref here or on the remote reaches the blob and the scan passes with no waiver. "
                    "It empties `HISTORY_WAIVERS`, updates `docs/PRIVACY-CI.md` and `docs/HANDOFF.md`, appends a decision entry holding what it observed, "
                    "records the observation in this page's JSON, and retakes the small generated-artifact cascade that observation invalidates "
                    "(`scripts/post_delete_cascade.py`; today the owner-decision dossier). The second command writes nothing: it checks that the removal is whole "
                    "and prints which steps are left.",
                    "make waiver-removal\nmake waiver-owner-postdelete",
                ),
                (
                    "Rebuild the Space's statistics and commit on a branch CI runs on. Step 4 added a decision entry and the Space's statistics count them. "
                    "Do not expect `make validate` to pass yet: `docs/AVAILABILITY.json` and `docs/HF-PUBLISH-PLAN.json` hash `space/public/data/stats.json`, "
                    "so `check-release-metadata` and `check-hf-publish` fail until step 6 (D125; `docs/HISTORY-WAIVER-FOLLOWUP.md` has the rehearsal that showed it). "
                    "The owner-decision dossier is not one of the allowed failures: step 4's cascade retake leaves it current before this commit.",
                    "python3 scripts/secret_scan.py --history   # no WAIVED line, exit 0\nmake space-stats\n"
                    "git add -A && git commit -m 'secret-scan: remove the history waiver; its branch is deleted'\ngit push",
                ),
                (
                    "Retake the two dated snapshots on the pushed commit (network, read-only; `make space` needs node), commit the four files alone, then validate.",
                    "make space\nmake availability\nmake hf-plan\n"
                    "git add docs/AVAILABILITY.json docs/AVAILABILITY.md docs/HF-PUBLISH-PLAN.json docs/HF-PUBLISH-PLAN.md\n"
                    "git commit -m 'snapshots: retaken after the waiver removal (D125)'\nmake validate\ngit push",
                ),
            ]
            for text, cmd in steps:
                n += 1
                w(f"{n}. {text}\n")
                w("   ```")
                o.extend(f"   {line}" for line in cmd.split("\n"))
                w("   ```\n")
            w(
                f"Without `make`: `git apply {PATCH_PATH}` makes the same three file edits as step 4, checks "
                "nothing, and writes no decision entry, observation or cascaded artifact. Use it only after step 3, write the entry by "
                "hand, run `python3 scripts/post_delete_cascade.py --write`, and delete the patch file in the same commit.\n"
            )
            w("### Putting the branch back\n")
            w("```")
            w(f"git fetch {bundle} refs/remotes/origin/{ref}:refs/heads/{ref}")
            w(f"git push origin refs/heads/{ref}")
            w("```\n")
            w(
                f"Or, from any clone that still has the commit: `git push origin {tip}:refs/heads/{ref}`. Once it "
                "is back the scan refuses again; restore the `HISTORY_WAIVERS` entry from D109's commit with it.\n"
            )

    w("## What this does not establish\n")
    w(
        "- That the blob is gone from GitHub after the deletion. GitHub can serve an unreferenced commit by its id "
        "for some time, and a fork or another clone keeps its own copy. The blob holds no credential, so this is a "
        "statement about the scan passing, not about a leak being closed.\n"
        "- That no pull-request ref holds it. `git ls-remote` lists `refs/pull/*` when they exist; the listing "
        "above is what it returned through the access this clone had.\n"
        "- That the hand-merged lines listed as absent are unimportant. They are shown so the owner can read them.\n"
        "- Anything about a clone other than the one this ran in. A stale clone keeps its tracking ref, and its "
        "scan keeps printing the waiver or, after the removal, refusing, until `git fetch --prune`.\n"
    )
    w(
        "`docs/HISTORY-WAIVER-FOLLOWUP.md` (`docs/DECISIONS.md` D138) takes the first three further: what "
        "GitHub's API says about forks and pull requests, the hand-merged Makefile judged rule by rule, and the "
        "steps after the deletion run to the end against a scratch remote.\n"
    )
    return "\n".join(o)


def build_report(root: Path, waivers: Waivers, remote: str | None) -> dict[str, Any]:
    report: dict[str, Any] = {
        "schema": SCHEMA,
        "generated_by": "scripts/history_waiver_cleanup.py verify" + (" --remote" if remote else ""),
        "head_commit": _git(root, "rev-parse", "HEAD").strip(),
        "clone": clone_evidence(root, waivers),
        "remote_observation": remote_observation(root, remote, waivers) if remote else None,
        "post_delete": None,
    }
    return report


def stable_view(clone: dict[str, Any]) -> list[dict[str, Any]]:
    """The part of the clone evidence that depends only on the waived blob and the recorded tip,
    not on which other refs a clone happens to hold."""
    view = []
    for e in clone["waivers"]:
        view.append(
            {
                "blob": e["blob"],
                "waiver": e["waiver"],
                "blob_facts": e["blob_facts"],
                "integration": [
                    {k: v for k, v in i.items() if k in ("ref", "tip", "commits_not_in_head", "added_paths")}
                    | {"blobs": [(p["path"], p.get("blob_at_tip"), p.get("byte_identical_in_head_history")) for p in i["paths"]]}
                    for i in e.get("integration", [])
                ],
            }
        )
    return json.loads(json.dumps(view))  # type: ignore[no-any-return]


def check(root: Path, waivers: Waivers) -> int:
    committed = json.loads((root / REPORT_JSON).read_text())
    if (root / REPORT_MD).read_text() != render(committed):
        print(f"history-waiver-cleanup: {REPORT_MD} is not the rendering of {REPORT_JSON}.", file=sys.stderr)
        return 1
    if not waivers:
        print("history-waiver-cleanup: HISTORY_WAIVERS is empty; the report is the record of the removal.")
        return 0 if committed.get("post_delete") else 1
    fresh = clone_evidence(root, waivers)
    if not fresh["verdict"]["blob_in_clone"]:
        print("history-waiver-cleanup: the waived blob is not in this clone; fetch every branch to re-verify.", file=sys.stderr)
        return 2
    problems = [k for k, val in fresh["verdict"].items() if isinstance(val, bool) and not val]
    if stable_view(fresh) != stable_view(committed["clone"]):
        problems.append("the committed report no longer equals what this clone shows")
    for p in problems:
        print(f"history-waiver-cleanup: {p}", file=sys.stderr)
    if problems:
        print(f"history-waiver-cleanup: REFUSING, {len(problems)} check(s) do not hold. Do not delete.", file=sys.stderr)
        return 1
    reach = fresh["waivers"][0]["reachability"]["refs_reaching_blob"]
    print(
        f"history-waiver-cleanup: {len(fresh['waivers'])} waived blob(s) re-verified; reached only by "
        f"{', '.join(r['ref'] for r in reach)}; integrated, recoverable, rehearsal passed."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    sub = parser.add_subparsers(dest="command", required=True)
    verify = sub.add_parser("verify", help="recompute the evidence from this clone")
    verify.add_argument("--remote", nargs="?", const="origin", default=None, help="also record `git ls-remote REMOTE`")
    verify.add_argument("--check", action="store_true", help="compare with the committed report; write nothing")
    sub.add_parser("render", help="re-render the .md from the committed .json")
    patch = sub.add_parser("patch", help="print the waiver-removal patch")
    patch.add_argument("--write", action="store_true", help=f"write it to {PATCH_PATH}")
    apply = sub.add_parser("apply-removal", help="post-delete: remove the waiver if nothing reaches the blob")
    apply.add_argument("--remote", default="origin")
    apply.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    waivers = secret_scan.HISTORY_WAIVERS
    try:
        if args.command == "verify":
            if args.check:
                return check(root, waivers)
            if not waivers:
                print("history-waiver-cleanup: HISTORY_WAIVERS is empty; nothing to verify.")
                return 0
            report = build_report(root, waivers, args.remote)
            _write_report(root, report)
            verdict = report["clone"]["verdict"]
            failed = [k for k, val in verdict.items() if isinstance(val, bool) and not val]
            print(f"history-waiver-cleanup: wrote {REPORT_JSON} and {REPORT_MD}; checks not holding: {failed or 'none'}.")
            return 1 if failed else 0
        if args.command == "render":
            (root / REPORT_MD).write_text(render(json.loads((root / REPORT_JSON).read_text())))
            return 0
        if args.command == "patch":
            text = build_patch(root, waivers)
            if args.write:
                (root / PATCH_PATH).parent.mkdir(parents=True, exist_ok=True)
                (root / PATCH_PATH).write_text(text)
            else:
                print(text, end="")
            return 0
        return apply_removal(root, waivers, args.remote, dry_run=args.dry_run)
    except (RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"history-waiver-cleanup: REFUSING, could not run: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
