"""Stage packets and import validation for the two open second-rater conflicts, C1 and C2
(`docs/R2-RUNBOOK.md`, "Conflicts the rehearsal found"; `docs/R2-CONFLICTS.md` is the owner's
order of work). It decides neither conflict. It makes what each choice rests on checkable.

    python3 scripts/r2_conflicts.py status
    python3 scripts/r2_conflicts.py packet --rater <id> --manifest <stem> --out <dir>
    python3 scripts/r2_conflicts.py import-check --packet <dir>/packet.json [--require-complete] [--out <file>]
    python3 scripts/r2_conflicts.py consistency --rater <id> [--min-separation-days 7] [--out <file>]

**packet** is taken before a stage (one rater, one pass, one manifest). It records what the
store and its audit log are at that moment, the bytes of the inputs, and a digest of the seeded
presentation order, and writes a session sheet beside it. It is blind: no answer field, no frame
id, no judge output.

**import-check** is run when the stage's store comes back from the labelling machine. It holds
the store to the packet:

- C1: the pass file the packet saw is, byte for byte, the beginning of the pass file now, and
  no other pass file changed. A sealed file that passes only grew. The check prints the digests
  a re-sealing entry would need and writes no lock line.
- C2: the stage's labels are the first labels of the order seeded for the packet's own manifest,
  which for the consensus pass is the adjudication manifest, not a registered one.
- every record added since the packet has its `label_recorded` event in the hash-chained audit
  log, written by `scripts/human_labels_cli.py`. A record that reached the file any other way,
  from a person, a script or a model, fails.

**consistency** reads one rater's own files against each other: one rater id, one rubric
revision, no frame twice in a pass, records in time order, manifests not interleaved, each
retest label after its primary label and how far after.

**What this never does.** It writes no label and no lock line, and never writes under
`data/labels/`. It does not change the labelling CLI, the strict auditor or the freeze gate. It
opens no judge output and imports nothing from `vernier.judges`. It reads one rater's directory
per run and compares no answer with any other answer: not between raters, not between a primary
and a retest label. The registered intra-rater agreement is `scripts/inter_rater_v2.py`'s and
is computed there only. Every record this writes holds counts, times, hashes and check names.

**Limits.** The audit log is a hash chain, not a signature. This catches a file edited,
imported or reordered outside the CLI; it does not catch someone who rewrites the pass file and
the log together, and it cannot tell who was at the keyboard. Those rest on the session notes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, get_args

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

import build_v2_r2_manifests as build_mod  # noqa: E402
import human_labels_cli as cli_mod  # noqa: E402

from vernier.labels.audit import AUDIT_LOG_NAME, ANSWER_FIELDS, AuditLog, AuditLogError, chain_problems  # noqa: E402
from vernier.labels.rules import rule_violations  # noqa: E402
from vernier.labels.store import _LABEL_LIST_ADAPTER  # noqa: E402
from vernier.models import FrameRef, HumanLabel, PassType  # noqa: E402

PACKET_SCHEMA = "vernier.r2_stage_packet/1"
IMPORT_SCHEMA = "vernier.r2_stage_import/1"
CONSISTENCY_SCHEMA = "vernier.r2_rater_consistency/1"
PACKET_NAME = "packet.json"
SHEET_NAME = "SESSION-SHEET.md"

REGISTERED: tuple[str, ...] = (build_mod.R2_MANIFEST, build_mod.EXTRA_MANIFEST)
# `scripts/inter_rater_v2.py` computes judge-against-human figures and imports the judges
# package, so it is not imported here. Its two names are restated;
# `tests/test_r2_conflicts.py` holds them equal to that script's.
ADJUDICATION_RATER = "adjudication"
ADJUDICATION_PREFIX = "V2-ADJUDICATE-"
PASSES: tuple[PassType, ...] = get_args(PassType)
LOCKS: tuple[str, ...] = ("docs/FROZEN.sha256", "release/FROZEN-INPUTS.sha256")
# What the rater reads and what the labelling session runs.
INPUT_FILES: tuple[str, ...] = (
    "docs/RUBRIC.md",
    "docs/PREREG-V2.md",
    "scripts/human_labels_cli.py",
    "src/vernier/labels/audit.py",
    "src/vernier/labels/rules.py",
    "src/vernier/labels/store.py",
    "src/vernier/labels/tool.py",
)

Check = dict[str, Any]


class PacketError(ValueError):
    """The stage asked for is not one a packet can be issued for."""


def _check(name: str, problems: list[str], detail: str = "") -> Check:
    return {"check": name, "status": "fail" if problems else "pass", "detail": detail, "problems": problems[:10]}


def _skipped(name: str, why: str) -> Check:
    return {"check": name, "status": "not_applicable", "detail": why, "problems": []}


def _sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _file_sha(path: Path) -> str | None:
    return _sha(path.read_bytes()) if path.is_file() else None


def _canonical(record: dict[str, Any]) -> bytes:
    return json.dumps(record, sort_keys=True, separators=(",", ":")).encode()


def _answer_keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return (set(value) & ANSWER_FIELDS).union(*(_answer_keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_answer_keys(v) for v in value)) if value else set()
    return set()


def _assert_answer_free(record: dict[str, Any], what: str) -> None:
    leaked = _answer_keys(record)
    if leaked:
        raise RuntimeError(f"{what} would carry answer field(s) {sorted(leaked)}")


def render(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def _under_label_store(root: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to((root / "data" / "labels").resolve())
    except ValueError:
        return False
    return True


# --- the stage ---------------------------------------------------------------------------------


def manifest_path(root: Path, stem: str) -> Path:
    return root / "data" / "membership" / f"{stem}.json"


def parent_manifest(stem: str) -> str | None:
    """The registered manifest an adjudication manifest takes its frames from, by the name
    `scripts/inter_rater_v2.py` gives it: `V2-ADJUDICATE-153` is written from `V2-R2-153`."""
    if not stem.startswith(ADJUDICATION_PREFIX):
        return None
    suffix = stem[len(ADJUDICATION_PREFIX) :]
    return next((name for name in REGISTERED if name.split("-")[-1] == suffix), None)


def stage_problems(root: Path, rater: str, pass_: str, stem: str) -> list[str]:
    """Why no packet is issued for this stage. Empty when one can be."""
    problems: list[str] = []
    try:
        cli_mod._validate_rater_id(rater)
    except ValueError as exc:
        problems.append(str(exc))
    if pass_ not in PASSES:
        problems.append(f"pass {pass_!r} is not one of {list(PASSES)}")
    path = manifest_path(root, stem)
    if not path.is_file():
        return [*problems, f"{path.relative_to(root)} does not exist"]
    payload = path.read_bytes()
    try:
        build_mod.assert_blind(payload)
        frames = cli_mod._load_frame_manifest(path)
    except (ValueError, build_mod.ManifestError) as exc:
        return [*problems, f"{stem}: {exc}"]
    parent = parent_manifest(stem)
    if stem in REGISTERED:
        if _sha(payload) != cli_mod._REGISTERED_MANIFEST_SHA256[stem]:
            problems.append(f"{stem}.json is not the bytes docs/PREREG-V2.md registers")
        if rater == ADJUDICATION_RATER:
            problems.append(f"the consensus id {ADJUDICATION_RATER!r} labels an adjudication manifest, not {stem}")
    elif parent is not None:
        if rater != ADJUDICATION_RATER:
            problems.append(f"{stem} is an adjudication manifest; its pass is labelled under the id {ADJUDICATION_RATER!r}")
        if pass_ != "primary":
            problems.append("the consensus pass is a primary pass")
        registered = {frame.frame_id: frame for frame in cli_mod._load_frame_manifest(manifest_path(root, parent))}
        strays = [frame.frame_id for frame in frames if registered.get(frame.frame_id) != frame]
        if strays:
            problems.append(f"{len(strays)} frame(s) of {stem} are not records of {parent}")
    else:
        problems.append(f"{stem} is neither a registered manifest nor an adjudication manifest of one")
    return problems


def seeded_order(root: Path, rater: str, pass_: PassType, stem: str) -> list[FrameRef]:
    path = manifest_path(root, stem)
    return cli_mod._manifest_order(cli_mod._load_frame_manifest(path), path, pass_, rater)


def order_digest(order: list[FrameRef]) -> str:
    """The digest `scripts/r2_preflight.py` reports for the same order."""
    return _sha("\n".join(frame.frame_id for frame in order).encode())


def sheet_token(stem: str, frame_id: str) -> str:
    """A row's token on the session sheet. It lets a note about a row be matched to the audit
    log afterwards without a frame id being written down during a session."""
    return _sha(f"{stem}:{frame_id}".encode())[:10]


def _raw_records(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    records = json.loads(path.read_bytes())
    if not isinstance(records, list) or not all(isinstance(r, dict) for r in records):
        raise ValueError(f"{path.name} is not a JSON array of records")
    return records


def _locks_naming(root: Path, rater: str) -> dict[str, list[str]]:
    prefix = f"data/labels/{rater}/"
    out: dict[str, list[str]] = {}
    for lock in LOCKS:
        path = root / lock
        names = [line.split("  ", 1)[1] for line in path.read_text().splitlines() if "  " in line] if path.is_file() else []
        out[lock] = sorted(name for name in names if name.startswith(prefix))
    return out


def baseline(root: Path, rater: str, stem: str) -> dict[str, Any]:
    """The rater's store as it is now: per pass file its size, digest, record count and the
    digest of everything before its closing bracket; the audit log's length and last hash."""
    store = root / "data" / "labels" / rater
    on_manifest = {frame.frame_id for frame in cli_mod._load_frame_manifest(manifest_path(root, stem))}
    passes: dict[str, Any] = {}
    for pass_ in PASSES:
        path = store / f"{pass_}.json"
        if not path.is_file():
            passes[pass_] = {"present": False}
            continue
        payload = path.read_bytes()
        records = _raw_records(path)
        passes[pass_] = {
            "present": True,
            "bytes": len(payload),
            "sha256": _sha(payload),
            "open_prefix_sha256": _sha(payload[:-1]),
            "records": len(records),
            "records_on_this_manifest": sum(1 for r in records if r.get("frame_id") in on_manifest),
            "last_labelled_at": records[-1].get("labelled_at") if records else None,
        }
    log_path = store / AUDIT_LOG_NAME
    log: dict[str, Any] = {"present": log_path.is_file()}
    if log_path.is_file():
        events = AuditLog(store).read_verified()
        log.update(events=len(events), head=events[-1].get("hash") if events else None)
    return {"store_exists": store.is_dir(), "passes": passes, "audit_log": log, "locks": _locks_naming(root, rater)}


