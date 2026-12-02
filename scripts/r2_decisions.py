"""Decision tooling for the two open second-rater conflicts, C1 and C2 (`docs/R2-RUNBOOK.md`,
"Conflicts the rehearsal found"). It decides neither. It makes each choice checkable.

    python3 scripts/r2_decisions.py status                    # where the study stands; which conflict bites next
    python3 scripts/r2_decisions.py reseal-check --rater <id> # C1: a sealed pass file only grew, on one manifest's frames
    python3 scripts/r2_decisions.py adjudication-preflight    # before the consensus pass: the manifest is blind and both raters are done
    python3 scripts/r2_decisions.py adjudication-audit        # C2: the consensus store against the order of its own manifest
    python3 scripts/r2_decisions.py estimate [--hourly-rate X]# frames and time, from committed counts and the first rater's recorded pace
    python3 scripts/r2_decisions.py notes-template --rater <id> # a session-notes entry: the runbook's blinding questions, unanswered
    python3 scripts/r2_decisions.py record [--check]          # rewrite or check docs/R2-DECISIONS.{json,md}

**What this never does.** It writes no label, edits no lock line, changes no sealed file and no
part of the labelling path or the strict auditor. It opens no judge output. From a label store
it reads frame identities, times and durations, and compares a record with an earlier copy of
itself for equality; it never reports an answer, an agreement figure or a count of differences
between two raters. `reseal-check` prints the lines a re-sealing would need and leaves writing
them, and the `docs/DECISIONS.md` entry beside them, to the owner.

**The record.** `record` builds a scratch directory holding copies of the frozen inputs, runs
each check there on a case that should pass and on planted cases that must not, and writes what
happened. Where a control needs a label store it drives the real labelling CLI in-process with
the image fetch, the viewer, the keyboard and the clock replaced, under made-up rater ids, as
`tests/test_r2_audit.py` does. Records built that way are placeholders: one fixed sequence of
keystrokes for every frame, in a temporary directory that is deleted before the script returns.
Nothing in the record is a label, a result, or evidence about any frame, rater or judge.

**Time estimates** are arithmetic on committed numbers: the manifests' lengths and the seconds
the first rater's own records say each frame took. They project one person's recorded pace onto
another person and are not registered, not a prediction of record, and not a cost in money:
no hourly rate is in the repository, and one is applied only when passed on the command line.
"""

from __future__ import annotations

import argparse
import builtins
import hashlib
import json
import shutil
import statistics
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator
from contextlib import contextmanager

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

import build_v2_r2_manifests as build_mod  # noqa: E402
import check_frozen as frozen_mod  # noqa: E402
import human_labels_cli as cli_mod  # noqa: E402
import r2_audit as audit_mod  # noqa: E402
import r2_c1_blast_radius as blast_mod  # noqa: E402

from vernier.labels.audit import ANSWER_FIELDS, AuditLog, AuditLogError, sha256_file  # noqa: E402
from vernier.labels.store import _LABEL_LIST_ADAPTER  # noqa: E402

SCHEMA = "vernier.r2_decisions/1"
RECORD_JSON = "docs/R2-DECISIONS.json"
RECORD_MD = "docs/R2-DECISIONS.md"
R1 = "caio"
# `scripts/inter_rater_v2.py` imports the judges package (it computes judge-against-human
# numbers), so this script, which reads label stores, does not import it. Its three constants
# are restated and `tests/test_r2_decisions.py` holds them equal to the script's.
ADJUDICATION = "adjudication"
BATCH_1_N = 93
STAGE_1, STAGE_2 = audit_mod.MANIFESTS
LOCKS: tuple[str, ...] = (frozen_mod.MANIFEST, "release/FROZEN-INPUTS.sha256")
RETEST_GAP_DAYS = 7
RETEST_MAX_FRAMES = 50

Check = dict[str, Any]


def _check(name: str, problems: list[str], detail: str = "") -> Check:
    return {"check": name, "status": "fail" if problems else "pass", "detail": detail, "problems": problems[:10]}


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _pass_path(root: Path, rater: str, pass_: str = "primary") -> Path:
    return root / "data" / "labels" / rater / f"{pass_}.json"


def _manifest_path(root: Path, stem: str) -> Path:
    return root / "data" / "membership" / f"{stem}.json"


def adjudication_stem(registered_stem: str) -> str:
    """`V2-ADJUDICATE-<n>`, the name `scripts/inter_rater_v2.py` writes for a registered manifest."""
    return f"V2-ADJUDICATE-{registered_stem.split('-')[-1]}"


def _frame_ids(path: Path) -> list[str]:
    """The `frame_id` of every record of a JSON array, in file order. Reads no other key."""
    return [str(record["frame_id"]) for record in json.loads(path.read_text())] if path.is_file() else []


def lock_lines(root: Path, name: str) -> dict[str, str]:
    """`{lock file: recorded digest}` for every lock that names `name`."""
    found = {}
    for lock in LOCKS:
        path = root / lock
        if path.is_file():
            digest = frozen_mod.read_manifest(path).get(name)
            if digest:
                found[lock] = digest
    return found


# --- C1: a sealed pass file that only grew -------------------------------------------------------


def grew_only(sealed: bytes, current: bytes, allowed_new_frame_ids: set[str]) -> tuple[list[str], dict[str, Any]]:
    """Is `current` the sealed pass file with records appended, each on an allowed frame?

    Records are compared as parsed JSON objects, whole: any key of an earlier record that
    changed is a difference, and which key it was is never reported. Returns `(problems, facts)`;
    the facts hold digests and counts only."""
    facts: dict[str, Any] = {"sealed_sha256": sha256_bytes(sealed), "current_sha256": sha256_bytes(current)}
    try:
        before, after = json.loads(sealed), json.loads(current)
    except ValueError as exc:
        return [f"not JSON: {exc}"], facts
    if not (isinstance(before, list) and isinstance(after, list)):
        return ["a pass file is a JSON array of records"], facts
    facts.update(records_sealed=len(before), records_now=len(after), records_appended=max(0, len(after) - len(before)))
    problems: list[str] = []
    if len(after) < len(before):
        problems.append(f"the file holds {len(after)} records, the sealed file held {len(before)}")
    changed = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
    if changed:
        problems.append(f"{len(changed)} of the sealed records differ from the record now at the same position, first at index {changed[0]}")
    appended = after[len(before):]
    ids = [str(r.get("frame_id")) if isinstance(r, dict) else "" for r in after]
    if len(set(ids)) != len(ids):
        problems.append("a frame_id appears more than once")
    outside = [i for i, r in enumerate(appended, start=len(before)) if not isinstance(r, dict) or r.get("frame_id") not in allowed_new_frame_ids]
    if outside:
        problems.append(f"{len(outside)} appended record(s) are not on a frame of the named manifest, first at index {outside[0]}")
    facts["appended_frames_all_in_the_manifest"] = not outside
    facts["manifest_frames"] = len(allowed_new_frame_ids)
    facts["manifest_complete_in_the_appended_records"] = not outside and len({str(r.get("frame_id")) for r in appended if isinstance(r, dict)}) == len(allowed_new_frame_ids)
    facts["sealed_bytes_are_a_prefix_of_the_file_now"] = current.startswith(sealed.rstrip()[:-1]) if sealed.rstrip().endswith(b"]") else False
    return problems, facts


def reseal_facts(sealed: bytes, recorded_digest: str | None, current: bytes, allowed: set[str]) -> tuple[str, list[str], dict[str, Any]]:
    """`(status, problems, facts)`; status is `unchanged`, `grew_only` or `refused`."""
    problems, facts = grew_only(sealed, current, allowed)
    if recorded_digest is None:
        problems.insert(0, "no lock line names this file at the baseline: it is not a sealed file, and there is nothing to re-seal")
    elif facts["sealed_sha256"] != recorded_digest:
        problems.insert(0, "the baseline copy is not the file the lock line records: compare against the commit that sealed it")
    facts["lock_line_at_baseline"] = recorded_digest
    if problems:
        return "refused", problems, facts
    return ("unchanged" if sealed == current else "grew_only"), [], facts


def _git_show(root: Path, ref: str, name: str) -> bytes | None:
    proc = subprocess.run(["git", "-C", str(root), "show", f"{ref}:{name}"], capture_output=True, check=False)
    return proc.stdout if proc.returncode == 0 else None


