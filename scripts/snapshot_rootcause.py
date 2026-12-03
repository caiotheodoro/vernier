"""Say why a dated record is stale: a retake that is due, or a record that was never true.

`scripts/snapshot_freshness.py` (D125) and `scripts/history_waiver_followup.py` (D156) refuse a
record whose hashed files, or whose decision number, are not the tree's. Each refusal says "as
it was at <commit>; it has changed since", and neither gate checks the first half of that
sentence: they compare the record with the files beside it and never with the commit the
record names. So the same message is printed for two different states:

- the record described its commit and a later commit moved a file (a retake is due, nothing
  is wrong with any script), and
- the record did not describe the commit it names (a probe run on an edited tree, a record
  edited by hand, a step run out of order), where retaking it hides the defect.

This script tells them apart from git objects alone. For every repository file a record
hashed (and the decision number the removal rehearsal took) it reads three states: the value
the record holds, the value at the commit the record names, and the value now. The verdicts:

    fresh                    the record's value is the work tree's
    retake                   the record's value is its commit's; commits since moved the file,
                             and they are listed
    work-tree                the record's value is its commit's and HEAD's; only an uncommitted
                             edit differs
    derived                  the staged file is built by an exporter, not copied from one
                             tracked file, so no single file's history explains it
    not-true-at-its-commit   the record's value is not what its commit holds: a defect
    unknown-commit           the commit is not in this history, or HEAD does not descend from it
    unexplained              the value differs at HEAD and no commit since touched the file

Last, every error the two gates print for these records is counted against the stale items
found here. A gate error with no item behind it is listed as `unclassified`, so the account
cannot quietly cover less than the gates refuse.

Offline, writes nothing, not part of `make validate`, and not a gate: it changes no verdict
and a `retake` here is still a failing `make validate`. `python3 scripts/snapshot_rootcause.py`
(`make snapshot-rootcause`) exits 0 when every record is fresh, 1 when all that is stale is a
retake or an uncommitted edit, 2 when anything is a defect, derived, or unclassified.
`--json` prints the account as JSON.

What it does not do: retake anything, ask a host anything, or say whether a record whose files
are unchanged still describes what the hosts serve.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import snapshot_freshness as sf  # noqa: E402

FOLLOWUP = "docs/HISTORY-WAIVER-FOLLOWUP.json"
DECISIONS = "docs/DECISIONS.md"
# The files `scripts/history_waiver_cleanup.py apply-removal` edits besides the decision log.
REMOVAL_PATHS = ("docs/HANDOFF.md", "docs/PRIVACY-CI.md", "scripts/secret_scan.py")
RETAKES = {
    sf.AVAILABILITY: "`make availability` [network, HEAD pushed, clean work tree]",
    sf.PLAN: "`make space-stats`, `make space`, `make hf-plan` [network, HEAD pushed, clean work tree]",
    FOLLOWUP: "`make waiver-followup-rehearse` [slow, clean work tree]",
}
# The order `make waiver-chain-status` gives: each retake is committed before the next is asked.
ORDER = (FOLLOWUP, sf.PLAN, sf.AVAILABILITY)

SHOWN = 3  # commits printed per stale value, oldest first
DEFECTS = ("derived", "not-true-at-its-commit", "unknown-commit", "unexplained")

Reader = Callable[[bytes], str]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def card_digest(data: bytes) -> str:
    return str(json.loads(data)["content_digest"])


def next_decision(data: bytes) -> str:
    import history_waiver_cleanup as hwc

    return f"D{hwc._next_decision(data.decode()):03d}"


@dataclass(frozen=True)
class Claim:
    """One value a record holds about one tracked file at the commit the record names."""

    record: str
    commit: str
    what: str
    path: str | None  # the tracked file the value is read from; None where an exporter builds it
    recorded: str | None
    now: str | None = None  # given for a derived file, whose current value is a fresh export's
    read: Reader = sha256
    # Set where the value is not one file's: the files under `paths` that differ from this
    # commit (the version tag), as the availability snapshot lists them. `path` then names
    # the paths for the reader and `paths` is what git is asked about.
    differs_from: str | None = None
    paths: tuple[str, ...] = ()
    mark: str = ""  # words of the gate's error for this value, where it does not quote the path
    # Set where the value is built from several files: (root, commit or None for the work tree)
    # gives it. `note`, where set, says of a stale value what kind of change moved it.
    value_at: Callable[[Path, str | None], str | None] | None = None
    note: Callable[[Path, str], str | None] | None = None

    def marks(self) -> list[str]:
        if self.mark:
            return [self.mark]
        quoted = re.findall(r"`[^`]+`", self.what)
        return quoted or [f"`{self.path}`"]


def _git(root: Path, *args: str) -> tuple[int, bytes]:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, check=False)
    return done.returncode, done.stdout


def _value(read: Reader, data: bytes | None) -> str | None:
    if data is None:
        return None
    try:
        return read(data)
    except (ValueError, KeyError, TypeError):
        return None


def _at(root: Path, rev: str | None, claim: Claim) -> str | None:
    """The claim's value at a commit, or in the work tree where `rev` is None."""
    if claim.value_at is not None:
        return claim.value_at(root, rev)
    if claim.differs_from is not None:
        code, out = _git(root, "diff", "--name-only", claim.differs_from, *([rev] if rev else []), "--", *claim.paths)
        return json.dumps(sorted(out.decode().splitlines())) if code == 0 else None
    assert claim.path is not None
    if rev is None:
        file = root / claim.path
        return _value(claim.read, file.read_bytes() if file.is_file() else None)
    code, data = _git(root, "show", f"{rev}:{claim.path}")
    return _value(claim.read, data if code == 0 else None)