def build_packet(root: Path, rater: str, pass_: PassType, stem: str) -> dict[str, Any]:
    problems = stage_problems(root, rater, pass_, stem)
    if problems:
        raise PacketError("; ".join(problems))
    order = seeded_order(root, rater, pass_, stem)
    base = baseline(root, rater, stem)
    pass_name = f"data/labels/{rater}/{pass_}.json"
    sealed_in = [lock for lock, names in base["locks"].items() if pass_name in names]
    parent = parent_manifest(stem)
    packet: dict[str, Any] = {
        "schema": PACKET_SCHEMA,
        "stage": {
            "rater": rater,
            "pass": pass_,
            "manifest": stem,
            "manifest_sha256": _file_sha(manifest_path(root, stem)),
            "frames": len(order),
            "registered_manifest": stem in REGISTERED,
            "adjudicates": parent,
        },
        "inputs": {name: _file_sha(root / name) for name in INPUT_FILES},
        "rubric_rev": cli_mod._RUBRIC_REV,
        "order": {
            "seed": f"{cli_mod._SEED}:{rater}:{pass_}:{stem}",
            "order_sha256": order_digest(order),
            "sheet_tokens_sha256": _sha("\n".join(sheet_token(stem, f.frame_id) for f in order).encode()),
        },
        "baseline": base,
        "conflicts": {
            "C1": {
                "applies": bool(sealed_in),
                "sealed_in": sealed_in,
                "reading": (
                    f"{pass_name} is sealed and this stage appends to it; the freeze gate fails from the first label until the owner's C1 entry"
                    if sealed_in
                    else f"{pass_name} is in no lock now; C1 is reached if it is sealed before this rater's last stage"
                ),
            },
            "C2": {
                "applies": parent is not None,
                "reading": (
                    "the strict audit holds this store to a registered manifest's order and cannot exit zero; import-check holds it to this manifest's own"
                    if parent is not None
                    else "not the consensus pass"
                ),
            },
        },
    }
    _assert_answer_free(packet, "the packet")
    packet["packet_sha256"] = _sha(_canonical(packet))
    return packet


