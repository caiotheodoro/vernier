"""Coverage and noncoverage accounting, computed from the committed artifacts.

`docs/COVERAGE.md` says in prose what vernier does and does not measure. This script is the
ledger under that prose: for every Build AI release, every drawn sample and every label source
it counts what the committed records actually carry, and derives from those counts which
analyses each one can and cannot support. Nothing here is typed in by hand -- a "no" in the
output means a field is null or absent in every committed record, and the count that makes it
a "no" is printed beside it.

Scope, stated so the ledger is not read as more than it is:

- It reads **this repository's committed files only** (`data/membership/`, `data/labels/`,
  `data/gold_judged/`, the judge-response files under `data/`, `docs/upstream/PROVENANCE*.json`).
  It is offline and deterministic. It does not re-read the upstream parquets, so what an
  upstream release *ships* is evidenced here only through the records drawn from it;
  `docs/UPSTREAM-FINDINGS.md` F9/F10 remain the source for the upstream schemas themselves.
- A release with no committed record is reported as exactly that -- "no committed artifact" --
  and never as "the release lacks X". Absence of evidence in this repo is not a finding about
  the vendor.
- It reads the frozen inputs (`data/membership/G200-*.json`, the label files) and never writes
  them.

Outputs: `data/coverage_accounting.json` and `docs/COVERAGE-ACCOUNTING.md`, both regenerated
from scratch. `--check` regenerates in memory and exits nonzero if either committed file is
stale, which is what `make validate` runs (AGENTS.md rule 2).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
_OUT_JSON = "data/coverage_accounting.json"
_OUT_MD = "docs/COVERAGE-ACCOUNTING.md"
# Written by scripts/probe_upstream_releases.py (networked, dated). Read here if committed; the
# ledger never fetches anything itself.
_PROBE = "data/coverage_upstream_probe.json"

# ── declared registry ───────────────────────────────────────────────────────────────────────
# The only hand-written inputs. Everything else is counted.

# Every Build AI release the project's documents name. `provenance` is the pinned-snapshot file
# if one was ever committed; a release without one was never read by this project.
_RELEASES: tuple[dict[str, Any], ...] = (
    {
        "key": "egocentric-10k-evaluation",
        "repo": "builddotai/Egocentric-10K-Evaluation",
        "kind": "evaluation release (frames + vendor labels)",
        "provenance": "docs/upstream/PROVENANCE.json",
        "aggregate_results": ("data/e2_full_n10000.json", "data/e5_full_n2000.json"),
    },
    {
        "key": "egocentric-10k-raw",
        "repo": "builddotai/Egocentric-10K",
        "kind": "raw corpus (video shards + clip sidecars)",
        "provenance": "docs/upstream/PROVENANCE-10k-raw.json",
        "aggregate_results": (
            "data/h2_design_effect.S10k-U.json",
            "data/h2_design_effect.S10k-S.json",
        ),
    },
    {
        "key": "egocentric-100k-evaluation",
        "repo": "builddotai/Egocentric-100K-Evaluation",
        "kind": "evaluation release (frames + vendor labels)",
        "provenance": "docs/upstream/PROVENANCE-100k-eval.json",
        "aggregate_results": ("data/e2_100k_eval.json",),
    },
    {
        "key": "egocentric-100k-raw",
        "repo": "builddotai/Egocentric-100K",
        "kind": "raw corpus",
        "provenance": None,
        "aggregate_results": (),
    },
    {
        "key": "egocentric-1m",
        "repo": "builddotai/Egocentric-1M",
        "kind": "announced release (no public Hub repo found, docs/UPSTREAM-FINDINGS.md F6)",
        "provenance": None,
        "aggregate_results": (),
    },
)

# `FrameRef.corpus` is "egocentric-10k" for all three evaluation arms (a recorded judgment call
# in src/vernier/sampling/draw.py); the source dataset is carried by the `sample` name only.
_SOURCE_BY_SUFFIX: tuple[tuple[str, str], ...] = (
    ("-ego4d", "Ego4D"),
    ("-epic", "EPIC-KITCHENS-100"),
)
_DEFAULT_SOURCE = "Egocentric (Build AI)"
_UNRESOLVED_SOURCE = "unresolved"
# Sample-name prefixes whose name states the arm. A frame whose `sample` value has none of
# these (`R100` is drawn across all three gold sets) is resolved by looking its `frame_id` up
# in the manifests that do, and reported as unresolved if it is in none.
_ARM_NAMED_PREFIXES = ("E10k-", "E100k-", "G200-", "S10k-", "P2k")

# FrameRef fields that tie a frame back to where it was recorded.
_PROVENANCE_FIELDS = ("factory_id", "worker_id", "clip_id", "timestamp_s", "fps", "codec")

# An annotation kind, and the record-key pattern that would have to exist for it to be present.
# The patterns are matched against every key of every committed record family.
_ANNOTATION_KINDS: tuple[tuple[str, str, str], ...] = (
    ("hand count (per frame)", r"^(hands_visible|hand_count)$", "quality"),
    ("active manipulation (per frame)", r"^(manipulation|active_labor)$", "quality"),
    ("worker / participant id", r"^worker_id$", "diversity"),
    ("factory / site id", r"^factory_id$", "diversity"),
    ("clip id and in-clip timestamp", r"^(clip_id|timestamp_s)$", "diversity"),
    ("task / activity label", r"task(?!_confidences)|activity", "diversity"),
    ("object label", r"object|noun", "diversity"),
    ("action / verb label", r"action|verb", "diversity"),
    ("3D pose / keypoints (needed for MPJPE)", r"pose|keypoint|joint|mpjpe|skeleton", "3D pose MPJPE"),
)

_SLA_AXES = ("quality", "diversity", "3D pose MPJPE")


# ── reading ─────────────────────────────────────────────────────────────────────────────────


def _load_json(path: Path) -> Any:
    with path.open() as handle:
        return json.load(handle)


def _load_records(path: Path) -> list[dict[str, Any]]:
    """A committed record file as a list of dicts: a JSON array, or JSON lines."""
    if path.suffix == ".jsonl":
        with path.open() as handle:
            return [json.loads(line) for line in handle if line.strip()]
    data = _load_json(path)
    if not isinstance(data, list):
        raise ValueError(f"{path}: expected a JSON array of records")
    return [r for r in data if isinstance(r, dict)]


def source_dataset(sample_name: str) -> str | None:
    """The source dataset a sample name states, or None if the name does not state one."""
    if not sample_name.startswith(_ARM_NAMED_PREFIXES):
        return None
    for suffix, source in _SOURCE_BY_SUFFIX:
        if sample_name.endswith(suffix):
            return source
    return _DEFAULT_SOURCE


def source_index(membership: dict[str, list[dict[str, Any]]]) -> dict[str, str]:
    """`frame_id` -> source dataset, from every frame whose `sample` value names its arm."""
    index: dict[str, str] = {}
    for frames in membership.values():
        for r in frames:
            source = source_dataset(str(r["sample"]))
            if source is not None:
                index.setdefault(str(r["frame_id"]), source)
    return index


def _frac(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


# ── samples ─────────────────────────────────────────────────────────────────────────────────


def summarize_membership(
    name: str, frames: list[dict[str, Any]], sources: dict[str, str] | None = None
) -> dict[str, Any]:
    """What one membership manifest carries, field by field, and what follows from it."""
    n = len(frames)
    lookup = sources if sources is not None else source_index({name: frames})
    non_null = {f: sum(1 for r in frames if r.get(f) is not None) for f in _PROVENANCE_FIELDS}
    workers = {r["worker_id"] for r in frames if r.get("worker_id") is not None}
    per_worker = Counter(r["worker_id"] for r in frames if r.get("worker_id") is not None)

    def full(*fields: str) -> bool:
        return n > 0 and all(non_null[f] == n for f in fields)

    return {
        "file": f"data/membership/{name}.json",
        "n_frames": n,
        "n_distinct_frame_ids": len({r["frame_id"] for r in frames}),
        "corpus_field_values": sorted({str(r["corpus"]) for r in frames}),
        "corpus_revs": sorted({str(r["corpus_rev"]) for r in frames}),
        "source_datasets": dict(
            sorted(Counter(lookup.get(str(r["frame_id"]), _UNRESOLVED_SOURCE) for r in frames).items())
        ),
        "strata": len({str(r["stratum"]) for r in frames}),
        "provenance_non_null": non_null,
        "n_workers": len(workers),
        "n_factories": len({r["factory_id"] for r in frames if r.get("factory_id") is not None}),
        "n_clips": len({r["clip_id"] for r in frames if r.get("clip_id") is not None}),
        "max_frames_per_worker": max(per_worker.values()) if per_worker else None,
        "supports": {
            "worker_clustered_interval": full("worker_id"),
            "factory_level_structure": full("factory_id"),
            "clip_and_temporal_position": full("clip_id", "timestamp_s"),
            "trace_to_source_video": full("clip_id", "timestamp_s", "fps", "codec"),
        },
    }


# ── label sources ───────────────────────────────────────────────────────────────────────────


def _confidence_kinds(records: list[dict[str, Any]]) -> dict[str, int]:
    kinds: Counter[str] = Counter()
    for r in records:
        confidence = r.get("confidence")
        kinds[str(confidence.get("kind")) if isinstance(confidence, dict) else "absent"] += 1
    return dict(sorted(kinds.items()))


def summarize_judge_file(path: str, records: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "file": path,
        "n_records": len(records),
        "n_distinct_frame_ids": len({r["frame_id"] for r in records}),
        "judges": sorted({str(r.get("judge")) for r in records}),
        "prompt_variants": sorted({str(r.get("prompt_variant")) for r in records}),
        "status": dict(sorted(Counter(str(r.get("status")) for r in records).items())),
        "confidence_kinds": _confidence_kinds(records),
        "supports_calibration": any(
            isinstance(r.get("confidence"), dict) and r["confidence"].get("value") is not None
            for r in records
        ),
    }


def summarize_gold_cell(
    gold_ids: set[str],
    primary: dict[str, dict[str, Any]],
    retest_ids: set[str],
) -> dict[str, Any]:
    """One gold set: how much of it a human labelled, and how thin each label class is."""
    labelled = [primary[i] for i in sorted(gold_ids & set(primary))]
    hands = Counter(int(r["hands_visible"]) for r in labelled)
    manipulation = Counter(bool(r["manipulation"]) for r in labelled)
    tags = Counter(str(t) for r in labelled for t in r.get("edge_case", ()))
    n = len(labelled)
    return {
        "n_gold_drawn": len(gold_ids),
        "n_human_primary": n,
        "fraction_labelled": _frac(n, len(gold_ids)),
        "n_unlabelled": len(gold_ids) - n,
        "n_retest_pairs": len(gold_ids & set(primary) & retest_ids),
        "hands_visible": {str(k): hands.get(k, 0) for k in (0, 1, 2)},
        "manipulation": {"yes": manipulation.get(True, 0), "no": manipulation.get(False, 0)},
        "difficulty": dict(sorted(Counter(str(r["difficulty"]) for r in labelled).items())),
        "edge_case_tags": dict(sorted(tags.items())),
        "empty_classes": sorted(
            [f"hands_visible={k}" for k in (0, 1, 2) if hands.get(k, 0) == 0]
            + [f"manipulation={'yes' if k else 'no'}" for k in (True, False) if manipulation.get(k, 0) == 0]
        ),
    }


# ── annotation kinds ────────────────────────────────────────────────────────────────────────


def annotation_kinds(key_sets: dict[str, set[str]]) -> list[dict[str, Any]]:
    """For each annotation kind, which committed record families carry a field for it."""
    rows: list[dict[str, Any]] = []
    for kind, pattern, axis in _ANNOTATION_KINDS:
        regex = re.compile(pattern)
        found = {
            family: sorted(k for k in keys if regex.search(k))
            for family, keys in sorted(key_sets.items())
        }
        found = {family: keys for family, keys in found.items() if keys}
        rows.append(
            {
                "kind": kind,
                "sla_axis": axis,
                "key_pattern": pattern,
                "present": bool(found),
                "found_in": found,
            }
        )
    return rows


def sla_axes(kinds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each advertised SLA axis, graded only by which of its annotation kinds exist."""
    rows: list[dict[str, Any]] = []
    for axis in _SLA_AXES:
        mine = [k for k in kinds if k["sla_axis"] == axis]
        present = [k["kind"] for k in mine if k["present"]]
        absent = [k["kind"] for k in mine if not k["present"]]
        status = "none" if not present else ("all" if not absent else "partial")
        rows.append(
            {
                "axis": axis,
                "annotation_kinds_present": present,
                "annotation_kinds_absent": absent,
                "status": status,
            }
        )
    return rows