def reseal_check(root: Path, rater: str, stem: str, ref: str) -> dict[str, Any]:
    name = f"data/labels/{rater}/primary.json"
    sealed = _git_show(root, ref, name)
    lock = _git_show(root, ref, frozen_mod.MANIFEST)
    out: dict[str, Any] = {"file": name, "manifest": stem, "baseline": ref}
    if sealed is None or lock is None or not (root / name).is_file():
        return {**out, "status": "refused", "problems": [f"{name} or {frozen_mod.MANIFEST} is not at {ref}, or the file is not on disk"], "facts": {}}
    recorded = {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in lock.decode().splitlines() if line and not line.startswith("#") and "  " in line}
    status, problems, facts = reseal_facts(sealed, recorded.get(name), (root / name).read_bytes(), set(_frame_ids(_manifest_path(root, stem))))
    out.update(status=status, problems=problems, facts=facts)
    out["lock_lines_a_reseal_would_replace"] = {lock_file: {"from": digest, "to": facts["current_sha256"]} for lock_file, digest in lock_lines(root, name).items()} if status == "grew_only" else {}
    return out


# --- C2: the consensus store against its own manifest ----------------------------------------------


def adjudication_manifest_checks(root: Path, registered_stem: str) -> tuple[list[Check], list[str]]:
    """The adjudication manifest of one registered manifest: blind, and inside it. Returns the
    checks and the manifest's frame ids (empty when the file is absent or unreadable)."""
    path = _manifest_path(root, adjudication_stem(registered_stem))
    if not path.is_file():
        return [], []
    problems: list[str] = []
    ids: list[str] = []
    try:
        build_mod.assert_blind(path.read_bytes())
        ids = [frame.frame_id for frame in cli_mod._load_frame_manifest(path)]
        registered = {frame.frame_id: frame for frame in cli_mod._load_frame_manifest(_manifest_path(root, registered_stem))}
        strangers = [f for f in cli_mod._load_frame_manifest(path) if registered.get(f.frame_id) != f]
        if strangers:
            problems.append(f"{len(strangers)} record(s) are not records of {registered_stem}")
    except (OSError, ValueError, build_mod.ManifestError) as exc:
        problems.append(str(exc).splitlines()[0])
        ids = []
    return [_check(f"consensus_manifest_blind_and_inside:{registered_stem}", problems, f"{path.name}: bare FrameRef records of {registered_stem}, no label field, no duplicate")], ids


def adjudication_audit(root: Path, require_complete: bool = False) -> dict[str, Any]:
    """The audit `make r2-audit RATER=adjudication` cannot give (C2), without changing it.

    The strict auditor is run unchanged. Its `presentation_order` check holds the consensus
    store to the order seeded for a *registered* manifest and so cannot pass; every other check
    of its must. This then holds the store to what the consensus pass is: for each registered
    manifest, the labels are a prefix of the order the CLI seeds for that manifest's
    adjudication manifest as it is on disk, every session of this store ran on those bytes, and
    there is no retest pass."""
    export = audit_mod.audit(root, ADJUDICATION)
    base = {c["check"]: c["status"] for c in export["checks"]}
    others = sorted(f"{name}={status}" for name, status in base.items() if status in ("fail", "warn") and name != "presentation_order")
    checks: list[Check] = [_check("strict_audit_passes_apart_from_presentation_order", others, "every check of scripts/r2_audit.py --strict except the one C2 names")]
    store_dir = root / "data" / "labels" / ADJUDICATION
    labelled = _frame_ids(store_dir / "primary.json")
    progress: dict[str, Any] = {}
    order_problems: list[str] = []
    session_problems: list[str] = []
    try:
        starts = [e for e in AuditLog(store_dir).read() if e.get("event") == "session_start"] if store_dir.is_dir() else []
    except AuditLogError as exc:
        starts, session_problems = [], [str(exc)]
    allowed_stems = set()
    for stem in audit_mod.MANIFESTS:
        manifest_checks, adj_ids = adjudication_manifest_checks(root, stem)
        checks += manifest_checks
        adj_path = _manifest_path(root, adjudication_stem(stem))
        registered_ids = set(_frame_ids(_manifest_path(root, stem)))
        mine = [fid for fid in labelled if fid in registered_ids]
        progress[stem] = {"adjudication_manifest_on_disk": adj_path.is_file(), "frames": len(adj_ids), "labelled": len(mine), "complete": bool(adj_ids) and len(mine) == len(adj_ids)}
        if not adj_path.is_file():
            if mine:
                order_problems.append(f"{len(mine)} consensus label(s) on frames of {stem} and no {adj_path.name}")
            continue
        allowed_stems.add(adj_path.stem)
        if adj_ids:
            frames = cli_mod._load_frame_manifest(adj_path)
            expected = [f.frame_id for f in cli_mod._manifest_order(frames, adj_path, "primary", ADJUDICATION)][: len(mine)]
            if mine != expected:
                order_problems.append(f"{adj_path.stem}: the {len(mine)} labels are not the first {len(mine)} of the order seeded for that manifest, in order")
        on_disk = sha256_file(adj_path)
        seen = {str(e.get("manifest_sha256")) for e in starts if e.get("manifest") == adj_path.stem}
        if seen - {on_disk}:
            session_problems.append(f"{adj_path.stem}: a session ran on bytes other than the file on disk")
        if require_complete and not progress[stem]["complete"]:
            order_problems.append(f"{adj_path.stem}: {len(mine)} of {len(adj_ids)} frames labelled")
    elsewhere = sorted({str(e.get("manifest")) for e in starts} - allowed_stems)
    if elsewhere:
        session_problems.append(f"session(s) of this store ran on {', '.join(elsewhere)}, which is not an adjudication manifest on disk")
    known = set().union(*(set(_frame_ids(_manifest_path(root, s))) for s in audit_mod.MANIFESTS))
    if [fid for fid in labelled if fid not in known]:
        order_problems.append("a consensus label is on a frame of neither registered manifest")
    checks.append(_check("consensus_order", order_problems, "labels follow the (seed, adjudication, primary, adjudication manifest) order"))
    checks.append(_check("consensus_sessions_on_the_manifest_on_disk", session_problems, "every session_start names an adjudication manifest and the bytes now on disk"))
    retest = _frame_ids(store_dir / "retest.json")
    checks.append(_check("no_consensus_retest", [f"{len(retest)} retest record(s) in the consensus store"] if retest else [], "the registration defines no retest of the consensus pass"))
    out = {
        "schema": "vernier.r2_adjudication_audit/1",
        "rater": ADJUDICATION,
        "strict_audit": {"checks": base, "presentation_order": base.get("presentation_order", "not_run")},
        "progress": progress,
        "checks": checks,
        "store": export.get("store"),
        "audit_log": export.get("audit_log"),
        "passes": not any(c["status"] == "fail" for c in checks),
    }
    _refuse_answers(out)
    return out


def adjudication_preflight(root: Path, r1: str, r2: str | None) -> dict[str, Any]:
    """Before a consensus session: is there a manifest, is it blind, are both raters done?

    Counts frame ids and nothing else in either rater's store. It cannot tell whether the
    manifest is the set of frames the raters disagree on: that is `scripts/inter_rater_v2.py`'s
    to compute, once, after both have finished (D144)."""
    checks: list[Check] = []
    stages: dict[str, Any] = {}
    for stem in audit_mod.MANIFESTS:
        manifest_checks, adj_ids = adjudication_manifest_checks(root, stem)
        registered_ids = set(_frame_ids(_manifest_path(root, stem)))
        counts = {who: len(registered_ids & set(_frame_ids(_pass_path(root, rater)))) if rater else None for who, rater in (("r1", r1), ("r2", r2))}
        both_done = all(n == len(registered_ids) for n in counts.values())
        name = adjudication_stem(stem) + ".json"
        on_disk = bool(manifest_checks)
        stages[stem] = {"frames": len(registered_ids), "labelled": counts, "both_raters_finished": both_done, "adjudication_manifest_on_disk": on_disk, "adjudication_frames": len(adj_ids) if on_disk else None}
        checks += manifest_checks
        if on_disk:
            checks.append(_check(f"both_raters_finished_before_the_manifest:{stem}", [] if both_done else [f"{name} is on disk and a rater has not finished {stem} ({counts}); it is not the adjudication manifest (D144). Do not open it"]))
            tracked = f"data/membership/{name}"
            checks.append(_check(f"consensus_manifest_sealed:{stem}", [] if frozen_mod.MANIFEST in lock_lines(root, tracked) else [f"{tracked} has no line in {frozen_mod.MANIFEST}: commit it and run check_frozen.py --write before the first consensus session"]))
    store = root / "data" / "labels" / ADJUDICATION
    if store.is_dir():
        audit = adjudication_audit(root)
        checks += [c for c in audit["checks"] if not c["check"].startswith("consensus_manifest_blind_and_inside")]
    try:
        cli_mod._validate_rater_id(r2 or "x")
        id_problems = [] if r2 not in (r1, ADJUDICATION) else ["--r2 is the first rater or the consensus id"]
    except ValueError as exc:
        id_problems = [str(exc)]
    checks.append(_check("second_rater_id", id_problems))
    return {"schema": "vernier.r2_adjudication_preflight/1", "stages": stages, "checks": checks, "ready_for_a_consensus_session": any(s["adjudication_manifest_on_disk"] for s in stages.values()) and not any(c["status"] == "fail" for c in checks)}


