"""Tests for `scripts/coverage_accounting.py` and `scripts/probe_upstream_releases.py`.

Three kinds. The pure functions are tested on synthetic records. The committed ledger is
required to equal a fresh run. And a copy of the tree is mutated, one record at a time, to show
the ledger moves when the records move -- a ledger that passes whatever the data says would be
the transcribed table it replaces.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import coverage_accounting as ca  # noqa: E402
import probe_upstream_releases as probe  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent


def _frame(frame_id: str, sample: str, worker: str | None = None, **over: Any) -> dict[str, Any]:
    traced = worker is not None
    base: dict[str, Any] = {
        "frame_id": frame_id,
        "corpus": "egocentric-10k",
        "corpus_rev": "rev-eval",
        "factory_id": "factory_001" if traced else None,
        "worker_id": worker,
        "clip_id": f"clip-{frame_id}" if traced else None,
        "timestamp_s": 1.0 if traced else None,
        "fps": 30.0 if traced else None,
        "codec": "h265" if traced else None,
        "sample": sample,
        "stratum": "unstratified",
    }
    base.update(over)
    return base


def _label(frame_id: str, hands: int, manipulation: bool) -> dict[str, Any]:
    return {
        "frame_id": frame_id,
        "hands_visible": hands,
        "manipulation": manipulation,
        "edge_case": [],
        "difficulty": "easy",
        "rubric_rev": "1.2.0",
    }


# ── pure functions ──────────────────────────────────────────────────────────────────────────


def test_a_sample_without_worker_ids_cannot_support_a_clustered_interval() -> None:
    summary = ca.summarize_membership("E10k-ego", [_frame("a", "E10k-ego"), _frame("b", "E10k-ego")])

    assert summary["provenance_non_null"]["worker_id"] == 0
    assert not any(summary["supports"].values())


def test_one_frame_missing_its_worker_id_withdraws_the_capability() -> None:
    """The rule is every frame, not most: a cluster bootstrap over a sample with one
    unattributed frame is silently a different estimator."""
    frames = [_frame("a", "S10k-U", "f1/w1"), _frame("b", "S10k-U", "f1/w2")]
    assert ca.summarize_membership("S10k-U", frames)["supports"]["worker_clustered_interval"]

    frames.append(_frame("c", "S10k-U"))
    summary = ca.summarize_membership("S10k-U", frames)

    assert summary["provenance_non_null"]["worker_id"] == 2
    assert not summary["supports"]["worker_clustered_interval"]


def test_source_dataset_comes_from_the_sample_name_and_never_from_corpus() -> None:
    assert ca.source_dataset("E10k-ego4d") == "Ego4D"
    assert ca.source_dataset("G200-epic") == "EPIC-KITCHENS-100"
    assert ca.source_dataset("P2k") == "Egocentric (Build AI)"
    assert ca.source_dataset("R100") is None


def test_a_sample_name_that_states_no_arm_is_resolved_by_frame_id_or_left_unresolved() -> None:
    membership = {
        "G200-ego4d": [_frame("a", "G200-ego4d")],
        "R100": [_frame("a", "R100"), _frame("z", "R100")],
    }
    summary = ca.summarize_membership("R100", membership["R100"], ca.source_index(membership))

    assert summary["source_datasets"] == {"Ego4D": 1, "unresolved": 1}


def test_gold_cell_reports_thin_and_empty_classes() -> None:
    primary = {"a": _label("a", 2, True), "b": _label("b", 2, True), "x": _label("x", 0, False)}
    cell = ca.summarize_gold_cell({"a", "b", "c", "d"}, primary, retest_ids={"a", "c"})

    assert cell["n_human_primary"] == 2
    assert cell["n_unlabelled"] == 2
    assert cell["fraction_labelled"] == 0.5
    assert cell["n_retest_pairs"] == 1  # "c" has a retest but no primary: not a pair
    assert cell["hands_visible"] == {"0": 0, "1": 0, "2": 2}
    assert cell["empty_classes"] == ["hands_visible=0", "hands_visible=1", "manipulation=no"]


def test_a_judge_file_without_confidence_values_is_not_calibration_scorable() -> None:
    vendor = [{"frame_id": "a", "judge": "g", "status": "ok", "confidence": {"kind": "none", "value": None}}]
    live = [{"frame_id": "a", "judge": "q", "status": "ok", "confidence": {"kind": "logprob", "value": 0.9}}]

    assert not ca.summarize_judge_file("v.json", vendor)["supports_calibration"]
    assert ca.summarize_judge_file("l.json", live)["supports_calibration"]


def test_annotation_kind_is_present_only_when_a_matching_field_exists() -> None:
    kinds = {k["kind"]: k for k in ca.annotation_kinds({"labels": {"hands_visible", "task_confidences"}})}

    assert kinds["hand count (per frame)"]["present"]
    # `task_confidences` is a per-task confidence map on a judge response, not a task label.
    assert not kinds["task / activity label"]["present"]
    assert not kinds["3D pose / keypoints (needed for MPJPE)"]["present"]

    with_pose = {k["kind"]: k for k in ca.annotation_kinds({"x": {"hand_keypoints_3d"}})}
    assert with_pose["3D pose / keypoints (needed for MPJPE)"]["present"]


def test_sla_axis_grade_follows_the_kinds() -> None:
    axes = {a["axis"]: a["status"] for a in ca.sla_axes(ca.annotation_kinds({"x": {"hands_visible", "manipulation", "worker_id"}}))}

    assert axes == {"quality": "all", "diversity": "partial", "3D pose MPJPE": "none"}


def test_probe_tree_counts_workers_as_factory_worker_pairs_in_both_layouts() -> None:
    tree = probe.summarize_tree(
        [
            "README.md",
            "factory_001/workers/worker_001/a.tar",
            "factory_001/workers/worker_001/intrinsics.json",
            "factory_002/workers/worker_001/b.tar",
            "factory003/worker001/part000.tar",
            "factory003/worker001/intrinsics.json",
        ]
    )

    assert tree["n_factories"] == 3
    assert tree["n_worker_dirs_with_tar"] == 3
    assert tree["n_worker_dirs_with_intrinsics"] == 2
    assert tree["n_worker_dirs_with_tar_but_no_intrinsics"] == 1
    assert tree["n_tar_shards"] == 3


def _probe_payload(status_1m: int, control: int, listed_1m: bool = False) -> dict[str, Any]:
    listing = [{"id": "o/A", "gated": False, "head_sha": "aaa", "last_modified": None}]
    if listed_1m:
        listing.append({"id": "o/1M", "gated": False, "head_sha": "mmm", "last_modified": None})
    return {
        "retrieved_utc": "2000-01-01T00:00:00Z",
        "authenticated": False,
        "org_datasets": listing,
        "named_releases": [
            {"id": "o/A", "unauthenticated_http_status": 200},
            {"id": "o/1M", "unauthenticated_http_status": status_1m},
        ],
        "control": {"unauthenticated_http_status": control},
        "evaluation_parquet_footers": {
            "o/A": {"revision": "aaa", "parquets": [{"file": "f.parquet", "num_rows": 3, "columns": [{"name": "image", "type": "x"}]}]}
        },
        "raw_corpus_file_listings": {},
    }


def test_probe_summary_separates_listing_evidence_from_an_uninformative_status() -> None:
    summary = ca.summarize_probe(_probe_payload(401, 401), {"o/A": "old", "o/1M": None})
    by_repo = {r["repo"]: r for r in summary["releases"]}

    assert by_repo["o/1M"]["in_org_listing"] is False
    assert by_repo["o/1M"]["status_equals_control"] is True
    assert by_repo["o/1M"]["pin_is_head"] is None
    assert by_repo["o/A"]["pin_is_head"] is False  # the pin went stale: reported, not hidden
    assert summary["evaluation_parquet_schemas"][0]["has_frame_id"] is False


def test_probe_summary_reports_a_release_that_appears() -> None:
    """If the announced release is ever published, the ledger must say so, not keep the old line."""
    summary = ca.summarize_probe(_probe_payload(200, 401, listed_1m=True), {})
    by_repo = {r["repo"]: r for r in summary["releases"]}

    assert by_repo["o/1M"]["in_org_listing"] is True
    assert "absent" not in "\n".join(ca._render_probe(summary))


# ── the committed ledger ────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def committed() -> dict[str, Any]:
    with (_ROOT / "data" / "coverage_accounting.json").open() as handle:
        loaded: dict[str, Any] = json.load(handle)
    return loaded


@pytest.fixture(scope="module")
def fresh() -> dict[str, Any]:
    return ca.build(_ROOT)


def test_committed_ledger_equals_a_fresh_run(fresh: dict[str, Any]) -> None:
    assert (_ROOT / "data" / "coverage_accounting.json").read_text() == ca._dump(fresh)
    assert (_ROOT / "docs" / "COVERAGE-ACCOUNTING.md").read_text() == ca.render(fresh)
    assert ca.main(["--check"]) == 0


def test_every_manifest_is_accounted_for_and_tied_to_a_release(committed: dict[str, Any]) -> None:
    on_disk = sorted(p.stem for p in (_ROOT / "data" / "membership").glob("*.json"))
    assert sorted(committed["samples"]) == on_disk

    tied = sorted(n for r in committed["releases"] for n in r["membership_manifests"])
    assert tied == on_disk, "a manifest whose revision matches no pinned release is unaccounted for"


def test_capabilities_agree_with_the_analyses_the_repository_actually_ran(committed: dict[str, Any]) -> None:
    """The ledger's "can support" has to match what was done: H2's cluster bootstrap ran on the
    raw-corpus draws and nowhere else, and the ledger must say that is the only place it could."""
    clustered = sorted(n for n, s in committed["samples"].items() if s["supports"]["worker_clustered_interval"])
    assert clustered == ["S10k-S", "S10k-U"]

    for name in clustered:
        with (_ROOT / "data" / f"h2_design_effect.{name}.json").open() as handle:
            h2 = json.load(handle)
        assert h2["cluster_by"] == "worker_id"
        # The H2 run clusters over frames with a usable response, a subset of the draw.
        assert h2["clusters"]["n_clusters"] <= committed["samples"][name]["n_workers"]
        assert h2["n_frames_drawn"] == committed["samples"][name]["n_frames"]


def test_gold_cells_agree_with_the_analysis_file(committed: dict[str, Any]) -> None:
    with (_ROOT / "data" / "wave4_analysis.json").open() as handle:
        wave4 = json.load(handle)
    gold = committed["gold_sets"]

    assert sum(g["n_human_primary"] for g in gold.values()) == wave4["n_primary"]
    assert gold["G200-ego"]["n_human_primary"] == wave4["H5"]["egocentric"]["n"]
    assert gold["G200-epic"]["n_human_primary"] == wave4["H5"]["epic_kitchens"]["n"]
    assert committed["human_labels"]["n_primary_outside_gold_sets"] == 0
    for g in gold.values():
        assert sum(g["hands_visible"].values()) == g["n_human_primary"]
        assert sum(g["manipulation"].values()) == g["n_human_primary"]
        assert g["n_human_primary"] + g["n_unlabelled"] == g["n_gold_drawn"]


def test_noncoverage_the_documents_state_is_what_the_records_show(committed: dict[str, Any]) -> None:
    """AGENTS.md's published weaknesses, each held to a count rather than a sentence."""
    human = committed["human_labels"]
    assert human["n_raters"] == 1 and not human["supports_inter_rater_agreement"]  # one human rater

    axes = {a["axis"]: a["status"] for a in committed["sla_axes"]}
    assert axes["3D pose MPJPE"] == "none"  # MPJPE is not checkable
    assert axes["diversity"] == "partial"

    vendor = [f for f in committed["judge_label_files"] if "gemini-2.5-flash" in f["judges"]]
    assert vendor and not any(f["supports_calibration"] for f in vendor)  # their judge exposes no confidence

    by_key = {r["key"]: r for r in committed["releases"]}
    assert by_key["egocentric-1m"]["evidence_depth"] == "no committed artifact"
    assert by_key["egocentric-100k-raw"]["evidence_depth"] == "no committed artifact"
    assert by_key["egocentric-100k-evaluation"]["evidence_depth"] == "aggregate-only"
    assert not by_key["egocentric-10k-evaluation"]["samples_supporting"]["worker_clustered_interval"]