def _commits_since(root: Path, commit: str, *paths: str) -> list[dict[str, str]]:
    code, out = _git(root, "log", "--format=%H%x09%s", f"{commit}..HEAD", "--", *paths)
    rows = [line.split("\t", 1) for line in out.decode().splitlines()] if code == 0 else []
    return [{"commit": row[0], "subject": row[1] if len(row) > 1 else ""} for row in rows]


def classify(root: Path, claim: Claim) -> dict[str, Any]:
    out: dict[str, Any] = {
        "record": claim.record, "what": claim.what, "path": claim.path, "record_commit": claim.commit,
        "recorded": claim.recorded, "marks": claim.marks(),
    }  # fmt: skip
    if claim.path is None:
        out["now"] = claim.now
        out["verdict"] = "fresh" if claim.now == claim.recorded else "derived"
        return out
    now = _at(root, None, claim)
    out["now"] = now
    if now == claim.recorded:
        out["verdict"] = "fresh"
        return out
    known = _git(root, "cat-file", "-e", f"{claim.commit}^{{commit}}")[0] == 0
    if not known or _git(root, "merge-base", "--is-ancestor", claim.commit, "HEAD")[0] != 0:
        out["verdict"] = "unknown-commit"
        return out
    out["at_record_commit"] = _at(root, claim.commit, claim)
    out["at_head"] = _at(root, "HEAD", claim)
    if out["at_record_commit"] != claim.recorded:
        out["verdict"] = "not-true-at-its-commit"
    elif out["at_head"] == claim.recorded:
        out["verdict"] = "work-tree"
    else:
        out["moved_by"] = _commits_since(root, claim.commit, *(claim.paths or (claim.path,)))
        out["verdict"] = "retake" if out["moved_by"] else "unexplained"
        if claim.note is not None and (note := claim.note(root, claim.commit)):
            out["note"] = note
    return out


# --- the claims each record makes ----------------------------------------------------------