# --- the session notes: the blinding questions no command checks ----------------------------------

RUNBOOK = "docs/R2-RUNBOOK.md"
BLINDING_HEADING = "## Blinding, which no command checks"


def blinding_questions(root: Path) -> list[str]:
    """The numbered items under the runbook's blinding section, read from the runbook so that
    this script holds no second copy of them."""
    text = (root / RUNBOOK).read_text()
    if BLINDING_HEADING not in text:
        raise ValueError(f"{RUNBOOK} has no section {BLINDING_HEADING!r}")
    section = text.split(BLINDING_HEADING, 1)[1].split("\n## ", 1)[0]
    items: list[str] = []
    for line in section.splitlines():
        start = line.split(". ", 1)
        if len(start) == 2 and start[0].isdigit():
            if int(start[0]) != len(items) + 1:
                raise ValueError(f"{RUNBOOK}: the blinding items are not numbered 1, 2, 3, ...")
            items.append(start[1].strip())
        elif items and line.startswith("   ") and line.strip():
            items[-1] += " " + line.strip()
        elif items and line.strip():
            raise ValueError(f"{RUNBOOK}: text after the blinding items that is not part of one")
    if not items:
        raise ValueError(f"{RUNBOOK}: no numbered item under {BLINDING_HEADING!r}")
    return items


def notes_template(root: Path, rater: str, manifest: str, pass_: str) -> str:
    """One entry for `data/labels/<rater>/SESSION-NOTES.md`, with every answer left blank.

    The machine fills in what a program can know (the commit, whether tracked files differ from
    it, the digests of the rubric and the labelling CLI). Everything else is a blank for the
    operator. It reads no label store and prints no frame id."""
    cli_mod._validate_rater_id(rater)
    head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=False).stdout.strip() or "unknown"
    dirty = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True, check=False).stdout.strip()
    lines = [
        f"## Session: rater `{rater}`, `{manifest}`, pass `{pass_}`",
        "",
        "Written by the operator. No answer, no frame id, no opinion about a frame (docs/R2-RUNBOOK.md, \"Session notes\").",
        "",
        "Filled in by `scripts/r2_decisions.py notes-template`:",
        "",
        f"- commit: `{head}`; tracked files differ from it: {'YES' if dirty else 'no'}",
        f"- docs/RUBRIC.md sha256: `{sha256_file(root / 'docs' / 'RUBRIC.md')}`",
        f"- scripts/human_labels_cli.py sha256: `{sha256_file(root / 'scripts' / 'human_labels_cli.py')}`",
        "",
        "Filled in by the operator:",
        "",
        "- date: ____  start (wall clock): ____  end: ____",
        "- the machine's clock checked against: ____  difference: ____",
        f"- `make r2-verify-inputs` and `make r2-preflight RATER={rater} MANIFEST={manifest} PASS={pass_} IMAGES=1` passed on this commit: ____",
        "- viewer: ____  screen: ____  anything about the room that changed since the last session: ____",
        f"- `make r2-audit RATER={rater}` exited zero after this session: ____",
        "- interruptions, errors and waivers (`--accept-store-drift`), each with its time: ____",
        "- anything the rater reported, with its time (not which answer was intended): ____",
        "",
        "Blinding (first session; later sessions record only what changed). A \"no\" is a limitation to report, not a reason to stop writing:",
        "",
    ]
    lines += [f"{i}. {item}\n   - answer: ____" for i, item in enumerate(blinding_questions(root), start=1)]
    return "\n".join(lines) + "\n"


# --- where the study stands ------------------------------------------------------------------------


def status(root: Path) -> dict[str, Any]:
    labels = root / "data" / "labels"
    raters = sorted(p.name for p in labels.iterdir() if p.is_dir()) if labels.is_dir() else []
    ext_ids, r2_ids = set(_frame_ids(_manifest_path(root, STAGE_2))), set(_frame_ids(_manifest_path(root, STAGE_1)))
    stores = {}
    for rater in raters:
        ids = set(_frame_ids(_pass_path(root, rater)))
        name = f"data/labels/{rater}/primary.json"
        stores[rater] = {"primary_records": len(ids), "on": {STAGE_1: len(ids & r2_ids), STAGE_2: len(ids & ext_ids)}, "primary_sealed_in": sorted(lock_lines(root, name))}
    second = [r for r in raters if r not in (R1, ADJUDICATION)]
    r1_sealed = bool(stores.get(R1, {}).get("primary_sealed_in"))
    out = {
        "rater_directories": raters,
        "stores": stores,
        "second_rater_candidates": second,
        "adjudication_manifests_on_disk": sorted(p.name for p in (root / "data" / "membership").glob("V2-ADJUDICATE-*.json")),
        "analysis_report_on_disk": (root / "data" / "inter_rater_v2.json").is_file(),
        "c1": {
            "first_rater_pass_is_sealed": r1_sealed,
            "bites_for_the_first_rater": "at the first rater's first label on " + STAGE_2 if r1_sealed else "not while the first rater's pass file is unsealed",
            "bites_for_a_second_rater": f"only if that rater's primary.json is sealed after {STAGE_1} and the rater then labels {STAGE_2}",
            "second_rater_pass_sealed": {r: bool(stores[r]["primary_sealed_in"]) for r in second},
        },
        "c2": {"bites": "at the audit of the consensus store, after the first consensus session", "consensus_store_exists": ADJUDICATION in raters},
    }
    return out


# --- frames and time -------------------------------------------------------------------------------


def _pace(seconds: list[int]) -> dict[str, Any]:
    q = statistics.quantiles(seconds, n=4, method="inclusive")
    return {"frames": len(seconds), "seconds_total": sum(seconds), "seconds_mean": sum(seconds) / len(seconds), "seconds_median": statistics.median(seconds), "seconds_q1": q[0], "seconds_q3": q[2], "seconds_max": max(seconds)}


def estimate(root: Path, hourly_rate: float | None = None) -> dict[str, Any]:
    """Frames per stage, and what they come to at the pace the first rater's records hold.

    Reads `labelled_at` and `seconds_spent` of the first rater's primary pass and no answer."""
    labels = _LABEL_LIST_ADAPTER.validate_json(_pass_path(root, R1).read_bytes())
    stage_1 = set(_frame_ids(_manifest_path(root, STAGE_1)))
    labels = [label for label in labels if label.frame_id in stage_1]
    n1, n2 = len(stage_1), len(_frame_ids(_manifest_path(root, STAGE_2)))
    batches = {"batch_1": labels[: BATCH_1_N], "batch_2": labels[BATCH_1_N:]}
    paces = {}
    for name, batch in batches.items():
        block = _pace([label.seconds_spent for label in batch])
        block["wall_clock_seconds_first_to_last_label"] = (batch[-1].labelled_at - batch[0].labelled_at).total_seconds()
        paces[name] = block
    rates = {
        "batch_1_mean": paces["batch_1"]["seconds_mean"],
        "batch_1_median": paces["batch_1"]["seconds_median"],
        "batch_2_mean": paces["batch_2"]["seconds_mean"],
        "batch_2_median": paces["batch_2"]["seconds_median"],
    }
    stages = {
        f"second rater, {STAGE_1}": n1,
        f"second rater, {STAGE_2}": n2,
        f"first rater, {STAGE_2}": n2,
        "retest, either rater, at most": RETEST_MAX_FRAMES,
        f"consensus pass on {STAGE_1}, at most": n1,
        f"consensus pass on {STAGE_2}, at most": n2,
    }
    projections: dict[str, dict[str, Any]] = {
        stage: {"frames": n, "minutes_at": {rate: n * seconds / 60 for rate, seconds in rates.items()}} for stage, n in stages.items()
    }
    money: dict[str, Any] = {
        "judge_calls": 0,
        "why_no_judge_call": "docs/PREREG-V2.md: every one of the 270 frames already has committed judge output, and no judge is called for this study",
        "hourly_rate": hourly_rate,
        "person_cost_at": None,
        "about_the_rate": "no hourly rate is recorded in the repository; pass --hourly-rate to price the labelling time",
    }
    if hourly_rate is not None:
        money["person_cost_at"] = {stage: {rate: block["minutes_at"][rate] / 60 * hourly_rate for rate in rates} for stage, block in projections.items()}
        money["about_the_rate"] = "the rate was passed on the command line and is not a figure of the repository"
    return {
        "source": f"data/labels/{R1}/primary.json: labelled_at and seconds_spent of the {len(labels)} records on {STAGE_1}; batches as docs/PREREG-V2.md defines them",
        "first_rater_recorded_pace": paces,
        "seconds_per_frame_used": rates,
        "stages": projections,
        "consensus_note": "the consensus pass covers the frames the two raters disagree on, a count nobody knows before R2-G1 is computed; the figure is the ceiling, every frame of the manifest. Two people answer together, so person-time is twice the session time",
        "retest": {"max_frames": RETEST_MAX_FRAMES, "min_days_after_that_rater_s_primary_label": RETEST_GAP_DAYS, "enforced_by": "--min-separation-days, per frame, on the labelling machine's clock"},
        "calendar_floor": f"none for the primary passes or the consensus pass; a retest frame becomes eligible {RETEST_GAP_DAYS} days after its primary label",
        "money": money,
        "limits": [
            "`seconds_spent` is what the CLI timed between showing a frame and the last answer; it is not time in the chair, and the largest values include breaks",
            "the first rater wrote the rubric and labelled the second batch about three times faster per frame than the first (D085); a second rater reading the rubric for the first time is not that person",
            "image download on first use, the dry run, the audit after each session and the notes are not in these figures",
        ],
    }


