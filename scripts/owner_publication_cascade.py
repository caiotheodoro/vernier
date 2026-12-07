"""Dependency-aware regeneration of the owner/postdelete/publication generated artifacts.

    python3 scripts/owner_publication_cascade.py plan        # the dependency order and why
    python3 scripts/owner_publication_cascade.py --check     # every artifact is current, in dependency order
    python3 scripts/owner_publication_cascade.py --write     # retake stale artifacts in dependency order
    python3 scripts/owner_publication_cascade.py --rootcause # commit-scoped why for each stale artifact

Why this exists. The owner-decision dossier, the waiver owner package, the publish-plan
continuity record, the post-delete execution-readiness package, the post-delete negative
evidence and the DINOv2 owner record are generated artifacts that byte-pin or quote other
committed evidence. When the availability snapshot or the publish plan is retaken — the last
step of every close order — every one of them that pinned the old bytes goes stale at once,
and wave 20's hosted validation showed what an implicit dependency graph costs: the final
snapshots moved, the dossier and the post-delete cascade were not retaken, and the exact head
went red with exact-hash failures that no gate could attribute to the commits that caused
them. The dependency order was known to the close machinery but the regeneration was not one
command, and a stale artifact could not say whether it was merely behind (a retake is due) or
never true (a defect a retake would hide).

This module is deliberately separate from `scripts/post_delete_cascade.py`. That model is the
cascade *inside the scratch removal the waiver rehearsal performs*, and the committed
rehearsal evidence is of exactly that model; widening it would invalidate rehearsed bytes
this module has no authority to retake. This module is the integration-checkout cascade: the
artifacts a snapshot or evidence retake invalidates here, in the order their inputs flow.

The order, each artifact depending only on rows before it:

1. hf-plan-continuity          reads the committed publish plans and the availability snapshot
2. waiver-owner-d149-d211      reads the decision log and the rehearsal evidence
3. dinov2-owner-decision       reads the decision log and the committed run observations
4. postdelete-negative-evidence reads the harvested DOES-NOT-HOLD records
5. postdelete-execution-readiness reads the waiver owner package's outputs (row 2)
6. owner-decision-dossier      reads rows 1 and 2 and the snapshot/plan bytes directly

The publish plan and the availability snapshot themselves are *not* rows: their retake needs
the network, a pushed commit and a clean tree, so they are inputs this cascade consumes, never
outputs it writes. The held-run owner packet is likewise not a row: its receipt binds GitHub
artifact bytes no offline regeneration can reproduce. Where one of those is stale this module
says so and regenerates nothing above it silently — the check side reports it through the
artifact that pins it.

`--rootcause` is the commit-scoped check. For every stale artifact it asks git, not prose:
which commit last wrote the artifact's files, and which commits since then touched each input
the artifact reads. The verdicts:

    current      the artifact's own checker passes now
    retake-due   the artifact is stale and at least one input moved in a named later commit;
                 the exact commits are printed per input
    work-tree    the staleness is an uncommitted edit; no commit moved anything
    upstream-stale the artifact is stale, no direct input moved, no work-tree edit explains it,
                 and an artifact it depends on is already stale; repair upstream first
    defect       the artifact is stale and neither a later input commit, a work-tree edit nor a
                 stale upstream artifact explains it: it was not what its commit's evidence gave,
                 and a retake would hide that
    unknown      the checkout cannot answer (no git history, or the artifact was never committed)

Exit codes mirror `scripts/snapshot_rootcause.py`: 0 when every artifact is current, 1 when
all that is stale is a retake that is due or an uncommitted edit, 2 when anything is a defect
or unknown. Writes no file in `--check` or `--rootcause`. Decides nothing: every owner
question stays NOT DECIDED here exactly as the artifacts themselves print it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import dinov2_owner_decision as dod  # noqa: E402
import hf_plan_continuity as hpc  # noqa: E402
import owner_decision_dossier as odd  # noqa: E402
import postdelete_execution_readiness as per  # noqa: E402
import postdelete_readiness_inputs as readiness_inputs  # noqa: E402
import postdelete_negative_evidence as pne  # noqa: E402
import waiver_owner_decision_package as wop  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent

AVAILABILITY_INPUTS = ("docs/AVAILABILITY.json", "docs/AVAILABILITY.md")
PLAN_INPUTS = ("docs/HF-PUBLISH-PLAN.json", "docs/HF-PUBLISH-PLAN.md")
WAIVER_REHEARSAL_DIR = "docs/observations/waiver-rehearsal"


@dataclass(frozen=True)
class CascadeArtifact:
    key: str
    files: tuple[str, ...]
    generator: str
    direct_inputs: tuple[str, ...]
    depends_on: tuple[str, ...]
    why: str


HF_PLAN_CONTINUITY = CascadeArtifact(
    "hf-plan-continuity",
    (hpc.RECORD, hpc.RENDERED),
    "make hf-plan-continuity",
    (
        *PLAN_INPUTS,
        *AVAILABILITY_INPUTS,
        "data/stats.json",
        "docs/DECISIONS.md",
        "scripts/hf_plan_continuity.py",
    ),
    (),
    "the continuity record reads every committed publish plan from git objects and the availability snapshot's freshness; a retaken plan or snapshot moves it",
)

WAIVER_OWNER_PACKAGE = CascadeArtifact(
    "waiver-owner-d149-d211",
    (wop.RECORD, wop.RENDERING),
    "make waiver-owner-d149-d211",
    (
        "docs/DECISIONS.md",
        "docs/HISTORY-WAIVER-FOLLOWUP.json",
        WAIVER_REHEARSAL_DIR,
        "scripts/waiver_owner_decision_package.py",
        "scripts/history_waiver_followup.py",
        "scripts/waiver_rule_decision.py",
    ),
    (),
    "the owner package reads the committed rehearsal runs and the decision log; a retaken rehearsal or a new entry moves it",
)

DINOV2_OWNER_DECISION = CascadeArtifact(
    "dinov2-owner-decision",
    (dod.RECORD, dod.RENDERING),
    "make dinov2-owner-decision",
    (
        "docs/DECISIONS.md",
        "docs/observations/ci-runs",
        "docs/observations/ci-runs-held",
        "docs/observations/dinov2-reextraction",
        "scripts/dinov2_owner_decision.py",
        "scripts/dinov2_observations.py",
        "scripts/check_ci_observations.py",
    ),
    (),
    "the DINOv2 owner record reads the decision log and the committed run observations; a moved or admitted run moves it",
)

POSTDELETE_NEGATIVE_EVIDENCE = CascadeArtifact(
    "postdelete-negative-evidence",
    (str(pne.OUT_JSON), str(pne.OUT_MD)),
    "make postdelete-negative-evidence",
    (
        "docs/HISTORY-WAIVER-FOLLOWUP.json",
        WAIVER_REHEARSAL_DIR,
        "scripts/postdelete_negative_evidence.py",
        "scripts/history_waiver_followup.py",
    ),
    (),
    "the negative evidence reads the harvested DOES-NOT-HOLD records byte for byte; a changed observation or rendering moves it",
)

POSTDELETE_EXECUTION_READINESS = CascadeArtifact(
    "postdelete-execution-readiness",
    (str(per.JSON_PATH), str(per.MD_PATH)),
    "make postdelete-execution-readiness",
    (
        wop.RECORD,
        wop.RENDERING,
        "docs/HISTORY-WAIVER-FOLLOWUP.json",
        "docs/HISTORY-WAIVER-OWNER-CHECK.json",
        "scripts/postdelete_execution_readiness.py",
        "scripts/postdelete_readiness_inputs.py",
        "scripts/post_delete_cascade.py",
        "scripts/close_chain.py",
    ),
    (WAIVER_OWNER_PACKAGE.key,),
    "the readiness package pins its whole transitive dependency closure, so a moved waiver owner package — or any script in the closure — moves it; the closure it pins exactly is its own record's, this row names the headline inputs only",
)

OWNER_DECISION_DOSSIER = CascadeArtifact(
    "owner-decision-dossier",
    (odd.RECORD, odd.RENDERED),
    "make owner-decision-dossier",
    (
        *odd.EVIDENCE_PATHS,
        odd.PRIVACY_ABSENCE,
        "docs/observations/hf-rollback",
        "scripts/owner_decision_dossier.py",
    ),
    (HF_PLAN_CONTINUITY.key, WAIVER_OWNER_PACKAGE.key),
    "the dossier byte-hashes the publish plan, the availability snapshot, the continuity record and the waiver owner package; the final snapshot retake of every close order moves it last",
)

# Linear dependency order: every row's depends_on names only rows before it. `plan` refuses
# a table that breaks that rule rather than regenerating against stale upstream bytes.
ARTIFACTS: tuple[CascadeArtifact, ...] = (
    HF_PLAN_CONTINUITY,
    WAIVER_OWNER_PACKAGE,
    DINOV2_OWNER_DECISION,
    POSTDELETE_NEGATIVE_EVIDENCE,
    POSTDELETE_EXECUTION_READINESS,
    OWNER_DECISION_DOSSIER,
)

WRITES = tuple(path for artifact in ARTIFACTS for path in artifact.files)

# Inputs no offline regeneration produces: the network snapshots and the held-run packet.
# They are named here so the plan is honest about where the cascade's inputs come from.
EXTERNAL_ROOTS = (
    ("docs/AVAILABILITY.json", "retaken by `make availability` [network, HEAD pushed, clean work tree]"),
    ("docs/HF-PUBLISH-PLAN.json", "retaken by `make space-stats`, `make space`, `make hf-plan` [network, HEAD pushed, clean work tree]"),
    ("docs/observations/held-run-owner-packet/packet.json", "retaken only by the held-run rehearsal order; its receipt binds GitHub artifact bytes"),
)


def _write_continuity(root: Path) -> None:
    record = hpc.build_record(root)
    (root / hpc.RECORD).write_text(hpc.record_text(record))
    (root / hpc.RENDERED).write_text(hpc.render(record))


def _write_dinov2(root: Path) -> None:
    record = dod.build(root)
    (root / dod.RECORD).write_text(dod.render_record(record))
    (root / dod.RENDERING).write_text(dod.render_markdown(record))


_WRITERS: dict[str, Callable[[Path], None]] = {
    HF_PLAN_CONTINUITY.key: _write_continuity,
    WAIVER_OWNER_PACKAGE.key: wop.write,
    DINOV2_OWNER_DECISION.key: _write_dinov2,
    POSTDELETE_NEGATIVE_EVIDENCE.key: pne.write,
    POSTDELETE_EXECUTION_READINESS.key: per.write_fixed_point,
    OWNER_DECISION_DOSSIER.key: odd.write,
}


def _check_one(root: Path, key: str) -> list[str]:
    if key == HF_PLAN_CONTINUITY.key:
        errors, _notes = hpc.check_errors(root)
        return list(errors)
    if key == WAIVER_OWNER_PACKAGE.key:
        return wop.check(root)
    if key == DINOV2_OWNER_DECISION.key:
        return dod.check(root)
    if key == POSTDELETE_NEGATIVE_EVIDENCE.key:
        return pne.check(root)
    if key == POSTDELETE_EXECUTION_READINESS.key:
        return per.check(root)
    if key == OWNER_DECISION_DOSSIER.key:
        return odd.check(root)
    raise KeyError(f"no check implementation for cascade artifact `{key}`")  # pragma: no cover


def _input_covers_output(input_rel: str, output_rel: str) -> bool:
    """Whether one declared input names an upstream output exactly or as a directory."""
    return input_rel == output_rel or output_rel.startswith(input_rel.rstrip("/") + "/")


def _generated_input_dependencies(artifact: CascadeArtifact, artifacts: tuple[CascadeArtifact, ...]) -> set[str]:
    """Upstream rows whose output files are named, directly or through a directory, as inputs."""
    needed: set[str] = set()
    for upstream in artifacts:
        if upstream.key == artifact.key:
            continue
        if any(_input_covers_output(input_rel, output) for input_rel in artifact.direct_inputs for output in upstream.files):
            needed.add(upstream.key)
    return needed


def _order_problems(artifacts: tuple[CascadeArtifact, ...] = ARTIFACTS) -> list[str]:
    """Structural problems in the dependency-aware table itself.

    Order is not merely topological prose: if a row reads another row's generated file, the edge
    must be explicit; and an explicit edge must be justified by at least one generated input. The
    second direction prevents dependency arrows that are true of the close order socially but false
    of this artifact's bytes.
    """
    seen: set[str] = set()
    keys = {artifact.key for artifact in artifacts}
    problems = []
    for artifact in artifacts:
        for dependency in artifact.depends_on:
            if dependency not in keys:
                problems.append(f"{artifact.key} depends on {dependency}, which is not a cascade artifact")
            elif dependency not in seen:
                problems.append(f"{artifact.key} depends on {dependency}, which does not precede it in ARTIFACTS")
        if artifact.key not in _WRITERS:
            problems.append(f"{artifact.key} has no retake implementation")
        required = _generated_input_dependencies(artifact, artifacts)
        missing = sorted(required - set(artifact.depends_on))
        unjustified = sorted(set(artifact.depends_on) - required)
        if missing:
            problems.append(f"{artifact.key} reads generated input(s) without dependency edge(s): {', '.join(missing)}")
        if unjustified:
            problems.append(f"{artifact.key} has dependency edge(s) justified by no generated input: {', '.join(unjustified)}")
        seen.add(artifact.key)
    return problems


def plan() -> dict[str, Any]:
    """Pure data: the dependency order, inputs and outputs. No file outside the table is read."""
    return {
        "artifacts": [
            {
                "position": index,
                "key": artifact.key,
                "files": list(artifact.files),
                "generator": artifact.generator,
                "direct_inputs": list(artifact.direct_inputs),
                "depends_on": list(artifact.depends_on),
                "why": artifact.why,
            }
            for index, artifact in enumerate(ARTIFACTS, 1)
        ],
        "external_roots": [{"file": rel, "how_retaken": how} for rel, how in EXTERNAL_ROOTS],
        "rule": (
            "after any input moves — the final snapshot retake of a close order above all — retake in this order, "
            "committing as the close order prescribes; never retake a row while a row it depends on is stale"
        ),
        "scope": (
            "the integration-checkout cascade only; the cascade inside the scratch waiver-removal rehearsal is "
            "scripts/post_delete_cascade.py and is not widened here, because the committed rehearsal evidence is of it"
        ),
        "not_a_decision": "every owner question stays NOT DECIDED; regeneration copies evidence, it chooses nothing",
        "order_problems": _order_problems(),
    }


def _sha256(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def retake(root: Path) -> dict[str, Any]:
    """Regenerate every artifact in dependency order. A failed row skips the rows that depend on it."""
    rows = []
    failed: set[str] = set()
    ok = True
    for artifact in ARTIFACTS:
        blocked_by = sorted(dependency for dependency in artifact.depends_on if dependency in failed)
        if blocked_by:
            rows.append({"key": artifact.key, "changed": [], "missing": [], "error": "", "skipped": f"upstream failed: {', '.join(blocked_by)}", "ok": False})
            failed.add(artifact.key)
            ok = False
            continue
        before = {rel: _sha256(root / rel) for rel in artifact.files}
        error = ""
        try:
            _WRITERS[artifact.key](root)
        except Exception as exc:  # the retake reports every artifact's failure rather than dying on the first
            error = f"{type(exc).__name__}: {exc}"
        after = {rel: _sha256(root / rel) for rel in artifact.files}
        changed = [rel for rel in artifact.files if before.get(rel) != after.get(rel)]
        missing = [rel for rel in artifact.files if after.get(rel) is None]
        remaining = _check_one(root, artifact.key) if not error else [error]
        row_ok = not error and not missing and not remaining
        ok = ok and row_ok
        if not row_ok:
            failed.add(artifact.key)
        rows.append(
            {
                "key": artifact.key,
                "changed": changed,
                "missing": missing,
                "error": error,
                "skipped": "",
                "check_after_write": remaining,
                "ok": row_ok,
            }
        )
    return {"ok": ok, "artifacts": rows}


def check(root: Path) -> list[str]:
    """Every artifact's own checker, in dependency order, each error prefixed with its artifact."""
    problems = []
    for artifact in ARTIFACTS:
        for problem in _check_one(root, artifact.key):
            problems.append(f"{artifact.key}: {problem}")
    return problems