def availability_claims(root: Path, snap: dict[str, Any]) -> list[Claim]:
    commit = snap["compared_against_commit"]
    claims = [
        Claim(sf.AVAILABILITY, commit, f"Hub {repo} `{hub_path}`", entry["repo_path"], entry["repo_sha256"])
        for repo in ("dataset", "model", "space")
        for hub_path, entry in snap["hub"][repo].get("files", {}).items()
    ]
    if (root / "MEASUREMENT_CARD.json").is_file():
        digest = snap["hub"]["repo_card_digest"]
        claims.append(Claim(sf.AVAILABILITY, commit, "measurement card digest", "MEASUREMENT_CARD.json", digest, read=card_digest, mark="measurement card"))
    tag = snap["release"].get("version_tag_commit")
    known = tag and sf.is_git_checkout(root) and _git(root, "cat-file", "-e", f"{tag}^{{commit}}")[0] == 0
    for key, paths, mark in (
        ("paper_files_changed_since_version_tag", ("paper",), "files under paper/"),
        ("metadata_files_changed_since_version_tag", ("CITATION.cff", ".zenodo.json"), "release metadata files"),
    ):
        recorded = snap.get("checkout", {}).get(key)
        if known and recorded is not None:
            what = f"the files under {', '.join(paths)} that differ from the version tag"
            claims.append(Claim(sf.AVAILABILITY, commit, what, " ".join(paths), json.dumps(sorted(recorded)), differs_from=tag, paths=paths, mark=mark))
    return claims


def plan_claims(
    root: Path,
    plan: dict[str, Any],
    staged: dict[str, dict[str, str]] | None = None,
    sources: dict[str, dict[str, str]] | None = None,
) -> list[Claim]:
    """`staged` is a fresh export's {target: {Hub path: sha256}}; `sources` names, per target, the
    tracked file each copied Hub path is copied from. A staged path with no source is derived."""
    commit = plan["built_from_commit"]
    claims: list[Claim] = []
    if (root / "MEASUREMENT_CARD.json").is_file():
        claims.append(Claim(sf.PLAN, commit, "measurement card digest", "MEASUREMENT_CARD.json", plan["repo_card_digest"], read=card_digest, mark="measurement card"))
    for name, now in (staged or {}).items():
        then = {path: entry["sha256"] for path, entry in plan["targets"][name]["staged"].items()}
        for path in sorted(set(then) | set(now)):
            source = (sources or {}).get(name, {}).get(path)
            claims.append(Claim(sf.PLAN, commit, f"staged {name} `{path}`", source, then.get(path), now.get(path)))
    for path, entry in plan["targets"]["space"]["staged"].items():
        space_file = sf._space_source(root, path)
        if space_file is not None:
            claims.append(Claim(sf.PLAN, commit, f"staged Space `{path}`", space_file.relative_to(root).as_posix(), entry["sha256"]))
    return claims


def removal_patch(root: Path, rev: str | None) -> str | None:
    """The patch `apply-removal` would make of the files at a commit, or of the work tree."""
    import history_waiver_cleanup as hwc

    def read(path: Path) -> str:
        if rev is None:
            return (root / path).read_text()
        code, data = _git(root, "show", f"{rev}:{Path(path).as_posix()}")
        if code != 0:
            raise FileNotFoundError(path)
        return data.decode()

    try:
        edits = hwc.removal_edits(read)
    except (OSError, ValueError, RuntimeError, SystemExit):
        return None
    out: list[str] = []
    for path, (old, new) in sorted(edits.items()):
        out.append(f"diff --git a/{path} b/{path}\n")
        out.extend(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True), f"a/{path}", f"b/{path}"))
    return "".join(out)


def _patch_digest(root: Path, rev: str | None) -> str | None:
    patch = removal_patch(root, rev)
    return None if patch is None else sha256(patch.encode())


def _without_positions(patch: str | None) -> list[str] | None:
    return None if patch is None else [line for line in patch.splitlines() if not line.startswith("@@ ")]