# --- the scratch directory and its controls --------------------------------------------------------


@contextmanager
def _driven_cli(root: Path) -> Iterator[None]:
    """The labelling CLI pointed at `root`, with image fetch, viewer, keyboard and clock replaced."""
    root = root.resolve()
    if _ROOT == root or _ROOT in root.parents or not (root / ".r2-decisions-scratch").is_file():
        raise RuntimeError("the driver runs only in a scratch directory outside the repository")
    answers = ["1", "y", "", "easy", ""]
    state = {"i": 0, "t": 0}

    def _input(*_args: object) -> str:
        state["i"] += 1
        return answers[(state["i"] - 1) % len(answers)]

    def _tick() -> datetime:
        state["t"] += 1
        return datetime(2030, 1, 20, 12, 0, tzinfo=timezone.utc) + timedelta(seconds=state["t"])

    saved = {name: getattr(cli_mod, name) for name in ("_LABEL_STORE_ROOT", "image_bytes_for", "_show_frame", "_now")}
    saved_input = builtins.input
    replaced: dict[str, Any] = {
        "_LABEL_STORE_ROOT": root / "data" / "labels",
        "image_bytes_for": lambda frame: b"placeholder bytes, not an image",
        "_show_frame": lambda image_bytes: None,
        "_now": _tick,
    }
    for name, value in replaced.items():
        setattr(cli_mod, name, value)
    builtins.input = _input
    try:
        yield
    finally:
        builtins.input = saved_input
        for name, value in saved.items():
            setattr(cli_mod, name, value)


def _session(root: Path, rater: str, stem: str, *extra: str) -> int:
    import contextlib
    import io

    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        try:
            return int(cli_mod.main(["--rater", rater, "--pass", "primary", "--frame-manifest", str(_manifest_path(root, stem)), *extra]))
        except SystemExit as exc:
            return int(exc.code or 0)


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), "-c", "user.name=scratch", "-c", "user.email=scratch@example.invalid", *args], check=True, capture_output=True)


def build_scratch(parent: Path) -> Path:
    root = parent / "scratch"
    names = sorted({*frozen_mod.read_manifest(_ROOT / frozen_mod.MANIFEST), *LOCKS, "docs/PREREG-V2.md.sha256"})
    for name in names:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_ROOT / name, root / name)
    for name in ("scripts", "src"):
        (root / name).symlink_to(_ROOT / name)
    (root / ".r2-decisions-scratch").write_text("scratch of scripts/r2_decisions.py; nothing here is a label\n")
    _git(root, "init", "--quiet")
    _git(root, "add", "data", "docs", "release")
    _git(root, "commit", "--quiet", "-m", "frozen inputs as committed")
    return root


def _control(ident: str, what: str, expected: str, observed: dict[str, Any], held: bool) -> dict[str, Any]:
    return {"id": ident, "what": what, "expected": expected, "observed": observed, "held": bool(held)}


def c1_controls(root: Path) -> list[dict[str, Any]]:
    """C1 on a scratch copy of the first rater's sealed pass file, grown with placeholders."""
    out: list[dict[str, Any]] = []
    name = f"data/labels/{R1}/primary.json"
    path, lock_path = root / name, root / frozen_mod.MANIFEST
    sealed = path.read_bytes()
    recorded = frozen_mod.read_manifest(lock_path)[name]
    manifest = _manifest_path(root, STAGE_2)
    allowed = set(_frame_ids(manifest))

    out.append(_control("c1.baseline_freeze_holds", "the freeze gate on the scratch copy, untouched", "no finding", {"findings": len(frozen_mod.verify(root))}, not frozen_mod.verify(root)))
    status_, _, facts = reseal_facts(sealed, recorded, sealed, allowed)
    out.append(_control("c1.reseal_check_unchanged", "the re-seal check on the sealed file itself", "unchanged, nothing appended", {"status": status_, "records_appended": facts["records_appended"]}, status_ == "unchanged"))

    three = blast_mod.grown_pass(sealed, manifest, R1, 3)
    path.write_bytes(three)
    findings = frozen_mod.verify(root)
    import contextlib
    import io

    with contextlib.redirect_stdout(io.StringIO()):
        frozen_mod.write(root)
    after_write = frozen_mod.verify(root)
    out.append(
        _control(
            "c1.freeze_refuses_growth",
            "three placeholder records appended to the scratch copy of the first rater's sealed pass file, then check_frozen.py --write",
            "one finding, on that file, before and after --write: the conflict as the runbook records it",
            {"findings": len(findings), "findings_after_write": len(after_write), "files": sorted({f.split(":")[0] for f in findings + after_write})},
            len(findings) == len(after_write) == 1 and findings[0].startswith(name + ":"),
        )
    )

    full = blast_mod.grown_pass(sealed, manifest, R1)
    path.write_bytes(full)
    status_, problems, facts = reseal_facts(sealed, recorded, full, allowed)
    out.append(
        _control(
            "c1.reseal_check_accepts_growth",
            f"one placeholder appended for every frame of {STAGE_2}",
            "grew_only: the sealed records unchanged, every appended record on a manifest frame, the manifest complete",
            {"status": status_, **{k: facts[k] for k in ("records_sealed", "records_now", "records_appended", "manifest_frames", "manifest_complete_in_the_appended_records", "sealed_bytes_are_a_prefix_of_the_file_now")}},
            status_ == "grew_only" and facts["manifest_complete_in_the_appended_records"],
        )
    )

    records = json.loads(full)
    n = facts["records_sealed"]
    other = sorted(set(_frame_ids(_manifest_path(root, "R100"))) - allowed - {r["frame_id"] for r in records})[0]

    def _mutant(edit: Any) -> bytes:
        copy = json.loads(full)
        edit(copy)
        return json.dumps(copy).encode()

    mutants = {
        "an_earlier_record_changed_in_one_field": _mutant(lambda rs: rs[0].__setitem__("seconds_spent", rs[0]["seconds_spent"] + 1)),
        "an_earlier_record_removed": _mutant(lambda rs: rs.pop(1)),
        "two_earlier_records_swapped": _mutant(lambda rs: rs.__setitem__(slice(0, 2), [rs[1], rs[0]])),
        "an_appended_record_on_a_frame_outside_the_manifest": _mutant(lambda rs: rs[n].__setitem__("frame_id", other)),
        "an_appended_record_on_a_frame_already_labelled": _mutant(lambda rs: rs[n].__setitem__("frame_id", rs[0]["frame_id"])),
        "the_file_shortened": _mutant(lambda rs: rs.__delitem__(slice(n - 1, None))),
    }
    refused = {label: reseal_facts(sealed, recorded, payload, allowed)[0] for label, payload in mutants.items()}
    refused["the_baseline_is_not_the_sealed_file"] = reseal_facts(three, recorded, full, allowed)[0]
    refused["no_lock_line_names_the_file"] = reseal_facts(sealed, None, full, allowed)[0]
    out.append(_control("c1.reseal_check_negative_controls", "eight planted cases the re-seal check must refuse", "refused, every one", refused, set(refused.values()) == {"refused"}))

    base = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    lock_before = lock_path.read_text()
    lock_path.write_text(lock_before.replace(f"{recorded}  {name}", f"{sha256_bytes(full)}  {name}"))
    resealed = frozen_mod.verify(root)
    _git(root, "commit", "--quiet", "-am", "scratch: the lock line rewritten by hand")
    against_base = frozen_mod.verify_against_base(root, base)
    out.append(
        _control(
            "c1.reseal_meets_the_base_check",
            "the lock line replaced by hand with the grown file's digest and committed; then check_frozen.py and check_frozen.py --base <the commit before>",
            "the plain gate passes; the --base gate, which CI runs on every push, refuses the same commit twice over (the file, and the rewritten line)",
            {"findings_plain": len(resealed), "findings_against_base": len(against_base), "base_findings_name": sorted({f.split(":")[0] for f in against_base})},
            not resealed and len(against_base) == 2,
        )
    )

    ids = build_mod.r1_primary_frame_ids(path)
    stage_1 = set(_frame_ids(_manifest_path(root, STAGE_1)))
    missing, outside = stage_1 - set(ids), set(ids) - stage_1 - allowed
    grown_ids = [label.frame_id for label in _LABEL_LIST_ADAPTER.validate_json(full)]
    batch_1 = grown_ids[:BATCH_1_N]
    batch_2 = [fid for fid in grown_ids[BATCH_1_N:] if fid in stage_1]
    out.append(
        _control(
            "c1.registered_readers_tolerate_growth",
            "the two readers the second registration names, on the grown scratch file: the manifest builder's --check conditions, and the analysis's batch split",
            f"the builder's check finds no {STAGE_1} frame missing and none outside both manifests; the batches stay {BATCH_1_N} and {len(stage_1) - BATCH_1_N}",
            {"builder_missing": len(missing), "builder_outside": len(outside), "batch_1": len(batch_1), "batch_2": len(batch_2)},
            not missing and not outside and len(batch_1) == BATCH_1_N and len(batch_1) + len(batch_2) == len(stage_1),
        )
    )
    return out


