"""What the owner needs beside the publish plan to upload it, undo it, and know what each does
(`docs/DECISIONS.md` D196). Uploads only under `--rollback`, which needs a credential.

`scripts/hf_publish.py` stages, plans, packages and dry-runs the upload. It did not say what
the upload makes public, what state a failure leaves, or how to put the Hub back. This does:

    python3 scripts/hf_operator.py --sheet                  # offline: the operator sheet for the committed plan
    python3 scripts/hf_operator.py --preflight              # offline: every digest link, READY or NOT READY
    python3 scripts/hf_operator.py --snapshot DIR           # NETWORK, read-only: the Hub's files as the plan saw them
    python3 scripts/hf_operator.py --verify-snapshot DIR    # offline: DIR holds those bytes
    python3 scripts/hf_operator.py --dry-run-rollback DIR   # offline: the commits that would undo the publish
    python3 scripts/hf_operator.py --rehearse-failures      # offline: each place the upload can stop, and what then
    HF_TOKEN=... python3 scripts/hf_operator.py --rollback DIR --expect-record-sha256 HEX   # UPLOADS

The sheet is a function of the committed plan and is not committed: it has the plan's digests
and revisions in it, and a committed copy would be one more file to go stale at every retake.
`docs/HF-PUBLISH-RUNBOOK.md` is the procedure in words and carries none of those values.

A rollback is a new commit that restores the files a snapshot holds. It needs the bytes the
Hub served before the publish, so the snapshot is taken first, while they are still the head:
every file of each repository at the revision the plan observed, fetched anonymously and held
to the git blob id or LFS SHA-256 the plan recorded for it. The snapshot's record is hashed,
and `--rollback` asks for that hash, because after a publish the committed plan describes the
new Hub state and can no longer vouch for the old one.

`--dry-run-rollback` runs where no connection can be opened (`scripts/no_network.py`). It
takes the Hub to be what the plan would leave and computes the commits that restore the
snapshot; they must be the plan's commits inverted. A real rollback observes the Hub instead.
It refuses to restore a manipulation ECE (D097 retracted it) unless told to in so many words.

`--rehearse-failures` (D202) needs neither the package nor the snapshot. The upload's commits
are not one transaction, so it can stop after any of them. For each such stop the rehearsal
derives, from the committed plan's listings alone, what the Hub would then serve, the commits
that would put it back, and whether a repeat of the upload would be let through. It checks
that the undo is exactly the accepted commits inverted and that a repeat is refused.

`--snapshot` does not replace a snapshot of other revisions (D202): after an upload that
stopped part way the old snapshot is the only local copy of what the Hub served before it.

Nothing here runs in `make validate` or in CI. Without `--rollback` nothing is written to the
Hub: `--snapshot` makes anonymous GETs and the other modes make no request.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import hf_publish  # noqa: E402
import no_network  # noqa: E402

RECORD = "HF-ROLLBACK-SNAPSHOT.json"
CONTINUITY_PATH = _ROOT / "docs" / "HF-PLAN-CONTINUITY.json"
DRY_RUN_REPORTS = _ROOT / "docs" / "observations" / "hf-dry-run"
DEFAULT_PACKAGE = _ROOT / "hf" / "package"
# Not under hf/: that is a release tree, and `make release-hygiene` refuses an image in one.
DEFAULT_SNAPSHOT = _ROOT / ".hub-rollback"
RESTORE_FLAG = "--restore-retracted-figure"
_CHANGING = ("add", "update", "delete")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- what a publish makes visible ----------------------------------------------------------


def old_url(entry: dict[str, Any], path: str) -> str:
    """Where a file the Hub serves now stays readable after the head has moved past it."""
    return f"{entry['url']}/resolve/{entry['hub_revision']}/{urllib.parse.quote(path)}"


def visibility(plan: dict[str, Any]) -> dict[str, Any]:
    """Per repository, what an upload of this plan puts in front of an anonymous reader, what
    it replaces, and what it takes off the head without taking it off the Hub."""
    out: dict[str, Any] = {}
    for name, entry in sorted(plan["targets"].items()):
        actions, staged, hub = entry["actions"], entry["staged"], entry["hub"]
        out[name] = {
            "repo_id": entry["repo_id"],
            "repo_type": entry["repo_type"],
            "url": entry["url"],
            "hub_revision": entry["hub_revision"],
            "published_for_the_first_time": [
                {"path": p, "size": staged[p]["size"], "sha256": staged[p]["sha256"]} for p in actions["add"]
            ],
            "replaced_on_the_head": [
                {
                    "path": p,
                    "size_before": hub[p]["size"],
                    "size_after": staged[p]["size"],
                    "sha256_after": staged[p]["sha256"],
                    "stays_readable_at": old_url(entry, p),
                }
                for p in actions["update"]
            ],
            "removed_from_the_head": [{"path": p, "stays_readable_at": old_url(entry, p)} for p in actions["delete"]],
            "bytes_published_for_the_first_time": sum(staged[p]["size"] for p in actions["add"]),
            "changes": any(actions[k] for k in _CHANGING),
        }
    stats = plan["targets"]["space"].get("hub_stats") or {}
    out["retracted_figure"] = {
        "hub_space_serves_a_manipulation_ece": bool(stats.get("serves_manipulation_ece")),
        "stays_readable_at": old_url(plan["targets"]["space"], "data/stats.json")
        if stats.get("serves_manipulation_ece")
        else None,
    }
    return out


# --- the snapshot: the Hub's bytes before the publish ---------------------------------------

# Where each repository states the manipulation calibration: the file, and the keys to its block.
MANIPULATION_BLOCKS: dict[str, tuple[str, tuple[str, ...]]] = {
    "space": ("data/stats.json", ("calibration", "manipulation")),
    "dataset": ("results/wave4_analysis.json", ("H7_calibration", "manipulation")),
}


def carries_manipulation_ece(name: str, tree: hf_publish.Tree) -> bool | None:
    """Do these bytes state the manipulation ECE D097 retracted? None where that cannot be read,
    or where the repository has no file that would state it."""
    path, keys = MANIPULATION_BLOCKS.get(name, (None, ()))
    if path is None or path not in tree:
        return None
    try:
        block = json.loads(tree[path].read_text())
        for key in keys:
            block = block[key]
        return "ece" in block
    except (ValueError, KeyError, TypeError):
        return None



def _get_bytes(url: str, timeout: float = 120.0) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers={"User-Agent": hf_publish._UA})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status), response.read()
    except urllib.error.HTTPError as error:
        return int(error.code), b""


def _matches(data: bytes, meta: dict[str, Any]) -> bool:
    """The bytes are the file a Hub listing names: by LFS SHA-256, or by git blob id."""
    if len(data) != meta["size"]:
        return False
    if meta["sha256"] is not None:
        return bool(hashlib.sha256(data).hexdigest() == meta["sha256"])
    return bool(hf_publish.git_blob_oid(data) == meta["git_oid"])


def observe_history(target: hf_publish.Target, head: str) -> dict[str, Any]:
    """Is a revision that is no longer the head still served to an anonymous reader?"""
    status, commits = hf_publish._get_json(f"{hf_publish.HUB}/api/{target.kind}/{target.repo_id}/commits/main")
    if status != 200 or not isinstance(commits, list):
        return {"http_status": status}
    ids = [c["id"] for c in commits]
    out: dict[str, Any] = {"http_status": status, "commits_listed": len(ids), "head_is_first_listed": ids[:1] == [head]}
    earlier = next((i for i in ids if i != head), None)
    out["earlier_revision"] = earlier
    if earlier is not None:
        status, listing = hf_publish._get_json(
            f"{hf_publish.HUB}/api/{target.kind}/{target.repo_id}/tree/{earlier}?recursive=true"
        )
        out["earlier_revision_listing_http_status"] = status
        out["earlier_revision_files_listed"] = len(listing) if isinstance(listing, list) else None
        files = [e for e in listing if e["type"] == "file"] if isinstance(listing, list) else []
        if files:
            smallest = min(files, key=lambda e: (e["size"], e["path"]))
            lfs = smallest.get("lfs")
            meta = {"size": smallest["size"], "sha256": lfs["oid"] if lfs else None, "git_oid": None if lfs else smallest["oid"]}
            status, data = _get_bytes(f"{target.web}/resolve/{earlier}/{urllib.parse.quote(smallest['path'])}")
            out["earlier_revision_file_read"] = {
                "path": smallest["path"],
                "http_status": status,
                "is_the_file_listed": status == 200 and _matches(data, meta),
            }
    return out


def take_snapshot(plan: dict[str, Any], out: Path) -> tuple[dict[str, Any], list[str]]:
    """NETWORK, anonymous, read-only. Every file of each repository at the revision the plan
    observed, written under `out/<target>/` only when it is the file the plan's listing names."""
    errors: list[str] = []
    record: dict[str, Any] = {
        "schema": 1,
        "observed_at": hf_publish._now(),
        "plan_built_from_commit": plan["built_from_commit"],
        "plan_observed_at": plan["observed_at"],
        "credential_present": hf_publish._credential() is not None,
        "targets": {},
    }
    if out.exists():
        shutil.rmtree(out)
    for target in hf_publish.TARGETS:
        entry = plan["targets"][target.name]
        files: dict[str, Any] = {}
        for path, meta in sorted(entry["hub"].items()):
            status, data = _get_bytes(old_url(entry, path))
            if status != 200:
                errors.append(f"{target.name} {path}: HTTP {status} at revision {entry['hub_revision'][:12]}")
                continue
            if not _matches(data, meta):
                errors.append(f"{target.name} {path}: the bytes served are not the file the plan's listing names")
                continue
            dest = out / target.name / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            files[path] = {**meta, "sha256_of_bytes": hashlib.sha256(data).hexdigest()}
        record["targets"][target.name] = {
            "repo_id": entry["repo_id"],
            "repo_type": entry["repo_type"],
            "url": entry["url"],
            "revision": entry["hub_revision"],
            "files": files,
            "bytes": sum(f["size"] for f in files.values()),
            "history": observe_history(target, entry["hub_revision"]),
        }
        record["targets"][target.name]["carries_manipulation_ece"] = carries_manipulation_ece(
            target.name, hf_publish._walk(out / target.name) if (out / target.name).is_dir() else {}
        )
    record["errors"] = errors
    out.mkdir(parents=True, exist_ok=True)
    (out / RECORD).write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    return record, errors