# --- commit-scoped rootcause -----------------------------------------------------------------------


def _git(root: Path, *args: str) -> tuple[int, str]:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    return done.returncode, done.stdout


def _is_checkout(root: Path) -> bool:
    code, out = _git(root, "rev-parse", "--is-inside-work-tree")
    return code == 0 and out.strip() == "true"


def _last_commit_touching(root: Path, paths: tuple[str, ...]) -> str | None:
    code, out = _git(root, "log", "-1", "--format=%H", "--", *paths)
    commit = out.strip()
    return commit if code == 0 and commit else None


def _commits_touching_since(root: Path, commit: str, path: str) -> list[str]:
    code, out = _git(root, "log", "--format=%H", f"{commit}..HEAD", "--", path)
    if code != 0:
        return []
    return [line for line in out.splitlines() if line]


def _dirty_tracked(root: Path) -> list[str]:
    code, out = _git(root, "status", "--porcelain", "--untracked-files=no")
    if code != 0:
        return []
    return [line[3:] for line in out.splitlines() if line]


def attribution_inputs(root: Path, artifact: CascadeArtifact) -> tuple[str, ...]:
    """The input surface rootcause attributes commits against.

    The plan's `direct_inputs` are the headline contract a reader needs. Rootcause must be wider
    where the artifact's own generator pins a wider exact surface: the readiness package pins its
    whole transitive script closure, including the non-imported operator entry point. Treating only
    the headline rows as inputs misclassifies a legitimate closure edit as a defect.
    """
    inputs = list(artifact.direct_inputs)
    if artifact.key == POSTDELETE_EXECUTION_READINESS.key:
        inputs.extend(str(path) for path in readiness_inputs.authority_input_paths(root))
    return tuple(dict.fromkeys(inputs))