def c1_second_rater_controls(root: Path) -> list[dict[str, Any]]:
    """Option "seal after the last stage", for a rater whose pass file is not sealed yet."""
    rater = "scratch-r2"
    name = f"data/labels/{rater}/primary.json"
    exits = [_session(root, rater, STAGE_1, "--stop-after", "3")]
    untracked = frozen_mod.verify(root)
    export = audit_mod.audit(root, rater)
    export_path = root / "data" / "labels" / rater / "audit_export.scratch.json"
    export_path.write_text(audit_mod.render(export))
    pinned = (export.get("store") or {}).get("files", {}).get("primary.json")
    _git(root, "add", str(export_path.relative_to(root)), f"data/labels/{rater}/audit.jsonl")
    import contextlib
    import io

    with contextlib.redirect_stdout(io.StringIO()):
        frozen_mod.write(root)
    sealed_names = sorted(n for n in frozen_mod.read_manifest(root / frozen_mod.MANIFEST) if n.startswith(f"data/labels/{rater}/"))
    exits.append(_session(root, rater, STAGE_1, "--stop-after", "2"))
    after_growth = frozen_mod.verify(root)
    out = [
        _control(
            "c1.unsealed_pass_file_can_grow_under_a_sealed_export",
            "a placeholder rater's pass file left untracked, its audit export and audit log tracked and the export sealed, then two more placeholder records",
            "the freeze gate passes before and after; the sealed export holds the pass file's digest as it stood, and the pass file itself has no lock line",
            {"cli_exit": exits, "findings_untracked": len(untracked), "findings_after_growth": len(after_growth), "sealed_under_the_rater": [n.replace(rater, "<rater>") for n in sealed_names], "export_pins_the_pass_file_digest": bool(pinned)},
            exits == [0, 0] and not untracked and not after_growth and bool(pinned) and name not in sealed_names and len(sealed_names) == 1,
        )
    ]
    _git(root, "add", name)
    with contextlib.redirect_stdout(io.StringIO()):
        frozen_mod.write(root)
    code = _session(root, rater, STAGE_1, "--stop-after", "1")
    tracked_growth = frozen_mod.verify(root)
    out.append(
        _control(
            "c1.tracked_pass_file_is_sealed_at_once",
            "the same pass file tracked (`git add data/labels/<rater>/`, as the runbook's stage end has it), check_frozen.py --write, then one more placeholder record",
            "one finding on the pass file: tracking it is what seals it",
            {"cli_exit": code, "findings": len(tracked_growth)},
            code == 0 and len(tracked_growth) == 1 and tracked_growth[0].startswith(name + ":"),
        )
    )
    return out


def c2_controls(root: Path) -> list[dict[str, Any]]:
    """C2 on a placeholder consensus store written by the real CLI over a stand-in manifest."""
    out: list[dict[str, Any]] = []
    stand_in = _manifest_path(root, adjudication_stem(STAGE_1))
    frames = sorted(json.loads(_manifest_path(root, STAGE_1).read_text()), key=lambda f: str(f["frame_id"]))
    stand_in.write_text(json.dumps(frames[::31], indent=2) + "\n")
    n = len(frames[::31])
    store = root / "data" / "labels" / ADJUDICATION

    def _summary(report: dict[str, Any]) -> dict[str, Any]:
        return {"passes": report["passes"], "failing": sorted(c["check"] for c in report["checks"] if c["status"] == "fail"), "strict_presentation_order": report["strict_audit"]["presentation_order"]}

    exits = [_session(root, ADJUDICATION, stand_in.stem, "--stop-after", "2")]
    partial = adjudication_audit(root)
    partial_required = adjudication_audit(root, require_complete=True)
    exits.append(_session(root, ADJUDICATION, stand_in.stem))
    strict = audit_mod.audit(root, ADJUDICATION)
    strict_not_passing = sorted(f"{c['check']}={c['status']}" for c in strict["checks"] if c["status"] in ("fail", "warn"))
    clean = adjudication_audit(root, require_complete=True)
    out.append(
        _control(
            "c2.strict_audit_cannot_pass",
            f"a placeholder consensus pass over a stand-in manifest of {n} frames, then the strict auditor unchanged",
            "presentation_order is the only check not passing: the conflict as the runbook records it",
            {"cli_exit": exits, "records": len(_frame_ids(store / "primary.json")), "strict_not_passing": strict_not_passing},
            exits == [0, 0] and strict_not_passing == ["presentation_order=warn"],
        )
    )
    out.append(
        _control(
            "c2.companion_passes_a_clean_consensus_pass",
            "the companion audit on the same store, part-way and complete",
            "passes part-way; with --require-complete refuses part-way and passes when complete",
            {"partial": _summary(partial), "partial_require_complete": _summary(partial_required), "complete": _summary(clean)},
            partial["passes"] and not partial_required["passes"] and clean["passes"],
        )
    )

    primary = store / "primary.json"
    original, manifest_bytes = primary.read_bytes(), stand_in.read_bytes()
    negatives: dict[str, Any] = {}

    records = json.loads(original)
    primary.write_text(json.dumps([records[1], records[0], *records[2:]]))
    negatives["two_stored_labels_swapped"] = _summary(adjudication_audit(root))
    primary.write_bytes(original)

    stand_in.write_text(json.dumps(frames[1::31], indent=2) + "\n")
    negatives["the_manifest_replaced_after_the_pass"] = _summary(adjudication_audit(root))
    tainted = json.loads(manifest_bytes)
    tainted[0]["manipulation"] = True
    stand_in.write_text(json.dumps(tainted))
    negatives["the_manifest_carries_an_answer_field"] = _summary(adjudication_audit(root))
    stand_in.write_text(json.dumps([*json.loads(manifest_bytes), json.loads(_manifest_path(root, "R100").read_text())[0]], indent=2) + "\n")
    negatives["the_manifest_holds_a_frame_outside_its_registered_manifest"] = _summary(adjudication_audit(root))
    stand_in.unlink()
    negatives["the_manifest_is_gone"] = _summary(adjudication_audit(root))
    stand_in.write_bytes(manifest_bytes)

    log = store / "audit.jsonl"
    log_bytes = log.read_bytes()
    log.write_bytes(log_bytes.replace(b'"seconds_spent"', b'"seconds_spent_"', 1))
    negatives["the_audit_log_edited"] = _summary(adjudication_audit(root))
    log.write_bytes(log_bytes)

    (store / "retest.json").write_bytes(original.replace(b'"pass":"primary"', b'"pass":"retest"'))
    negatives["a_retest_pass_in_the_consensus_store"] = _summary(adjudication_audit(root))
    (store / "retest.json").unlink()

    restored = adjudication_audit(root, require_complete=True)
    code = _session(root, ADJUDICATION, STAGE_1, "--stop-after", "1")
    negatives["a_consensus_session_on_a_registered_manifest"] = {"cli_exit": code, **_summary(adjudication_audit(root))}
    out.append(
        _control(
            "c2.companion_negative_controls",
            "eight planted faults in the consensus store, its manifest or its log; the store is restored between them and passes again before the last",
            "the companion refuses every one",
            {"restored_passes": restored["passes"], **negatives},
            restored["passes"] and not any(v["passes"] for v in negatives.values()),
        )
    )
    return out