def snapshot_trees(snapshot: Path) -> dict[str, hf_publish.Tree]:
    return hf_publish.package_trees(snapshot)


def snapshot_errors(snapshot: Path) -> list[str]:
    """Offline. The directory holds its record and exactly the bytes the record names."""
    if not (snapshot / RECORD).is_file():
        return [f"{snapshot}: no {RECORD} (take one with `make hf-rollback-snapshot`)"]
    record = json.loads((snapshot / RECORD).read_text())
    errors = [f"snapshot: taken with errors: {e}" for e in record.get("errors", [])]
    expected = {RECORD} | {target.name for target in hf_publish.TARGETS}
    for stray in sorted(p.name for p in snapshot.iterdir() if p.name not in expected):
        errors.append(f"snapshot: `{stray}` is in the directory and the record does not account for it")
    for name, tree in snapshot_trees(snapshot).items():
        files = record["targets"].get(name, {}).get("files", {})
        for path in sorted(set(tree) | set(files)):
            if path not in files:
                errors.append(f"snapshot: {name}/{path} is in the directory and not in the record")
            elif path not in tree:
                errors.append(f"snapshot: {name}/{path} is in the record and not in the directory")
            elif not _matches(tree[path].read_bytes(), files[path]):
                errors.append(f"snapshot: {name}/{path} does not have the bytes the record names")
    return errors


def snapshot_plan_errors(snapshot: Path, plan: dict[str, Any]) -> list[str]:
    """Offline. The snapshot is of the Hub state this plan observed: same revisions, same files."""
    record = json.loads((snapshot / RECORD).read_text())
    errors = []
    for name, entry in sorted(plan["targets"].items()):
        held = record["targets"].get(name, {})
        if held.get("revision") != entry["hub_revision"]:
            errors.append(
                f"snapshot: {name} is of revision {str(held.get('revision'))[:12]};"
                f" the plan observed {entry['hub_revision'][:12]}"
            )
            continue
        listed = {p: {k: m[k] for k in ("size", "sha256", "git_oid")} for p, m in held["files"].items()}
        if listed != entry["hub"]:
            errors.append(f"snapshot: {name} does not hold exactly the files the plan lists for the Hub")
    return errors