# ── upstream probe ──────────────────────────────────────────────────────────────────────────


def summarize_probe(probe: dict[str, Any], pinned: dict[str, str | None]) -> dict[str, Any]:
    """The dated upstream snapshot, reduced to the claims the ledger makes from it.

    `pinned` maps a repo id to the revision this project pinned (None if it never pinned one).
    """
    listed = {str(d["id"]): d for d in probe["org_datasets"]}
    control_status = probe["control"]["unauthenticated_http_status"]
    releases = []
    for named in probe["named_releases"]:
        repo = str(named["id"])
        head = listed[repo]["head_sha"] if repo in listed else None
        pin = pinned.get(repo)
        releases.append(
            {
                "repo": repo,
                "in_org_listing": repo in listed,
                "unauthenticated_http_status": named["unauthenticated_http_status"],
                # Indistinguishable from a name that cannot exist: no evidence either way.
                "status_equals_control": named["unauthenticated_http_status"] == control_status,
                "gated": listed[repo]["gated"] if repo in listed else None,
                "head_sha": head,
                "pinned_revision": pin,
                "pin_is_head": (pin == head) if (pin is not None and head is not None) else None,
            }
        )
    named_ids = {str(n["id"]) for n in probe["named_releases"]}
    schemas = []
    for repo, entry in sorted(probe["evaluation_parquet_footers"].items()):
        for parquet in entry["parquets"]:
            columns = [str(c["name"]) for c in parquet["columns"]]
            schemas.append(
                {
                    "repo": repo,
                    "revision": entry["revision"],
                    "file": parquet["file"],
                    "num_rows": parquet["num_rows"],
                    "columns": columns,
                    "has_frame_id": "frame_id" in columns,
                }
            )
    upstream_keys = {c for s in schemas for c in s["columns"]}
    return {
        "retrieved_utc": probe["retrieved_utc"],
        "authenticated": probe["authenticated"],
        "n_org_datasets": len(listed),
        "org_datasets": sorted(listed),
        "org_datasets_not_named_in_this_project": sorted(set(listed) - named_ids),
        "control_unauthenticated_http_status": control_status,
        "releases": releases,
        "evaluation_parquet_schemas": schemas,
        "evaluation_parquet_columns": sorted(upstream_keys),
        "raw_corpus_file_listings": probe["raw_corpus_file_listings"],
    }