def preflight_controls(root: Path) -> list[dict[str, Any]]:
    """The consensus preflight, on the scratch as `c2_controls` left it and on planted states."""
    ready = adjudication_preflight(root, R1, "scratch-r2")
    failing = sorted(c["check"] for c in ready["checks"] if c["status"] == "fail")
    return [
        _control(
            "preflight.refuses_a_manifest_before_both_raters_finish",
            "the consensus preflight where an adjudication manifest is on disk, the second placeholder rater has not finished, the manifest has no lock line, and the consensus store holds a session on a registered manifest",
            "not ready, and it says each of those",
            {"ready": ready["ready_for_a_consensus_session"], "failing": failing},
            not ready["ready_for_a_consensus_session"]
            and {f"both_raters_finished_before_the_manifest:{STAGE_1}", f"consensus_manifest_sealed:{STAGE_1}", "consensus_sessions_on_the_manifest_on_disk"} <= set(failing),
        )
    ]


# --- the decision matrices -------------------------------------------------------------------------


def matrices(st: dict[str, Any], controls: dict[str, dict[str, Any]], blast: dict[str, Any] | None) -> dict[str, Any]:
    """The options the tooling leaves open, each with what it needs and which control shows it.

    The text is the worker's reading of the measured behaviour. The choice is the owner's."""
    r1_sealed = st["c1"]["first_rater_pass_is_sealed"]
    readers = (blast or {}).get("generators_that_read_the_appended_records")
    c1: dict[str, Any] = {
        "question": f"A rater's primary.json is one file for both manifests. Once it is sealed, the next label on {STAGE_2} changes a sealed file.",
        "who_it_reaches": {
            "first rater": f"always: data/labels/{R1}/primary.json is sealed now in {', '.join(st['stores'][R1]['primary_sealed_in'])}" if r1_sealed else "not sealed",
            "second rater": f"only if the pass file is tracked at the end of {STAGE_1} and the rater goes on to {STAGE_2}",
        },
        "options": [
            {
                "id": "C1-0",
                "name": f"Do not run Stage 2 ({STAGE_2})",
                "needs": ["nothing in the tooling", "M-V2 reported as not run, as docs/PREREG-V2.md already words it"],
                "first_rater": "not reached", "second_rater": "not reached",
                "registered_text_touched": False,
                "shown_by": [],
                "cost": "the confirmatory margin stays exploratory",
            },
            {
                "id": "C1-A",
                "name": "Seal a rater's pass file only after that rater's last stage; the stage export carries the state in between",
                "needs": [
                    f"at the end of {STAGE_1}: `git add` the export and the audit log by name, not `data/labels/<r2>/`; primary.json stays untracked",
                    "a runbook change to the stage-end commands, by decision entry",
                ],
                "first_rater": "not available: the file has been sealed since before the second registration",
                "second_rater": "available",
                "registered_text_touched": False,
                "shown_by": ["c1.unsealed_pass_file_can_grow_under_a_sealed_export", "c1.tracked_pass_file_is_sealed_at_once"],
                "cost": f"the second rater's {STAGE_1} labels are in no commit until Stage 2 ends: one disk holds them; the sealed export pins their digest, not their bytes",
            },
            {
                "id": "C1-B",
                "name": "Re-seal a pass file that only grew, as a dated entry holding the earlier digest",
                "needs": [
                    "`make r2-reseal-check RATER=<id>` reports grew_only against the commit that sealed the file",
                    "the lock line replaced by hand in every lock that names the file, in the same commit as the entry",
                    "a decision on the push itself: check_frozen.py --base refuses that commit, and CI runs it on every push",
                ],
                "first_rater": "available, and the only option here that lets the first rater label the extension into the registered file",
                "second_rater": "available",
                "registered_text_touched": False,
                "shown_by": ["c1.freeze_refuses_growth", "c1.reseal_check_accepts_growth", "c1.reseal_check_negative_controls", "c1.reseal_meets_the_base_check"],
                "cost": "a sealed human-label file changes once per re-sealing, in the open; the freeze gate's --base check has to be answered for that push",
            },
            {
                "id": "C1-C",
                "name": "Give the extension its own pass file or rater id",
                "needs": ["a change to the labelling CLI or to the registered command line, and to how the analysis loads the first rater"],
                "first_rater": "not available without departing from docs/PREREG-V2.md, which fixes the tool and both commands",
                "second_rater": "not available, for the same reason",
                "registered_text_touched": True,
                "shown_by": [],
                "cost": "a recorded deviation from the registration; not implemented here",
            },
        ],
        "combination_with_fewest_acts": f"C1-A for the second rater and C1-B once for the first rater, after the first rater's last label on {STAGE_2}: one re-sealing in all. This is a reading of the table, not a decision.",
        "past_the_freeze_line": {
            "record": blast_mod.RECORD if blast else None,
            "observed_at_commit": (blast or {}).get("observed_at_commit"),
            "generators_that_read_the_appended_records": readers,
            "generators_unaffected": (blast or {}).get("generators_unaffected"),
            "reading": (
                "With the first rater's pass file extended, these generators of committed artifacts no longer reproduce the committed bytes, "
                "so `make check-deterministic` fails under C1-A and C1-B alike until each is either restricted to the frames of "
                f"{STAGE_1} or its artifact is regenerated by decision. Which, per generator, is part of the C1 decision."
            ) if readers else ("no generator moved" if blast else "not measured in this checkout: run `make r2-c1-blast-radius`"),
        },
        "the_entry_must_say": [
            "which option, per rater",
            "for C1-B: the file, the digest before, the digest after, the records before and after, the manifest, and the commit the comparison was made against (all printed by `make r2-reseal-check`)",
            "for C1-B: how the push that carries the re-sealing answers check_frozen.py --base",
            "for each generator that reads the appended records: restricted to the registered frames, or regenerated, and why",
        ],
    }
    c2: dict[str, Any] = {
        "question": "`make r2-audit RATER=adjudication` holds the consensus store to the order seeded for a registered manifest, which the consensus pass does not follow, so it cannot exit zero.",
        "options": [
            {
                "id": "C2-A",
                "name": "Leave the auditor; run it without --strict and record presentation_order as the one check not passing",
                "needs": ["nothing; this is the runbook as it stands"],
                "registered_text_touched": False,
                "shown_by": ["c2.strict_audit_cannot_pass"],
                "cost": "nothing checks the order the consensus frames were shown in, and `make r2-audit-export` cannot write an export of the consensus stage",
            },
            {
                "id": "C2-B",
                "name": "Leave the auditor; add the companion audit as the consensus stage's exit condition",
                "needs": ["`make r2-adjudication-audit REQUIRE_COMPLETE=1` exits zero", "a runbook change naming it, by decision entry"],
                "registered_text_touched": False,
                "shown_by": ["c2.companion_passes_a_clean_consensus_pass", "c2.companion_negative_controls"],
                "cost": "two commands with two meanings of the order check; `make r2-audit RATER=adjudication` still exits non-zero",
            },
            {
                "id": "C2-C",
                "name": "Change the strict auditor so that the consensus id is held to its own manifest's order",
                "needs": [
                    "an edit to scripts/r2_audit.py, by decision entry, before the consensus stage",
                    "`make r2-rehearsal` retaken: the step turns DIFFERS until the runbook's section is rewritten, and the auditor's digest in the record changes",
                ],
                "registered_text_touched": False,
                "shown_by": ["c2.companion_passes_a_clean_consensus_pass", "c2.companion_negative_controls"],
                "cost": "the meaning of --strict changes for one rater id; the companion's checks are the ones to move",
            },
        ],
        "the_entry_must_say": [
            "which option",
            "for C2-B or C2-C: that the order checked is the one seeded for the adjudication manifest on disk, and that every session ran on those bytes",
            "what pins the end of the consensus stage: the companion's --out record, or an export of the changed auditor",
        ],
    }
    for matrix in (c1, c2):
        for option in matrix["options"]:
            option["controls_held"] = {ident: controls[ident]["held"] for ident in option["shown_by"]}
    return {"C1": c1, "C2": c2}


