"""Audit the blind second-rater workflow: the frozen inputs, the blinding, and one rater's
label store against the audit log the labelling CLI wrote (`docs/R2-TOOLING.md`).

    python3 scripts/r2_audit.py                          # frozen inputs and blinding only
    python3 scripts/r2_audit.py --rater <r2>             # ...plus that rater's store and log
    python3 scripts/r2_audit.py --rater <r2> --strict --out data/labels/<r2>/audit_export.json
    python3 scripts/r2_audit.py --rater <r2> --strict --prior-export <earlier export> --out <later export>

Read-only apart from `--out`. Deterministic: no clock, no RNG, no network; the same files give
a byte-identical export.

**What this never does.** It never opens judge output (`data/gold_judged/`, the Space's
`frames.json`, the stored vendor labels), never opens a second rater's directory, and never
compares a label to anything: no agreement figure, no judge-against-human figure. The export
holds frame identities, counts, times and hashes, and no answer field -- so producing it before
adjudication does not breach the order `docs/PREREG-V2.md` fixes. `scripts/inter_rater_v2.py`
is where the registered quantities are computed; this script decides nothing about them.

**Checks.** Each is `pass`, `fail`, `warn` or `not_applicable`. Exit status is 1 on any `fail`,
and under `--strict` on any `warn` too. The one `warn` that matters is `labels_attested`:
a label on a manifest frame with no matching `label_recorded` event did not provably come
through the CLI. The first rater's labels that predate the log are in that state, and stay
reported as such rather than being back-filled.

**Limits.** The log is a hash chain, not a signature (`vernier.labels.audit`): it catches a
label file edited, imported or reordered outside the CLI, not a forger who rewrites both files.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, get_args

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

import build_v2_r2_manifests as build_mod  # noqa: E402
import human_labels_cli as cli_mod  # noqa: E402

from vernier.labels.audit import AUDIT_LOG_NAME, ANSWER_FIELDS, AuditLog, AuditLogError, chain_problems, sha256_file  # noqa: E402
from vernier.labels.rules import rule_violations  # noqa: E402
from vernier.labels.store import _LABEL_LIST_ADAPTER  # noqa: E402
from vernier.models import FrameRef, HumanLabel, PassType  # noqa: E402

EXPORT_SCHEMA = "vernier.r2_audit/1"
MANIFESTS: tuple[str, ...] = (build_mod.R2_MANIFEST, build_mod.EXTRA_MANIFEST)
PASSES: tuple[PassType, ...] = get_args(PassType)

# Source files on the labelling path. None may import `vernier.judges` or name a judge artifact.
BLIND_SOURCES: tuple[str, ...] = (
    "scripts/human_labels_cli.py",
    "src/vernier/labels/__init__.py",
    "src/vernier/labels/audit.py",
    "src/vernier/labels/rules.py",
    "src/vernier/labels/store.py",
    "src/vernier/labels/tool.py",
)
# Path fragments of committed judge output. A string literal holding one, in code on the
# labelling path, would be a read path to a judge's answer.
JUDGE_ARTIFACT_FRAGMENTS: tuple[str, ...] = ("gold_judged", "frames.json", "rung1_stored_labels", "space/public")

Check = dict[str, Any]


def _check(name: str, problems: list[str], *, warn: bool = False, detail: str = "") -> Check:
    status = "pass" if not problems else "warn" if warn else "fail"
    return {"check": name, "status": status, "detail": detail, "problems": problems}


def _skipped(name: str, why: str) -> Check:
    return {"check": name, "status": "not_applicable", "detail": why, "problems": []}


# --- frozen inputs ---------------------------------------------------------------------------


def registered_manifest_hashes(prereg_text: str) -> dict[str, str]:
    """`{manifest stem: sha256}` as `docs/PREREG-V2.md`'s frozen-inputs table records them."""
    found = re.findall(r"`data/membership/([\w-]+)\.json` \| `([0-9a-f]{64})`", prereg_text)
    return dict(found)