def render_sheet(packet: dict[str, Any], order: list[FrameRef]) -> str:
    stage = packet["stage"]
    lines = [
        f"# Session sheet: {stage['rater']}, {stage['pass']}, {stage['manifest']}",
        "",
        "Written by `scripts/r2_conflicts.py packet`; kept by the operator, not shown to the rater.",
        f"Packet `{packet['packet_sha256']}`. Rows are in this rater's seeded order for this manifest.",
        "",
        "This sheet has no column for an answer and none is to be written on it. Answers are typed",
        "into `scripts/human_labels_cli.py` by the rater and reach the store no other way; `import-check`",
        "fails a record that did. A row holds no frame id. Mark only what happened to the showing of",
        "a row: the session it fell in, a second showing, an image that did not open, and the time at",
        "which the rater reported something. Do not write what was reported to be the intended answer.",
        "",
        "| row | token | session | shown again | did not open | reported at (time only) |",
        "|---|---|---|---|---|---|",
    ]
    lines += [f"| {i} | `{sheet_token(stage['manifest'], frame.frame_id)}` | | | | |" for i, frame in enumerate(order, 1)]
    return "\n".join(lines) + "\n"


def verify_packet(packet: Any) -> list[str]:
    if not isinstance(packet, dict) or packet.get("schema") != PACKET_SCHEMA:
        return [f"not a {PACKET_SCHEMA} packet"]
    body = {k: v for k, v in packet.items() if k != "packet_sha256"}
    if _sha(_canonical(body)) != packet.get("packet_sha256"):
        return ["the packet's own digest does not match its content: it was edited after it was issued"]
    return []


