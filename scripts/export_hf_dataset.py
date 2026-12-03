"""Build the Hugging Face dataset release, `caiotheodoro/vernier`, from the committed `data/`
artifacts -- labels, membership, judge output, and results. No image bytes, ever
(`docs/ETHICS.md` section 4): the release is identifiers, labels, and statistics only.

Regenerable and testable: `python3 scripts/export_hf_dataset.py` writes `hf/dataset/`
(gitignored, it is derived), and `tests/test_export_hf_dataset.py` asserts row counts equal the
source counts and that every number in the generated README comes from a result file --
`AGENTS.md` rule 2 ("no transcribed numbers") applies to the dataset card the same way it
applies to `MEASUREMENT_CARD.json`.

Configs (one `.jsonl` each, listed in the README front matter so `load_dataset` finds them):

    human_labels   data/labels/caio/{primary,retest}.json      -> HumanLabel records
    gold_judged    data/gold_judged/G200-*.P0b.json            -> JudgeResponse (qwen3-vl, live)
    stored_labels  data/rung1_stored_labels.json               -> JudgeResponse (gemini, Build AI's own)
    membership     data/membership/*.json                      -> FrameRef records
    results        MEASUREMENT_CARD.json claims                -> one row per claim

Plus the raw result JSONs under `results/`, and copies of `RUBRIC.md`, `PRE-REGISTRATION.md`,
`CONTRACTS.md` and `MEASUREMENT_CARD.json` so the release is self-describing.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any, get_args

from vernier.models import FrameRef, HumanLabel, JudgeResponse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_coverage_caveat as coverage_caveat  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parent.parent
_DATA = _REPO_ROOT / "data"

_RESULT_FILES = (
    "wave4_analysis.json",
    "e2_full_n10000.json",
    "e5_full_n2000.json",
    "e2_100k_eval.json",
    "rung1_distillation.json",
    "eval_baseline_comparison.json",
    "judge_test_retest.json",
    # D072: the H2 claim's record_ref names both of these; a release that omits the files its
    # own card cites is not self-describing.
    "h2_design_effect.S10k-U.json",
    "h2_design_effect.S10k-S.json",
    # D079: exploratory, backs no card claim, and shipped anyway because the writeup cites it
    # and a reader following that citation should find the file rather than a dead path. The
    # filename carries the caveat.
    "margin_exploratory.json",
    # D115: post hoc, back no card claim, and shipped on D079's reasoning: the writeup and the
    # paper cite both by path, and `scripts/check_availability.py` already compares the first
    # with the Hub and found it absent.
    "cluster_posthoc.json",
    "net_overcall_posthoc.json",
    # D124: post hoc, backs no card claim; the paper cites it by path (D113). `hf_publish.py`
    # now refuses a release that omits a committed result file the paper, the writeup or the
    # README cites, so this list cannot fall behind them again.
    "ppi_coverage_posthoc.json",
    # D154: post hoc, backs no card claim; the paper now reads it (the paired readings under
    # the rater's review labels, D142) and prints its path and digest, so `hf_publish.py`
    # refuses a release without it.
    "rater_review_sensitivity_posthoc.json",
    # D158: post hoc, backs no card claim; the paper reads it (the two judges' shared error
    # frames and their agreement) and prints its path and digest.
    "judge_error_dependence_posthoc.json",
    # D182: post hoc, backs no card claim; the paper reads it (the simulated coverage of the
    # jackknife intervals on the design effects) and prints its path. Listed by the tenth
    # integration (D185): the branch that wrote the file had not run `hf_publish.py --check`.
    "deff_jackknife_coverage_posthoc.json",
)

_DOC_COPIES = {
    "docs/RUBRIC.md": "RUBRIC.md",
    "docs/PRE-REGISTRATION.md": "PRE-REGISTRATION.md",
    "CONTRACTS.md": "CONTRACTS.md",
    "MEASUREMENT_CARD.json": "MEASUREMENT_CARD.json",
    # D147: the post-hoc companion that says how far the card's interval labels can be trusted.
    # A separate file: the card and the `results` config built from it are unchanged.
    "MEASUREMENT_CARD.POSTHOC.json": "MEASUREMENT_CARD.POSTHOC.json",
}

_ARTICLE_URL = "https://caio.theodoro.dev/blog/vernier-judge-errors-run-one-way"
_REPO_URL = "https://github.com/caiotheodoro/vernier"
_SPACE_URL = "https://huggingface.co/spaces/caiotheodoro/vernier"
_MODEL_URL = "https://huggingface.co/caiotheodoro/vernier-rung1-probe"


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")
    return len(rows)


def _human_labels() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for pass_ in ("primary", "retest"):
        for raw in json.loads((_DATA / "labels" / "caio" / f"{pass_}.json").read_text()):
            # Validate against the frozen contract, then dump with the public field name
            # (`pass`, not the Python-safe `pass_` alias) so the jsonl matches CONTRACTS.md.
            rows.append(HumanLabel.model_validate(raw).model_dump(mode="json", by_alias=True))
    return rows


def _gold_judged() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in sorted((_DATA / "gold_judged").glob("G200-*.P0b.json")):
        sample = path.name.split(".")[0]
        for raw in json.loads(path.read_text()):
            record = JudgeResponse.model_validate(raw).model_dump(mode="json")
            record["sample"] = sample  # which G200-* pool the frame came from; not a model field
            rows.append(record)
    return rows


def _stored_labels() -> list[dict[str, Any]]:
    return [
        JudgeResponse.model_validate(raw).model_dump(mode="json")
        for raw in json.loads((_DATA / "rung1_stored_labels.json").read_text())
    ]


def _membership() -> list[dict[str, Any]]:
    """One row per frame per sample. A manifest whose records name another sample is a
    selection from that sample (the `V2-*` manifests of `docs/PREREG-V2.md` repeat `G200-*`
    records verbatim); copying it would publish those frames twice under the `G200-*` name and
    overstate each pool (D115)."""
    rows: list[dict[str, Any]] = []
    for path in sorted((_DATA / "membership").glob("*.json")):
        records = json.loads(path.read_text())
        if any(raw["sample"] != path.stem for raw in records):
            continue
        for raw in records:
            rows.append(FrameRef.model_validate(raw).model_dump(mode="json"))
    return rows


# Annotation of a `FrameRef` field -> the `datasets` dtype its column is declared with.
_HUB_DTYPES: dict[Any, str] = {str: "string", int: "int64", float: "float64", bool: "bool"}


def membership_features() -> list[dict[str, str]]:
    """The `membership` config's columns, declared from `FrameRef` (D124).

    Without a declaration the Hub (and `datasets.load_dataset`) infers each column's type from
    the first block of the file. The evaluation-release samples come first and carry no
    provenance, so `factory_id`, `worker_id`, `clip_id`, `timestamp_s`, `fps` and `codec` are
    inferred as the null type, and the corpus draws further down, which fill them, cannot be
    cast to it: the config does not load. Declaring the columns removes the inference; the
    `.jsonl` bytes do not change."""
    features = []
    for name, field in FrameRef.model_fields.items():
        annotation = field.annotation
        # every FrameRef field is one scalar type, optionally nullable (`str | None`)
        (base,) = [a for a in (get_args(annotation) or (annotation,)) if a is not type(None)]
        features.append({"name": name, "dtype": _HUB_DTYPES[base]})
    return features


def _features_yaml(features: list[dict[str, str]]) -> str:
    return "\n".join(f"      - name: {f['name']}\n        dtype: {f['dtype']}" for f in features)


_SIZE_CATEGORIES = (
    (1_000, "n<1K"),
    (10_000, "1K<n<10K"),
    (100_000, "10K<n<100K"),
    (1_000_000, "100K<n<1M"),
)


def size_category(n_rows: int) -> str:
    """The Hub's `size_categories` bucket for a release of `n_rows` rows over all configs."""
    for bound, label in _SIZE_CATEGORIES:
        if n_rows < bound:
            return label
    raise ValueError(f"{n_rows} rows: no size category defined here above 1M")