def frozen_input_checks(root: Path) -> list[Check]:
    membership = root / "data" / "membership"
    prereg = root / "docs" / "PREREG-V2.md"
    checks: list[Check] = []

    recorded = (root / "docs" / "PREREG-V2.md.sha256").read_text().split()[0]
    actual = sha256_file(prereg)
    checks.append(
        _check("prereg_v2_hash", [] if actual == recorded else [f"{prereg.name} is {actual}, its .sha256 records {recorded}"])
    )

    registered = registered_manifest_hashes(prereg.read_text())
    problems = []
    for stem in MANIFESTS:
        on_disk = sha256_file(membership / f"{stem}.json")
        for source, expected in (("docs/PREREG-V2.md", registered.get(stem)), ("the labelling CLI", cli_mod._REGISTERED_MANIFEST_SHA256.get(stem))):
            if on_disk is None or on_disk != expected:
                problems.append(f"{stem}.json is {on_disk}, {source} records {expected}")
    checks.append(_check("manifest_hashes", problems))

    frames: dict[str, list[FrameRef]] = {}
    problems = []
    for stem in MANIFESTS:
        path = membership / f"{stem}.json"
        try:
            build_mod.assert_blind(path.read_bytes())
            frames[stem] = cli_mod._load_frame_manifest(path)
        except (OSError, ValueError, build_mod.ManifestError) as exc:
            problems.append(f"{stem}: {exc}")
    checks.append(_check("manifests_blind", problems, detail="bare FrameRef records, no label field, no duplicate"))

    if len(frames) != len(MANIFESTS):
        checks.append(_skipped("manifests_from_frozen_pools", "a manifest did not load"))
        return checks
    pool = {
        frame.frame_id: frame for sample in build_mod.GOLD_SAMPLES for frame in build_mod._load_pool(sample, membership)
    }
    problems = [
        f"{stem}: {frame.frame_id} is not a frozen G200-* pool record"
        for stem in MANIFESTS
        for frame in frames[stem]
        if pool.get(frame.frame_id) != frame
    ]
    shared = {f.frame_id for f in frames[MANIFESTS[0]]} & {f.frame_id for f in frames[MANIFESTS[1]]}
    if shared:
        problems.append(f"the two manifests share {len(shared)} frame(s)")
    checks.append(_check("manifests_from_frozen_pools", problems[:10]))
    return checks


# --- blinding ----------------------------------------------------------------------------------


def blinding_problems(source: str, name: str) -> list[str]:
    """Imports of a judges module, and non-docstring string literals naming a judge artifact."""
    tree = ast.parse(source)
    problems: list[str] = []
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    for node in ast.walk(tree):
        modules: list[str] = []
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules = [node.module or ""] + [alias.name for alias in node.names]
        line = getattr(node, "lineno", 0)
        problems += [f"{name}:{line} imports {module}" for module in modules if "judges" in module]
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            problems += [
                f"{name}:{line} names the judge artifact {fragment!r}"
                for fragment in JUDGE_ARTIFACT_FRAGMENTS
                if fragment in node.value
            ]
    return problems


def blinding_checks(root: Path) -> list[Check]:
    problems: list[str] = []
    for name in BLIND_SOURCES:
        problems += blinding_problems((root / name).read_text(), name)
    return [_check("labelling_path_blind", problems, detail=f"{len(BLIND_SOURCES)} source files, no judges import, no judge artifact path")]


# --- one rater's store -----------------------------------------------------------------------


def _load_pass(path: Path) -> list[HumanLabel]:
    return _LABEL_LIST_ADAPTER.validate_json(path.read_bytes())


