"""Registered-boundary gate: a post-hoc diagnostic cannot change a registered verdict unseen.

`docs/PRE-REGISTRATION.md` fixes the hypotheses; each has one record a registered run wrote
(`data/rung1_distillation.json` for H6, `data/h2_design_effect.S10k-{U,S}.json` for H2). Since
then the repository has gained post-hoc and exploratory artifacts that recompute the same
quantities on other inputs or by other methods, and some of them carry the same field names as
the records. Nothing held the two apart except each script's own care. This gate does
(`docs/DECISIONS.md` D121). It checks, from committed files only:

1. **Lock.** Every registered record, and the evidence it was computed from, matches
   `docs/REGISTERED-RECORDS.sha256`. `--write` only adds a missing line; it never replaces a
   digest. `--base REF` also fails if any commit since REF changed a locked file or removed a
   lock line. A changed verdict is therefore the record, a hand-edited lock line and (AGENTS.md
   rule 1) a decision entry, in one diff.
2. **Classification.** Every tracked file under `data/` outside the frozen directories is
   listed below as a registered record, registered evidence, post hoc, mixed or supporting. A
   new artifact fails the gate until someone says which it is.
3. **Self-labelling.** A post-hoc artifact says so in a field of its own; a file that cannot
   (`LOOKALIKES`) is pinned by digest and may be named by its one reader only.
4. **Verdict fields.** A verdict-shaped key (`holds`, `floor_reached`, `h2_holds`) outside a
   registered record is either a declared copy of the registered verdict, which must equal
   it, or a declared post-hoc alternative. An alternative that disagrees with the registered
   value has to be acknowledged here with the decision that reports it; an acknowledgement
   that no longer applies is also a finding.
5. **Read graph.** The scripts that produce or render a registered verdict name no post-hoc
   artifact. `scripts/export_paper_tables.py` reads both kinds by design and is held by the
   interference test in `tests/test_registered_boundaries.py`, not by this rule.
6. **Downstream.** The card's H2 and H6 claims cite the registered records and no claim cites
   a post-hoc file; the Space's H2 block equals the records; the digest pinned in
   `scripts/h6_all_labels_posthoc.py` equals the lock; the probe digest recorded with the
   committed predictions equals the committed probe.

The findings and everything read are written to `docs/REGISTERED-BOUNDARIES.json`, rendered
as `docs/REGISTERED-BOUNDARIES.md`; without `--write` both must equal a fresh run.

What this cannot see: a script that computes a verdict under a key not listed in
`VERDICT_KEYS`; prose that misreports a verdict (the prose gates own that); H1, H1b and H3,
whose records are locked by digest but carry no boolean verdict field to compare.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
LOCK = "docs/REGISTERED-RECORDS.sha256"
REPORT_JSON = "docs/REGISTERED-BOUNDARIES.json"
REPORT_MD = "docs/REGISTERED-BOUNDARIES.md"
DECISION = "D121"

# Sealed inputs, held by scripts/check_frozen.py; not classified again here.
FROZEN_DATA_GLOBS: tuple[str, ...] = ("data/membership/*", "data/labels/*", "data/gold_judged/*")
VERDICT_KEYS: frozenset[str] = frozenset({"holds", "floor_reached", "h2_holds"})


@dataclass(frozen=True)
class Registered:
    hypothesis: str
    records: tuple[str, ...]
    runner: str
    evidence: tuple[str, ...] = ()
    verdict_fields: tuple[str, ...] = ()
    """Top-level fields of the record that state the verdict and the rule it was read against."""


@dataclass(frozen=True)
class Derived:
    """A file under `data/` that is not a registered record or its evidence."""

    path: str
    kind: str  # "post_hoc" | "mixed" | "supporting"
    decision: str
    generator: str
    label: tuple[str, Any] | None = None
    """Top-level key and the value it must hold, for a post-hoc artifact."""
    copies: tuple[tuple[str, str], ...] = ()
    """(dotted path, hypothesis): a copy of the registered verdict; must equal it."""
    alternatives: tuple[tuple[str, str], ...] = ()
    """(dotted path, hypothesis): the same rule recomputed post hoc on other inputs."""
    registered_sections: tuple[tuple[str, str], ...] = ()
    """(dotted path, hypothesis), mixed files only: where a registered verdict lives."""
    labelled_sections: tuple[tuple[str, str, Any], ...] = ()
    """(dotted path, key, value), mixed files only: a post-hoc section that must say so."""
    note: str = ""


REGISTERED: tuple[Registered, ...] = (
    Registered("H1, H1b", ("data/e2_full_n10000.json",), "scripts/e2_replication.py"),
    Registered("H3", ("data/e5_full_n2000.json",), "scripts/e5_prompt_sweep.py"),
    Registered(
        "H2",
        ("data/h2_design_effect.S10k-U.json", "data/h2_design_effect.S10k-S.json"),
        "scripts/h2_design_effect.py",
        evidence=(
            "data/h2_design_effect.S10k-U.S10k-U.responses.jsonl",
            "data/h2_design_effect.S10k-S.S10k-S.responses.jsonl",
        ),
        verdict_fields=("h2_holds", "h2_threshold", "cluster_by", "B", "seed", "prompt_variant"),
    ),
    Registered(
        "H6",
        ("data/rung1_distillation.json",),
        "scripts/distill_rung1.py",
        evidence=("data/rung1_probe.joblib",),
        verdict_fields=(
            "holds", "floor_reached", "target_floor", "target_coverage", "n_calibration_gold", "n_eval_gold",
        ),
    ),
)

DERIVED: tuple[Derived, ...] = (
    Derived("data/cluster_posthoc.json", "post_hoc", "D091", "scripts/cluster_posthoc.py", ("status", "post_hoc")),
    Derived("data/net_overcall_posthoc.json", "post_hoc", "D103", "scripts/net_overcall_posthoc.py", ("status", "post_hoc")),
    Derived("data/ppi_coverage_posthoc.json", "post_hoc", "D113", "scripts/ppi_coverage_posthoc.py", ("status", "post_hoc")),
    Derived(
        "data/ppi_coverage_profile_posthoc.json", "post_hoc", "D133", "scripts/ppi_coverage_profile_posthoc.py",
        ("status", "post_hoc"),
    ),
    Derived("data/margin_exploratory.json", "post_hoc", "D079", "scripts/margin_analysis.py", ("estimand", "exploratory")),
    Derived(
        "data/uncertainty_sensitivity.json", "post_hoc", "D108", "scripts/uncertainty_sensitivity.py",
        ("status", "post_hoc_exploratory"),
        copies=(("abstention_calibration.probe_abstention.registered_result", "H6"),),
    ),
    Derived(
        "data/h6_negative_diagnostics.json", "post_hoc", "D104", "scripts/h6_negative_diagnostics.py",
        ("estimand", "exploratory"),
        copies=(("h6_verdict_unchanged", "H6"),),
    ),
    Derived(
        "data/h6_all_labels_posthoc.json", "post_hoc", "D114", "scripts/h6_all_labels_posthoc.py",
        ("estimand", "post_hoc_diagnostic"),
        copies=(("registered_record", "H6"),),
        alternatives=(
            ("all_labels_run", "H6"),
            ("first_batch_calibration_added_batch_evaluation", "H6"),
        ),
    ),
    Derived(
        "data/wave4_analysis.json", "mixed", "D059", "scripts/wave4_analysis.py",
        registered_sections=(("H4", "H4"), ("H5", "H5")),
        labelled_sections=(("vendor_agreement_and_h5", "status", "post_hoc"),),
        alternatives=(("vendor_agreement_and_h5.H5", "H5"),),
        note="H4, H5, the intra-rater gate, PPI prevalence and H7 are registered analyses; "
        "`vendor_agreement_and_h5` and `h6_a8_baseline` were added post hoc (D099).",
    ),
    Derived("data/h6_all_labels_refit_check.json", "post_hoc", "D114", "scripts/distill_rung1.py",
            note="see LOOKALIKES"),
    Derived("data/h6_all_labels_predictions.json", "supporting", "D114", "scripts/h6_all_labels_posthoc.py",
            note="per-frame predictions of the committed probe; input to the D114 diagnostic"),
    Derived("data/h6_a8_predictions.json", "supporting", "D099", "scripts/h6_a8_audit.py",
            note="per-frame predictions of the committed probe; input to the D099 and D104 checks"),
    Derived("data/dinov2_features_frozen.json", "supporting", "D127", "scripts/check_dinov2_reextraction.py",
            note="DINOv2 features of the frames the two prediction files above cover, pinned by digest in "
                 "scripts/distill_rung1.py; holds no label and no verdict"),
    Derived("data/e2_100k_eval.json", "supporting", "D066", "scripts/e2_replication.py",
            note="additional check, not pre-registered; the card says so in the claim"),
    Derived("data/judge_test_retest.json", "supporting", "D059", "scripts/judge_test_retest.py"),
    Derived("data/eval_baseline_comparison.json", "supporting", "D016", "scripts/compare_eval_baseline_parquets.py"),
    Derived("data/coverage_accounting.json", "supporting", "D107", "scripts/coverage_accounting.py"),
    Derived("data/coverage_upstream_probe.json", "supporting", "D107", "scripts/probe_upstream_releases.py"),
    Derived("data/rung1_stored_labels.json", "supporting", "D047", "scripts/generate_rung1_labels.py",
            note="the vendor's stored labels: the probe's training target, an input to H6"),
    Derived("data/space_thumbnails.json", "supporting", "D073", "scripts/export_space_thumbnails.py"),
)

# A post-hoc file with the registered record's own schema and no field that says what it is:
# the verbatim output of scripts/distill_rung1.py on all 153 labels (D114). Labelling it would
# stop it being that output, so it is pinned by digest and may be named by these files only.
LOOKALIKES: dict[str, tuple[str, ...]] = {
    "data/h6_all_labels_refit_check.json": (
        "scripts/h6_all_labels_posthoc.py",
        "scripts/check_registered_boundaries.py",
    ),
}

# A post-hoc alternative whose verdict-shaped field disagrees with the registered record.
# (file, dotted path to the field) -> the decision entry that reports the disagreement.
ACKNOWLEDGED_DIVERGENCES: dict[tuple[str, str], str] = {
    ("data/h6_all_labels_posthoc.json", "all_labels_run.floor_reached"): "D114",
    ("data/h6_all_labels_posthoc.json", "first_batch_calibration_added_batch_evaluation.floor_reached"): "D114",
}

# Scripts and packages on the path from a registered run to where its verdict is shown.
VERDICT_PATH_SOURCES: tuple[str, ...] = (
    "scripts/distill_rung1.py",
    "scripts/h2_design_effect.py",
    "scripts/e2_replication.py",
    "scripts/e5_prompt_sweep.py",
    "scripts/emit_card.py",
    "scripts/export_space_data.py",
    "scripts/export_hf_model.py",
    "src/vernier/*.py",  # fnmatch: `*` crosses `/`, so this is the whole package
)
_SOURCE_GLOBS: tuple[str, ...] = ("scripts/*.py", "scripts/*.sh", "src/vernier/*.py", "cloud/*.py", "Makefile")

CARD = "MEASUREMENT_CARD.json"
SPACE_STATS = "space/public/data/stats.json"
H6_POSTHOC_SCRIPT = "scripts/h6_all_labels_posthoc.py"
PROBE = "data/rung1_probe.joblib"
PROBE_DIGEST_HOLDERS: tuple[str, ...] = ("data/h6_a8_predictions.json", "data/h6_all_labels_predictions.json")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def locked_paths() -> list[str]:
    paths = [p for reg in REGISTERED for p in (*reg.records, *reg.evidence)]
    return sorted([*paths, *LOOKALIKES])


def read_lock(path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    for number, line in enumerate(path.read_text().splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        digest, sep, name = line.partition("  ")
        if not sep or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError(f"{path.name}:{number}: not a `<sha256>  <path>` line")
        if name in entries:
            raise ValueError(f"{path.name}:{number}: {name} is listed twice")
        entries[name] = digest
    return entries


def _git_lines(root: Path, *args: str) -> list[str]:
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return [line for line in proc.stdout.split("\0" if "-z" in args else "\n") if line]


def tracked_files(root: Path) -> list[str]:
    return sorted(_git_lines(root, "ls-files", "-z"))


def _is_frozen_data(path: str) -> bool:
    return any(fnmatch.fnmatchcase(path, glob) for glob in FROZEN_DATA_GLOBS)


def _load(root: Path, rel: str) -> Any:
    return json.loads((root / rel).read_text())


def _at(obj: Any, dotted: str) -> Any:
    for part in dotted.split("."):
        if not isinstance(obj, dict) or part not in obj:
            raise KeyError(dotted)
        obj = obj[part]
    return obj


def _verdict_key_paths(obj: Any, prefix: str = "") -> list[str]:
    """Dotted paths of every verdict-shaped key, at any depth, lists included."""
    found: list[str] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            path = f"{prefix}.{key}" if prefix else key
            if key in VERDICT_KEYS:
                found.append(path)
            found.extend(_verdict_key_paths(value, path))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            found.extend(_verdict_key_paths(value, f"{prefix}[{index}]"))
    return found


def registered_verdicts(root: Path, findings: list[str]) -> dict[str, dict[str, Any]]:
    """Per hypothesis, the verdict fields as the registered records state them.

    H2 has one record per arm. The hypothesis is one claim over both, so a field the arms
    disagree on is a finding and `h2_holds` is true only if it is true on every arm.
    """
    verdicts: dict[str, dict[str, Any]] = {}
    for reg in REGISTERED:
        if not reg.verdict_fields:
            continue
        records = []
        for rel in reg.records:
            if (root / rel).is_file():
                records.append((rel, _load(root, rel)))
        if len(records) != len(reg.records):
            continue  # the lock check reports the missing file
        fields: dict[str, Any] = {}
        for name in reg.verdict_fields:
            values = []
            for rel, record in records:
                if name not in record:
                    findings.append(f"{rel}: registered record has no `{name}` field")
                else:
                    values.append(record[name])
            if len(values) != len(records):
                continue
            if name in VERDICT_KEYS:
                if not all(isinstance(v, bool) for v in values):
                    findings.append(f"{reg.hypothesis}: `{name}` is not a boolean in every record")
                    continue
                if len(set(values)) > 1:
                    findings.append(f"{reg.hypothesis}: the records disagree on `{name}`: {values}")
                fields[name] = all(values)
            elif any(v != values[0] for v in values):
                findings.append(f"{reg.hypothesis}: the records disagree on `{name}`: {values}")
            else:
                fields[name] = values[0]
        verdicts[reg.hypothesis] = fields
    for derived in DERIVED:
        if not (root / derived.path).is_file():
            continue
        for dotted, hypothesis in derived.registered_sections:
            try:
                section = _at(_load(root, derived.path), dotted)
            except KeyError:
                findings.append(f"{derived.path}: registered section `{dotted}` is missing")
                continue
            verdicts[hypothesis] = {k: v for k, v in section.items() if k in VERDICT_KEYS}
    return verdicts


def check_lock(root: Path) -> tuple[list[str], dict[str, str]]:
    lock_path = root / LOCK
    if not lock_path.is_file():
        return [f"{LOCK} is missing: no registered record is locked without it"], {}
    try:
        lock = read_lock(lock_path)
    except ValueError as exc:
        return [str(exc)], {}
    findings = []
    wanted = set(locked_paths())
    for name in sorted(wanted):
        path = root / name
        if name not in lock:
            findings.append(f"{name}: registered, but has no line in {LOCK}")
        elif not path.is_file():
            findings.append(f"{name}: locked, but the file is gone")
        elif (actual := sha256(path)) != lock[name]:
            findings.append(
                f"{name}: locked at {lock[name][:12]}, now {actual[:12]}. A registered record changes "
                "only with a docs/DECISIONS.md entry and a hand-edited lock line"
            )
    for name in sorted(set(lock) - wanted):
        findings.append(f"{name}: has a line in {LOCK} but is not a registered record, evidence or lookalike here")
    return findings, lock


def check_against_base(root: Path, base: str) -> list[str]:
    """No commit in base..HEAD changed a locked file that existed at base, or dropped a lock line."""
    findings = []
    at_base = set(_git_lines(root, "ls-tree", "-r", "-z", "--name-only", base))
    changed = set(_git_lines(root, "diff", "-z", "--name-only", "--no-renames", f"{base}...HEAD"))
    for name in locked_paths():
        if name in at_base and name in changed:
            findings.append(f"{name}: a registered record or its evidence, and changed between {base} and HEAD")
    if LOCK in at_base and LOCK in changed:
        proc = subprocess.run(["git", "-C", str(root), "show", f"{base}:{LOCK}"], capture_output=True, text=True, check=True)
        before = {line for line in proc.stdout.splitlines() if line.strip() and not line.startswith("#")}
        now = {line for line in (root / LOCK).read_text().splitlines() if line.strip()}
        for line in sorted(before - now):
            findings.append(f"{LOCK}: line removed or rewritten since {base}: {line[:12]}…  {line[66:]}")
    return findings


def check_classification(tracked: list[str]) -> list[str]:
    findings = []
    classified = set(locked_paths()) | {d.path for d in DERIVED}
    in_tree = {p for p in tracked if p.startswith("data/") and not _is_frozen_data(p)}
    for name in sorted(in_tree - classified):
        findings.append(
            f"{name}: tracked under data/ and not classified. Add it to REGISTERED or DERIVED in "
            "scripts/check_registered_boundaries.py: is it a registered record or post hoc?"
        )
    for name in sorted(classified - in_tree):
        findings.append(f"{name}: classified here but not tracked")
    duplicated = [d.path for d in DERIVED if d.path in {p for r in REGISTERED for p in (*r.records, *r.evidence)}]
    for name in duplicated:
        findings.append(f"{name}: listed both as registered and as derived")
    for name in sorted(LOOKALIKES):
        if name not in {d.path for d in DERIVED if d.kind == "post_hoc"}:
            findings.append(f"{name}: a lookalike must also be listed in DERIVED as post_hoc")
    return findings


def check_labels(root: Path) -> list[str]:
    findings = []
    for derived in DERIVED:
        path = root / derived.path
        if not path.is_file() or path.suffix != ".json":
            continue
        payload = _load(root, derived.path)
        if derived.kind == "post_hoc" and derived.path not in LOOKALIKES:
            if derived.label is None:
                findings.append(f"{derived.path}: post hoc, but no self-label is declared for it")
            elif not isinstance(payload, dict) or payload.get(derived.label[0]) != derived.label[1]:
                findings.append(
                    f"{derived.path}: post hoc, but its `{derived.label[0]}` field is not {derived.label[1]!r}"
                )
        for dotted, key, value in derived.labelled_sections:
            try:
                section = _at(payload, dotted)
            except KeyError:
                findings.append(f"{derived.path}: post-hoc section `{dotted}` is missing")
                continue
            if section.get(key) != value:
                findings.append(f"{derived.path}: post-hoc section `{dotted}` does not say `{key}: {value}`")
    for reg in REGISTERED:
        for rel in reg.records:
            if not (root / rel).is_file():
                continue
            record = _load(root, rel)
            for key in ("status", "estimand", "registered"):
                if isinstance(record, dict) and key in record:
                    findings.append(f"{rel}: a registered record carries the post-hoc label field `{key}`")
    return findings


def check_lookalikes(root: Path, tracked: list[str]) -> list[str]:
    """Any file shaped like a registered record is declared, and named by its readers only."""
    findings = []
    shapes: dict[str, frozenset[str]] = {}
    registered_bytes: dict[str, bytes] = {}
    for reg in REGISTERED:
        keys = frozenset(reg.verdict_fields) & VERDICT_KEYS
        if keys:
            shapes[reg.hypothesis] = keys
        for rel in reg.records:
            if (root / rel).is_file():
                registered_bytes[rel] = (root / rel).read_bytes()
    for derived in DERIVED:
        path = root / derived.path
        if not path.is_file() or path.suffix != ".json":
            continue
        payload = _load(root, derived.path)
        if not isinstance(payload, dict):
            continue
        for hypothesis, keys in shapes.items():
            if keys <= payload.keys() and derived.path not in LOOKALIKES:
                findings.append(
                    f"{derived.path}: carries {hypothesis}'s verdict fields {sorted(keys)} at top level, like "
                    "the registered record, and is not declared in LOOKALIKES"
                )
    sources = [p for p in tracked if any(fnmatch.fnmatchcase(p, g) for g in _SOURCE_GLOBS)]
    for name, readers in sorted(LOOKALIKES.items()):
        path = root / name
        if not path.is_file():
            continue
        for rel, content in registered_bytes.items():
            if path.read_bytes() == content:
                findings.append(f"{name}: byte-identical to the registered record {rel}")
        basename = Path(name).name
        for source in sources:
            if source in readers or not (root / source).is_file():
                continue
            if basename in (root / source).read_text(errors="replace"):
                findings.append(
                    f"{source}: names {basename}, a post-hoc file with the registered H6 record's schema; "
                    f"only {', '.join(readers)} may"
                )
    return findings


def check_verdict_fields(
    root: Path, verdicts: dict[str, dict[str, Any]]
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]]]:
    """Copies equal the registered verdict; alternatives are declared; divergences acknowledged."""
    findings: list[str] = []
    copies_seen: list[dict[str, Any]] = []
    alternatives_seen: list[dict[str, Any]] = []
    divergent: set[tuple[str, str]] = set()
    for derived in DERIVED:
        path = root / derived.path
        if not path.is_file() or path.suffix != ".json":
            continue
        payload = _load(root, derived.path)
        allowed: list[str] = []
        for dotted, hypothesis in derived.copies:
            allowed.append(dotted)
            try:
                copy = _at(payload, dotted)
            except KeyError:
                findings.append(f"{derived.path}: declared copy of {hypothesis}'s verdict `{dotted}` is missing")
                continue
            registered = verdicts.get(hypothesis, {})
            shared = sorted(k for k in copy if k in registered)
            if not any(k in VERDICT_KEYS for k in shared):
                findings.append(f"{derived.path}: `{dotted}` copies no verdict field of {hypothesis}")
            for key in shared:
                if copy[key] != registered[key]:
                    findings.append(
                        f"{derived.path}: `{dotted}.{key}` is {copy[key]!r}; the registered {hypothesis} "
                        f"record says {registered[key]!r}"
                    )
            copies_seen.append({"file": derived.path, "path": dotted, "hypothesis": hypothesis, "fields": shared})
        for dotted, hypothesis in derived.alternatives:
            allowed.append(dotted)
            try:
                alternative = _at(payload, dotted)
            except KeyError:
                findings.append(f"{derived.path}: declared alternative `{dotted}` is missing")
                continue
            registered = verdicts.get(hypothesis, {})
            for key in sorted(k for k in alternative if k in VERDICT_KEYS):
                differs = key in registered and alternative[key] != registered[key]
                field = f"{dotted}.{key}"
                acknowledged = ACKNOWLEDGED_DIVERGENCES.get((derived.path, field))
                if differs:
                    divergent.add((derived.path, field))
                    if acknowledged is None:
                        findings.append(
                            f"{derived.path}: post-hoc `{field}` is {alternative[key]!r} where the registered "
                            f"{hypothesis} record says {registered[key]!r}, and no decision acknowledges it "
                            "in ACKNOWLEDGED_DIVERGENCES"
                        )
                alternatives_seen.append({
                    "file": derived.path, "field": field, "hypothesis": hypothesis, "value": alternative[key],
                    "registered_value": registered.get(key), "differs_from_registered": differs,
                    "acknowledged_by": acknowledged if differs else None,
                })
        for dotted, _hypothesis in derived.registered_sections:
            allowed.append(dotted)
        for found in _verdict_key_paths(payload):
            parent = found.rpartition(".")[0]
            if derived.path in LOOKALIKES and not parent:
                continue
            if parent not in allowed:
                findings.append(
                    f"{derived.path}: verdict-shaped field `{found}` is neither a declared copy of a "
                    "registered verdict nor a declared post-hoc alternative"
                )
    for (name, field), decision in sorted(ACKNOWLEDGED_DIVERGENCES.items()):
        if (name, field) not in divergent:
            findings.append(
                f"{name}: `{field}` is acknowledged ({decision}) as differing from the registered record, "
                "but it no longer does; remove the acknowledgement"
            )
    return findings, copies_seen, alternatives_seen


def _expand(root: Path, tracked: list[str], globs: tuple[str, ...]) -> list[str]:
    return sorted(p for p in tracked if any(fnmatch.fnmatchcase(p, g) for g in globs) and (root / p).is_file())


def check_read_graph(root: Path, tracked: list[str]) -> list[str]:
    findings = []
    post_hoc = sorted({Path(d.path).name for d in DERIVED if d.kind == "post_hoc"})
    for source in _expand(root, tracked, VERDICT_PATH_SOURCES):
        text = (root / source).read_text(errors="replace")
        for basename in post_hoc:
            if basename in text:
                findings.append(
                    f"{source}: on the path of a registered verdict, and names the post-hoc artifact {basename}"
                )
    for reg in REGISTERED:
        if not (root / reg.runner).is_file():
            findings.append(f"{reg.hypothesis}: runner {reg.runner} is gone")
    return findings


def check_downstream(root: Path, verdicts: dict[str, dict[str, Any]], lock: dict[str, str]) -> list[str]:
    findings = []
    post_hoc_paths = [d.path for d in DERIVED if d.kind == "post_hoc"]
    if (root / CARD).is_file():
        claims = _load(root, CARD)["claims"]
        for claim in claims:
            for rel in post_hoc_paths:
                if rel in claim["record_ref"]:
                    findings.append(f"{CARD}: a claim cites the post-hoc artifact {rel} as its record")
        for reg in REGISTERED:
            if not reg.verdict_fields:
                continue
            citing = [c for c in claims if all(rel in c["record_ref"] for rel in reg.records)]
            if len(citing) != 1:
                findings.append(
                    f"{CARD}: {len(citing)} claim(s) cite every registered {reg.hypothesis} record; expected one"
                )
                continue
            statement = citing[0]["statement"]
            if not statement.startswith(reg.hypothesis):
                findings.append(f"{CARD}: the claim citing the {reg.hypothesis} records does not open with it")
            holds = next((verdicts.get(reg.hypothesis, {}).get(k) for k in ("holds", "h2_holds") if k in verdicts.get(reg.hypothesis, {})), None)
            says_not = re.search(rf"{reg.hypothesis} does not hold", statement, re.I) is not None
            if holds is False and not says_not:
                findings.append(f"{CARD}: the registered {reg.hypothesis} record does not hold; the claim does not say so")
            if holds is True and says_not:
                findings.append(f"{CARD}: the registered {reg.hypothesis} record holds; the claim says it does not")
    else:
        findings.append(f"{CARD} is missing")
    if (root / SPACE_STATS).is_file():
        h2 = _load(root, SPACE_STATS).get("h2", {})
        registered = verdicts.get("H2", {})
        for stats_key, record_key in (("holds", "h2_holds"), ("threshold", "h2_threshold"), ("cluster_by", "cluster_by"), ("B", "B"), ("seed", "seed")):
            if record_key in registered and h2.get(stats_key) != registered[record_key]:
                findings.append(
                    f"{SPACE_STATS}: h2.{stats_key} is {h2.get(stats_key)!r}; the registered records say "
                    f"{registered[record_key]!r}"
                )
    else:
        findings.append(f"{SPACE_STATS} is missing")
    script = root / H6_POSTHOC_SCRIPT
    if script.is_file():
        match = re.search(r'^REGISTERED_RECORD_SHA256 = "([0-9a-f]{64})"$', script.read_text(), re.M)
        if match is None:
            findings.append(f"{H6_POSTHOC_SCRIPT}: no REGISTERED_RECORD_SHA256 pin found")
        elif lock and match.group(1) != lock.get("data/rung1_distillation.json"):
            findings.append(f"{H6_POSTHOC_SCRIPT}: its pinned digest of the registered H6 record is not the one in {LOCK}")
    if (root / PROBE).is_file():
        probe_digest = sha256(root / PROBE)
        for rel in PROBE_DIGEST_HOLDERS:
            if (root / rel).is_file() and _load(root, rel).get("probe_sha256") != probe_digest:
                findings.append(f"{rel}: its probe_sha256 is not the digest of the committed {PROBE}")
    return findings


def audit(root: Path, tracked: list[str]) -> tuple[dict[str, Any], list[str]]:
    findings: list[str] = []
    lock_findings, lock = check_lock(root)
    findings.extend(lock_findings)
    findings.extend(check_classification(tracked))
    verdicts = registered_verdicts(root, findings)
    findings.extend(check_labels(root))
    findings.extend(check_lookalikes(root, tracked))
    field_findings, copies, alternatives = check_verdict_fields(root, verdicts)
    findings.extend(field_findings)
    findings.extend(check_read_graph(root, tracked))
    findings.extend(check_downstream(root, verdicts, lock))
    payload: dict[str, Any] = {
        "decision": DECISION,
        "what": "Which committed files state a registered verdict, which are post hoc, and where the two meet. "
        "Written by scripts/check_registered_boundaries.py --write; every value is read from the files named.",
        "lock": LOCK,
        "registered": [
            {
                "hypothesis": reg.hypothesis,
                "runner": reg.runner,
                "records": [{"path": p, "sha256": lock.get(p)} for p in reg.records],
                "evidence": [{"path": p, "sha256": lock.get(p)} for p in reg.evidence],
                "verdict": verdicts.get(reg.hypothesis, {}),
            }
            for reg in REGISTERED
        ],
        "registered_sections_of_mixed_files": [
            {"file": d.path, "path": dotted, "hypothesis": hyp, "verdict": verdicts.get(hyp, {})}
            for d in DERIVED for dotted, hyp in d.registered_sections
        ],
        "derived": [
            {
                "path": d.path, "kind": d.kind, "decision": d.decision, "generator": d.generator,
                "self_label": None if d.label is None else {d.label[0]: d.label[1]},
                "lookalike_of_registered_record": d.path in LOOKALIKES,
                "sha256_locked": lock.get(d.path) if d.path in LOOKALIKES else None,
                "note": d.note or None,
            }
            for d in DERIVED
        ],
        "copies_of_registered_verdicts": copies,
        "post_hoc_alternatives": alternatives,
        "verdict_path_sources": _expand(root, tracked, VERDICT_PATH_SOURCES),
        "n_findings": len(findings),
        "findings": findings,
    }
    return payload, findings


def render_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def render_md(payload: dict[str, Any]) -> str:
    lines = [
        "# Registered and post-hoc: where the boundary is",
        "",
        f"Generated by `scripts/check_registered_boundaries.py --write` from `{REPORT_JSON}`. Do not edit.",
        f"`make check-registered-boundaries` fails if either file differs from a fresh run. Decision: `docs/DECISIONS.md` {payload['decision']}.",
        "",
        "## Registered records",
        "",
        f"Locked by digest in `{payload['lock']}`. A line there is added once and never replaced by the tool.",
        "",
        "| Hypothesis | Record | Verdict fields as the record states them | Runner |",
        "|---|---|---|---|",
    ]
    for reg in payload["registered"]:
        verdict = ", ".join(f"`{k}`: {json.dumps(v)}" for k, v in reg["verdict"].items()) or "no boolean verdict field; digest only"
        records = "<br>".join(f"`{r['path']}`" for r in reg["records"])
        lines.append(f"| {reg['hypothesis']} | {records} | {verdict} | `{reg['runner']}` |")
    for section in payload["registered_sections_of_mixed_files"]:
        verdict = ", ".join(f"`{k}`: {json.dumps(v)}" for k, v in section["verdict"].items())
        lines.append(f"| {section['hypothesis']} | `{section['file']}#{section['path']}` | {verdict} | regenerated offline by `make check-reproduction` |")
    lines += ["", "Evidence locked with them:", ""]
    for reg in payload["registered"]:
        for item in reg["evidence"]:
            lines.append(f"- {reg['hypothesis']}: `{item['path']}`")
    lines += [
        "",
        "## Everything else under `data/`",
        "",
        "| File | Kind | Says so in | Decision | Written by |",
        "|---|---|---|---|---|",
    ]
    for d in payload["derived"]:
        if d["lookalike_of_registered_record"]:
            label = "nothing: same schema as the registered H6 record; pinned by digest, one reader"
        elif d["self_label"]:
            label = ", ".join(f"`{k}: {json.dumps(v)}`" for k, v in d["self_label"].items())
        else:
            label = d["note"] or "not applicable"
        lines.append(f"| `{d['path']}` | {d['kind'].replace('_', ' ')} | {label} | {d['decision']} | `{d['generator']}` |")
    lines += ["", "## Copies of a registered verdict inside post-hoc files", "", "Each must equal the record, field by field.", ""]
    for copy in payload["copies_of_registered_verdicts"]:
        lines.append(f"- `{copy['file']}#{copy['path']}` copies {copy['hypothesis']}: {', '.join(f'`{f}`' for f in copy['fields'])}")
    lines += [
        "",
        "## Post-hoc alternatives to a registered verdict",
        "",
        "The same rule recomputed on other inputs. None of these is the verdict. One that disagrees with the record must be acknowledged by a decision entry.",
        "",
        "| Field | Hypothesis | Post-hoc value | Registered value | Differs | Acknowledged by |",
        "|---|---|---|---|---|---|",
    ]
    for alt in payload["post_hoc_alternatives"]:
        lines.append(
            f"| `{alt['file']}#{alt['field']}` | {alt['hypothesis']} | {json.dumps(alt['value'])} | "
            f"{json.dumps(alt['registered_value'])} | {'yes' if alt['differs_from_registered'] else 'no'} | "
            f"{alt['acknowledged_by'] or ''} |"
        )
    lines += ["", "## Sources on the path of a registered verdict", "", "None of these may name a post-hoc artifact.", ""]
    lines += [f"- `{source}`" for source in payload["verdict_path_sources"]]
    lines += ["", "## Findings", ""]
    lines += [f"- {finding}" for finding in payload["findings"]] or ["None."]
    return "\n".join(lines) + "\n"


def write_lock(root: Path) -> int:
    lock_path = root / LOCK
    lock = read_lock(lock_path) if lock_path.is_file() else {}
    added = 0
    for name in locked_paths():
        if name not in lock and (root / name).is_file():
            lock[name] = sha256(root / name)
            added += 1
    header = (
        "# Registered result records, the evidence they were computed from, and post-hoc files with a\n"
        "# registered record's schema, with their SHA-256. Verify: `make check-registered-boundaries` or\n"
        "# `sha256sum -c --quiet` after stripping these comment lines. Written by\n"
        "# scripts/check_registered_boundaries.py --write, which only adds lines. Editing a line means a\n"
        "# registered record changed: docs/DECISIONS.md, AGENTS.md rule 1.\n"
    )
    lock_path.write_text(header + "".join(f"{digest}  {name}\n" for name, digest in sorted(lock.items())))
    return added


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--write", action="store_true", help="add missing lock lines (never replaces one) and rewrite the report")
    parser.add_argument("--base", help="also fail if base...HEAD changed a locked file or removed a lock line")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        tracked = tracked_files(root)
        if args.write:
            added = write_lock(root)
            print(f"check-registered-boundaries: {LOCK}: {added} line(s) added, none replaced.")
        payload, findings = audit(root, tracked)
        if args.base:
            findings.extend(check_against_base(root, args.base))
    except RuntimeError as exc:
        print(f"check-registered-boundaries: REFUSING, could not run: {exc}", file=sys.stderr)
        return 2
    if args.write:
        (root / REPORT_JSON).write_text(render_json(payload))
        (root / REPORT_MD).write_text(render_md(payload))
        print(f"check-registered-boundaries: wrote {REPORT_JSON} and {REPORT_MD}.")
    else:
        for rel, fresh in ((REPORT_JSON, render_json(payload)), (REPORT_MD, render_md(payload))):
            if not (root / rel).is_file() or (root / rel).read_text() != fresh:
                findings.append(f"{rel}: differs from a fresh run; regenerate with --write and read the diff")
    if findings:
        for finding in findings:
            print(f"check-registered-boundaries: {finding}", file=sys.stderr)
        print(f"check-registered-boundaries: REFUSING, {len(findings)} finding(s).", file=sys.stderr)
        return 1
    n_post_hoc = sum(1 for d in DERIVED if d.kind == "post_hoc")
    suffix = f", and none changed since {args.base}" if args.base else ""
    print(
        f"check-registered-boundaries: {len(locked_paths())} locked files match {LOCK}{suffix}; "
        f"{n_post_hoc} post-hoc artifacts are labelled, their verdict copies equal the records, and "
        "no source on a registered verdict's path names one."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