def patch_note(root: Path, commit: str) -> str | None:
    """The rehearsal's digest is over the patch with its hunk headers, so it moves when a line
    is added above a passage the removal edits and the edit itself is the same."""
    then, now = _without_positions(removal_patch(root, commit)), _without_positions(removal_patch(root, None))
    if then is None or now is None:
        return None
    if then == now:
        return "positions only: the removal's hunks hold the same lines as at the record's commit, at other line numbers"
    return "the lines the removal edits, or their context, changed"


def followup_claims(root: Path, record: dict[str, Any], with_patch: bool = False) -> list[Claim]:
    import history_waiver_followup as hwf

    rehearsal = record.get("removal_rehearsal")
    appended = hwf.rehearsed_entry(rehearsal) if rehearsal else None
    if not rehearsal or not appended:
        return []
    commit = rehearsal["head_commit"]
    claims = [Claim(FOLLOWUP, commit, "the entry the rehearsed removal appended", DECISIONS, appended[0], read=next_decision, mark="it appended")]
    if with_patch:
        paths = REMOVAL_PATHS
        claims.append(
            Claim(
                FOLLOWUP, commit, "the removal edit as rehearsed", " ".join(paths), rehearsal["removal_inputs_sha256"],
                paths=paths, mark="the removal edit changed since", value_at=_patch_digest, note=patch_note,
            )  # fmt: skip
        )
    return claims


def copied_sources() -> dict[str, dict[str, str]]:
    """The Hub paths the two exporters copy byte for byte, from the exporters' own tables."""
    import export_hf_dataset

    dataset = {f"results/{name}": f"data/{name}" for name in export_hf_dataset._RESULT_FILES}
    dataset.update({dst: src for src, dst in export_hf_dataset._DOC_COPIES.items()})
    model = {name: f"data/{name}" for name in ("rung1_probe.joblib", "rung1_distillation.json")}
    return {"dataset": dataset, "model": model}


# --- the account ---------------------------------------------------------------------------


def account(root: Path, claims: list[Claim], gate_errors: dict[str, list[str]]) -> dict[str, Any]:
    """`gate_errors` maps a record to what its gate prints now. An error is accounted for when
    it carries the mark of a value found stale here; any other is `unclassified`."""
    items = [classify(root, claim) for claim in claims]
    records: dict[str, Any] = {}
    for rel in sorted({c.record for c in claims} | set(gate_errors)):
        stale = [i for i in items if i["record"] == rel and i["verdict"] != "fresh"]
        errors = gate_errors.get(rel, [])
        verdicts = sorted({i["verdict"] for i in stale})
        marks = [mark for item in stale for mark in item["marks"]]
        unclassified = [error for error in errors if not any(mark in error for mark in marks)]
        if unclassified or any(v in DEFECTS for v in verdicts):
            state = "defect"
        else:
            state = "retake" if stale else "fresh"
        records[rel] = {
            "state": state, "verdicts": verdicts, "stale": stale, "gate_errors": errors, "unclassified": unclassified,
            "hashed": sum(1 for i in items if i["record"] == rel), "retake_with": RETAKES.get(rel),
        }  # fmt: skip
    states = {r["state"] for r in records.values()}
    overall = "defect" if "defect" in states else "retake" if "retake" in states else "fresh"
    return {"schema": "vernier.snapshot_rootcause/1", "overall": overall, "records": records}


