"""Conflict C1, measured past the freeze line: which committed artifacts stop regenerating once
the first rater's primary pass holds extension records (`docs/R2-DECISIONS.md`).

    python3 scripts/r2_c1_blast_radius.py            # run, rewrite docs/observations/r2-c1-blast-radius.json
    python3 scripts/r2_c1_blast_radius.py --check    # the committed record is well formed and holds no answer

`docs/PREREG-V2.md` has the first rater label `V2-EXTRA-117` into `data/labels/caio/primary.json`,
the file every generator of a committed result already reads. `docs/R2-RUNBOOK.md` records what
that does to the freeze gate (C1). This asks the next question: with the freeze line set aside,
does `make check-deterministic` still pass? It is a question about the generators, and it can be
answered before anyone labels anything.

**How.** The repository is cloned into a scratch directory. The deterministic-artifact gate
(`scripts/check_deterministic_artifacts.py`, the non-slow generators, as `make validate` runs it)
is run there twice: once untouched, as the baseline for this machine and interpreter, and once
after the scratch copy of the first rater's primary pass has been extended with one placeholder
record for every frame of `V2-EXTRA-117`. A generator that reproduces the committed bytes in the
first run and not in the second reads the appended records.

**What a placeholder is.** A record built by this script, not typed by anyone and not through
the labelling CLI. Its answers are a function of a hash of the frame id, its note says what it
is, and it exists only in the scratch clone, which is deleted before this script returns. It is
never written under this repository's `data/labels/`, never compared with a person's label, and
no number a generator computed from it is kept: the record holds generator names and statuses.
The first rater's 153 records are copied as bytes and are not read for their answers here.

**What this is not.** Not a prediction of any result, and not a claim about what the first
rater's real extension labels would do to a number: only *which* generators read them. The gate
restores its outputs after each generator, so each generator is run against the committed
outputs of the ones before it; a generator that would only move because an upstream artifact
moved is not found this way.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import timedelta
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

import check_deterministic_artifacts as gate_mod  # noqa: E402
import human_labels_cli as cli_mod  # noqa: E402

from vernier.labels.audit import ANSWER_FIELDS  # noqa: E402
from vernier.labels.store import _LABEL_LIST_ADAPTER  # noqa: E402
from vernier.models import HumanLabel  # noqa: E402

SCHEMA = "vernier.r2_c1_blast_radius/1"
RECORD = "docs/observations/r2-c1-blast-radius.json"
R1 = "caio"
R1_PRIMARY = f"data/labels/{R1}/primary.json"
EXTENSION = "V2-EXTRA-117"
PLACEHOLDER_NOTE = "PLACEHOLDER written by a script in a scratch directory; nobody answered; not a label"


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def placeholder_records(existing: list[HumanLabel], frame_ids: list[str], rater: str) -> list[HumanLabel]:
    """One placeholder per frame id, after the last existing record in time. The answers are a
    function of a hash of the frame id so that they vary, and satisfy rubric rule 12 (no hands,
    no manipulation). They mean nothing."""
    start = existing[-1].labelled_at if existing else cli_mod._now()
    rubric_rev = existing[-1].rubric_rev if existing else "placeholder"
    out = []
    for i, frame_id in enumerate(frame_ids, start=1):
        h = int(hashlib.sha256(frame_id.encode()).hexdigest(), 16)
        hands = h % 3
        out.append(
            HumanLabel.model_validate(
                {
                    "frame_id": frame_id,
                    "rater": rater,
                    "pass": "primary",
                    "rubric_rev": rubric_rev,
                    "hands_visible": hands,
                    "manipulation": bool(hands and (h >> 8) % 2),
                    "edge_case": [],
                    "difficulty": "easy",
                    "note": PLACEHOLDER_NOTE,
                    "labelled_at": start + timedelta(seconds=i),
                    "seconds_spent": 1,
                }
            )
        )
    return out


def grown_pass(primary_bytes: bytes, manifest: Path, rater: str, n: int | None = None) -> bytes:
    """`primary_bytes` followed by placeholders on the first `n` frames of `manifest` in this
    rater's seeded order (all of them by default), serialised as the label store serialises."""
    existing = _LABEL_LIST_ADAPTER.validate_json(primary_bytes)
    order = cli_mod._manifest_order(cli_mod._load_frame_manifest(manifest), manifest, "primary", rater)
    done = {label.frame_id for label in existing}
    pending = [frame.frame_id for frame in order if frame.frame_id not in done][:n]
    return _LABEL_LIST_ADAPTER.dump_json(existing + placeholder_records(existing, pending, rater), by_alias=True)