def test_committed_probe_matches_the_pins_and_the_corpus_check(committed: dict[str, Any]) -> None:
    """The dated upstream snapshot against two things recorded independently of it: the
    revisions this project pinned, and the corpus counts `check_corpus_manifest.py` holds."""
    import check_corpus_manifest as ccm

    up = committed["upstream_probe"]
    assert up is not None, "data/coverage_upstream_probe.json is not committed"
    pins = {r["repo"]: r for r in up["releases"]}
    for repo in ("builddotai/Egocentric-10K", "builddotai/Egocentric-10K-Evaluation", "builddotai/Egocentric-100K-Evaluation"):
        assert pins[repo]["pin_is_head"] is True
    assert pins["builddotai/Egocentric-1M"]["in_org_listing"] is False

    raw = up["raw_corpus_file_listings"]["builddotai/Egocentric-10K"]
    assert raw["n_tar_shards"] == ccm.EXPECTED_SHARDS
    assert raw["n_worker_dirs_with_tar"] == ccm.VERIFIED_WORKERS
    assert raw["n_worker_dirs_with_intrinsics"] == ccm.VERIFIED_WORKERS
    assert raw["n_factories"] == ccm.PUBLISHED_FACTORIES

    has_id = {(s["repo"], s["has_frame_id"]) for s in up["evaluation_parquet_schemas"]}
    assert has_id == {
        ("builddotai/Egocentric-10K-Evaluation", True),
        ("builddotai/Egocentric-100K-Evaluation", False),
    }