def build(root: Path = _ROOT) -> dict[str, Any]:
    """The account of the three committed records of `root`, which is this repository."""
    import hf_publish
    import history_waiver_followup as hwf
    import secret_scan

    snap = json.loads((root / sf.AVAILABILITY).read_text())
    plan = json.loads((root / sf.PLAN).read_text())
    followup = json.loads((root / FOLLOWUP).read_text())
    with tempfile.TemporaryDirectory() as tmp:
        trees = {"dataset": hf_publish.stage_dataset(Path(tmp) / "dataset"), "model": hf_publish.stage_model(Path(tmp) / "model")}
        staged = {n: {p: e["sha256"] for p, e in hf_publish.manifest(t).items()} for n, t in trees.items()}
    rehearsal = followup.get("removal_rehearsal")
    gate_errors = {
        sf.AVAILABILITY: sf.availability_errors(root, snap),
        sf.PLAN: sf.plan_errors(root, plan, staged),
        FOLLOWUP: [],
    }
    waived = bool(secret_scan.HISTORY_WAIVERS)  # once the waiver is removed the record is history
    if rehearsal and waived:
        if rehearsal["removal_inputs_sha256"] != hwf.removal_inputs_digest(root):
            gate_errors[FOLLOWUP].append("removal rehearsal: the removal edit changed since it was rehearsed")
        gate_errors[FOLLOWUP] += hwf.rehearsed_entry_problems(root, rehearsal)
    claims = availability_claims(root, snap) + plan_claims(root, plan, staged, copied_sources())
    claims += followup_claims(root, followup, with_patch=True) if waived else []
    result = account(root, claims, gate_errors)
    code, head = _git(root, "rev-parse", "HEAD")
    result["head"] = head.decode().strip() if code == 0 else None
    result["uncommitted"] = sf.uncommitted_changes(root)
    return result


def lines(result: dict[str, Any]) -> list[str]:
    out = [f"snapshot-rootcause: HEAD {str(result.get('head'))[:12]}"]
    if result.get("uncommitted"):
        out.append(f"  the work tree differs from HEAD in {len(result['uncommitted'])} tracked file(s); `work-tree` verdicts are theirs")
    for rel in [r for r in ORDER if r in result["records"]] + sorted(set(result["records"]) - set(ORDER)):
        record = result["records"][rel]
        out.append(f"{rel}: {record['state'].upper()} ({record['hashed']} value(s) held, {len(record['stale'])} stale)")
        for item in record["stale"]:
            where = f" (`{item['path']}`)" if item["path"] else ""
            out.append(f"  {item['verdict']}: {item['what']}{where}, recorded at {item['record_commit'][:12]}")
            if item["verdict"] == "not-true-at-its-commit":
                out.append(f"    the record holds {item['recorded']}; that commit holds {item.get('at_record_commit')}: retaking would hide this")
            moved = item.get("moved_by", [])
            # git lists the newest first; the commit that made the record stale is the oldest
            for commit in moved[-SHOWN:][::-1]:
                out.append(f"    touched since by {commit['commit'][:12]} {commit['subject'][:100]}")
            if item.get("note"):
                out.append(f"    {item['note']}")
            if len(moved) > SHOWN:
                out.append(f"    and by {len(moved) - SHOWN} later commit(s); `--json` lists them")
        for error in record["unclassified"]:
            out.append(f"  unclassified gate error: {error}")
        if record["state"] == "retake":
            out.append(f"  retake: {record['retake_with']}")
    due = [rel for rel in ORDER if result["records"].get(rel, {}).get("state") == "retake"]
    if due:
        out.append("order (each committed before the next is asked; `make waiver-chain-status` is the authority): " + ", then ".join(due))
    out.append(
        {
            "fresh": "snapshot-rootcause: FRESH, every value each record holds is the tree's",
            "retake": "snapshot-rootcause: RETAKE DUE, every stale value was its commit's and later commits moved it; no script or order defect found",
            "defect": "snapshot-rootcause: DEFECT, a stale value is not explained by commits after the record; do not retake over it",
        }[result["overall"]]
    )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--json", action="store_true", help="print the account as JSON")
    args = parser.parse_args(argv)
    result = build()
    print(json.dumps(result, indent=2, sort_keys=True) if args.json else "\n".join(lines(result)))
    return {"fresh": 0, "retake": 1, "defect": 2}[result["overall"]]


if __name__ == "__main__":
    sys.exit(main())