# --- import validation -------------------------------------------------------------------------


def _parse(records: list[dict[str, Any]]) -> list[HumanLabel]:
    return _LABEL_LIST_ADAPTER.validate_python(records)


def import_check(root: Path, packet: dict[str, Any], require_complete: bool = False) -> dict[str, Any]:
    """The stage's store, as it is now, against the packet issued before the stage."""
    report: dict[str, Any] = {"schema": IMPORT_SCHEMA, "packet_sha256": packet.get("packet_sha256") if isinstance(packet, dict) else None}
    intact = verify_packet(packet)
    checks: list[Check] = [_check("packet_intact", intact, "the packet is the one that was issued")]
    if intact:
        return _finish(report, checks)
    stage, base = packet["stage"], packet["baseline"]
    rater, pass_, stem = str(stage["rater"]), str(stage["pass"]), str(stage["manifest"])
    report["stage"] = stage
    store = root / "data" / "labels" / rater

    now_inputs = {name: _file_sha(root / name) for name in INPUT_FILES}
    changed = [name for name in INPUT_FILES if now_inputs[name] != packet["inputs"].get(name)]
    if _file_sha(manifest_path(root, stem)) != stage["manifest_sha256"]:
        changed.append(f"data/membership/{stem}.json")
    checks.append(_check("inputs_unchanged", [f"{name} is not the bytes the packet saw" for name in changed], "rubric, registration, manifest and labelling path"))
    stage_now = stage_problems(root, rater, pass_, stem)
    checks.append(_check("stage_still_valid", stage_now, "rater id, manifest blind, frames from the registered manifest"))
    if changed or stage_now:
        return _finish(report, checks)

    # C1: what the packet saw is the beginning of what is there now.
    prefix_problems: list[str] = []
    files: dict[str, Any] = {}
    for name in PASSES:
        before = base["passes"][name]
        path = store / f"{name}.json"
        payload = path.read_bytes() if path.is_file() else None
        files[name] = {"sha256_at_packet": before.get("sha256"), "sha256_now": _sha(payload) if payload is not None else None}
        if not before["present"]:
            if payload is not None and name != pass_:
                prefix_problems.append(f"{name}.json did not exist at the packet and is not this stage's pass file")
            continue
        if payload is None:
            prefix_problems.append(f"{name}.json existed at the packet and is gone")
        elif name != pass_:
            if _sha(payload) != before["sha256"]:
                prefix_problems.append(f"{name}.json is not this stage's pass file and its bytes changed")
        elif _sha(payload) != before["sha256"]:
            n = int(before["bytes"])
            if len(payload) < n or _sha(payload[: n - 1]) != before["open_prefix_sha256"]:
                prefix_problems.append(f"{name}.json no longer begins with the bytes the packet saw: a record that existed then was changed, removed or reordered")
            elif payload[n - 1 : n] != b",":
                prefix_problems.append(f"{name}.json does not continue the packet's array with a further record")
    checks.append(_check("grew_only", prefix_problems, "C1: the pass file the packet saw is byte for byte the beginning of the file now; no other pass file changed"))

    try:
        raw = _raw_records(store / f"{pass_}.json")
        labels = _parse(raw)
    except ValueError as exc:
        checks.append(_check("store_parses", [str(exc).splitlines()[0]]))
        return _finish(report, checks)
    n_before = int(base["passes"][pass_].get("records", 0))
    if prefix_problems or len(labels) < n_before:
        return _finish(report, checks)
    old, new = labels[:n_before], labels[n_before:]
    order = [frame.frame_id for frame in seeded_order(root, rater, pass_, stem)]  # type: ignore[arg-type]
    position = {frame_id: i for i, frame_id in enumerate(order)}

    record_problems: list[str] = []
    seen = {label.frame_id for label in old}
    previous = old[-1].labelled_at if old else None
    for i, label in enumerate(new, n_before):
        where = f"record {i}"
        if label.rater != rater or label.pass_ != pass_:
            record_problems.append(f"{where} carries rater {label.rater!r}, pass {label.pass_!r}")
        if label.frame_id not in position:
            record_problems.append(f"{where} is on a frame that is not in {stem}")
        if label.frame_id in seen:
            record_problems.append(f"{where} is on a frame this file already holds")
        seen.add(label.frame_id)
        if label.rubric_rev != packet["rubric_rev"]:
            record_problems.append(f"{where} carries rubric revision {label.rubric_rev!r}")
        if previous is not None and label.labelled_at < previous:
            record_problems.append(f"{where} is timestamped before the record ahead of it")
        previous = label.labelled_at
        if rule_violations(label):
            record_problems.append(f"{where} breaks a checkable rubric rule ({len(rule_violations(label))})")
    checks.append(_check("added_records", record_problems, "rater, pass, this manifest's frames, no repeat, rubric revision, time order, rubric rule 12"))

    # C2: the order is the one seeded for the packet's own manifest.
    labelled = [label.frame_id for label in labels if label.frame_id in position]
    if pass_ == "primary":
        in_order = labelled == order[: len(labelled)]
        checks.append(
            _check(
                "seeded_order",
                [] if in_order else [f"the {len(labelled)} labels on {stem} are not the first {len(labelled)} of the order seeded for it, in order"],
                f"C2: held to the order seeded for {stem} itself (digest {packet['order']['order_sha256'][:12]})",
            )
        )
    else:
        checks.append(_skipped("seeded_order", "a retest is offered by eligibility under the separation gap, not as a prefix of the order"))

    checks += _log_checks(store, packet, new, position)
    if require_complete:
        missing = len(order) - len(labelled)
        checks.append(_check("complete", [f"{missing} of {len(order)} frames of {stem} are not labelled"] if missing else []))

    current = files[pass_]["sha256_now"]
    report["store"] = {
        "files": files,
        "records_at_packet": n_before,
        "records_now": len(labels),
        "records_added": len(new),
        "labelled_on_manifest": len(labelled),
        "frames": len(order),
    }
    sealed_in = packet["conflicts"]["C1"]["sealed_in"]
    report["C1_reseal"] = {
        "applies": bool(sealed_in) and bool(new),
        "file": f"data/labels/{rater}/{pass_}.json",
        "locks_naming_the_file": sealed_in,
        "sha256_sealed": base["passes"][pass_].get("sha256"),
        "sha256_now": current,
        "records_sealed": n_before,
        "records_now": len(labels),
        "written": "nothing: a lock line is replaced by the owner, in the commit that carries the decision entry",
    }
    report["C2_order"] = {"applies": bool(packet["conflicts"]["C2"]["applies"]), "held_to": packet["order"]["seed"]}
    return _finish(report, checks)