# ── mutations: the ledger must move when the records move ───────────────────────────────────


@pytest.fixture()
def tree(tmp_path: Path) -> Path:
    """A copy of just what the ledger reads, small enough to mutate freely."""
    for rel in ("data/labels", "data/gold_judged", "docs/upstream"):
        shutil.copytree(_ROOT / rel, tmp_path / rel)
    (tmp_path / "data" / "membership").mkdir(parents=True)
    for name in ("G200-ego", "G200-ego4d", "G200-epic", "R100"):
        shutil.copy(_ROOT / "data" / "membership" / f"{name}.json", tmp_path / "data" / "membership")
    return tmp_path


def _rewrite(path: Path, mutate: Any) -> None:
    data = json.loads(path.read_text())
    mutate(data)
    path.write_text(json.dumps(data))


def test_mutation_a_second_rater_turns_inter_rater_support_on(tree: Path) -> None:
    assert not ca.build(tree)["human_labels"]["supports_inter_rater_agreement"]

    shutil.copytree(tree / "data" / "labels" / "caio", tree / "data" / "labels" / "second")
    after = ca.build(tree)["human_labels"]

    assert after["n_raters"] == 2 and after["supports_inter_rater_agreement"]


def test_mutation_dropping_a_label_moves_the_gold_cell(tree: Path) -> None:
    before = ca.build(tree)["gold_sets"]
    gold_ego = {r["frame_id"] for r in json.loads((tree / "data/membership/G200-ego.json").read_text())}

    def drop_one(labels: list[dict[str, Any]]) -> None:
        index = next(i for i, r in enumerate(labels) if r["frame_id"] in gold_ego)
        del labels[index]

    _rewrite(tree / "data/labels/caio/primary.json", drop_one)
    after = ca.build(tree)["gold_sets"]

    assert after["G200-ego"]["n_human_primary"] == before["G200-ego"]["n_human_primary"] - 1
    assert after["G200-epic"] == before["G200-epic"]