def _run_gate(scratch: Path) -> tuple[int, dict[str, str]]:
    env = {**os.environ, "PYTHONPATH": str(scratch / "src")}
    env.pop(gate_mod.KEEP_DRIFT_ENV, None)
    proc = subprocess.run(
        [sys.executable, "scripts/check_deterministic_artifacts.py", "--require-claimed-python"],
        cwd=scratch, env=env, capture_output=True, text=True, check=False,
    )
    selected = [g.name for g in gate_mod.GENERATORS if not g.slow]
    passed = set(re.findall(r"^deterministic-artifacts: ([\w-]+): regenerates byte for byte$", proc.stdout, flags=re.M))
    drifted = set(re.findall(r"^deterministic-artifacts: DRIFT ([\w-]+): ", proc.stderr, flags=re.M))
    statuses = {}
    for name in selected:
        statuses[name] = "reproduces" if name in passed else "does_not_reproduce" if name in drifted else "not_reported"
    return proc.returncode, statuses


def observe(scratch_parent: Path | None) -> dict[str, Any]:
    head = subprocess.run(["git", "-C", str(_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", str(_ROOT), "status", "--porcelain", "--untracked-files=no", "--", "scripts", "src", "data"], capture_output=True, text=True, check=True).stdout
    before = sha256_bytes((_ROOT / R1_PRIMARY).read_bytes())
    parent = Path(tempfile.mkdtemp(prefix="r2-c1-", dir=scratch_parent))
    scratch = parent / "clone"
    try:
        subprocess.run(["git", "clone", "--quiet", "--shared", str(_ROOT), str(scratch)], check=True)
        baseline_exit, baseline = _run_gate(scratch)
        target = scratch / R1_PRIMARY
        original = target.read_bytes()
        grown = grown_pass(original, scratch / "data" / "membership" / f"{EXTENSION}.json", R1)
        target.write_bytes(grown)
        n_before = len(json.loads(original))
        n_after = len(json.loads(grown))
        grown_exit, with_extension = _run_gate(scratch)
    finally:
        shutil.rmtree(parent, ignore_errors=True)
    names = [g.name for g in gate_mod.GENERATORS if not g.slow]
    readers = [n for n in names if baseline[n] == "reproduces" and with_extension[n] != "reproduces"]
    record: dict[str, Any] = {
        "schema": SCHEMA,
        "what_this_is": (
            "Which generators of the deterministic-artifact gate stop reproducing the committed bytes when a scratch "
            "copy of the first rater's primary pass is extended with one placeholder record per frame of V2-EXTRA-117. "
            "Nobody answered; the placeholders were built by the script and deleted with the scratch clone. Nothing "
            "here is a label or a result, and no value a generator computed from a placeholder was kept."
        ),
        "observed_at_commit": head,
        "tracked_inputs_uncommitted_at_run": bool(dirty.strip()),
        "python": platform.python_version(),
        "gate": {"script": "scripts/check_deterministic_artifacts.py", "generators_run": names, "slow_generators_not_run": [g.name for g in gate_mod.GENERATORS if g.slow]},
        "first_rater_pass": {"path": R1_PRIMARY, "records_before": n_before, "records_in_the_scratch_copy": n_after, "placeholders_appended": n_after - n_before, "manifest": EXTENSION},
        "baseline": {"gate_exit": baseline_exit, "generators": baseline},
        "with_extension_placeholders": {"gate_exit": grown_exit, "generators": with_extension},
        "generators_that_read_the_appended_records": readers,
        "generators_unaffected": [n for n in names if baseline[n] == "reproduces" and with_extension[n] == "reproduces"],
        "generators_not_reproducing_at_baseline": [n for n in names if baseline[n] != "reproduces"],
        "repository_label_store": {
            "first_rater_pass_byte_identical_before_and_after": sha256_bytes((_ROOT / R1_PRIMARY).read_bytes()) == before,
            "scratch_directory_removed": not parent.exists(),
        },
    }
    return record


def _keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value).union(*(_keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_keys(v) for v in value)) if value else set()
    return set()


def record_problems(record: dict[str, Any]) -> list[str]:
    problems = []
    if record.get("schema") != SCHEMA:
        problems.append(f"schema is not {SCHEMA}")
    leaked = _keys(record) & ANSWER_FIELDS
    if leaked:
        problems.append(f"the record carries answer field(s) {sorted(leaked)}")
    store = record.get("repository_label_store") or {}
    if not (store.get("first_rater_pass_byte_identical_before_and_after") and store.get("scratch_directory_removed")):
        problems.append("the repository's label store changed, or the scratch directory survived")
    known = {g.name for g in gate_mod.GENERATORS}
    for block in ("baseline", "with_extension_placeholders"):
        names = set(((record.get(block) or {}).get("generators") or {}))
        if not names or names - known:
            problems.append(f"{block}: generator names are not the gate's")
    base = (record.get("baseline") or {}).get("generators") or {}
    grown = (record.get("with_extension_placeholders") or {}).get("generators") or {}
    # A generator that does not reproduce in the untouched clone says nothing about the appended
    # records: the interpreter lacked something, or the tree had drifted. The first run of this
    # script was made in an environment without scipy, ten generators failed at baseline, and the
    # record it wrote named one reader where there are more. Such a record is refused.
    not_at_baseline = sorted(n for n in base if base[n] != "reproduces")
    if not_at_baseline or (record.get("baseline") or {}).get("gate_exit") != 0:
        problems.append(f"the baseline is incomplete: the untouched clone did not reproduce {not_at_baseline}; nothing is known about those generators")
    if record.get("tracked_inputs_uncommitted_at_run"):
        problems.append("tracked files under scripts/, src/ or data/ differed from the commit when the record was taken; the clone ran the commit, not the tree")
    readers = sorted(n for n in base if base[n] == "reproduces" and grown.get(n) != "reproduces")
    if sorted(record.get("generators_that_read_the_appended_records") or []) != readers:
        problems.append("generators_that_read_the_appended_records is not what the two runs give")
    return problems


def render(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--check", action="store_true", help="check the committed record; run nothing")
    parser.add_argument("--scratch-parent", type=Path, default=None, help="where the scratch clone is made (default: the system temporary directory)")
    args = parser.parse_args(argv)
    path = _ROOT / RECORD
    if args.check:
        if not path.is_file():
            print(f"r2-c1-blast-radius: {RECORD} is missing", file=sys.stderr)
            return 1
        problems = record_problems(json.loads(path.read_text()))
        for problem in problems:
            print(f"r2-c1-blast-radius: {problem}", file=sys.stderr)
        if not problems:
            print(f"r2-c1-blast-radius: {RECORD} is well formed and holds no answer field")
        return 1 if problems else 0
    if sys.version_info[:2] != gate_mod._CLAIMED_PYTHON:
        print("r2-c1-blast-radius: REFUSING, the gate claims byte identity on Python 3.11 only", file=sys.stderr)
        return 2
    record = observe(args.scratch_parent)
    for name in record["gate"]["generators_run"]:
        print(f"{record['baseline']['generators'][name]:>20} -> {record['with_extension_placeholders']['generators'][name]:<20} {name}")
    problems = record_problems(record)
    if problems:
        for problem in problems:
            print(f"r2-c1-blast-radius: {problem}", file=sys.stderr)
        print(f"r2-c1-blast-radius: {RECORD} is NOT written", file=sys.stderr)
        return 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(record))
    print(f"wrote {RECORD}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