def store_checks(root: Path, rater: str, export: dict[str, Any]) -> list[Check]:
    membership = root / "data" / "membership"
    store_dir = root / "data" / "labels" / rater
    checks: list[Check] = []

    try:
        cli_mod._validate_rater_id(rater)
        rater_problems: list[str] = []
    except ValueError as exc:
        rater_problems = [str(exc)]
    checks.append(_check("rater_is_a_person", rater_problems, detail="the id is a plain name and names no model"))
    if rater_problems or not store_dir.is_dir():
        checks.append(_check("store_exists", [] if store_dir.is_dir() else [f"{store_dir} does not exist"]))
        return checks

    manifests = {stem: cli_mod._load_frame_manifest(membership / f"{stem}.json") for stem in MANIFESTS}
    manifest_of = {frame.frame_id: stem for stem, frames in manifests.items() for frame in frames}
    known = set(manifest_of)
    for sample in (*build_mod.GOLD_SAMPLES, "R100"):
        path = membership / f"{sample}.json"
        if path.is_file():
            known |= {frame.frame_id for frame in cli_mod._load_frame_manifest(path)}

    labels: dict[PassType, list[HumanLabel]] = {}
    record_problems: list[str] = []
    for pass_ in PASSES:
        path = store_dir / f"{pass_}.json"
        if not path.is_file():
            labels[pass_] = []
            continue
        try:
            labels[pass_] = _load_pass(path)
        except ValueError as exc:
            labels[pass_] = []
            record_problems.append(f"{path.name} does not parse as HumanLabel records: {str(exc).splitlines()[0]}")
            continue
        seen: set[str] = set()
        previous: datetime | None = None
        for label in labels[pass_]:
            where = f"{path.name}: {label.frame_id}"
            if label.rater != rater:
                record_problems.append(f"{where} carries rater {label.rater!r}, not {rater!r}")
            if label.pass_ != pass_:
                record_problems.append(f"{where} carries pass {label.pass_!r}")
            if label.frame_id in seen:
                record_problems.append(f"{where} is labelled more than once")
            seen.add(label.frame_id)
            if label.frame_id not in known:
                record_problems.append(f"{where} is in no manifest and no frozen pool")
            if previous is not None and label.labelled_at < previous:
                record_problems.append(f"{where} is timestamped before the record ahead of it")
            previous = label.labelled_at
            record_problems += [f"{where}: {violation}" for violation in rule_violations(label)]
    checks.append(
        _check("store_records", record_problems[:20], detail="rater, pass, uniqueness, known frame, file order by time, rubric rule 12")
    )
    primary_ids = {label.frame_id for label in labels["primary"]}
    orphans = [label.frame_id for label in labels["retest"] if label.frame_id in manifest_of and label.frame_id not in primary_ids]
    # A warn, not a fail: a retest label collected from `R100` before the manifests existed can
    # sit on a manifest frame its rater never primary-labelled. It is an exposure worth seeing
    # (the rater has met that frame before its primary pass), not a broken record.
    checks.append(
        _check(
            "retest_has_primary",
            [f"{len(orphans)} retest label(s) on manifest frames this rater has not primary-labelled"] if orphans else [],
            warn=True,
        )
    )

    # Order: within one manifest, a primary pass must be a prefix of the seeded order. A retest
    # under a separation gap is offered by eligibility, so no prefix rule applies to it.
    order_problems: list[str] = []
    progress: dict[str, Any] = {}
    for stem, frames in manifests.items():
        path = membership / f"{stem}.json"
        progress[stem] = {"frames": len(frames)}
        for pass_ in PASSES:
            labelled = [label.frame_id for label in labels[pass_] if manifest_of.get(label.frame_id) == stem]
            progress[stem][pass_] = {"labelled": len(labelled), "complete": len(labelled) == len(frames)}
            if pass_ == "primary":
                expected = [f.frame_id for f in cli_mod._manifest_order(frames, path, pass_, rater)][: len(labelled)]
                if labelled != expected:
                    order_problems.append(f"{stem} primary: the {len(labelled)} labels are not the first {len(labelled)} of the seeded order, in order")
    checks.append(_check("presentation_order", order_problems, warn=True, detail="primary labels follow the (seed, rater, pass, manifest) order"))

    files = sorted(p.name for p in store_dir.iterdir() if p.is_file())
    export["store"] = {
        "files": {name: sha256_file(store_dir / name) for name in files},
        "passes": {
            pass_: {
                "labels": len(labels[pass_]),
                "first_labelled_at": labels[pass_][0].labelled_at.isoformat() if labels[pass_] else None,
                "last_labelled_at": labels[pass_][-1].labelled_at.isoformat() if labels[pass_] else None,
                "rubric_revs": sorted({label.rubric_rev for label in labels[pass_]}),
            }
            for pass_ in PASSES
        },
        "manifests": progress,
    }
    checks += log_checks(store_dir, labels, manifest_of, export)
    return checks