def _results(card: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "record_type": claim["record_type"],
            "record_ref": claim["record_ref"],
            "statement": claim["statement"],
        }
        for claim in card["claims"]
    ]


def _h7_line(ece: dict[str, Any]) -> str:
    """H7 as the card states it: an ECE for each task that has one, and the retraction (D097)
    for a task whose own call's logprob was never stored."""
    measured = [f"{task} ECE {block['ece']:.3f}" for task, block in ece.items() if "ece" in block]
    retracted = [task for task, block in ece.items() if "ece" not in block]
    line = (
        "; ".join(measured)
        + "; greedy decoding puts ~all confidence in one bin, so this is a weak curve by construction."
    )
    if retracted:
        line += (
            f" The {' and '.join(retracted)} ECE is retracted: the judge adapter stored only the"
            " hand-count call's logprob (`DECISIONS.md` D097)."
        )
    return line


def _pct(x: float) -> str:
    return f"{100 * x:.1f}"


def _readme(card: dict[str, Any], counts: dict[str, int]) -> str:
    """The dataset card. Every figure is read from a result file here, never typed."""
    e2 = json.loads((_DATA / "e2_full_n10000.json").read_text())
    e2_100k = json.loads((_DATA / "e2_100k_eval.json").read_text())
    wave4 = json.loads((_DATA / "wave4_analysis.json").read_text())
    rung1 = json.loads((_DATA / "rung1_distillation.json").read_text())
    # D083: the error-direction counts are produced by export_space_data, not recounted here.
    stats = json.loads((_REPO_ROOT / "space" / "public" / "data" / "stats.json").read_text())
    margins = json.loads((_DATA / "margin_exploratory.json").read_text())

    h1 = e2["H1"]
    h1k = e2_100k["published_comparison"]
    intra = wave4["intra_rater"]
    h4 = wave4["H4"]
    h5 = wave4["H5"]
    ppi_ego_m = wave4["ppi"]["G200-ego"]["manipulation"]
    n_primary = wave4["n_primary"]
    n_pairs = intra["manipulation"]["n_pairs"]
    ece = wave4["H7_calibration"]
    conf = stats["confusion"]
    err = conf["error_direction"]
    sep = wave4["retest_separation"]
    margin = margins["comparisons"]["egocentric-10k_minus_epic-kitchens-100"]["manipulation"]
    n_claims = len(card["claims"])
    n_unchecked = len(card["what_could_not_be_checked"])
    # D147: the two intervals this card prints, each tied to the simulated cell it was run on;
    # the wording lives in scripts/render_coverage_caveat.py and refuses on a changed artifact.
    ego_ci = ppi_ego_m["ppi"]["ci"]
    ego_coverage = coverage_caveat.hub_interval_sentence(
        coverage_caveat.open_judge_cell("egocentric-10k", "manipulation", ego_ci["lo"], ego_ci["hi"])
    )
    margin_coverage = coverage_caveat.hub_margin_sentence(
        coverage_caveat.open_judge_epic_margin("manipulation", margin["ci_pp"]["lo"], margin["ci_pp"]["hi"])
    )
    coverage_limitations = coverage_caveat.hub_limitations(coverage_caveat.facts())

    def h1_row(name: str, block: dict[str, Any], label: str) -> str:
        b = block[name]
        ok = "yes" if b["within_2pp_tolerance"] else "**no**"
        return (
            f"| {label} | {_pct(b['observed_P0a'])} | {_pct(b['published'])} | "
            f"{b['diff_pp']:.2f} | {ok} |"
        )

    return f"""---
license: apache-2.0
pretty_name: vernier
language:
  - en
task_categories:
  - image-classification
size_categories:
  - {size_category(sum(counts.values()))}
source_datasets:
  - builddotai/Egocentric-10K-Evaluation
  - builddotai/Egocentric-100K-Evaluation
tags:
  - egocentric
  - dataset-audit
  - llm-as-judge
  - prediction-powered-inference
  - hand-detection
  - build-ai
configs:
  - config_name: human_labels
    data_files: data/human_labels.jsonl
  - config_name: gold_judged
    data_files: data/gold_judged.jsonl
  - config_name: stored_labels
    data_files: data/stored_labels.jsonl
  - config_name: membership
    data_files: data/membership.jsonl
  - config_name: results
    data_files: data/results.jsonl
dataset_info:
  - config_name: membership
    features:
{_features_yaml(membership_features())}
---

# vernier

Error bars on a dataset vendor's quality claim. Build AI publishes hand-visibility and
active-manipulation rates for `Egocentric-10K` / `Egocentric-100K`, judged once by
`gemini-2.5-flash` with no human gold, no interval, and no test that the judge scores a factory
floor and a home kitchen on the same scale. This release is the data behind an independent,
pre-registered measurement of that claim: human labels against a written rubric, a live
open-weights judge on the same frames, Build AI's own stored labels, and every computed
result. **No image is redistributed in this dataset** -- frames are identified by `frame_id` and fetched from
the vendor's own release.

**Full writeup, with the argument and the charts: [{_ARTICLE_URL}]({_ARTICLE_URL}).**

Code, protocol and decision log: [{_REPO_URL}]({_REPO_URL}). Frame-by-frame view:
[Space]({_SPACE_URL}). Distilled probe (negative result): [model]({_MODEL_URL}).
Machine-checked verdict: `MEASUREMENT_CARD.json` in this repo -- {n_claims} claims,
{n_unchecked} items that could not be checked, verdict `{card["verdict"]}`.

## What was found

Live judge: `Qwen/Qwen3-VL-8B-Instruct-FP8`, self-hosted, temperature 0, prompt `P0a`
(Build AI's own wording), N = 10,000 frames per release.

| figure | measured | published | diff (pp) | within ±2 pp |
|---|---:|---:|---:|---|
{h1_row("hand_ge1_rate", h1, "Egocentric-10K, ≥1 hand")}
{h1_row("hand_eq2_rate", h1, "Egocentric-10K, 2 hands")}
{h1_row("active_manipulation_rate", h1, "Egocentric-10K, active manipulation")}
{h1_row("hand_ge1_rate", h1k, "Egocentric-100K, ≥1 hand")}
{h1_row("hand_eq2_rate", h1k, "Egocentric-100K, 2 hands")}
{h1_row("active_manipulation_rate", h1k, "Egocentric-100K, active manipulation")}

Same judge, same gap on the same figure (2 hands) on both the superseded and the current
release. The 100K rows are a disclosed extension, not pre-registered.

Against human gold (one rater, n = {n_primary} primary labels, rubric v1.2.0):

- Rubric is decidable: intra-rater AC1 {intra["hand_count"]["ac1"]:.3f} (hand count),
  {intra["manipulation"]["ac1"]:.3f} (manipulation), n = {n_pairs} blind re-labels, gate 0.70.
- Judge–human AC1 {h4["hand_count"]["ac1"]:.3f} (hand count, 95% CI
  [{h4["hand_count"]["ac1_ci"]["lo"]:.3f}, {h4["hand_count"]["ac1_ci"]["hi"]:.3f}]),
  {h4["manipulation"]["ac1"]:.3f} (manipulation, 95% CI
  [{h4["manipulation"]["ac1_ci"]["lo"]:.3f}, {h4["manipulation"]["ac1_ci"]["hi"]:.3f}]).
- PPI++-corrected active-manipulation prevalence, Egocentric-10K:
  {_pct(ppi_ego_m["ppi"]["value"])}% (95% CI [{_pct(ppi_ego_m["ppi"]["ci"]["lo"])},
  {_pct(ppi_ego_m["ppi"]["ci"]["hi"])}]) vs published {_pct(ppi_ego_m["published"])}%;
  judge alone {_pct(ppi_ego_m["naive"]["value"])}%. Not clustered by worker (no worker id on
  these frames) -- a lower bound on the true width.
  {ego_coverage}
- **Every judge error in the gold set inflates the statistic.** {err["total_errors"]} errors
  across {conf["n"]} frames: hand count {err["hand_count"]["over"]} over-counts out of
  {err["hand_count"]["at_risk_over"]} frames that could be over-counted and
  {err["hand_count"]["under"]} under-counts out of {err["hand_count"]["at_risk_under"]};
  manipulation {err["manipulation"]["over"]} out of {err["manipulation"]["at_risk_over"]} and
  {err["manipulation"]["under"]} out of {err["manipulation"]["at_risk_under"]}. Build AI's own
  stored `gemini-2.5-flash` labels carry the same sign on the same frames, so this is not one
  model's quirk.
- **The published lead over EPIC-KITCHENS-100 does not survive correction, and is not refuted
  either.** Exploratory, not pre-registered: the active-manipulation margin goes from a
  published {margin["published_margin_pp"]:+.2f}pp to {margin["corrected_margin_pp"]:+.2f}pp
  (95% CI [{margin["ci_pp"]["lo"]:.2f}, {margin["ci_pp"]["hi"]:.2f}]). The sign flips and the
  interval still covers the published value, so this fails to resolve the margin rather than
  refuting it. {margin_coverage} About {margin["gold_per_arm_to_exclude_published"]["gold_per_arm"]} gold frames per
  arm would settle it, against the {ppi_ego_m["ppi"]["n_gold"]} and 60 that exist; an earlier
  revision of this card said 59, on a calculation that wrongly scaled the whole standard error
  with the gold sample (`DECISIONS.md` D088).
- Domain bias (H5): judge error on manipulation {_pct(h5["egocentric"]["error_rate"])}%
  (Egocentric, n = {h5["egocentric"]["n"]}) vs {_pct(h5["epic_kitchens"]["error_rate"])}%
  (EPIC-KITCHENS-100, n = {h5["epic_kitchens"]["n"]}). Underpowered by design at this n;
  reported, not concluded.
- Calibration (H7): {_h7_line(ece)}
- Distillation (H6): DINOv2-small linear probe, teacher fidelity
  {rung1["fidelity_vs_gemini_2_5_flash"]:.3f} vs target 0.90; the 0.80 agreement floor is
  unreachable at 95% confidence on n = {rung1["n_calibration_gold"]} calibration gold.
  Negative result, shipped as such.

Every statement above is one row of the `results` config, with the file and key it came from.

## Configs

| config | rows | one row is |
|---|---:|---|
| `human_labels` | {counts["human_labels"]} | a `HumanLabel`: `frame_id, rater, pass, rubric_rev, hands_visible, manipulation, edge_case, difficulty, note, labelled_at, seconds_spent` |
| `gold_judged` | {counts["gold_judged"]} | a `JudgeResponse` from the live judge on the three 200-frame gold pools (`sample` added) |
| `stored_labels` | {counts["stored_labels"]} | a `JudgeResponse` reconstructed from Build AI's own published `gemini-2.5-flash` labels (`P0b`) |
| `membership` | {counts["membership"]} | a `FrameRef`: which pre-registered sample each frame belongs to, with the provenance the source release does (not) ship |
| `results` | {counts["results"]} | one `MEASUREMENT_CARD.json` claim: `record_type, record_ref, statement` |

Schemas are the pydantic models in `CONTRACTS.md` (copied here). Raw result files are under
`results/`. `RUBRIC.md` is the annotation rubric the human labels follow;
`PRE-REGISTRATION.md` is the protocol, frozen before any data was drawn.

## Limitations

One rater, so no inter-rater agreement -- the blind re-label is the substitute, and it ran a
median of {sep["median_days"] * 24:.1f} hours after the primary pass rather than the seven days
the protocol specified ({sep["n_pairs_meeting_requirement"]} of {sep["n_pairs"]} pairs met it),
so it measures consistency within a session and cannot rule out recall (`DECISIONS.md` D076). The rater had
read the audited prompt before writing the rubric. Human gold is n = {n_primary}, reduced from
the pre-registered 600; every interval is correspondingly wide and every negative result is
ambiguous between "no effect" and "cannot see one". No cluster-robust interval exists yet: the
evaluation release ships no worker id. All of this is in the repo's `docs/RED-TEAM.md`.

{coverage_limitations}

## Contributing a second rater

Re-label `G200-ego` (200 frames, ids in `membership`) against `RUBRIC.md` with the repo's
`make human-labels RATER=<you>`, and open a discussion here with the file. Inter-rater
agreement is the one number this project cannot produce alone.

## License

Apache-2.0 for labels, records and code. Source frames remain under Build AI's release terms
and are not included.
"""


def export(out_dir: Path) -> dict[str, int]:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    card = json.loads((_REPO_ROOT / "MEASUREMENT_CARD.json").read_text())
    counts = {
        "human_labels": _write_jsonl(out_dir / "data" / "human_labels.jsonl", _human_labels()),
        "gold_judged": _write_jsonl(out_dir / "data" / "gold_judged.jsonl", _gold_judged()),
        "stored_labels": _write_jsonl(out_dir / "data" / "stored_labels.jsonl", _stored_labels()),
        "membership": _write_jsonl(out_dir / "data" / "membership.jsonl", _membership()),
        "results": _write_jsonl(out_dir / "data" / "results.jsonl", _results(card)),
    }

    (out_dir / "results").mkdir()
    for name in _RESULT_FILES:
        shutil.copy(_DATA / name, out_dir / "results" / name)
    for src, dst in _DOC_COPIES.items():
        shutil.copy(_REPO_ROOT / src, out_dir / dst)

    (out_dir / "README.md").write_text(_readme(card, counts))
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=_REPO_ROOT / "hf" / "dataset")
    args = parser.parse_args(argv)
    counts = export(args.out)
    print(json.dumps({"out": str(args.out), "rows": counts}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