def _dirty_input_edits(root: Path, artifact: CascadeArtifact, dirty: list[str], inputs: tuple[str, ...]) -> list[str]:
    """Uncommitted edits to artifact files or inputs, with directory inputs understood as directories."""
    covered: set[str] = set()
    directories = {rel for rel in inputs if (root / rel).is_dir()}
    for path in dirty:
        if path in artifact.files or path in inputs or any(path.startswith(rel.rstrip("/") + "/") for rel in directories):
            covered.add(path)
    return sorted(covered)


def rootcause_one(
    root: Path,
    artifact: CascadeArtifact,
    dirty: list[str],
    problems_by_key: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    if problems_by_key is not None:
        problems = problems_by_key.get(artifact.key, [])
    else:
        problems = _check_one(root, artifact.key)
    row: dict[str, Any] = {"key": artifact.key, "problems": problems}
    if not problems:
        row["verdict"] = "current"
        return row
    inputs = attribution_inputs(root, artifact)
    own_dirty = _dirty_input_edits(root, artifact, dirty, inputs)
    commit = _last_commit_touching(root, artifact.files)
    if commit is None:
        row["verdict"] = "unknown"
        row["reason"] = "no commit in this history wrote the artifact's files"
        return row
    row["artifact_commit"] = commit
    moved: dict[str, list[str]] = {}
    for rel in inputs:
        commits = _commits_touching_since(root, commit, rel)
        if commits:
            moved[rel] = commits
    row["inputs_moved_since"] = {rel: commits for rel, commits in sorted(moved.items())}
    row["uncommitted_edits"] = own_dirty
    upstream: dict[str, dict[str, Any]] = {}
    if problems_by_key is not None:
        for dependency in artifact.depends_on:
            dependency_problems = problems_by_key.get(dependency, [])
            upstream[dependency] = {
                "verdict": "current" if not dependency_problems else "stale",
                "problem_count": len(dependency_problems),
            }
    row["upstream"] = upstream
    stale_upstream = sorted(key for key, state in upstream.items() if state["verdict"] == "stale")
    if moved:
        row["verdict"] = "retake-due"
        row["reason"] = "inputs moved in the named commits after the artifact was written; regenerating restates it from current evidence"
    elif own_dirty:
        row["verdict"] = "work-tree"
        row["reason"] = "no commit moved an input; the difference is an uncommitted edit"
    elif stale_upstream:
        row["verdict"] = "upstream-stale"
        row["reason"] = (
            "no direct input commit or work-tree edit explains this row, but upstream artifact(s) "
            + ", ".join(stale_upstream)
            + " are stale; repair in dependency order before treating this row as a defect"
        )
    else:
        row["verdict"] = "defect"
        row["reason"] = (
            "no commit since the artifact's own touched any input it reads, no work-tree edit explains it, "
            "and every artifact it depends on is current: it was not current at its commit, and retaking it would hide that"
        )
    return row


def rootcause(root: Path) -> dict[str, Any]:
    if not _is_checkout(root):
        return {"ok": False, "error": "not a git checkout: the commit-scoped questions cannot be asked", "artifacts": []}
    dirty = _dirty_tracked(root)
    problems_by_key = {artifact.key: _check_one(root, artifact.key) for artifact in ARTIFACTS}
    rows = [rootcause_one(root, artifact, dirty, problems_by_key) for artifact in ARTIFACTS]
    verdicts = [row["verdict"] for row in rows]
    defects = [row["key"] for row in rows if row["verdict"] in ("defect", "unknown")]
    retakes = [row["key"] for row in rows if row["verdict"] in ("retake-due", "work-tree", "upstream-stale")]
    return {
        "ok": not defects and not retakes,
        "artifacts": rows,
        "verdicts": {row["key"]: row["verdict"] for row in rows},
        "exit": 2 if defects else (1 if retakes else 0),
        "limit": (
            "a retake-due verdict names the exact commits that moved each input; it does not rebuild the artifact "
            "against its own commit's inputs, so a defect written in the same commit as a legitimate input move is "
            "not separated here — that is what the fixed-point write controls of the generators are for"
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("plan", nargs="?", default=None, help=argparse.SUPPRESS)
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    group.add_argument("--rootcause", action="store_true")
    args, extra = parser.parse_known_args(argv)
    root = args.root.resolve()
    if extra or args.plan not in (None, "plan"):
        parser.error("usage: owner_publication_cascade.py plan|--write|--check|--rootcause")
    if args.plan == "plan":
        print(json.dumps(plan(), indent=1, sort_keys=True))
        return 0 if not plan()["order_problems"] else 2
    if args.write:
        result = retake(root)
        moved = [f"{row['key']}:{','.join(row['changed']) or 'byte-identical'}" for row in result["artifacts"]]
        print(f"owner-publication-cascade: {'retook in dependency order' if result['ok'] else 'FAILED'} ({'; '.join(moved)})")
        for row in result["artifacts"]:
            for problem in row.get("check_after_write", []):
                print(f"owner-publication-cascade: {row['key']}: {problem}", file=sys.stderr)
            if row.get("skipped"):
                print(f"owner-publication-cascade: {row['key']}: {row['skipped']}", file=sys.stderr)
        return 0 if result["ok"] else 1
    if args.rootcause:
        account = rootcause(root)
        print(json.dumps(account, indent=1, sort_keys=True))
        return int(account.get("exit", 2))
    problems = check(root)
    for problem in problems:
        print(f"owner-publication-cascade: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("owner-publication-cascade: every artifact is current in dependency order")
    return 0


if __name__ == "__main__":
    sys.exit(main())