def _log_checks(store: Path, packet: dict[str, Any], new: list[HumanLabel], position: dict[str, int]) -> list[Check]:
    stage, base = packet["stage"], packet["baseline"]
    pass_, stem = stage["pass"], stage["manifest"]
    n_events = int(base["audit_log"].get("events", 0)) if base["audit_log"]["present"] else 0
    log = AuditLog(store)
    if not log.path.is_file():
        problem = [f"{len(new)} record(s) added and no {AUDIT_LOG_NAME}: nothing shows they came through the labelling CLI"] if new or n_events else []
        return [_check("log_extends_packet", problem), _check("added_records_attested", problem)]
    try:
        events = log.read()
    except AuditLogError as exc:
        return [_check("log_extends_packet", [str(exc)])]
    problems = chain_problems(events)[:5]
    if len(events) < n_events:
        problems.append(f"the log holds {len(events)} events, the packet saw {n_events}")
    elif n_events and events[n_events - 1].get("hash") != base["audit_log"]["head"]:
        problems.append("the event the packet recorded as the end of the log is not at that place now")
    checks = [_check("log_extends_packet", problems, f"hash chain verifies and its first {n_events} events are the ones the packet saw")]
    if problems:
        return checks
    later = events[n_events:]

    attest: list[str] = []
    recorded = [e for e in later if e.get("event") == "label_recorded" and e.get("pass") == pass_]
    by_frame: dict[str, list[dict[str, Any]]] = {}
    for event in recorded:
        by_frame.setdefault(str(event.get("frame_id")), []).append(event)
    presented = {str(e.get("frame_id")) for e in later if e.get("event") == "frame_presented" and e.get("pass") == pass_}
    for i, label in enumerate(new):
        matches = by_frame.get(label.frame_id, [])
        if len(matches) != 1:
            attest.append(f"added record {i} has {len(matches)} label_recorded event(s) since the packet: it did not come through the labelling CLI")
            continue
        event = matches[0]
        if event.get("manifest") != stem or event.get("position") != position.get(label.frame_id):
            attest.append(f"added record {i} was recorded on another manifest or at another place in the order")
        if datetime.fromisoformat(str(event.get("labelled_at"))) != label.labelled_at or event.get("seconds_spent") != label.seconds_spent:
            attest.append(f"added record {i} differs from its label_recorded event in time or duration")
        if label.frame_id not in presented:
            attest.append(f"added record {i} was recorded with no frame_presented event")
    if [str(e.get("frame_id")) for e in recorded] != [label.frame_id for label in new]:
        attest.append("the label_recorded events since the packet are not the added records, in file order")
    current = _file_sha(store / f"{pass_}.json")
    if recorded and recorded[-1].get("store_sha256") != current:
        attest.append("the pass file is not the bytes the last label_recorded event saw")
    checks.append(_check("added_records_attested", attest, f"{len(new)} added record(s), each with one label_recorded event written by the labelling CLI since the packet"))

    session_problems: list[str] = []
    for event in later:
        kind = event.get("event")
        if kind == "store_drift_accepted":
            session_problems.append(f"a store-drift waiver was used at {event.get('at')}: the file had been changed outside the CLI")
        if kind != "session_start":
            continue
        if event.get("manifest") != stem or event.get("pass") != pass_:
            session_problems.append(f"a session at {event.get('at')} ran on {event.get('manifest')} ({event.get('pass')}), not on the packet's stage")
        elif event.get("manifest_sha256") != stage["manifest_sha256"]:
            session_problems.append(f"a session at {event.get('at')} ran on other bytes of {stem}")
        elif event.get("cli_sha256") != packet["inputs"]["scripts/human_labels_cli.py"] or event.get("rubric_rev") != packet["rubric_rev"]:
            session_problems.append(f"a session at {event.get('at')} ran another labelling CLI or rubric revision")
    checks.append(_check("sessions_on_packet_stage", session_problems, "every session since the packet ran this stage, on the packet's manifest bytes and CLI, with no waiver"))
    return checks