def test_mutation_a_pose_field_flips_the_mpjpe_axis(tree: Path) -> None:
    def add_pose(frames: list[dict[str, Any]]) -> None:
        frames[0]["hand_pose_3d"] = [0.0, 0.0, 0.0]

    _rewrite(tree / "data/membership/G200-ego.json", add_pose)
    axes = {a["axis"]: a["status"] for a in ca.build(tree)["sla_axes"]}

    assert axes["3D pose MPJPE"] == "all"


def test_mutation_a_stale_ledger_fails_the_check(tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ca, "_ROOT", tree)
    (tree / "docs").mkdir(exist_ok=True)
    assert ca.main([]) == 0 and ca.main(["--check"]) == 0

    _rewrite(tree / "data/labels/caio/retest.json", lambda labels: labels.pop())

    assert ca.main(["--check"]) == 1


def test_the_frozen_inputs_are_read_and_never_written(tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ca, "_ROOT", tree)
    (tree / "docs").mkdir(exist_ok=True)
    inputs = sorted(p for p in tree.rglob("*") if p.is_file())
    before = {p: p.read_bytes() for p in inputs}

    assert ca.main([]) == 0

    assert {p: p.read_bytes() for p in inputs} == before
    written = sorted(p.relative_to(tree).as_posix() for p in tree.rglob("*") if p.is_file() and p not in before)
    assert written == ["data/coverage_accounting.json", "docs/COVERAGE-ACCOUNTING.md"]