def log_checks(
    store_dir: Path, labels: dict[PassType, list[HumanLabel]], manifest_of: dict[str, str], export: dict[str, Any]
) -> list[Check]:
    log = AuditLog(store_dir)
    manifest_labels = {
        pass_: [label for label in labels[pass_] if label.frame_id in manifest_of] for pass_ in PASSES
    }
    n_manifest_labels = sum(len(v) for v in manifest_labels.values())
    if not log.path.is_file():
        export["audit_log"] = None
        no_log = [f"{n_manifest_labels} label(s) on manifest frames and no {AUDIT_LOG_NAME}"] if n_manifest_labels else []
        return [
            _skipped("audit_chain", f"no {AUDIT_LOG_NAME} in the store"),
            _check("labels_attested", no_log, warn=True, detail="every manifest-frame label has a label_recorded event"),
        ]
    try:
        events = log.read()
    except AuditLogError as exc:
        export["audit_log"] = {"sha256": sha256_file(log.path), "readable": False}
        return [_check("audit_chain", [str(exc)])]

    checks = [_check("audit_chain", chain_problems(events)[:10], detail=f"{len(events)} events, hash-chained, no answer field")]

    recorded: dict[tuple[str, str], list[dict[str, Any]]] = {}
    presented: dict[tuple[str, str], int] = {}
    for event in events:
        key = (str(event.get("pass")), str(event.get("frame_id")))
        if event.get("event") == "label_recorded":
            recorded.setdefault(key, []).append(event)
        elif event.get("event") == "frame_presented":
            presented[key] = presented.get(key, 0) + 1

    unattested: list[str] = []
    mismatched: list[str] = []
    for pass_ in PASSES:
        logged_order = [str(e["frame_id"]) for e in events if e.get("event") == "label_recorded" and e.get("pass") == pass_]
        attested_order: list[str] = []
        for label in manifest_labels[pass_]:
            matches = recorded.get((pass_, label.frame_id), [])
            if not matches:
                unattested.append(f"{pass_}: {label.frame_id}")
                continue
            attested_order.append(label.frame_id)
            event = matches[0]
            if len(matches) > 1:
                mismatched.append(f"{pass_}: {label.frame_id} has {len(matches)} label_recorded events")
            if datetime.fromisoformat(str(event.get("labelled_at"))) != label.labelled_at or event.get("seconds_spent") != label.seconds_spent:
                mismatched.append(f"{pass_}: {label.frame_id} differs from its label_recorded event in time or duration")
            if presented.get((pass_, label.frame_id), 0) < 1:
                mismatched.append(f"{pass_}: {label.frame_id} was recorded with no frame_presented event")
        stored = {label.frame_id for label in labels[pass_]}
        vanished = [fid for fid in logged_order if fid not in stored]
        if vanished:
            mismatched.append(f"{pass_}: {len(vanished)} logged label(s) are no longer in the store, e.g. {vanished[0]}")
        if attested_order != [fid for fid in logged_order if fid in set(attested_order)]:
            mismatched.append(f"{pass_}: the store's order is not the order the log recorded")
        seen = [e for e in events if e.get("pass") == pass_ and "store_sha256" in e]
        current = sha256_file(store_dir / f"{pass_}.json")
        if seen and seen[-1]["store_sha256"] != current:
            mismatched.append(f"{pass_}.json is {current}, the log last saw {seen[-1]['store_sha256']}")
    checks.append(_check("labels_attested", unattested[:10], warn=True, detail=f"{len(unattested)} of {n_manifest_labels} manifest-frame labels have no label_recorded event"))
    checks.append(_check("log_matches_store", mismatched[:10], detail="times, durations, order, and the pass files' final hashes"))

    starts = [e for e in events if e.get("event") == "session_start"]
    manifest_problems = []
    for stem in MANIFESTS:
        hashes = {str(e.get("manifest_sha256")) for e in starts if e.get("manifest") == stem}
        registered = cli_mod._REGISTERED_MANIFEST_SHA256[stem]
        if hashes - {registered}:
            manifest_problems.append(f"{stem}: a session ran on bytes other than the registered manifest")
    checks.append(_check("sessions_used_registered_manifests", manifest_problems))

    labelled_keys = {(pass_, label.frame_id) for pass_ in PASSES for label in labels[pass_]}
    export["audit_log"] = {
        "sha256": sha256_file(log.path),
        "readable": True,
        "events": len(events),
        "head": events[-1].get("hash") if events else None,
        "sessions": [
            {k: e.get(k) for k in ("at", "pass", "manifest", "manifest_sha256", "n_done", "n_pending", "cli_sha256", "rubric_rev", "min_separation_days", "stop_after")}
            for e in starts
        ],
        "session_ends": [
            {k: e.get(k) for k in ("at", "pass", "manifest", "reason", "n_labelled")} for e in events if e.get("event") == "session_end"
        ],
        "store_drift_accepted": [{k: e.get(k) for k in ("at", "pass", "detail")} for e in events if e.get("event") == "store_drift_accepted"],
        "presented_more_than_once": sorted(f"{p}:{fid}" for (p, fid), n in presented.items() if n > 1),
        "presented_never_labelled": sorted(f"{p}:{fid}" for (p, fid) in presented if (p, fid) not in labelled_keys),
    }
    return checks