# ── assembly ────────────────────────────────────────────────────────────────────────────────


def build(root: Path = _ROOT) -> dict[str, Any]:
    membership_dir = root / "data" / "membership"
    membership = {p.stem: _load_records(p) for p in sorted(membership_dir.glob("*.json"))}
    ids_by_sample = {name: {str(r["frame_id"]) for r in frames} for name, frames in membership.items()}
    sources = source_index(membership)
    samples = {name: summarize_membership(name, frames, sources) for name, frames in membership.items()}

    key_sets: dict[str, set[str]] = {
        "membership manifests": {k for frames in membership.values() for r in frames for k in r},
    }

    # Human labels: one directory per rater, `primary.json` / `retest.json` inside.
    labels_dir = root / "data" / "labels"
    raters = sorted(p.name for p in labels_dir.iterdir() if p.is_dir()) if labels_dir.is_dir() else []
    primary: dict[str, dict[str, Any]] = {}
    retest_ids: set[str] = set()
    human: dict[str, Any] = {"raters": raters, "n_raters": len(raters), "per_rater": {}}
    human_keys: set[str] = set()
    for rater in raters:
        entry: dict[str, Any] = {}
        for pass_name in ("primary", "retest"):
            path = labels_dir / rater / f"{pass_name}.json"
            records = _load_records(path) if path.exists() else []
            human_keys.update(k for r in records for k in r)
            entry[f"n_{pass_name}"] = len(records)
            entry[f"{pass_name}_rubric_revs"] = sorted({str(r["rubric_rev"]) for r in records})
            if pass_name == "primary":
                for r in records:
                    primary.setdefault(str(r["frame_id"]), r)
            else:
                retest_ids.update(str(r["frame_id"]) for r in records)
        human["per_rater"][rater] = entry
    primary_raters: Counter[str] = Counter()
    for rater in raters:
        path = labels_dir / rater / "primary.json"
        if path.exists():
            for r in _load_records(path):
                primary_raters[str(r["frame_id"])] += 1
    human["n_frames_with_primary"] = len(primary)
    human["n_frames_with_two_or_more_raters"] = sum(1 for c in primary_raters.values() if c >= 2)
    human["supports_inter_rater_agreement"] = human["n_frames_with_two_or_more_raters"] > 0
    human["supports_intra_rater_agreement"] = len(set(primary) & retest_ids) > 0
    human["n_intra_rater_pairs"] = len(set(primary) & retest_ids)
    key_sets["human labels"] = human_keys

    # Machine labels: the live judge's committed responses, and the vendor's stored labels.
    judge_paths = sorted(
        [p for p in (root / "data" / "gold_judged").glob("*.json")]
        + [p for p in (root / "data").glob("*.responses.jsonl")]
        + [p for p in (root / "data").glob("*stored_labels.json")]
    )
    judge_files: list[dict[str, Any]] = []
    judge_ids: dict[str, set[str]] = {}
    judge_keys: set[str] = set()
    for path in judge_paths:
        records = _load_records(path)
        rel = path.relative_to(root).as_posix()
        judge_files.append(summarize_judge_file(rel, records))
        judge_keys.update(k for r in records for k in r)
        for r in records:
            for judge in (str(r.get("judge")),):
                judge_ids.setdefault(judge, set()).add(str(r["frame_id"]))
    key_sets["judge / vendor label records"] = judge_keys

    for name, summary in samples.items():
        ids = ids_by_sample[name]
        summary["labels"] = {
            "n_human_primary": len(ids & set(primary)),
            "n_human_retest": len(ids & retest_ids),
            "n_frame_level_records_by_judge": {
                judge: len(ids & seen) for judge, seen in sorted(judge_ids.items())
            },
        }

    # Gold sets: the G200-* draws are the human-label frame; cell sizes per source dataset.
    gold = {
        name: {"source_dataset": source_dataset(name) or _UNRESOLVED_SOURCE, **summarize_gold_cell(ids_by_sample[name], primary, retest_ids)}
        for name in sorted(membership)
        if name.startswith("G200-")
    }
    gold_union: set[str] = set().union(*(ids_by_sample[n] for n in gold)) if gold else set()
    human["n_primary_outside_gold_sets"] = len(set(primary) - gold_union)

    # Releases: tie each manifest to a release through the pinned revision, never by name.
    releases: list[dict[str, Any]] = []
    for spec in _RELEASES:
        provenance_path = spec["provenance"]
        provenance = _load_json(root / provenance_path) if provenance_path and (root / provenance_path).exists() else None
        revision = provenance.get("revision") if provenance else None
        mine = sorted(name for name, s in samples.items() if revision is not None and revision in s["corpus_revs"])
        frame_ids: set[str] = set().union(*(ids_by_sample[n] for n in mine)) if mine else set()
        aggregates = [p for p in spec["aggregate_results"] if (root / p).exists()]
        aggregate_n = {}
        for p in aggregates:
            payload = _load_json(root / p)
            if isinstance(payload, dict) and isinstance(payload.get("n_frames_drawn"), int):
                aggregate_n[p] = payload["n_frames_drawn"]
        if mine:
            depth = "frame-level"
        elif provenance and aggregates:
            depth = "aggregate-only"
        elif provenance:
            depth = "snapshot-only"
        else:
            depth = "no committed artifact"
        any_support = {
            capability: sorted(n for n in mine if samples[n]["supports"][capability])
            for capability in (
                "worker_clustered_interval",
                "factory_level_structure",
                "clip_and_temporal_position",
                "trace_to_source_video",
            )
        }
        releases.append(
            {
                "key": spec["key"],
                "repo": spec["repo"],
                "kind": spec["kind"],
                "provenance_file": provenance_path if provenance else None,
                "pinned_revision": revision,
                "gated": provenance.get("gated") if provenance else None,
                "evidence_depth": depth,
                "membership_manifests": mine,
                "n_distinct_frames_in_manifests": len(frame_ids),
                "aggregate_result_files": aggregates,
                "aggregate_n_frames_drawn": aggregate_n,
                "n_human_primary": len(frame_ids & set(primary)),
                "n_frame_level_records_by_judge": {
                    judge: len(frame_ids & seen) for judge, seen in sorted(judge_ids.items())
                },
                "samples_supporting": any_support,
            }
        )

    probe_path = root / _PROBE
    upstream: dict[str, Any] | None = None
    if probe_path.exists():
        upstream = summarize_probe(
            _load_json(probe_path), {str(r["repo"]): r["pinned_revision"] for r in releases}
        )
        key_sets["upstream evaluation parquet columns (probe)"] = set(upstream["evaluation_parquet_columns"])

    kinds = annotation_kinds(key_sets)
    return {
        "upstream_probe": upstream,
        "generated_by": "scripts/coverage_accounting.py",
        "scope": (
            "Counts over this repository's committed records only. Offline; upstream parquets "
            "are not re-read. 'No committed artifact' is a statement about this repository, "
            "not about the vendor's release."
        ),
        "releases": releases,
        "samples": samples,
        "human_labels": human,
        "gold_sets": gold,
        "judge_label_files": judge_files,
        "record_families_scanned": {family: sorted(keys) for family, keys in sorted(key_sets.items())},
        "annotation_kinds": kinds,
        "sla_axes": sla_axes(kinds),
    }