def _finish(report: dict[str, Any], checks: list[Check]) -> dict[str, Any]:
    report["checks"] = checks
    report["summary"] = {status: sum(1 for c in checks if c["status"] == status) for status in ("pass", "fail", "not_applicable")}
    report["ok"] = report["summary"]["fail"] == 0
    _assert_answer_free(report, "the report")
    return report


# --- one rater's files against each other ------------------------------------------------------


def consistency(root: Path, rater: str, min_separation_days: float | None = None) -> dict[str, Any]:
    """Structure only. No answer of this rater is compared with another answer of this rater."""
    report: dict[str, Any] = {"schema": CONSISTENCY_SCHEMA, "rater": rater, "compares_answers": False}
    store = root / "data" / "labels" / rater
    try:
        cli_mod._validate_rater_id(rater)
        id_problems: list[str] = []
    except ValueError as exc:
        id_problems = [str(exc)]
    if not store.is_dir():
        id_problems.append(f"data/labels/{rater}/ does not exist")
    checks: list[Check] = [_check("rater_store", id_problems)]
    if id_problems:
        return _finish(report, checks)

    labels: dict[str, list[HumanLabel]] = {}
    parse_problems: list[str] = []
    for pass_ in PASSES:
        try:
            labels[pass_] = _parse(_raw_records(store / f"{pass_}.json"))
        except ValueError as exc:
            labels[pass_] = []
            parse_problems.append(f"{pass_}.json: {str(exc).splitlines()[0]}")
    checks.append(_check("files_parse", parse_problems))

    manifest_of: dict[str, str] = {}
    for path in sorted((root / "data" / "membership").glob("V2-*.json")):
        if path.stem in REGISTERED:
            manifest_of.update({frame.frame_id: path.stem for frame in cli_mod._load_frame_manifest(path)})

    identity: list[str] = []
    repeats: list[str] = []
    out_of_time: list[str] = []
    durations: list[str] = []
    rule_breaks = 0
    for file_pass, records in labels.items():
        seen: set[str] = set()
        previous: datetime | None = None
        for i, label in enumerate(records):
            if label.rater != rater or label.pass_ != file_pass:
                identity.append(f"{file_pass}.json record {i} carries rater {label.rater!r}, pass {label.pass_!r}")
            if label.frame_id in seen:
                repeats.append(f"{file_pass}.json record {i} is on a frame the file already holds")
            seen.add(label.frame_id)
            if previous is not None and label.labelled_at < previous:
                out_of_time.append(f"{file_pass}.json record {i} is timestamped before the record ahead of it")
            previous = label.labelled_at
            if label.seconds_spent < 0:
                durations.append(f"{file_pass}.json record {i} has a negative duration")
            rule_breaks += len(rule_violations(label))
    revisions = sorted({label.rubric_rev for records in labels.values() for label in records})
    checks += [
        _check("one_rater_one_pass_per_file", identity),
        _check("one_rubric_revision", [f"records carry {len(revisions)} rubric revisions: {revisions}"] if len(revisions) > 1 else [], f"revisions: {revisions}"),
        _check("no_frame_twice_in_a_pass", repeats),
        _check("file_order_is_time_order", out_of_time),
        _check("durations", durations),
        _check("rubric_rule_12", [f"{rule_breaks} record(s) break rubric rule 12; `make check-label-rules` names them"] if rule_breaks else []),
    ]

    blocks = [manifest_of.get(label.frame_id, "outside the registered manifests") for label in labels["primary"]]
    runs = [name for i, name in enumerate(blocks) if i == 0 or blocks[i - 1] != name]
    interleaved = len(runs) != len(set(runs))
    checks.append(
        _check(
            "manifests_not_interleaved",
            ["primary.json returns to a manifest after leaving it: a session ran on the wrong manifest between two stages"] if interleaved else [],
            "C1: each stage is one contiguous block of primary.json, so the end of a stage is a place in the file",
        )
    )

    primary_at = {label.frame_id: label.labelled_at for label in labels["primary"]}
    orphans = sum(1 for label in labels["retest"] if label.frame_id not in primary_at)
    gaps = [(label.labelled_at - primary_at[label.frame_id]).total_seconds() / 86400 for label in labels["retest"] if label.frame_id in primary_at]
    before = sum(1 for gap in gaps if gap <= 0)
    checks.append(_check("retest_has_primary", [f"{orphans} retest label(s) on frames this rater has not primary-labelled"] if orphans else []))
    checks.append(_check("retest_after_primary", [f"{before} retest label(s) are not later than the primary label on the same frame"] if before else []))
    if min_separation_days is None:
        checks.append(_skipped("retest_gap", "no --min-separation-days given"))
    else:
        short = sum(1 for gap in gaps if gap < min_separation_days)
        checks.append(
            _check(
                "retest_gap",
                [f"{short} of {len(gaps)} retest label(s) were written less than {min_separation_days:g} days after the primary label"] if short else [],
                "the gap the registration's optional retest enforces in the tool",
            )
        )
    report["counts"] = {
        "records": {name: len(records) for name, records in labels.items()},
        "primary_blocks": [{"manifest": name, "records": sum(1 for b in blocks if b == name)} for name in dict.fromkeys(runs)],
        "retest_pairs": len(gaps),
        "retest_gap_days_median": round(statistics.median(gaps), 4) if gaps else None,
        "retest_gap_days_min": round(min(gaps), 4) if gaps else None,
    }
    return _finish(report, checks)