# --- the record ------------------------------------------------------------------------------------


def _answer_keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return (set(value) & ANSWER_FIELDS).union(*(_answer_keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_answer_keys(v) for v in value)) if value else set()
    return set()


def _refuse_answers(value: Any) -> None:
    leaked = _answer_keys(value)
    if leaked:
        raise RuntimeError(f"the record would carry answer field(s) {sorted(leaked)}")


def _label_tree_digest(root: Path) -> str:
    labels = root / "data" / "labels"
    digest = hashlib.sha256()
    for path in sorted(p for p in labels.rglob("*") if p.is_file()):
        digest.update(str(path.relative_to(labels)).encode() + b"\0" + str(sha256_file(path)).encode() + b"\n")
    return digest.hexdigest()


def build_record(scratch_parent: Path | None = None) -> dict[str, Any]:
    before = _label_tree_digest(_ROOT)
    parent = Path(tempfile.mkdtemp(prefix="r2-decisions-", dir=scratch_parent))
    try:
        root = build_scratch(parent)
        controls = c1_controls(root)
        with _driven_cli(root):
            controls += c1_second_rater_controls(root)
            controls += c2_controls(root)
            controls += preflight_controls(root)
    finally:
        shutil.rmtree(parent, ignore_errors=True)
    blast_path = _ROOT / blast_mod.RECORD
    blast = json.loads(blast_path.read_text()) if blast_path.is_file() else None
    st = status(_ROOT)
    record = {
        "schema": SCHEMA,
        "what_this_is": (
            "Decision support for conflicts C1 and C2 of docs/R2-RUNBOOK.md: the options the tooling leaves open, what each "
            "needs, and controls run in a scratch directory with nobody answering. It decides nothing. Every record a control "
            "wrote was a placeholder that was deleted with the scratch directory; nothing here is a label, an agreement figure, "
            "or evidence about any frame, rater or judge."
        ),
        "status": st,
        "matrices": matrices(st, {c["id"]: c for c in controls}, blast),
        "controls": controls,
        "estimate": estimate(_ROOT),
        "repository_label_store": {"byte_identical_before_and_after": _label_tree_digest(_ROOT) == before, "scratch_directory_removed": not parent.exists()},
        "summary": {"controls": len(controls), "held": sum(1 for c in controls if c["held"]), "not_held": [c["id"] for c in controls if not c["held"]]},
    }
    _refuse_answers(record)
    return record