# ── rendering ───────────────────────────────────────────────────────────────────────────────


def _yn(value: bool) -> str:
    return "yes" if value else "**no**"


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return lines


def _pct(fraction: float | None) -> str:
    return "n/a" if fraction is None else f"{fraction * 100:.1f}%"


def render(acc: dict[str, Any]) -> str:
    out: list[str] = [
        "# Coverage accounting",
        "",
        "<!-- GENERATED by scripts/coverage_accounting.py from data/coverage_accounting.json."
        " Do not edit; run `make coverage-accounting`. -->",
        "",
        "The ledger under `docs/COVERAGE.md`: what each Build AI release, each drawn sample and",
        "each label source in this repository can and cannot support, counted from the committed",
        "records. Every cell is produced by `scripts/coverage_accounting.py` and stored in",
        "`data/coverage_accounting.json`; `make validate` fails if this file and the records disagree.",
        "",
        f"**Scope.** {acc['scope']} Upstream schemas are evidenced in",
        "`docs/UPSTREAM-FINDINGS.md` (F9, F10), not here.",
        "",
        "## 1. Releases: how deep the evidence goes",
        "",
        "\"Frame-level\" means a membership manifest pinned to the release's revision is committed.",
        "\"Aggregate-only\" means result files exist but no per-frame membership does, so no",
        "per-frame claim about that release can be re-derived from this repository.",
        "",
    ]
    rows = []
    for r in acc["releases"]:
        machine = ", ".join(f"{j}: {n:,}" for j, n in r["n_frame_level_records_by_judge"].items() if n) or "0"
        aggregate = ", ".join(f"`{p}` (n={n:,})" for p, n in r["aggregate_n_frames_drawn"].items()) or "none"
        clustered = (
            _yn(bool(r["samples_supporting"]["worker_clustered_interval"]))
            if r["membership_manifests"]
            else "n/a (no frame-level record)"
        )
        rows.append(
            [
                f"`{r['repo']}`",
                f"`{r['pinned_revision'][:12]}`" if r["pinned_revision"] else "none",
                r["evidence_depth"],
                str(len(r["membership_manifests"])),
                f"{r['n_distinct_frames_in_manifests']:,}",
                str(r["n_human_primary"]),
                machine,
                aggregate,
                clustered,
            ]
        )
    out += _table(
        [
            "Release",
            "Pinned revision",
            "Evidence depth",
            "Manifests",
            "Distinct frames",
            "Human-labelled frames",
            "Frames with a committed machine label",
            "Aggregate results stating their n",
            "Worker-clustered interval possible",
        ],
        rows,
    )
    out += [
        "",
        "## 2. Samples: which provenance fields are populated, and what that licenses",
        "",
        "A capability is \"yes\" only when the field it needs is non-null on every frame of the",
        "sample. The non-null count is what decides it.",
        "",
    ]
    rows = []
    for name, s in acc["samples"].items():
        nn = s["provenance_non_null"]
        rows.append(
            [
                f"`{name}`",
                f"{s['n_frames']:,}",
                ", ".join(f"{src} {n:,}" for src, n in s["source_datasets"].items()),
                f"{nn['worker_id']:,}",
                f"{s['n_workers']:,}",
                f"{s['n_factories']:,}",
                f"{s['n_clips']:,}",
                _yn(s["supports"]["worker_clustered_interval"]),
                _yn(s["supports"]["factory_level_structure"]),
                _yn(s["supports"]["clip_and_temporal_position"]),
            ]
        )
    out += _table(
        [
            "Sample",
            "Frames",
            "Source dataset",
            "Frames with `worker_id`",
            "Workers",
            "Factories",
            "Clips",
            "Worker-clustered interval",
            "Factory structure",
            "Clip / temporal position",
        ],
        rows,
    )
    one_corpus = sorted(
        name
        for name, s in acc["samples"].items()
        if len(s["source_datasets"]) > 1 and len(s["corpus_field_values"]) == 1
    )
    mislabelled = sorted(
        name
        for name, s in acc["samples"].items()
        if set(s["source_datasets"]) - {_DEFAULT_SOURCE} and all(v.startswith("egocentric") for v in s["corpus_field_values"])
    )
    out += [
        "",
        f"**The `corpus` field does not identify the source dataset.** {len(mislabelled)} manifests",
        "hold Ego4D or EPIC-KITCHENS-100 frames whose `corpus` value is an `egocentric-*` string",
        f"({', '.join(f'`{n}`' for n in mislabelled)}); {len(one_corpus)} of them mix source datasets under one",
        "`corpus` value. The source dataset is recoverable from the `sample` name only. Any analysis",
        "that groups by `corpus` silently pools the three datasets.",
        "",
        "## 3. Label coverage per sample",
        "",
    ]
    judges = sorted({j for s in acc["samples"].values() for j in s["labels"]["n_frame_level_records_by_judge"]})
    rows = []
    for name, s in acc["samples"].items():
        lab = s["labels"]
        rows.append(
            [f"`{name}`", f"{s['n_frames']:,}", str(lab["n_human_primary"]), str(lab["n_human_retest"])]
            + [f"{lab['n_frame_level_records_by_judge'].get(j, 0):,}" for j in judges]
        )
    out += _table(
        ["Sample", "Frames", "Human primary", "Human retest"] + [f"`{j}` records" for j in judges],
        rows,
    )
    out += [
        "",
        "A zero here means no frame-level record for that judge is committed for that sample. It",
        "does not mean no comparison was run: some results were computed from the upstream parquet",
        "and committed as aggregates only (section 1).",
        "",
        "## 4. Human gold: how much of each gold set is labelled, and how thin each class is",
        "",
    ]
    h = acc["human_labels"]
    rows = []
    for name, g in acc["gold_sets"].items():
        rows.append(
            [
                f"`{name}`",
                g["source_dataset"],
                str(g["n_gold_drawn"]),
                str(g["n_human_primary"]),
                _pct(g["fraction_labelled"]),
                str(g["n_unlabelled"]),
                " / ".join(str(g["hands_visible"][k]) for k in ("0", "1", "2")),
                f"{g['manipulation']['yes']} / {g['manipulation']['no']}",
                str(g["n_retest_pairs"]),
                ", ".join(f"`{c}`" for c in g["empty_classes"]) or "none",
            ]
        )
    out += _table(
        [
            "Gold set",
            "Source dataset",
            "Drawn",
            "Labelled",
            "Labelled share",
            "Unlabelled",
            "Hands 0 / 1 / 2",
            "Manipulation yes / no",
            "Retest pairs",
            "Empty classes",
        ],
        rows,
    )
    out += [
        "",
        f"- Raters with committed labels: {h['n_raters']} ({', '.join(f'`{r}`' for r in h['raters'])}).",
        f"- Frames labelled by two or more raters: {h['n_frames_with_two_or_more_raters']}."
        f" Inter-rater agreement supported: {_yn(h['supports_inter_rater_agreement'])}.",
        f"- Frames with both a primary and a retest label: {h['n_intra_rater_pairs']}."
        f" Intra-rater agreement supported: {_yn(h['supports_intra_rater_agreement'])}.",
        f"- Primary labels on frames outside every gold set: {h['n_primary_outside_gold_sets']}.",
        "",
        "A per-class error rate (for example, how often a judge misses a zero-hand frame) has the",
        "class count above as its denominator. An empty class supports no estimate at all.",
        "",
        "## 5. Machine-label files: what each can be scored for",
        "",
    ]
    rows = []
    for f in acc["judge_label_files"]:
        rows.append(
            [
                f"`{f['file']}`",
                ", ".join(f["judges"]),
                ", ".join(f["prompt_variants"]),
                f"{f['n_records']:,}",
                ", ".join(f"{k} {v:,}" for k, v in f["status"].items()),
                ", ".join(f"{k} {v:,}" for k, v in f["confidence_kinds"].items()),
                _yn(f["supports_calibration"]),
            ]
        )
    out += _table(
        ["File", "Judge", "Prompt", "Records", "Status", "Confidence kind", "Calibration scorable"],
        rows,
    )
    out += [
        "",
        "## 6. Annotation kinds present in any committed record",
        "",
        "A kind is present when a field matching its key pattern exists in at least one committed",
        "record family (membership manifests, human labels, judge and vendor label records), or",
        "among the upstream evaluation-parquet columns when the probe in section 8 is committed.",
        "The raw corpora's per-clip JSON sidecars are inside tar shards no step here opens; what",
        "this project read from them is what the `S10k-*` manifests carry.",
        "",
    ]
    rows = []
    for k in acc["annotation_kinds"]:
        where = "; ".join(f"{fam}: {', '.join(f'`{x}`' for x in keys)}" for fam, keys in k["found_in"].items())
        rows.append([k["kind"], k["sla_axis"], _yn(k["present"]), where or "no matching field in any record family"])
    out += _table(["Annotation kind", "SLA axis", "Present", "Where"], rows)
    out += ["", "## 7. The advertised SLA axes, graded by the annotation kinds above", ""]
    rows = []
    for a in acc["sla_axes"]:
        rows.append(
            [
                a["axis"],
                a["status"],
                ", ".join(a["annotation_kinds_present"]) or "none",
                ", ".join(a["annotation_kinds_absent"]) or "none",
            ]
        )
    out += _table(["Axis", "Annotation kinds available", "Present", "Absent"], rows)
    out += [
        "",
        "\"All\" on the quality axis means both per-frame label kinds exist, which is what makes the",
        "published operationalisation checkable. It is not a verdict on quality, and it says nothing",
        "about the items `docs/COVERAGE.md` lists as untested within that axis.",
        "",
    ]
    out += _render_probe(acc.get("upstream_probe"))
    return "\n".join(out)