# --- where the study stands --------------------------------------------------------------------


def status(root: Path) -> dict[str, Any]:
    membership = root / "data" / "membership"
    frames = {stem: {f.frame_id for f in cli_mod._load_frame_manifest(manifest_path(root, stem))} for stem in REGISTERED}
    label_root = root / "data" / "labels"
    raters: dict[str, Any] = {}
    for store in sorted(p for p in label_root.iterdir() if p.is_dir()) if label_root.is_dir() else []:
        locks = _locks_naming(root, store.name)
        entry: dict[str, Any] = {"audit_log": (store / AUDIT_LOG_NAME).is_file(), "passes": {}}
        for pass_ in PASSES:
            path = store / f"{pass_}.json"
            if not path.is_file():
                continue
            ids = [r.get("frame_id") for r in _raw_records(path)]
            name = f"data/labels/{store.name}/{pass_}.json"
            entry["passes"][pass_] = {
                "records": len(ids),
                "on": {stem: sum(1 for i in ids if i in frames[stem]) for stem in REGISTERED},
                "sealed_in": [lock for lock, names in locks.items() if name in names],
            }
        raters[store.name] = entry
    out = {
        "raters": raters,
        "adjudication_manifests_on_disk": sorted(p.stem for p in membership.glob(f"{ADJUDICATION_PREFIX}*.json")),
        "C1_reaches": sorted(
            name for name, entry in raters.items() if entry["passes"].get("primary", {}).get("sealed_in") and name != ADJUDICATION_RATER
        ),
        "C2_reached": ADJUDICATION_RATER in raters,
    }
    _assert_answer_free(out, "the status")
    return out