# --- the rollback: the commits that restore a snapshot --------------------------------------


def remote_after_publish(plan: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The Hub as this plan would leave it, for a dry run: what it stages, and what it keeps.
    The revision is the commit the publish would create, which nobody knows before it exists."""
    out: dict[str, dict[str, Any]] = {}
    for name, entry in plan["targets"].items():
        files = {p: dict(m) for p, m in entry["staged"].items()}
        files |= {p: dict(entry["hub"][p]) for p in entry["actions"]["keep"]}
        published = any(entry["actions"][k] for k in _CHANGING)
        out[name] = {"revision": None if published else entry["hub_revision"], "files": files}
    return out


def rollback_requests(
    record: dict[str, Any], trees: dict[str, hf_publish.Tree], remote: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """One commit per repository whose head is not the snapshot: write what differs or is
    missing, delete what the snapshot does not hold. Hub-managed files are left alone."""
    requests = []
    for target in hf_publish.TARGETS:
        if target.name not in remote:
            continue
        tree = {p: f for p, f in trees[target.name].items() if p not in hf_publish.KEPT_REMOTE}
        there = {p: m for p, m in remote[target.name]["files"].items() if p not in hf_publish.KEPT_REMOTE}
        actions = hf_publish.diff(hf_publish.manifest(tree), there)
        if not any(actions[k] for k in _CHANGING):
            continue
        revision = record["targets"][target.name]["revision"]
        requests.append(
            {
                "target": target.name,
                "repo_id": target.repo_id,
                "repo_type": target.repo_type,
                "revision": "main",
                "parent_commit": remote[target.name]["revision"],
                "commit_message": f"roll back to the files of {revision[:12]} (docs/HF-PUBLISH-RUNBOOK.md)",
                "add": actions["add"] + actions["update"],
                "delete": list(actions["delete"]),
            }
        )
    return requests


def inverse_errors(plan: dict[str, Any], requests: list[dict[str, Any]]) -> list[str]:
    """A rollback from the state the plan would leave is the plan's commits, inverted."""
    errors = []
    got = {r["target"]: r for r in requests}
    for commit in plan["commits"]:
        actions = plan["targets"][commit["target"]]["actions"]
        back = got.pop(commit["target"], None)
        if back is None:
            errors.append(f"rollback: no commit undoes the plan's commit to {commit['target']}")
        elif sorted(back["add"]) != sorted(actions["update"] + actions["delete"]) or sorted(back["delete"]) != sorted(actions["add"]):
            errors.append(f"rollback: the commit to {commit['target']} is not the plan's commit inverted")
    errors += [f"rollback: a commit to {name}, where the plan commits nothing" for name in sorted(got)]
    return errors


def retracted_figure_errors(trees: dict[str, hf_publish.Tree], requests: list[dict[str, Any]]) -> list[str]:
    """Would a rollback put a manipulation ECE back on a head? (D097)"""
    errors = []
    for request in requests:
        path = MANIPULATION_BLOCKS.get(request["target"], (None, ()))[0]
        if path is None or path not in request["add"]:
            continue
        carries = carries_manipulation_ece(request["target"], trees[request["target"]])
        if carries is None:
            errors.append(f"rollback: {request['target']} {path} cannot be read for a manipulation ECE")
        elif carries:
            errors.append(
                f"rollback: restores {request['target']} {path}, which carries the manipulation ECE"
                f" D097 retracted (pass {RESTORE_FLAG} to do it anyway)"
            )
    return errors


def apply_rollback(
    requests: list[dict[str, Any]], trees: dict[str, hf_publish.Tree], api: Any, operations: Any
) -> list[str]:
    """Issue the commits. Every file is on disk before the first one is sent."""
    for request in requests:
        for path in request["add"]:
            if not trees[request["target"]][path].is_file():
                raise RuntimeError(f"refusing to roll back: {request['target']} {path} is not in the snapshot")
    done = []
    for request in requests:
        tree = trees[request["target"]]
        ops = [
            operations.CommitOperationAdd(path_in_repo=p, path_or_fileobj=str(tree[p])) for p in request["add"]
        ] + [operations.CommitOperationDelete(path_in_repo=p) for p in request["delete"]]
        api.create_commit(
            repo_id=request["repo_id"],
            repo_type=request["repo_type"],
            operations=ops,
            commit_message=request["commit_message"],
            revision=request["revision"],
            parent_commit=request["parent_commit"],
        )
        done.append(request["target"])
    return done


def _operations() -> tuple[Any, str]:
    try:
        library: Any = importlib.import_module("huggingface_hub")
        return library, f"huggingface_hub {library.__version__}"
    except ImportError:
        return hf_publish._PlainOperations, "scripts/hf_publish.py (huggingface_hub is not installed)"


def _commit_record(commit: dict[str, Any]) -> dict[str, Any]:
    operations = [hf_publish._operation_record(op) for op in commit["operations"]]
    return {
        "repo_id": commit["repo_id"],
        "repo_type": commit["repo_type"],
        "revision": commit["revision"],
        "parent_commit": commit["parent_commit"],
        "commit_message": commit["commit_message"],
        "files_written": sum(op["op"] == "add" for op in operations),
        "files_deleted": sum(op["op"] == "delete" for op in operations),
        "operations": operations,
    }


def dry_run_rollback(snapshot: Path, plan: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Offline. The commits that would undo a publish of `plan`, sent nowhere.

    The Hub is taken to be what the plan would leave. The parent of each commit is then the
    commit the publish creates, which does not exist yet, so it is recorded as null; a real
    rollback observes the Hub and names the revision it sees. A restored manipulation ECE is
    reported in `would_restore_retracted_figure` and is not an error of the dry run."""
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    record: dict[str, Any] = {"schema": 1, "snapshot": _shown(snapshot), "requests_made": 0, "commits": []}
    with no_network.refused() as attempts:
        errors = snapshot_errors(snapshot)
        if not errors:
            held = json.loads((snapshot / RECORD).read_text())
            record |= {
                "snapshot_record_sha256": sha256_file(snapshot / RECORD),
                "snapshot_observed_at": held["observed_at"],
                "plan_built_from_commit": plan["built_from_commit"],
                "plan_package_digest": plan["package_digest"],
                "hub_assumed": "what the plan would leave",
            }
            errors = snapshot_plan_errors(snapshot, plan)
        if not errors:
            trees = snapshot_trees(snapshot)
            requests = rollback_requests(held, trees, remote_after_publish(plan))
            errors = inverse_errors(plan, requests)
            record["would_restore_retracted_figure"] = retracted_figure_errors(trees, requests)
            operations, record["operations_from"] = _operations()
            api = hf_publish._RecordingApi()
            record["targets_committed"] = apply_rollback(requests, trees, api, operations)
            record["commits"] = [_commit_record(c) for c in api.commits]
            for commit in record["commits"]:
                files = held["targets"][commit["repo_type"]]["files"]
                for op in commit["operations"]:
                    if op["op"] == "add" and (op["sha256"], op["size"]) != (files[op["path"]]["sha256_of_bytes"], files[op["path"]]["size"]):
                        errors.append(f"rollback: {commit['repo_type']} {op['path']}: the operation's bytes are not the snapshot's")
    record["requests_made"] = attempts.count
    errors += [f"the dry run reached for the network: {seen}" for seen in attempts.seen]
    return record, errors


def rollback(
    snapshot: Path, expect_record_sha256: str, targets: list[str], restore_retracted: bool, api: Any, operations: Any
) -> tuple[dict[str, Any], list[str]]:
    """UPLOADS through `api`. Observe the Hub, restore the snapshot's files, observe again."""
    errors = snapshot_errors(snapshot)
    if not errors and sha256_file(snapshot / RECORD) != expect_record_sha256:
        errors = [f"snapshot: {RECORD} is not the record whose SHA-256 was given"]
    report: dict[str, Any] = {"snapshot": _shown(snapshot), "rolled_back": [], "left_to_change": {}}
    if errors:
        return report, errors
    held = json.loads((snapshot / RECORD).read_text())
    trees = snapshot_trees(snapshot)
    chosen = [t for t in hf_publish.TARGETS if t.name in targets]

    def observe() -> dict[str, dict[str, Any]]:
        return {t.name: hf_publish.observe_remote(t) for t in chosen}

    requests = rollback_requests(held, trees, observe())
    blocked = [] if restore_retracted else retracted_figure_errors(trees, requests)
    if blocked:
        return report, blocked
    report["rolled_back"] = apply_rollback(requests, trees, api, operations)
    left = rollback_requests(held, trees, observe())
    report["left_to_change"] = {r["target"]: len(r["add"]) + len(r["delete"]) for r in left}
    if left:
        errors.append(f"after the rollback the Hub still differs from the snapshot: {report['left_to_change']}")
    return report, errors


# --- a snapshot is not replaced by one of another Hub state (D202) --------------------------


def snapshot_overwrite_errors(plan: dict[str, Any], out: Path) -> list[str]:
    """Offline. May `--snapshot` write to `out`? Yes when it is absent or empty, or holds a
    snapshot of the very revisions this plan observed (a retake of the same state). A snapshot
    of other revisions is what a rollback of an earlier upload needs, and a directory that is
    not a snapshot is somebody's files: neither is removed."""
    if not out.exists() or (out.is_dir() and not any(out.iterdir())):
        return []
    if not (out / RECORD).is_file():
        return [f"{_shown(out)} exists and is not a snapshot (no {RECORD}); it was left as it is"]
    try:
        held = json.loads((out / RECORD).read_text())["targets"]
        other = sorted(n for n, e in plan["targets"].items() if held.get(n, {}).get("revision") != e["hub_revision"])
    except (ValueError, KeyError, TypeError, AttributeError):
        return [f"{_shown(out)}/{RECORD} cannot be read; the directory was left as it is"]
    if other:
        return [
            f"{_shown(out)} holds a snapshot of other revisions than the committed plan observed ({', '.join(other)})."
            " It may be the only local copy of what the Hub served before an upload, and was left as it is:"
            " give --snapshot another directory, or move this one aside"
        ]
    return []


# --- where an upload can stop, and what each stop leaves (D202) -----------------------------

CREATED = "<the commit step 4 created>"


def _same_file(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Two listings name one file. A Hub listing gives a git blob id or an LFS SHA-256, never
    both, so a missing value on both sides is not agreement (`hf_publish.diff` compares a
    staged file, which has both, with a listing; this compares any two)."""
    if a["size"] != b["size"]:
        return False
    return any(a[k] is not None and a[k] == b[k] for k in ("sha256", "git_oid"))


def plan_after(plan: dict[str, Any], accepted: list[str]) -> dict[str, Any]:
    """The plan a retake would write once the Hub has accepted the commits to `accepted` and
    no other: for those repositories the Hub lists what was staged and what is kept, at a
    revision nobody knows yet; the others are as the plan observed them. A published file is
    listed here with both of its digests, where the Hub would give one."""
    after: dict[str, Any] = json.loads(json.dumps(plan))
    left = remote_after_publish(plan)
    for name in accepted:
        entry = after["targets"][name]
        entry["hub"] = dict(sorted(left[name]["files"].items()))
        entry["hub_revision"] = CREATED
        entry["actions"] = hf_publish.diff(entry["staged"], entry["hub"])
    after["commits"] = hf_publish.commit_requests(after)
    return after


def undo_from_listing(before: dict[str, Any], now: dict[str, Any]) -> dict[str, list[str]]:
    """What a rollback writes back and deletes to turn the listing `now` into `before`.
    Files the Hub manages are left alone, as in `rollback_requests`."""
    before = {p: m for p, m in before.items() if p not in hf_publish.KEPT_REMOTE}
    now = {p: m for p, m in now.items() if p not in hf_publish.KEPT_REMOTE}
    return {
        "written_back": sorted(p for p, m in before.items() if p not in now or not _same_file(m, now[p])),
        "deleted": sorted(p for p in now if p not in before),
    }


def failure_states(plan: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Offline, from the plan alone. One state per place the upload can stop: before its first
    commit, after each commit the Hub accepted while it refused the next, and after the last.

    Per state: which repositories are published, which commit was refused, which were never
    sent; the commits a rollback to the plan's Hub listing would send; whether that rollback
    writes back a file that can state the retracted figure; and what a repeat of the upload
    with the same package would meet. The errors are the properties that must hold: the undo
    is the accepted commits inverted and touches no other repository, and a repeat after a
    partial upload is refused by `hf_publish.hub_continuity_errors`."""
    states: list[dict[str, Any]] = []
    errors: list[str] = []
    commits = plan["commits"]
    for k in range(len(commits) + 1):
        accepted = [c["target"] for c in commits[:k]]
        after = plan_after(plan, accepted)
        undo = []
        for name, entry in plan["targets"].items():
            actions = undo_from_listing(entry["hub"], after["targets"][name]["hub"])
            if actions["written_back"] or actions["deleted"]:
                path = MANIPULATION_BLOCKS.get(name, (None, ()))[0]
                undo.append({"target": name, "repo_id": entry["repo_id"], **actions,
                             "writes_back_a_file_that_can_state_the_retracted_figure": path if path in actions["written_back"] else None})  # fmt: skip
        for item in undo:
            planned = plan["targets"][item["target"]]["actions"]
            if item["target"] not in accepted:
                errors.append(f"stop after {k} commit(s): the undo touches {item['target']}, which was not published")
            elif item["written_back"] != sorted(planned["update"] + planned["delete"]) or item["deleted"] != sorted(planned["add"]):
                errors.append(f"stop after {k} commit(s): the undo of {item['target']} is not its commit inverted")
        if sorted(i["target"] for i in undo) != sorted(accepted):
            errors.append(f"stop after {k} commit(s): the undo does not cover exactly the repositories published")
        refusal = hf_publish.hub_continuity_errors(plan, after, "the package's plan")
        if bool(refusal) != bool(accepted):
            errors.append(f"stop after {k} commit(s): a repeat with the same package is {'refused' if refusal else 'let through'}")
        states.append(
            {
                "commits_accepted": k,
                "published": accepted,
                "refused": commits[k]["target"] if k < len(commits) else None,
                "never_sent": [c["target"] for c in commits[k + 1 :]],
                "complete": k == len(commits),
                "undo": undo,
                "repeat_with_the_same_package": {"refused": bool(refusal), "because": refusal},
                "a_retaken_plan_would_send": [
                    {"target": c["target"], "written": len(c["add"]), "deleted": len(c["delete"])} for c in after["commits"]
                ],
            }
        )
    return states, errors


def rehearse_failures(plan: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """`failure_states`, where no connection can be opened, with the attempts counted."""
    with no_network.refused() as attempts:
        states, errors = failure_states(plan)
    errors += [f"the rehearsal reached for the network: {seen}" for seen in attempts.seen]
    record = {
        "schema": 1,
        "plan_built_from_commit": plan["built_from_commit"],
        "plan_package_digest": plan["package_digest"],
        "from": "the plan's listings; no package, no snapshot, no request",
        "requests_made": attempts.count,
        "states": states,
    }
    return record, errors


def _state_words(state: dict[str, Any]) -> str:
    if state["complete"]:
        return "every commit accepted" if state["published"] else "nothing to send"
    return f"{', '.join(state['published']) or 'nothing'} published; the commit to {state['refused']} refused"


# --- preflight: every digest link, offline --------------------------------------------------


def _shown(path: Path) -> str:
    """A path as a reader of a report should see it: inside the checkout, relative to it."""
    try:
        return path.resolve().relative_to(_ROOT.resolve()).as_posix()
    except ValueError:
        return str(path)


def _link(name: str, ok: bool | None, detail: str) -> dict[str, Any]:
    return {"link": name, "holds": ok, "detail": detail}


def preflight(package: Path = DEFAULT_PACKAGE, snapshot: Path = DEFAULT_SNAPSHOT) -> dict[str, Any]:
    """Offline, writes nothing. Each link between the committed plan and what would be sent.

    `holds` is true, false, or null where the thing to compare is absent or only informs.
    READY needs every required link true. The Hub is not asked: whether it still serves what
    the plan observed is what the upload itself checks, through each commit's parent."""
    links: list[dict[str, Any]] = []
    plan = json.loads(hf_publish.PLAN_PATH.read_text())
    digest = plan["package_digest"]
    links.append(_link("plan.digest", hf_publish.package_digest(plan) == digest,
                       "the plan's package digest is the digest of the staged files it lists"))  # fmt: skip
    links.append(_link("plan.commits", plan.get("commits") == hf_publish.commit_requests(plan),
                       "the plan's commits are the ones its actions imply"))  # fmt: skip
    flags = []
    if plan["uploaded"]:
        flags.append("the plan records an upload")
    if plan["tracked_files_differ_from_commit"]:
        flags.append("the plan was built from a tree with uncommitted changes")
    flags += hf_publish.plan_errors(plan)
    links.append(_link("plan.flags", not flags, "; ".join(flags) or "not uploaded, built from a committed tree, no check failing"))
    gate = hf_publish.check()
    links.append(_link("plan.tree", not gate,
                       "; ".join(gate[:3]) + (f"; and {len(gate) - 3} more" if len(gate) > 3 else "")
                       if gate else "`hf_publish.py --check`: the plan describes this checkout"))  # fmt: skip
    if CONTINUITY_PATH.is_file():
        through = json.loads(CONTINUITY_PATH.read_text())["through"]
        covered = through["package_digest"] == digest and through["built_from_commit"] == plan["built_from_commit"]
        links.append(_link("continuity", covered,
                           "docs/HF-PLAN-CONTINUITY.json ends at this plan" if covered
                           else f"docs/HF-PLAN-CONTINUITY.json ends at the plan built from {through['built_from_commit'][:12]}"
                           " (`make hf-plan-continuity`)"))  # fmt: skip
    else:
        links.append(_link("continuity", None, "docs/HF-PLAN-CONTINUITY.json is absent"))
    if (package / hf_publish._PACKAGE_PLAN).is_file():
        errors = hf_publish.verify_package(package)
        if not errors and json.loads((package / hf_publish._PACKAGE_PLAN).read_text()) != plan:
            errors = ["its plan is not the committed plan"]
        sums = package / hf_publish._PACKAGE_SUMS
        if not errors and "sha256:" + sha256_file(sums) != digest:
            errors = ["SHA256SUMS does not hash to the plan's package digest"]
        links.append(_link("package", not errors, "; ".join(errors[:3]) or f"{_shown(package)} holds the plan's bytes and its SHA256SUMS hashes to the package digest"))
    else:
        links.append(_link("package", False, f"{_shown(package)} is absent (`make hf-ready`)"))
    if (snapshot / RECORD).is_file():
        errors = snapshot_errors(snapshot) or snapshot_plan_errors(snapshot, plan)
        links.append(_link("snapshot", not errors, "; ".join(errors[:3]) or
                           f"{_shown(snapshot)} holds the Hub's files at the revisions the plan observed; record sha256 {sha256_file(snapshot / RECORD)}"))  # fmt: skip
    else:
        links.append(_link("snapshot", False, f"{_shown(snapshot)} is absent (`make hf-rollback-snapshot`)"))
    states, wrong = failure_states(plan)
    links.append(_link("failure_states", not wrong, "; ".join(wrong[:3]) or
                       f"at each of the {len(states)} place(s) the upload can stop, the undo is the accepted commits inverted"
                       " and a repeat after a partial upload is refused"))  # fmt: skip
    reports = sorted(DRY_RUN_REPORTS.glob("upload-*.json")) if DRY_RUN_REPORTS.is_dir() else []
    same = [p.name for p in reports if json.loads(p.read_text()).get("package_digest") == digest]
    links.append(_link("committed_dry_runs", None,
                       f"{len(same)} of {len(reports)} committed dry-run report(s) are of this plan's package"
                       " (dated observations; `make hf-ready` runs one on the package)"))  # fmt: skip
    links.append(_link("credential", None,
                       "a Hub credential is in this environment" if hf_publish._credential() else "no Hub credential is in this environment"))  # fmt: skip
    failing = [entry["link"] for entry in links if entry["holds"] is False]
    return {
        "schema": 1,
        "plan_built_from_commit": plan["built_from_commit"],
        "plan_observed_at": plan["observed_at"],
        "package_digest": digest,
        "links": links,
        "failing": failing,
        "standing": "NOT READY" if failing else "READY FOR THE OWNER",
        "hub_observed": False,
    }


# --- the operator sheet ---------------------------------------------------------------------


def _n(items: list[Any]) -> str:
    return str(len(items))


def sheet(plan: dict[str, Any]) -> str:
    """The plan as the steps a person takes, with the values they should see. A function of
    the plan's content, like `hf_publish.render`."""
    plan = hf_publish.canonical(plan)
    seen = visibility(plan)
    after = remote_after_publish(plan)
    short = plan["built_from_commit"][:12]
    lines = [
        "# Hugging Face publish: operator sheet",
        "",
        f"Generated by `scripts/hf_operator.py --sheet` from the publish plan built from `{short}`,",
        f"observed {plan['observed_at']}. Not committed: it is a function of that plan, and stale when the",
        "plan is. The procedure in words, and what each step proves, is `docs/HF-PUBLISH-RUNBOOK.md`.",
        "",
        "Only the repository owner uploads. No step before step 4 needs or should have a credential.",
        "",
        "## 1. Hold the bytes (offline, no credential)",
        "",
        "    make hf-ready",
        "",
        f"- It must end with `hf-ready: hf/package/ is the committed plan's bytes`, and the package digest it prints must be `{plan['package_digest']}`.",
        "- The dry run must print `requests made: 0` and these commits, in this order:",
    ]
    for commit in plan["commits"]:
        lines.append(
            f"  - {commit['target']} `{commit['repo_id']}`, parent `{commit['parent_commit']}`:"
            f" {_n(commit['add'])} written, {_n(commit['delete'])} deleted."
        )
    if not plan["commits"]:
        lines.append("  - none: the Hub already serves what is staged.")
    lines += [
        "",
        "## 2. Keep what the Hub serves now (network, anonymous, read-only)",
        "",
        "    make hf-rollback-snapshot",
        "",
        "It fetches every file at the revisions below and keeps a file only when it is the one the plan lists:",
        "",
        "| Repository | Revision | Files | Bytes |",
        "|---|---|---:|---:|",
    ]
    for name, entry in plan["targets"].items():
        lines.append(f"| {name} `{entry['repo_id']}` | `{entry['hub_revision']}` | {_n(list(entry['hub']))} | {sum(m['size'] for m in entry['hub'].values())} |")
    lines += [
        "",
        "Write down the `record sha256` it prints. A rollback asks for it. `make hf-rollback-dry-run` then prints the commits that would undo step 4; it must print `requests made: 0`.",
        "",
        "## 3. Preflight (offline, no credential)",
        "",
        "    make hf-operator-preflight",
        "",
        "It must print `READY FOR THE OWNER`. Any other standing names the link that does not hold; do not upload.",
        "",
        "## What step 4 makes public",
        "",
        "All three repositories answered an anonymous request when the plan was taken, so each is public:",
        "a commit to one is readable by anyone as soon as the Hub accepts it. There is no draft state.",
        "",
    ]
    for name in ("dataset", "model", "space"):
        v = seen[name]
        lines.append(f"### {name}: `{v['repo_id']}`")
        lines.append("")
        if not v["changes"]:
            lines += ["Nothing changes; no commit is sent.", ""]
            continue
        lines.append(f"- Published for the first time ({_n(v['published_for_the_first_time'])} file(s), {v['bytes_published_for_the_first_time']} bytes): {hf_publish._files([f['path'] for f in v['published_for_the_first_time']])}.")
        lines.append(f"- Replaced on the head ({_n(v['replaced_on_the_head'])}): {hf_publish._files([f['path'] for f in v['replaced_on_the_head']])}.")
        lines.append(f"- Removed from the head ({_n(v['removed_from_the_head'])}): {hf_publish._files([f['path'] for f in v['removed_from_the_head']])}.")
        lines.append(f"- Every replaced or removed file stays readable at `{v['url']}/resolve/{v['hub_revision']}/<path>`: the publish adds a commit and removes none.")
        lines.append("")
    if seen["retracted_figure"]["hub_space_serves_a_manipulation_ece"]:
        lines += [
            "The Space's head serves the manipulation ECE that D097 retracted. After step 4 the head no longer does,",
            f"and the file that does stays readable at <{seen['retracted_figure']['stays_readable_at']}>.",
            "Taking it off the Hub altogether would mean rewriting that repository's history, which nothing here does.",
            "",
        ]
    lines += [
        "## 4. Upload (owner only; the one step with a credential)",
        "",
        "    HF_TOKEN=... make hf-publish-package",
        "",
        "- It repeats step 1, observes the Hub again, and sends one commit per repository, in the order of step 1.",
        "- It sends nothing, and leaves the plan as it is, unless each head it observes is the revision in the table of step 2,",
        "  each listing is the plan's, and the commits it would send are the ones of step 1. A head that moved since the plan",
        "  was taken ends it with `refusing to upload: this is not the upload the plan describes`.",
        "- Each commit names the revision just observed as its parent. If a repository moves between that observation and",
        "  the commit, the Hub refuses the commit.",
        "- It ends by observing the Hub again and rewriting `docs/HF-PUBLISH-PLAN.{json,md}`; it fails if anything is left to change.",
        "",
        "### If step 4 stops part way",
        "",
        "The commits are not one transaction. These are the places it can stop (`make hf-failure-rehearsal` derives them):",
        "",
        "| Stopped with | Undo (step 6) sends | A repeat of step 4 as it is |",
        "|---|---|---|",
    ]
    for state in failure_states(plan)[0]:
        undo = "; ".join(f"{u['target']}: {_n(u['written_back'])} written back, {_n(u['deleted'])} deleted" for u in state["undo"]) or "nothing"
        if state["complete"]:
            repeat = "nothing left to send; go to step 5"
        elif state["published"]:
            repeat = "refused: " + ", ".join(state["published"]) + " moved; retake the plan first"
        else:
            repeat = "allowed: the Hub is as the plan observed it"
        lines.append(f"| {_state_words(state)} | {undo} | {repeat} |")
    lines += [
        "",
        "After a partial stop, either undo (step 6, with the snapshot and the digest of step 2), or go on: `make hf-plan`,",
        "commit the plan, `make hf-plan-continuity`, commit, then this sheet again from step 1. Going on, do not retake the",
        "snapshot into `.hub-rollback/`: it is the only local copy of what the Hub served before the first commit, and",
        "`make hf-rollback-snapshot` refuses to replace it. Take the second one elsewhere",
        "(`python3 scripts/hf_operator.py --snapshot DIR`) and give the preflight `--snapshot-dir DIR`.",
        "",
        "## 5. Record it",
        "",
        "    git add docs/HF-PUBLISH-PLAN.json docs/HF-PUBLISH-PLAN.md && git commit",
        "    make hf-plan-continuity && make availability",
        "",
        "The committed plan must then say `Uploaded by the run that wrote this file: yes` and list no add, update or delete.",
        "",
        "## 6. Undo it (owner only)",
        "",
        "    HF_TOKEN=... python3 scripts/hf_operator.py --rollback .hub-rollback --expect-record-sha256 <the sha256 of step 2>",
        "",
        "It observes the Hub, and for each repository whose head is not the snapshot sends one commit that restores it.",
        "If the publish went through as planned, those commits are:",
        "",
    ]
    for commit in plan["commits"]:
        actions = plan["targets"][commit["target"]]["actions"]
        lines.append(
            f"- {commit['target']} `{commit['repo_id']}`: {len(actions['update']) + len(actions['delete'])} file(s) written back"
            f" ({hf_publish._files(actions['update'] + actions['delete'])}), {_n(actions['add'])} deleted ({hf_publish._files(actions['add'])})."
        )
    if not plan["commits"]:
        lines.append("- none.")
    lines += [
        "",
        "- A rollback is a further commit. The published files stay readable at the revision the publish created.",
        "- `--target NAME` (repeatable) limits it to one repository.",
    ]
    lines += [
        "- A rollback that would put the retracted manipulation ECE back on a head is refused unless",
        f"  `{RESTORE_FLAG}` is given. The dry run of step 2 names each file that applies to.",
    ]
    if seen["retracted_figure"]["hub_space_serves_a_manipulation_ece"] and after["space"]["revision"] is None:
        lines.append("  It applies to the Space here: prefer fixing forward (correct the tree, retake the plan, publish again).")
    lines += ["- Afterwards run `make hf-plan` and commit it, so the plan says what the Hub serves.", ""]
    lines += [
        "## Checklist",
        "",
        "Tick each line only on seeing the text quoted in it. Stop at the first that cannot be ticked.",
        "",
        "- [ ] `git status --porcelain` prints nothing, and `git rev-parse HEAD` is the commit to be published.",
        "- [ ] Step 1 ended `hf-ready: hf/package/ is the committed plan's bytes`.",
        f"- [ ] Step 1 printed the package digest `{plan['package_digest']}`.",
        f"- [ ] Step 1's dry run printed `requests made: 0` and {_n(plan['commits'])} commit(s), with the parents listed under step 1.",
        "- [ ] Step 2 ended `ok; record sha256 ...`, and that SHA-256 is written down outside this checkout.",
        "- [ ] `make hf-rollback-dry-run` ended `ok; requests made: 0`, and its notes on the retracted figure were read.",
        "- [ ] `make hf-failure-rehearsal` ended `ok; requests made: 0`.",
        "- [ ] Step 3 ended `READY FOR THE OWNER`.",
        "- [ ] \"What step 4 makes public\" above was read, file list by file list.",
        "- [ ] No credential was in the environment for any line above (step 3 prints `no Hub credential is in this environment`).",
        "- [ ] Step 4 ran with the credential and ended without `refusing to upload` and without `the Hub still differs`.",
        "- [ ] Step 5's plan says `Uploaded by the run that wrote this file: yes`, and it is committed.",
        "- [ ] The credential is out of the environment again (`unset` it, or close the shell).",
        "",
    ]
    return "\n".join(lines)


# --- command line ---------------------------------------------------------------------------


def _committed_plan() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(hf_publish.PLAN_PATH.read_text())
    return loaded


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--sheet", action="store_true", help="offline: print the operator sheet for the committed plan")
    mode.add_argument("--preflight", action="store_true", help="offline: every digest link; exit 2 unless READY")
    mode.add_argument("--snapshot", type=Path, metavar="DIR", help="NETWORK, read-only: write the Hub's files as the plan saw them to DIR")
    mode.add_argument("--verify-snapshot", type=Path, metavar="DIR", help="offline: DIR holds those bytes")
    mode.add_argument("--dry-run-rollback", type=Path, metavar="DIR", help="offline, no credential: the commits that would undo the publish; nothing is sent")
    mode.add_argument("--rehearse-failures", action="store_true", help="offline, no credential: each place the upload can stop, the undo from there, and whether a repeat is refused; nothing is sent")
    mode.add_argument("--rollback", type=Path, metavar="DIR", help="UPLOADS (needs HF_TOKEN): restore DIR's files on the Hub")
    parser.add_argument("--out", type=Path, metavar="FILE", help="with --sheet: write it to FILE instead of printing it")
    parser.add_argument("--package", type=Path, default=DEFAULT_PACKAGE, metavar="DIR", help="with --preflight: the package (default hf/package)")
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT, metavar="DIR", help="with --preflight: the snapshot (default .hub-rollback)")
    parser.add_argument("--report", type=Path, metavar="FILE", help="with --snapshot, --preflight, --dry-run-rollback or --rehearse-failures: also write the record")
    parser.add_argument("--expect-record-sha256", metavar="HEX", help=f"with --rollback: the SHA-256 of DIR/{RECORD}, as printed when it was taken")
    parser.add_argument("--target", action="append", choices=[t.name for t in hf_publish.TARGETS], help="with --rollback: only this repository (repeatable)")
    parser.add_argument(RESTORE_FLAG, action="store_true", help="with --rollback: allow putting D097's retracted figure back on a head")
    args = parser.parse_args(argv)

    def write_report(record: dict[str, Any]) -> None:
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")

    if args.sheet:
        text = sheet(_committed_plan())
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text)
        else:
            sys.stdout.write(text)
        return 0
    if args.preflight:
        result = preflight(args.package, args.snapshot_dir)
        write_report({"observed_at": hf_publish._now(), **result})
        for entry in result["links"]:
            mark = {True: "ok  ", False: "FAIL", None: "note"}[entry["holds"]]
            print(f"hf-operator preflight: {mark} {entry['link']}: {entry['detail']}")
        print(f"hf-operator preflight: {result['standing']} (plan built from {result['plan_built_from_commit'][:12]}; the Hub was not asked)")
        return 2 if result["failing"] else 0
    if args.rehearse_failures:
        rehearsal, errors = rehearse_failures(_committed_plan())
        rehearsal = {"observed_at": hf_publish._now(), "errors": errors, "credential_present": hf_publish._credential() is not None, **rehearsal}
        write_report(rehearsal)
        for error in errors:
            print(f"hf-operator: {error}", file=sys.stderr)
        for state in rehearsal["states"]:
            undo = "; ".join(f"{u['target']} {len(u['written_back'])} written back, {len(u['deleted'])} deleted" for u in state["undo"]) or "nothing"
            repeat = "a repeat with the same package is " + ("refused" if state["repeat_with_the_same_package"]["refused"] else "not refused")
            print(f"hf-operator failure rehearsal: {_state_words(state)}: undo sends {undo}; {'nothing is left to send' if state['complete'] else repeat}")
            for item in state["undo"]:
                if item["writes_back_a_file_that_can_state_the_retracted_figure"]:
                    print(
                        f"hf-operator failure rehearsal: note: that undo writes back {item['target']}"
                        f" {item['writes_back_a_file_that_can_state_the_retracted_figure']}, which can state the figure D097 retracted;"
                        " `make hf-rollback-dry-run` reads the snapshot's copy"
                    )
        print(f"hf-operator failure rehearsal: {'FAIL' if errors else 'ok'}; requests made: {rehearsal['requests_made']} (nothing sent; the Hub was not asked)")
        return 1 if errors else 0
    if args.snapshot:
        blocked = snapshot_overwrite_errors(_committed_plan(), args.snapshot)
        if blocked:
            for error in blocked:
                print(f"hf-operator: {error}", file=sys.stderr)
            print("hf-operator snapshot: nothing was fetched or written", file=sys.stderr)
            return 2
        record, errors = take_snapshot(_committed_plan(), args.snapshot)
        write_report(record)
        for error in errors:
            print(f"hf-operator: {error}", file=sys.stderr)
        for name, entry in record["targets"].items():
            print(f"hf-operator snapshot: {name} {entry['repo_id']} at {entry['revision'][:12]}: {len(entry['files'])} file(s), {entry['bytes']} bytes")
        print(f"hf-operator snapshot {args.snapshot}: {'FAIL' if errors else 'ok'}; record sha256 {sha256_file(args.snapshot / RECORD)}")
        return 1 if errors else 0
    if args.verify_snapshot:
        errors = snapshot_errors(args.verify_snapshot)
        errors = errors or snapshot_plan_errors(args.verify_snapshot, _committed_plan())
        for error in errors:
            print(f"hf-operator: {error}", file=sys.stderr)
        tail = "" if errors else f"; record sha256 {sha256_file(args.verify_snapshot / RECORD)}"
        print(f"hf-operator snapshot {args.verify_snapshot}: {'FAIL' if errors else 'ok'}{tail}")
        return 1 if errors else 0
    if args.dry_run_rollback:
        dry, errors = dry_run_rollback(args.dry_run_rollback, _committed_plan())
        dry = {"observed_at": hf_publish._now(), "errors": errors, "credential_present": hf_publish._credential() is not None, **dry}
        write_report(dry)
        for error in errors:
            print(f"hf-operator: {error}", file=sys.stderr)
        for commit in dry["commits"]:
            print(
                f"hf-operator rollback dry run: {commit['repo_type']} {commit['repo_id']}:"
                f" {commit['files_written']} written back, {commit['files_deleted']} deleted (not sent)"
            )
        for note in dry.get("would_restore_retracted_figure", []):
            print(f"hf-operator rollback dry run: note: {note}")
        print(f"hf-operator rollback dry run {args.dry_run_rollback}: {'FAIL' if errors else 'ok'}; requests made: {dry['requests_made']}")
        return 1 if errors else 0

    token = hf_publish._credential()
    if token is None:
        print("hf-operator: --rollback needs HF_TOKEN; nothing was read or uploaded", file=sys.stderr)
        return 2
    if not args.expect_record_sha256:
        print("hf-operator: --rollback needs --expect-record-sha256; nothing was read or uploaded", file=sys.stderr)
        return 2
    import huggingface_hub

    targets = args.target or [t.name for t in hf_publish.TARGETS]
    report, errors = rollback(
        args.rollback, args.expect_record_sha256, targets, args.restore_retracted_figure,
        huggingface_hub.HfApi(token=token), huggingface_hub,
    )  # fmt: skip
    for error in errors:
        print(f"hf-operator: {error}", file=sys.stderr)
    print(json.dumps(report, indent=1))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