def _render_probe(up: dict[str, Any] | None) -> list[str]:
    out = ["## 8. Upstream, as probed live", ""]
    if up is None:
        return out + [
            f"No probe is committed (`{_PROBE}` absent). Run `make coverage-probe`.",
            "",
        ]
    auth = "authenticated" if up["authenticated"] else "unauthenticated"
    out += [
        f"From `{_PROBE}`, written by `scripts/probe_upstream_releases.py`. **Retrieved",
        f"{up['retrieved_utc']}, {auth}, public metadata only.** This section is a dated snapshot;",
        "every other section is recomputed from committed records on each run.",
        "",
        f"The org listing holds {up['n_org_datasets']} datasets: "
        + ", ".join(f"`{d}`" for d in up["org_datasets"])
        + ".",
    ]
    extra = up["org_datasets_not_named_in_this_project"]
    if extra:
        out += [
            "Listed but not among the releases this project names, and not examined by it: "
            + ", ".join(f"`{d}`" for d in extra)
            + ".",
        ]
    out += [""]
    rows = []
    for r in up["releases"]:
        pin_is_head = {True: "yes", False: "**no**", None: "n/a"}[r["pin_is_head"]]
        rows.append(
            [
                f"`{r['repo']}`",
                _yn(r["in_org_listing"]),
                str(r["unauthenticated_http_status"]),
                "n/a" if r["gated"] is None else str(r["gated"]),
                f"`{r['head_sha'][:12]}`" if r["head_sha"] else "n/a",
                f"`{r['pinned_revision'][:12]}`" if r["pinned_revision"] else "never pinned",
                pin_is_head,
            ]
        )
    out += _table(
        ["Release", "In org listing", "HTTP status", "Gated", "Head", "Pinned here", "Pin is head"],
        rows,
    )
    unlisted_same = [r["repo"] for r in up["releases"] if not r["in_org_listing"] and r["status_equals_control"]]
    out += [
        "",
        f"A request for a name that cannot exist returned {up['control_unauthenticated_http_status']}.",
    ]
    if unlisted_same:
        out += [
            "The unlisted release"
            + ("s " if len(unlisted_same) > 1 else " ")
            + ", ".join(f"`{r}`" for r in unlisted_same)
            + " returned the same status, so the status alone does not separate \"absent\" from",
            "\"private\" for an unauthenticated caller. The listing is the evidence: no public repo",
            "of that name is listed under the org.",
        ]
    out += ["", "Evaluation parquet footers (schema and row count; no row read):", ""]
    rows = [
        [
            f"`{s['repo']}`",
            f"`{s['file']}`",
            f"{s['num_rows']:,}",
            ", ".join(f"`{c}`" for c in s["columns"]),
            _yn(s["has_frame_id"]),
        ]
        for s in up["evaluation_parquet_schemas"]
    ]
    out += _table(["Release", "File", "Rows", "Columns", "`frame_id` shipped"], rows)
    out += ["", "Raw corpus file listings, counted by kind (no shard opened):", ""]
    rows = [
        [
            f"`{repo}`",
            f"`{str(t['revision'])[:12]}`",
            f"{t['n_tar_shards']:,}",
            f"{t['n_factories']:,}",
            f"{t['n_worker_dirs_with_tar']:,}",
            f"{t['n_worker_dirs_with_intrinsics']:,}",
            ", ".join(f"{k} {v:,}" for k, v in t["files_by_suffix"].items()),
        ]
        for repo, t in sorted(up["raw_corpus_file_listings"].items())
    ]
    out += _table(
        [
            "Release",
            "Revision",
            "Tar shards",
            "Factory directories",
            "Worker directories with a shard",
            "Worker directories with intrinsics",
            "Files by suffix",
        ],
        rows,
    )
    out += [
        "",
        "A file listing shows which kinds of file a corpus ships. It does not show what is inside a",
        "shard, so it cannot rule an annotation in or out for the raw corpora.",
        "",
    ]
    return out


def _dump(acc: dict[str, Any]) -> str:
    return json.dumps(acc, indent=2, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="fail if the committed outputs are stale; write nothing")
    args = parser.parse_args(argv)

    acc = build(_ROOT)
    outputs = {_OUT_JSON: _dump(acc), _OUT_MD: render(acc)}

    if args.check:
        stale = [
            path
            for path, text in outputs.items()
            if not (_ROOT / path).exists() or (_ROOT / path).read_text() != text
        ]
        if stale:
            print(
                "coverage-accounting: stale -- " + ", ".join(stale) + " no longer match the committed "
                "records. Run `make coverage-accounting` and commit the result.",
                file=sys.stderr,
            )
            return 1
        print(f"coverage-accounting: {_OUT_JSON} and {_OUT_MD} match the committed records.")
        return 0

    for path, text in outputs.items():
        (_ROOT / path).write_text(text)
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