# --- entry point -------------------------------------------------------------------------------


def _emit(record: dict[str, Any], out: Path | None, root: Path) -> None:
    for check in record.get("checks", []):
        print(f"{check['status']:>14}  {check['check']}" + "".join(f"\n{'':16}{p}" for p in check["problems"]))
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render(record))
        print(f"wrote {out}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=_ROOT, help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="which rater's pass file is sealed, what is labelled on which manifest")
    p = sub.add_parser("packet", help="record the store and the inputs before a stage; write the session sheet")
    p.add_argument("--rater", required=True)
    p.add_argument("--pass", dest="pass_", default="primary", choices=PASSES)
    p.add_argument("--manifest", required=True, help="manifest stem under data/membership/, e.g. V2-EXTRA-117 or V2-ADJUDICATE-153")
    p.add_argument("--out", type=Path, required=True, help="a directory, not under data/labels/, that does not hold a packet yet")
    i = sub.add_parser("import-check", help="hold the stage's store to the packet issued before it")
    i.add_argument("--packet", type=Path, required=True)
    i.add_argument("--require-complete", action="store_true", help="also fail unless every frame of the manifest is labelled")
    i.add_argument("--out", type=Path, default=None, help="write the report as JSON; not under data/labels/")
    c = sub.add_parser("consistency", help="one rater's own files against each other; compares no answers")
    c.add_argument("--rater", required=True)
    c.add_argument("--min-separation-days", type=float, default=None)
    c.add_argument("--out", type=Path, default=None, help="write the report as JSON; not under data/labels/")
    args = parser.parse_args(argv)
    root: Path = args.root

    out: Path | None = getattr(args, "out", None)
    if out is not None and _under_label_store(root, out):
        print(f"r2-conflicts: --out {out} is under data/labels/: only the labelling CLI and the audit export write there", file=sys.stderr)
        return 2

    if args.command == "status":
        print(render(status(root)), end="")
        return 0
    if args.command == "packet":
        assert out is not None
        if (out / PACKET_NAME).exists():
            print(f"r2-conflicts: {out / PACKET_NAME} exists; a packet is issued once per stage. Pick a new directory.", file=sys.stderr)
            return 2
        try:
            packet = build_packet(root, args.rater, args.pass_, args.manifest)
        except (PacketError, AuditLogError, ValueError) as exc:
            print(f"r2-conflicts: no packet: {exc}", file=sys.stderr)
            return 2
        out.mkdir(parents=True, exist_ok=True)
        (out / PACKET_NAME).write_text(render(packet))
        (out / SHEET_NAME).write_text(render_sheet(packet, seeded_order(root, args.rater, args.pass_, args.manifest)))
        print(f"wrote {out / PACKET_NAME} ({packet['packet_sha256']}) and {out / SHEET_NAME}")
        for name in ("C1", "C2"):
            print(f"  {name}: {'applies' if packet['conflicts'][name]['applies'] else 'does not apply'}: {packet['conflicts'][name]['reading']}")
        return 0
    if args.command == "import-check":
        try:
            packet = json.loads(args.packet.read_text())
        except (OSError, ValueError) as exc:
            print(f"r2-conflicts: {args.packet}: {exc}", file=sys.stderr)
            return 2
        report = import_check(root, packet, require_complete=args.require_complete)
    else:
        report = consistency(root, args.rater, args.min_separation_days)
    _emit(report, out, root)
    if report.get("C1_reseal", {}).get("applies"):
        r = report["C1_reseal"]
        print(f"C1: {r['file']} grew from {r['records_sealed']} to {r['records_now']} records; sealed {r['sha256_sealed']}, now {r['sha256_now']}. No lock line was written.")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
