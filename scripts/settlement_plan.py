#!/usr/bin/env python3
"""Record a wave's status corrections in the evidence archive from a file, all of them or none.

    python3 scripts/settlement_plan.py --plan scripts/settlement_plans/wave-<n>.json   # offline
    make evidence-archive-settle WAVE=<n>

A plan of settlements (the wave-9 closing lane; the integration that merges it writes the entry
of `docs/DECISIONS.md`). The eighth integration report said the run of its final head "was not
awaited" and that a full `make validate` was not run on it. The verifier settled both the same
day, and the pairings were again commands somebody had to remember, typed after the reports were
archived. `scripts/settlement_plan.py` takes them from a file written when the reports are read
(`scripts/settlement_plans/wave-<n>.json`): each item names a report by its role in the wave,
quotes it, and names the evidence as a run id or as the wave's other report with a quotation.
It resolves the roles to the archived objects, holds the whole plan to rules 7 and 8 before it
writes anything, records all of it or none, skips a pairing already recorded, and re-renders the
index. A plan is typed, so it is held to nothing until it is applied: a quotation that is not in
the report is refused then, and nothing in a plan reaches the index except through that gate. A
settlement keeps the commit and the time it was recorded at, not the time of the evidence: a
correction made a wave late says so in the index.

It is a file of its own, beside `scripts/evidence_archive.py`, whose rules it calls and does
not restate: every pairing it writes passes `settlement_errors` first and is checked again by
`make check-evidence-archive`. A pairing somebody already recorded by hand with
`evidence_archive.py settle` (same report, same quotation, same evidence) is skipped.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import evidence_archive as ea  # noqa: E402

PLAN_SCHEMA = "vernier.evidence_archive.settlement_plan.v1"
_PLAN_ITEM_FIELDS = {"report", "quote", "by", "by_quote", "log_line", "job"}


def settle_plan(root: Path, plan: dict[str, Any], *, now: str | None = None) -> tuple[list[str], list[str]]:
    """Record every pairing of `plan` that is not yet recorded, or none. Offline. Returns (recorded, already recorded).

    An item names its report by role (`integration-report`, `independent-verifier-report`) within
    the plan's wave, and its evidence as a run id or as the other role with `by_quote`."""
    why_not = ea.history_available(root)
    if why_not:
        raise SystemExit(f"evidence-archive: cannot record here: {why_not}")
    if plan.get("schema") != PLAN_SCHEMA or not isinstance(plan.get("wave"), int) or not isinstance(plan.get("settlements"), list):
        raise SystemExit(f"evidence-archive: a plan is {{schema: {PLAN_SCHEMA}, wave: <n>, settlements: [...]}}")
    wave = plan["wave"]
    manifest = ea.load_manifest(root)
    reports = {e["role"]: e for e in manifest["objects"] if e["kind"] == ea.REPORT and e.get("wave") == wave}
    recorded = {"at_commit": ea._git(root, "rev-parse", "HEAD").stdout.decode().strip(), "utc": now or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}
    have = {ea._settlement_key(s) for s in manifest.get("settlements") or []}
    new: list[dict[str, Any]] = []
    problems: list[str] = []
    skipped: list[str] = []
    for index, item in enumerate(plan["settlements"], start=1):
        where = f"plan item {index}"
        if not isinstance(item, dict) or set(item) - _PLAN_ITEM_FIELDS:
            problems.append(f"{where}: its fields are {', '.join(sorted(_PLAN_ITEM_FIELDS))}; it has no free text")
            continue
        report = reports.get(str(item.get("report")))
        if report is None:
            problems.append(f"{where}: wave {wave} has no archived {item.get('report')!r}: archive the wave first (`close-wave`)")
            continue
        settlement: dict[str, Any] = {"report": report["object"], "quote": item.get("quote")}
        by = str(item.get("by"))
        if by in ea.ROLES:
            evidence = reports.get(by)
            settlement |= {"kind": ea.SETTLED_BY_REPORT, "by_quote": item.get("by_quote")}
        else:
            evidence = next((e for e in manifest["objects"] if e["kind"] == ea.RUN and e["title"] == f"run {by}"), None)
            settlement["kind"] = ea.SETTLED_BY_RUN
            if item.get("log_line") is not None:
                settlement |= {"kind": ea.SETTLED_BY_LOG_LINE, "job": item.get("job"), "log_line": item["log_line"]}
        if evidence is None:
            problems.append(f"{where}: its evidence, {by!r}, is not in the archive: a run needs an observation, a role needs wave {wave}'s report")
            continue
        settlement |= {"by": evidence["object"], "recorded": recorded}
        if ea._settlement_key(settlement) in have:
            skipped.append(f"{where}: already recorded")
            continue
        have.add(ea._settlement_key(settlement))
        new.append(settlement)
    trial = {**manifest, "settlements": [*(manifest.get("settlements") or []), *new]}
    problems += ea.settlement_errors(root, trial)
    if problems:
        raise SystemExit("evidence-archive: nothing recorded, the plan does not hold:\n  " + "\n  ".join(problems))
    if new:
        ea._write_manifest(root, trial)
    return [f"recorded ({s['kind']}) {s['quote']!r} by {s['by'].rsplit('/', 1)[-1][:12]}" for s in new], skipped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--plan", type=Path, required=True, help="scripts/settlement_plans/wave-<n>.json")
    args = parser.parse_args(argv)
    done, skipped = settle_plan(args.root.resolve(), json.loads(args.plan.read_text()))
    for line in [*done, *skipped]:
        print(f"evidence-archive: {line}")
    print(f"evidence-archive: {len(done)} recorded, {len(skipped)} already there; the index is rewritten. Commit docs/archive/ and run `make check-evidence-archive`.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