# --- entry point -------------------------------------------------------------------------------


def _answer_keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return (set(value) & ANSWER_FIELDS).union(*(_answer_keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_answer_keys(v) for v in value)) if value else set()
    return set()


def audit(root: Path = _ROOT, rater: str | None = None) -> dict[str, Any]:
    """The whole audit as one JSON-ready record. Holds no answer field."""
    export: dict[str, Any] = {"schema": EXPORT_SCHEMA, "rater": rater}
    checks = frozen_input_checks(root) + blinding_checks(root)
    if rater is not None:
        checks += store_checks(root, rater, export)
    export["checks"] = checks
    export["summary"] = {
        status: sum(1 for c in checks if c["status"] == status) for status in ("pass", "fail", "warn", "not_applicable")
    }
    leaked = _answer_keys(export)
    if leaked:
        raise RuntimeError(f"the audit export would carry answer field(s) {sorted(leaked)}")
    return export


def prior_export_check(root: Path, rater: str, prior: dict[str, Any]) -> Check:
    """The log an earlier export described is still the first part of this one.

    A pass file is sealed when it is committed; the audit log keeps growing (a retest pass, the
    extension manifest), so it cannot be sealed by a file hash. An export taken at the end of a
    stage records how many events the log held and the hash of the last one. Because each event
    carries the hash of the one before it, finding that hash at that position now means every
    earlier event is the one the export saw.
    """
    name = "log_extends_prior_export"
    log = (prior.get("audit_log") or {}) if isinstance(prior, dict) else {}
    n, head = log.get("events"), log.get("head")
    if prior.get("schema") != EXPORT_SCHEMA or prior.get("rater") != rater or not isinstance(n, int) or not head:
        return _check(name, [f"the prior export is not a {EXPORT_SCHEMA} export of {rater!r} with a readable audit log"])
    try:
        events = AuditLog(root / "data" / "labels" / rater).read()
    except AuditLogError as exc:
        return _check(name, [str(exc)])
    problems: list[str] = []
    if len(events) < n:
        problems.append(f"the log holds {len(events)} events, the prior export saw {n}")
    elif events[n - 1].get("hash") != head:
        problems.append(f"event {n - 1} is not the event the prior export recorded as the head of the log")
    return _check(name, problems, detail=f"the first {n} events are the ones the prior export saw")


def render(export: dict[str, Any]) -> str:
    return json.dumps(export, indent=2, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rater", default=None, help="audit data/labels/<rater>/ as well as the frozen inputs")
    parser.add_argument("--strict", action="store_true", help="exit 1 on a warn as well as on a fail")
    parser.add_argument("--out", type=Path, default=None, metavar="PATH", help="write the audit export as JSON")
    parser.add_argument(
        "--prior-export",
        type=Path,
        default=None,
        metavar="PATH",
        help="an earlier --out export of the same rater: also check the audit log still begins with the events it saw",
    )
    args = parser.parse_args(argv)
    if args.prior_export is not None and args.rater is None:
        parser.error("--prior-export needs --rater")

    export = audit(_ROOT, args.rater)
    if args.prior_export is not None:
        try:
            prior = json.loads(args.prior_export.read_text())
        except (OSError, ValueError) as exc:
            parser.error(f"--prior-export {args.prior_export}: {exc}")
        check = prior_export_check(_ROOT, args.rater, prior)
        export["checks"].append(check)
        export["summary"][check["status"]] += 1
        export["prior_export"] = {"events": (prior.get("audit_log") or {}).get("events"), "head": (prior.get("audit_log") or {}).get("head")}
    for check in export["checks"]:
        print(f"{check['status']:>14}  {check['check']}" + (f"  ({check['detail']})" if check["detail"] else ""))
        for problem in check["problems"]:
            print(f"{'':>16}- {problem}")
    if args.out is not None:
        args.out.write_text(render(export))
        print(f"wrote {args.out}")
    summary = export["summary"]
    failed = summary["fail"] + (summary["warn"] if args.strict else 0)
    print(f"r2-audit: {summary['pass']} pass, {summary['fail']} fail, {summary['warn']} warn, {summary['not_applicable']} not applicable")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
