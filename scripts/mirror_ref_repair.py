"""Non-destructively repair exact missing or fast-forwardable refs in a local bare mirror.

The wave-24 verifier's N2 debt was concrete: worker clones physically shared objects with a
bare mirror, while that mirror lacked exact integrated branch refs that GitHub held. Object
sharing made the objects visible; it did not make the mirror's refs current. This utility is
the deliberately narrow repair control for that operational defect.

Safety properties:

- only exact `refs/heads/...` names are accepted;
- the mirror must be an existing local bare repository;
- the fetch uses explicit `ref:ref` refspecs and never a force flag;
- an existing divergent or non-fast-forward mirror ref is refused by git rather than overwritten;
- no ref is deleted and no unrelated refspec is fetched;
- before and after states are recorded with `git ls-remote` comparison evidence;
- a receipt is operational provenance, never scientific validation evidence.

Example:

    python3 scripts/mirror_ref_repair.py \
      --mirror /path/to/vernier.git --remote origin --execute \
      --ref refs/heads/hillclimb/w23-integrated-vernier \
      --ref refs/heads/hillclimb/w24-integrated-vernier \
      --receipt docs/observations/clone-mirror-hygiene/w25-exact-ref-repair.json
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import clone_mirror_provenance as provenance  # noqa: E402

SCHEMA = "vernier.exact-mirror-ref-repair/1"


class RepairError(RuntimeError):
    """The requested mirror repair is unsafe, malformed or impossible as stated."""


def _git_text(args: list[str], cwd: Path | None = None) -> str | None:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=20)
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def valid_exact_head_ref(ref: str) -> bool:
    if not ref.startswith("refs/heads/") or ref == "refs/heads/":
        return False
    if any(ch.isspace() for ch in ref) or any(token in ref for token in ("..", "*", "?", "[", "\\")):
        return False
    return subprocess.run(["git", "check-ref-format", ref], capture_output=True, text=True).returncode == 0


def validate_refs(refs: list[str]) -> list[str]:
    if not refs:
        raise RepairError("at least one exact --ref is required")
    bad = [ref for ref in refs if not valid_exact_head_ref(ref)]
    if bad:
        raise RepairError("not exact safe refs/heads names: " + ", ".join(bad))
    if len(refs) != len(set(refs)):
        raise RepairError("duplicate refs are not accepted")
    return refs


def local_bare_mirror(path_text: str) -> Path:
    path = Path(path_text).expanduser()
    if not path.is_absolute():
        path = path.resolve()
    if not path.is_dir():
        raise RepairError(f"mirror `{path}` is not an existing local directory")
    bare = subprocess.run(
        ["git", "--git-dir", str(path), "rev-parse", "--is-bare-repository"],
        capture_output=True,
        text=True,
        timeout=20,
    )
    if bare.returncode != 0 or bare.stdout.strip() != "true":
        raise RepairError(f"mirror `{path}` is not a bare git repository; refusing to mutate it")
    return path


def resolve_remote(root: Path, remote: str) -> str:
    resolved = _git_text(["-C", str(root), "remote", "get-url", remote])
    return resolved or remote


def _redacted_target(root: Path, target: str) -> str:
    return provenance._resolved_target(root, target)


def _states(comparison: dict[str, Any]) -> dict[str, str]:
    return {ref: row["state"] for ref, row in comparison["refs"].items()}


def repair_refs(root: Path, mirror_text: str, remote: str, refs: list[str], execute: bool) -> dict[str, Any]:
    """Repair exact refs if missing or fast-forwardable; never force or delete."""
    root = root.resolve()
    refs = validate_refs(refs)
    mirror = local_bare_mirror(mirror_text)
    remote_url = resolve_remote(root, remote)
    before = provenance.compare_refs(root, str(mirror), remote, refs)
    before_states = _states(before)

    planned: list[str] = []
    refused: dict[str, str] = {}
    for ref in refs:
        row = before["refs"][ref]
        if row["state"] == "same":
            continue
        if row["remote"] is None:
            refused[ref] = "remote does not hold the exact ref; no object is invented"
        else:
            planned.append(ref)

    fetch_record: dict[str, Any] = {
        "executed": False,
        "command": None,
        "returncode": None,
        "output": "",
    }
    if execute and planned:
        refspecs = [f"{ref}:{ref}" for ref in planned]
        cmd = ["git", "--git-dir", str(mirror), "fetch", "--no-tags", remote_url, *refspecs]
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        fetch_record = {
            "executed": True,
            "command": ["git", "--git-dir", str(mirror), "fetch", "--no-tags", _redacted_target(root, remote), *refspecs],
            "returncode": done.returncode,
            "output": (done.stdout + done.stderr).strip()[-4000:],
        }
    elif execute:
        fetch_record["output"] = "no fetch needed: every repairable exact ref already compared same or was refused before mutation"

    after = provenance.compare_refs(root, str(mirror), remote, refs) if execute else before
    rows: dict[str, dict[str, Any]] = {}
    for ref in refs:
        before_state = before_states[ref]
        after_state = after["refs"][ref]["state"]
        if ref in refused:
            outcome = "refused_remote_missing"
        elif not execute:
            outcome = "dry_run_repair_needed" if before_state != "same" else "already_same"
        elif before_state == "same":
            outcome = "already_same"
        elif after_state == "same":
            outcome = "repaired_exact_ref"
        elif fetch_record["returncode"] not in (None, 0):
            outcome = "fetch_refused_or_failed_non_forcefully"
        else:
            outcome = "still_not_same"
        rows[ref] = {
            "before": before["refs"][ref],
            "after": after["refs"][ref],
            "outcome": outcome,
        }

    all_same_after = all(row["state"] == "same" for row in after["refs"].values())
    receipt = {
        "schema": SCHEMA,
        "observed_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "root": str(root),
        "mirror": str(mirror),
        "remote": remote,
        "remote_resolved": _redacted_target(root, remote),
        "execute": execute,
        "refs": rows,
        "fetch": fetch_record,
        "before_all_same": before["all_same"],
        "after_all_same": all_same_after,
        "safety": {
            "exact_refspecs_only": True,
            "force_flag_used": False,
            "deletes_performed": False,
            "unrelated_refs_fetched": False,
        },
        "nonclaims": [
            "this is operational mirror provenance, not scientific validation evidence",
            "same exact refs at one observation do not prove any other ref current",
            "shared object alternates remain a physical dependency boundary even when exact refs compare same",
            "a repaired mirror does not make any hosted red run green and does not advance close execution",
        ],
    }
    return receipt


def receipt_problems(receipt: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    if receipt.get("schema") != SCHEMA:
        problems.append("schema mismatch")
    safety = receipt.get("safety") or {}
    for key in ("exact_refspecs_only",):
        if safety.get(key) is not True:
            problems.append(f"safety.{key} is not true")
    for key in ("force_flag_used", "deletes_performed", "unrelated_refs_fetched"):
        if safety.get(key) is not False:
            problems.append(f"safety.{key} is not false")
    if not receipt.get("nonclaims"):
        problems.append("nonclaims are missing")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--mirror", required=True, help="existing local bare mirror to inspect and optionally repair")
    parser.add_argument("--remote", default="origin", help="remote name, path or URL holding the desired refs")
    parser.add_argument("--ref", action="append", default=[], help="exact refs/heads/... ref; repeatable")
    parser.add_argument("--execute", action="store_true", help="perform the non-force exact-ref fetch; default is dry-run")
    parser.add_argument("--receipt", type=Path, help="write the machine-readable repair receipt here")
    args = parser.parse_args(argv)
    try:
        receipt = repair_refs(args.root, args.mirror, args.remote, args.ref, args.execute)
    except (RepairError, RuntimeError, ValueError) as exc:
        print(f"mirror-ref-repair: REFUSING: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(receipt, indent=2, sort_keys=True) + "\n"
    if args.receipt:
        args.receipt.parent.mkdir(parents=True, exist_ok=True)
        args.receipt.write_text(text, encoding="utf-8")
    print(text, end="")
    if receipt["after_all_same"]:
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