def render_json(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def _minutes(value: float) -> str:
    return f"{value:.0f}" if value >= 10 else f"{value:.1f}"


def render_md(record: dict[str, Any]) -> str:
    st, est, mats = record["status"], record["estimate"], record["matrices"]
    lines = [
        "# Conflicts C1 and C2 of the second-rater workflow: what each choice needs",
        "",
        "Generated by `scripts/r2_decisions.py record` from `docs/R2-DECISIONS.json`; do not edit. `make check-r2-decisions`",
        "fails when this file is not what a run writes.",
        "",
        record["what_this_is"],
        "",
        "`docs/PREREG-V2.md` is the specification and is frozen; nothing here changes it. `docs/R2-RUNBOOK.md`,",
        '"Conflicts the rehearsal found", is where C1 and C2 are stated. Both are still open. Choosing is the owner\'s act,',
        "recorded as a `docs/DECISIONS.md` entry before the stage it affects. No second-rater label exists.",
        "",
        "## Where the study stands",
        "",
        f"- Rater directories under `data/labels/`: {', '.join(f'`{r}`' for r in st['rater_directories'])}.",
    ]
    for rater, store in st["stores"].items():
        sealed = ", ".join(f"`{lock}`" for lock in store["primary_sealed_in"]) or "no lock"
        lines.append(f"- `{rater}`: {store['primary_records']} primary records ({store['on'][STAGE_1]} on `{STAGE_1}`, {store['on'][STAGE_2]} on `{STAGE_2}`); `primary.json` is named in {sealed}.")
    lines += [
        f"- Adjudication manifests on disk: {', '.join(st['adjudication_manifests_on_disk']) or 'none'}. Analysis report on disk: {'yes' if st['analysis_report_on_disk'] else 'no'}.",
        f"- C1 bites for the first rater {st['c1']['bites_for_the_first_rater']}; for a second rater {st['c1']['bites_for_a_second_rater']}.",
        f"- C2 bites {st['c2']['bites']}.",
        "",
        "`python3 scripts/r2_decisions.py status` prints this for the checkout it is run in.",
        "",
    ]
    for key in ("C1", "C2"):
        matrix = mats[key]
        lines += [f"## {key}", "", matrix["question"], ""]
        if key == "C1":
            lines += [f"- Reaches the first rater: {matrix['who_it_reaches']['first rater']}.", f"- Reaches the second rater: {matrix['who_it_reaches']['second rater']}.", ""]
            lines += ["| option | first rater | second rater | needs | cost | controls |", "|---|---|---|---|---|---|"]
        else:
            lines += ["| option | needs | cost | controls |", "|---|---|---|---|"]
        for option in matrix["options"]:
            held = "; ".join(f"`{ident}` {'held' if ok else 'DID NOT HOLD'}" for ident, ok in option["controls_held"].items()) or "none: nothing to run"
            needs = "<br>".join(option["needs"])
            name = f"**{option['id']}.** {option['name']}" + (" *(departs from the registration)*" if option["registered_text_touched"] else "")
            if key == "C1":
                lines.append(f"| {name} | {option['first_rater']} | {option['second_rater']} | {needs} | {option['cost']} | {held} |")
            else:
                lines.append(f"| {name} | {needs} | {option['cost']} | {held} |")
        lines.append("")
        if key == "C1":
            lines += [matrix["combination_with_fewest_acts"], ""]
            past = matrix["past_the_freeze_line"]
            lines += ["### Past the freeze line", ""]
            if past["record"]:
                lines += [
                    f"`{past['record']}` (`make r2-c1-blast-radius`, taken at `{past['observed_at_commit'][:12]}`) ran the deterministic-artifact gate in a scratch clone twice: untouched, and with one placeholder",
                    f"record per frame of `{STAGE_2}` appended to the scratch copy of the first rater's pass file.",
                    "",
                    "- Generators that no longer reproduce the committed bytes: " + (", ".join(f"`{n}`" for n in past["generators_that_read_the_appended_records"]) or "none") + ".",
                    "- Generators unaffected: " + (", ".join(f"`{n}`" for n in past["generators_unaffected"]) or "none") + ".",
                    "",
                ]
            lines += [past["reading"], ""]
        lines += ["The decision entry must say:", ""] + [f"- {item}" for item in matrix["the_entry_must_say"]] + [""]
    lines += [
        "## Controls",
        "",
        f"{record['summary']['controls']} controls, {record['summary']['held']} held"
        + (f"; **not held: {', '.join(record['summary']['not_held'])}**" if record["summary"]["not_held"] else "")
        + ". Each ran in a scratch directory holding copies of the frozen inputs. The repository's label store was "
        + ("byte-identical before and after" if record["repository_label_store"]["byte_identical_before_and_after"] else "**CHANGED**")
        + ", and the scratch directory was "
        + ("removed." if record["repository_label_store"]["scratch_directory_removed"] else "**NOT removed**."),
        "",
        "| control | what was done | expected | held |",
        "|---|---|---|---|",
    ]
    lines += [f"| `{c['id']}` | {c['what']} | {c['expected']} | {'yes' if c['held'] else 'NO'} |" for c in record["controls"]]
    rates = est["seconds_per_frame_used"]
    lines += [
        "",
        "What each control observed is in the JSON under `controls[].observed`: exit codes, counts, check names and statuses.",
        "",
        "## Frames and time",
        "",
        f"Source: {est['source']}. These project one person's recorded pace onto another person. They are not registered and are not a result.",
        "",
        "| the first rater's records | frames | seconds, total | mean | median | quartiles | longest | first to last label, hours |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name, pace in est["first_rater_recorded_pace"].items():
        lines.append(
            f"| {name.replace('_', ' ')} | {pace['frames']} | {pace['seconds_total']} | {pace['seconds_mean']:.1f} | {pace['seconds_median']:g} | {pace['seconds_q1']:g} to {pace['seconds_q3']:g} | {pace['seconds_max']} | {pace['wall_clock_seconds_first_to_last_label'] / 3600:.1f} |"
        )
    lines += [
        "",
        "Minutes of answering at each of those paces (" + ", ".join(f"{name.replace('_', ' ')} {seconds:.1f} s per frame" for name, seconds in rates.items()) + "):",
        "",
        "| stage | frames | " + " | ".join(name.replace("_", " ") for name in rates) + " |",
        "|---|---|" + "---|" * len(rates),
    ]
    for stage, block in est["stages"].items():
        lines.append(f"| {stage} | {block['frames']} | " + " | ".join(_minutes(block["minutes_at"][name]) for name in rates) + " |")
    lines += [
        "",
        f"- Consensus: {est['consensus_note']}.",
        f"- Retest: at most {est['retest']['max_frames']} frames, each at least {est['retest']['min_days_after_that_rater_s_primary_label']} days after that rater's primary label ({est['retest']['enforced_by']}).",
        f"- Calendar floor: {est['calendar_floor']}.",
        f"- Money: {est['money']['judge_calls']} judge calls ({est['money']['why_no_judge_call']}). {est['money']['about_the_rate'][0].upper() + est['money']['about_the_rate'][1:]}: `python3 scripts/r2_decisions.py estimate --hourly-rate <rate>`.",
        "",
        "Limits of these figures:",
        "",
    ]
    lines += [f"- {limit[0].upper() + limit[1:]}." for limit in est["limits"]]
    lines += [
        "",
        "## The commands",
        "",
        "| command | what it does | writes |",
        "|---|---|---|",
        "| `make r2-decisions-status` | where the study stands and which conflict bites next | nothing |",
        "| `make r2-reseal-check RATER=<id> [MANIFEST=V2-EXTRA-117] [BASE=<commit>]` | C1-B: the pass file at `BASE` is the sealed one and the file now is it plus records on that manifest's frames; prints the lock lines a re-sealing would replace | nothing |",
        "| `make r2-adjudication-preflight RATER=<r2>` | before a consensus session: the adjudication manifest is blind, inside its registered manifest and sealed, and both raters have finished | nothing |",
        "| `make r2-adjudication-audit [REQUIRE_COMPLETE=1] [OUT=<path>]` | C2-B: the strict audit apart from `presentation_order`, plus the consensus store against its own manifest's order | `OUT`, once, if given |",
        "| `make r2-estimate [RATE=<per hour>]` | the table above for this checkout | nothing |",
        "| `make r2-notes-template RATER=<id> [MANIFEST=<stem>] [PASS=primary]` | prints one session-notes entry: the commit and two digests filled in, the runbook's blinding questions and the operator's lines left blank | nothing |",
        "| `make r2-c1-blast-radius` | reruns the measurement under \"Past the freeze line\" (minutes; Python 3.11) | `" + blast_mod.RECORD + "` |",
        "| `make r2-decisions` / `make check-r2-decisions` | rewrite / check this file and its JSON | this file and its JSON |",
        "",
        "## What this cannot do",
        "",
        "- Choose. Every option above is open until a `docs/DECISIONS.md` entry says otherwise.",
        "- Tell whether an adjudication manifest is the set of frames two people disagreed on. Only `scripts/inter_rater_v2.py` compares answers, once both raters have finished (D144).",
        "- Check that a rater is blind, that the clock is right, or that the consensus pass was made by both raters together.",
        "- Say what a real extension label does to any number. The placeholders show which generators read the file, not what they will compute.",
        "- Stand in for a re-run of `make r2-rehearsal`: the strict auditor, the labelling CLI and the freeze gate are unchanged here, and C1 and C2 are still reported there as open.",
        "",
    ]
    return "\n".join(lines)


def _print_checks(checks: list[Check]) -> None:
    for check in checks:
        print(f"{check['status']:>6}  {check['check']}" + (f"  ({check['detail']})" if check["detail"] else ""))
        for problem in check["problems"]:
            print(f"{'':>8}- {problem}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="where the study stands; read-only")
    p = sub.add_parser("reseal-check", help="C1: a sealed primary.json only grew, on one manifest's frames; read-only")
    p.add_argument("--rater", required=True)
    p.add_argument("--manifest", default=STAGE_2, choices=list(audit_mod.MANIFESTS))
    p.add_argument("--base", default="HEAD", help="the commit holding the sealed file and its lock line (default HEAD)")
    p = sub.add_parser("adjudication-preflight", help="before a consensus session; read-only")
    p.add_argument("--r1", default=R1)
    p.add_argument("--r2", required=True)
    p = sub.add_parser("adjudication-audit", help="C2: the consensus store against its own manifest's order")
    p.add_argument("--require-complete", action="store_true", help="also fail unless every frame of each adjudication manifest on disk is labelled")
    p.add_argument("--out", type=Path, default=None, help="write the record as JSON; refuses to overwrite")
    p = sub.add_parser("estimate", help="frames and time; read-only")
    p.add_argument("--hourly-rate", type=float, default=None, help="price the labelling time at this rate per hour; not a figure of the repository")
    p = sub.add_parser("notes-template", help="print one SESSION-NOTES.md entry with the runbook's blinding questions, unanswered; read-only")
    p.add_argument("--rater", required=True)
    p.add_argument("--manifest", default=STAGE_1, help="the manifest's stem (default the first stage's)")
    p.add_argument("--pass", dest="pass_", default="primary", choices=["primary", "retest"])
    p = sub.add_parser("record", help=f"rewrite {RECORD_JSON} and {RECORD_MD}")
    p.add_argument("--check", action="store_true", help="fail unless both files are what a run writes")
    p.add_argument("--scratch-parent", type=Path, default=None)
    args = parser.parse_args(argv)

    if args.command == "status":
        print(json.dumps(status(_ROOT), indent=2, sort_keys=True))
        return 0
    if args.command == "estimate":
        print(json.dumps(estimate(_ROOT, args.hourly_rate), indent=2, sort_keys=True))
        return 0
    if args.command == "notes-template":
        try:
            sys.stdout.write(notes_template(_ROOT, args.rater, args.manifest, args.pass_))
        except ValueError as exc:
            parser.error(str(exc))
        return 0
    if args.command == "reseal-check":
        try:
            cli_mod._validate_rater_id(args.rater)
        except ValueError as exc:
            parser.error(str(exc))
        report = reseal_check(_ROOT, args.rater, args.manifest, args.base)
        print(json.dumps(report, indent=2, sort_keys=True))
        print(f"r2-reseal-check: {report['status']}" + ("" if report["status"] != "grew_only" else "; this script replaced no lock line. Replacing one is a docs/DECISIONS.md entry"))
        return 1 if report["status"] == "refused" else 0
    if args.command == "adjudication-preflight":
        report = adjudication_preflight(_ROOT, args.r1, args.r2)
        _print_checks(report["checks"])
        print(json.dumps(report["stages"], indent=2, sort_keys=True))
        print(f"r2-adjudication-preflight: {'ready' if report['ready_for_a_consensus_session'] else 'NOT ready'} for a consensus session")
        return 0 if report["ready_for_a_consensus_session"] else 1
    if args.command == "adjudication-audit":
        if args.out is not None and args.out.exists():
            parser.error(f"{args.out} exists; a record is written once")
        if not (_ROOT / "data" / "labels" / ADJUDICATION).is_dir():
            print(f"r2-adjudication-audit: data/labels/{ADJUDICATION}/ does not exist; there is no consensus store to audit", file=sys.stderr)
            return 1
        report = adjudication_audit(_ROOT, args.require_complete)
        _print_checks(report["checks"])
        print(f"  strict audit's presentation_order: {report['strict_audit']['presentation_order']} (C2; not counted here)")
        if args.out is not None:
            args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
            print(f"wrote {args.out}")
        print(f"r2-adjudication-audit: {'passes' if report['passes'] else 'FAILS'}")
        return 0 if report["passes"] else 1

    record = build_record(args.scratch_parent)
    outputs = {RECORD_JSON: render_json(record), RECORD_MD: render_md(record)}
    for control in record["controls"]:
        print(f"{'held' if control['held'] else 'NOT HELD':>8}  {control['id']}")
    repo = record["repository_label_store"]
    if not (repo["byte_identical_before_and_after"] and repo["scratch_directory_removed"]):
        print("r2-decisions: the repository's label store changed, or the scratch directory survived", file=sys.stderr)
        return 1
    if record["summary"]["not_held"]:
        print(f"r2-decisions: {len(record['summary']['not_held'])} control(s) did not hold", file=sys.stderr)
        return 1
    if args.check:
        stale = [name for name, text in outputs.items() if not (_ROOT / name).is_file() or (_ROOT / name).read_text() != text]
        if stale:
            print(f"r2-decisions: {', '.join(stale)} is not what this run writes; run `make r2-decisions`", file=sys.stderr)
            return 1
        print("r2-decisions: the committed record is what this run writes")
        return 0
    for name, text in outputs.items():
        (_ROOT / name).write_text(text)
        print(f"wrote {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
