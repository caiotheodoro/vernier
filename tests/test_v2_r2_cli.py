"""The v2 follow-up's frozen inputs and the CLI paths that consume them (`docs/PREREG-V2.md`).

Three things are pinned here:

- the two blind manifests (`data/membership/V2-R2-153.json`, `V2-EXTRA-117.json`): frame
  identity only, reproducible from the frozen pools, covered by committed judge output;
- `scripts/human_labels_cli.py --frame-manifest` and `--min-separation-days`: the order rule,
  resumption, the retest gap, and the one-rater read path;
- the freeze itself: `docs/PREREG-V2.md` against its committed hash, and the manifest hashes
  the registration records against the manifest files.

Persistence is the real `HumanLabelStore` on `tmp_path`; only the image viewer, the image
fetch, the prompts and the clock are replaced.
"""

from __future__ import annotations

import ast
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import build_v2_r2_manifests as build_mod  # noqa: E402
import human_labels_cli as cli_mod  # noqa: E402

from vernier.labels.store import HumanLabelStore  # noqa: E402
from vernier.models import FrameRef, HumanLabel, PassType  # noqa: E402

_MEMBERSHIP = _REPO / "data" / "membership"
_R2_PATH = _MEMBERSHIP / "V2-R2-153.json"
_EXTRA_PATH = _MEMBERSHIP / "V2-EXTRA-117.json"
_PREREG = _REPO / "docs" / "PREREG-V2.md"
_PREREG_SHA = _REPO / "docs" / "PREREG-V2.md.sha256"
_NOW = datetime(2030, 1, 20, 12, 0, tzinfo=timezone.utc)


def _records(path: Path) -> list[dict[str, object]]:
    loaded: list[dict[str, object]] = json.loads(path.read_text())
    return loaded


def _ids(path: Path) -> list[str]:
    return [str(r["frame_id"]) for r in _records(path)]


def _frame(uid: str, sample: str = "G200-ego") -> FrameRef:
    return FrameRef(
        frame_id=f"uuid-{uid}",
        corpus="egocentric-10k",
        corpus_rev="deadbeef",
        factory_id=None,
        worker_id=None,
        clip_id=None,
        frame_index=0,
        timestamp_s=None,
        width=1920,
        height=1080,
        fps=None,
        codec=None,
        sample=sample,
        stratum="unstratified",
        why_no_provenance="test fixture",
    )


def _write_manifest(path: Path, frames: list[FrameRef]) -> Path:
    path.write_bytes(build_mod.render(frames))
    return path


def _label(frame_id: str, rater: str, pass_: PassType, at: datetime = _NOW) -> HumanLabel:
    payload: dict[str, object] = dict(
        frame_id=frame_id,
        rater=rater,
        pass_=pass_,
        rubric_rev="1.2.0",
        hands_visible=1,
        manipulation=True,
        edge_case=(),
        difficulty="easy",
        note="",
        labelled_at=at,
        seconds_spent=1,
    )
    return HumanLabel.model_validate(payload)


@pytest.fixture
def labelling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A label-store root on `tmp_path`, with the viewer, image fetch and clock stubbed."""
    root = tmp_path / "labels"
    monkeypatch.setattr(cli_mod, "_LABEL_STORE_ROOT", root)
    monkeypatch.setattr(cli_mod, "image_bytes_for", lambda f: b"\xff\xd8\xff fake jpeg")
    monkeypatch.setattr(cli_mod, "_show_frame", lambda image_bytes: None)
    monkeypatch.setattr(cli_mod, "_now", lambda: _NOW)
    return root


def _answer_forever(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every frame gets the same five answers: 1 hand, manipulation, no tags, easy, no note."""
    answers = ["1", "y", "", "easy", ""]
    state = {"i": 0}

    def _input(*_args: object) -> str:
        value = answers[state["i"] % len(answers)]
        state["i"] += 1
        return value

    monkeypatch.setattr("builtins.input", _input)


# --- the committed manifests -------------------------------------------------------------------


def test_manifests_rebuild_byte_identical_from_the_frozen_pools() -> None:
    """Seeded from the committed first manifest's own ids -- not R1's label file, which grows
    when R1 labels the extension -- so this holds before and after Stage 2."""
    already, extra = build_mod.build_manifests(_ids(_R2_PATH), _MEMBERSHIP)
    assert build_mod.render(already) == _R2_PATH.read_bytes()
    assert build_mod.render(extra) == _EXTRA_PATH.read_bytes()


def test_builder_check_mode_passes_on_the_committed_files(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(_REPO)
    assert build_mod.main(["--check"]) == 0


def test_manifest_sizes_are_the_registered_ones() -> None:
    r2, extra = _records(_R2_PATH), _records(_EXTRA_PATH)

    def _by_sample(records: list[dict[str, object]]) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in records:
            out[str(r["sample"])] = out.get(str(r["sample"]), 0) + 1
        return out

    assert _by_sample(r2) == {"G200-ego": 63, "G200-epic": 60, "G200-ego4d": 30}
    assert _by_sample(extra) == {"G200-ego": 57, "G200-epic": 60}
    for sample, target in build_mod.PER_ARM_TARGET.items():
        assert _by_sample(r2)[sample] + _by_sample(extra)[sample] == target == 120


def test_manifests_are_disjoint_and_free_of_duplicates() -> None:
    r2, extra = _ids(_R2_PATH), _ids(_EXTRA_PATH)
    assert len(set(r2)) == len(r2) and len(set(extra)) == len(extra)
    assert not set(r2) & set(extra)


@pytest.mark.parametrize("path", [_R2_PATH, _EXTRA_PATH], ids=["V2-R2-153", "V2-EXTRA-117"])
def test_manifest_records_are_bare_frame_refs_with_no_label_field(path: Path) -> None:
    allowed = set(FrameRef.model_fields)
    for record in _records(path):
        assert set(record) == allowed
        assert not set(record) & build_mod.FORBIDDEN_FIELDS
    for answer_field in ("hands_visible", "manipulation", "note", "notes"):
        assert answer_field in build_mod.FORBIDDEN_FIELDS
        assert f'"{answer_field}"' not in path.read_text()
    build_mod.assert_blind(path.read_bytes())


def test_manifest_records_equal_the_frozen_pool_records() -> None:
    """Nothing in a manifest record was invented or altered: each is the frozen pool's record."""
    pool = {
        str(r["frame_id"]): r
        for sample in build_mod.GOLD_SAMPLES
        for r in _records(_MEMBERSHIP / f"{sample}.json")
    }
    for record in _records(_R2_PATH) + _records(_EXTRA_PATH):
        assert record == pool[str(record["frame_id"])]


def test_first_manifest_is_sorted_and_carries_no_trace_of_r1_label_order() -> None:
    records = _records(_R2_PATH)
    keys = [(str(r["sample"]), str(r["frame_id"])) for r in records]
    assert keys == sorted(keys)


def test_extension_is_the_next_frames_in_frozen_order() -> None:
    labelled = set(_ids(_R2_PATH))
    expected: list[str] = []
    for sample, target in build_mod.PER_ARM_TARGET.items():
        pool = _ids(_MEMBERSHIP / f"{sample}.json")
        have = sum(1 for fid in pool if fid in labelled)
        expected += [fid for fid in pool if fid not in labelled][: target - have]
    assert _ids(_EXTRA_PATH) == expected


def test_r1_primary_labels_cover_the_first_manifest_and_nothing_outside_both() -> None:
    r1 = set(build_mod.r1_primary_frame_ids(_REPO / "data" / "labels" / "caio" / "primary.json"))
    assert set(_ids(_R2_PATH)) <= r1
    assert r1 <= set(_ids(_R2_PATH)) | set(_ids(_EXTRA_PATH))


def test_every_manifest_frame_is_covered_by_committed_judge_output(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(_REPO)
    already, extra = build_mod.build_manifests(_ids(_R2_PATH))
    assert len(already) + len(extra) == 270
    assert build_mod.coverage_gaps(already + extra) == []


def test_coverage_check_reports_a_frame_with_no_judge_output(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(_REPO)
    gaps = build_mod.coverage_gaps([_frame("not-a-real-frame")])
    assert any("uuid-not-a-real-frame" in gap for gap in gaps)


def test_builder_needs_only_frame_id_from_the_label_file(tmp_path: Path) -> None:
    """A label file stripped to `frame_id` alone builds the same manifests: no answer is read."""
    stripped = tmp_path / "primary.json"
    stripped.write_text(json.dumps([{"frame_id": fid} for fid in reversed(_ids(_R2_PATH))]))
    already, extra = build_mod.build_manifests(build_mod.r1_primary_frame_ids(stripped), _MEMBERSHIP)
    assert build_mod.render(already) == _R2_PATH.read_bytes()
    assert build_mod.render(extra) == _EXTRA_PATH.read_bytes()


def test_assert_blind_rejects_a_record_carrying_an_answer() -> None:
    record = _records(_R2_PATH)[0] | {"manipulation": True}
    with pytest.raises(build_mod.ManifestError, match="label fields"):
        build_mod.assert_blind(json.dumps([record]).encode())


def test_builder_refuses_to_replace_a_frozen_manifest_with_different_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What happens if someone reruns the builder after R1 has labelled part of the extension."""
    monkeypatch.chdir(_REPO)
    scratch = tmp_path / "membership"
    scratch.mkdir()
    for path in (_R2_PATH, _EXTRA_PATH):
        (scratch / path.name).write_bytes(path.read_bytes())
    grown = tmp_path / "primary.json"
    grown.write_text(json.dumps([{"frame_id": fid} for fid in _ids(_R2_PATH) + _ids(_EXTRA_PATH)[:5]]))
    monkeypatch.setattr(build_mod, "_R1_PRIMARY_LABELS", grown)
    real_root = build_mod._MEMBERSHIP_ROOT

    def _build_from_real_pools(labelled_ids: list[str], membership_root: Path = real_root) -> object:
        return real_build(labelled_ids, real_root)

    real_build = build_mod.build_manifests
    monkeypatch.setattr(build_mod, "build_manifests", _build_from_real_pools)
    monkeypatch.setattr(build_mod, "_MEMBERSHIP_ROOT", scratch)

    with pytest.raises(build_mod.ManifestError, match="frozen by docs/PREREG-V2.md"):
        build_mod.main([])
    assert (scratch / _R2_PATH.name).read_bytes() == _R2_PATH.read_bytes()
    assert (scratch / _EXTRA_PATH.name).read_bytes() == _EXTRA_PATH.read_bytes()


# --- the freeze ----------------------------------------------------------------------------------


def test_prereg_v2_matches_its_committed_sha256() -> None:
    digest, name = _PREREG_SHA.read_text().split()
    assert name == "docs/PREREG-V2.md"
    assert hashlib.sha256(_PREREG.read_bytes()).hexdigest() == digest


@pytest.mark.parametrize("path", [_R2_PATH, _EXTRA_PATH], ids=["V2-R2-153", "V2-EXTRA-117"])
def test_prereg_v2_records_the_manifest_hash(path: Path) -> None:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    row = next(line for line in _PREREG.read_text().splitlines() if f"`data/membership/{path.name}`" in line and "|" in line)
    assert f"`{digest}`" in row


def test_prereg_v2_names_the_three_rules_and_their_thresholds() -> None:
    text = _PREREG.read_text()
    for heading in ("## R2-G1:", "## R2-G2:", "## M-V2:"):
        assert heading in text
    assert "AC1 ≥ 0.70 on both tasks" in text
    assert "`U < +6.62`" in text and "`L > 0`" in text
    assert "There is no optional stopping" in text


def test_prereg_published_margin_is_the_committed_artifacts() -> None:
    margin = json.loads((_REPO / "data" / "margin_exploratory.json").read_text())
    cell = margin["vendor_full_arm"]["comparisons"]["egocentric-10k_minus_epic-kitchens-100"]["manipulation"]
    assert f"+{cell['published_margin_pp']:.2f} pp" in _PREREG.read_text()
    assert cell["left"]["n_unlabelled"] == cell["right"]["n_unlabelled"] == 9800
    cluster = json.loads((_REPO / "data" / "cluster_posthoc.json").read_text())
    assert f"`K = {cluster['evaluation_cluster_sensitivity']['epic_participants_K']}`" in _PREREG.read_text()


# --- the CLI stays blind -------------------------------------------------------------------------


@pytest.mark.parametrize("script", ["human_labels_cli.py", "build_v2_r2_manifests.py"])
def test_script_never_imports_judges(script: str) -> None:
    tree = ast.parse((_REPO / "scripts" / script).read_text())
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            imported.append(node.module or "")
    assert imported
    assert not [name for name in imported if "judges" in name]


def test_manifest_path_opens_only_the_named_raters_store(
    labelling: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1 has labelled every manifest frame. R2's run must neither see that nor look for it."""
    frames = [_frame(str(i)) for i in range(6)]
    manifest = _write_manifest(tmp_path / "V2-TEST.json", frames)
    r1_store = HumanLabelStore(labelling / "caio")
    for frame in frames:
        r1_store.write(_label(frame.frame_id, "caio", "primary"))

    opened: list[Path] = []

    class _RecordingStore(HumanLabelStore):
        def __init__(self, path: Path) -> None:
            opened.append(path)
            super().__init__(path)

    monkeypatch.setattr(cli_mod, "HumanLabelStore", _RecordingStore)
    _answer_forever(monkeypatch)

    assert len(cli_mod._manifest_pending_frames(manifest, "primary", "r2")) == len(frames)
    assert cli_mod.main(["--rater", "r2", "--pass", "primary", "--frame-manifest", str(manifest)]) == 0

    assert opened and set(opened) == {labelling / "r2"}
    assert len(HumanLabelStore(labelling / "r2").read_pass("primary")) == len(frames)
    assert len(r1_store.read_pass("primary")) == len(frames)


@pytest.mark.parametrize("rater", ["../caio", "caio/../r2", "..", ".", "", " r2", "a\\b"])
def test_rater_id_that_could_name_another_directory_is_refused(
    rater: str, labelling: Path, tmp_path: Path
) -> None:
    manifest = _write_manifest(tmp_path / "V2-TEST.json", [_frame("0")])
    with pytest.raises(SystemExit):
        cli_mod.main(["--rater", rater, "--pass", "primary", "--frame-manifest", str(manifest)])
    assert not labelling.exists() or not list(labelling.iterdir())


def test_manifest_carrying_a_label_field_does_not_load(tmp_path: Path) -> None:
    record = json.loads(build_mod.render([_frame("0")]))[0] | {"hands_visible": 2}
    leaky = tmp_path / "leaky.json"
    leaky.write_text(json.dumps([record]))
    with pytest.raises(ValueError):
        cli_mod._load_frame_manifest(leaky)


def test_empty_or_duplicated_manifest_does_not_load(tmp_path: Path) -> None:
    empty = tmp_path / "empty.json"
    empty.write_text("[]")
    with pytest.raises(ValueError, match="empty"):
        cli_mod._load_frame_manifest(empty)
    duplicated = _write_manifest(tmp_path / "dup.json", [_frame("0"), _frame("0")])
    with pytest.raises(ValueError, match="more than once"):
        cli_mod._load_frame_manifest(duplicated)


# --- --frame-manifest: order and resumption ---------------------------------------------------


def test_manifest_order_is_a_permutation_seeded_on_rater_pass_and_stem(tmp_path: Path) -> None:
    frames = [_frame(str(i)) for i in range(40)]
    manifest = tmp_path / "V2-TEST.json"
    order = [f.frame_id for f in cli_mod._manifest_order(frames, manifest, "primary", "r2")]

    assert sorted(order) == sorted(f.frame_id for f in frames)
    assert order != sorted(order)
    assert order == [f.frame_id for f in cli_mod._manifest_order(frames, manifest, "primary", "r2")]
    assert order == [f.frame_id for f in cli_mod._manifest_order(frames[::-1], manifest, "primary", "r2")]
    assert order != [f.frame_id for f in cli_mod._manifest_order(frames, manifest, "primary", "caio")]
    assert order != [f.frame_id for f in cli_mod._manifest_order(frames, manifest, "retest", "r2")]
    assert order != [f.frame_id for f in cli_mod._manifest_order(frames, tmp_path / "OTHER.json", "primary", "r2")]


def test_manifest_order_uses_the_documented_seed_string(tmp_path: Path) -> None:
    import random

    frames = [_frame(str(i)) for i in range(40)]
    expected = sorted(frames, key=lambda f: f.frame_id)
    random.Random("777:r2:primary:V2-R2-153").shuffle(expected)
    assert cli_mod._manifest_order(frames, tmp_path / "V2-R2-153.json", "primary", "r2") == expected


def test_real_manifest_presents_all_153_frames_to_r2_in_a_shuffled_order(labelling: Path) -> None:
    pending = cli_mod._manifest_pending_frames(_R2_PATH, "primary", "r2")
    assert sorted(f.frame_id for f in pending) == sorted(_ids(_R2_PATH))
    assert [f.frame_id for f in pending] != _ids(_R2_PATH)


def test_manifest_run_labels_exactly_the_manifest_then_stops(
    labelling: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    frames = [_frame(str(i)) for i in range(7)]
    manifest = _write_manifest(tmp_path / "V2-TEST.json", frames)
    _answer_forever(monkeypatch)

    assert cli_mod.main(["--rater", "r2", "--pass", "primary", "--frame-manifest", str(manifest)]) == 0

    written = HumanLabelStore(labelling / "r2").read_pass("primary")
    expected = [f.frame_id for f in cli_mod._manifest_order(frames, manifest, "primary", "r2")]
    assert [label.frame_id for label in written] == expected
    assert {label.rater for label in written} == {"r2"}
    assert cli_mod._label_one_frame("r2", "primary", frame_manifest=manifest) is False


def test_manifest_run_resumes_where_it_stopped_in_the_same_order(
    labelling: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    frames = [_frame(str(i)) for i in range(9)]
    manifest = _write_manifest(tmp_path / "V2-TEST.json", frames)
    _answer_forever(monkeypatch)
    argv = ["--rater", "r2", "--pass", "primary", "--frame-manifest", str(manifest)]

    cli_mod.main([*argv, "--stop-after", "4"])
    assert len(HumanLabelStore(labelling / "r2").read_pass("primary")) == 4
    cli_mod.main(argv)

    written = [label.frame_id for label in HumanLabelStore(labelling / "r2").read_pass("primary")]
    assert written == [f.frame_id for f in cli_mod._manifest_order(frames, manifest, "primary", "r2")]


def test_manifest_run_never_offers_a_frame_outside_the_manifest(
    labelling: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`next_frame` (the whole-pool path) must not be reached at all under `--frame-manifest`."""
    manifest = _write_manifest(tmp_path / "V2-TEST.json", [_frame("0"), _frame("1")])

    def _forbidden(**_kwargs: object) -> FrameRef:
        raise AssertionError("whole-pool next_frame called under --frame-manifest")

    monkeypatch.setattr(cli_mod, "next_frame", _forbidden)
    _answer_forever(monkeypatch)
    cli_mod.main(["--rater", "r2", "--pass", "primary", "--frame-manifest", str(manifest)])
    written = {label.frame_id for label in HumanLabelStore(labelling / "r2").read_pass("primary")}
    assert written == {"uuid-0", "uuid-1"}


def test_manifest_retest_is_limited_to_frames_this_rater_primary_labelled(
    labelling: Path, tmp_path: Path
) -> None:
    frames = [_frame(str(i)) for i in range(5)]
    manifest = _write_manifest(tmp_path / "V2-TEST.json", frames)
    store = HumanLabelStore(labelling / "r2")
    for frame in frames[:2]:
        store.write(_label(frame.frame_id, "r2", "primary"))
    HumanLabelStore(labelling / "caio").write(_label(frames[4].frame_id, "caio", "primary"))

    pending = {f.frame_id for f in cli_mod._manifest_pending_frames(manifest, "retest", "r2")}
    assert pending == {frames[0].frame_id, frames[1].frame_id}


# --- --min-separation-days ---------------------------------------------------------------------


def _primary_at(root: Path, rater: str, ages_days: dict[str, float]) -> None:
    store = HumanLabelStore(root / rater)
    for frame_id, age in ages_days.items():
        store.write(_label(frame_id, rater, "primary", at=_NOW - timedelta(days=age)))


def test_separation_withholds_frames_labelled_too_recently(labelling: Path, tmp_path: Path) -> None:
    frames = [_frame(str(i)) for i in range(4)]
    manifest = _write_manifest(tmp_path / "V2-TEST.json", frames)
    _primary_at(labelling, "r2", {"uuid-0": 8.0, "uuid-1": 7.0, "uuid-2": 6.99, "uuid-3": 0.1})

    pending = cli_mod._manifest_pending_frames(manifest, "retest", "r2")
    eligible, next_eligible = cli_mod._separated_frames(pending, "r2", 7.0, _NOW)

    assert {f.frame_id for f in eligible} == {"uuid-0", "uuid-1"}
    assert next_eligible == _NOW - timedelta(days=6.99) + timedelta(days=7)


def test_separation_run_labels_only_eligible_frames_and_says_when_the_rest_open(
    labelling: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    frames = [_frame(str(i)) for i in range(3)]
    manifest = _write_manifest(tmp_path / "V2-TEST.json", frames)
    _primary_at(labelling, "r2", {"uuid-0": 10.0, "uuid-1": 1.0, "uuid-2": 2.0})
    _answer_forever(monkeypatch)

    argv = ["--rater", "r2", "--pass", "retest", "--frame-manifest", str(manifest), "--min-separation-days", "7"]
    assert cli_mod.main(argv) == 0

    retest = HumanLabelStore(labelling / "r2").read_pass("retest")
    assert [label.frame_id for label in retest] == ["uuid-0"]
    out = capsys.readouterr().out
    assert "no frame is retestable yet: 2 pending" in out
    assert (_NOW + timedelta(days=5)).isoformat(timespec="seconds") in out


def test_separation_applies_to_retest_from_primary_too(
    labelling: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    by_id = {"uuid-0": _frame("0"), "uuid-1": _frame("1")}
    monkeypatch.setattr(cli_mod, "_frames_by_id", lambda frame_ids: {k: v for k, v in by_id.items() if k in frame_ids})
    _primary_at(labelling, "r2", {"uuid-0": 30.0, "uuid-1": 0.5})
    _answer_forever(monkeypatch)

    argv = ["--rater", "r2", "--pass", "retest", "--retest-from-primary", "--min-separation-days", "7"]
    assert cli_mod.main(argv) == 0
    assert [label.frame_id for label in HumanLabelStore(labelling / "r2").read_pass("retest")] == ["uuid-0"]


def test_zero_separation_withholds_nothing(labelling: Path, tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path / "V2-TEST.json", [_frame("0")])
    _primary_at(labelling, "r2", {"uuid-0": 0.0})
    pending = cli_mod._manifest_pending_frames(manifest, "retest", "r2")
    assert cli_mod._separated_frames(pending, "r2", 0.0, _NOW) == (pending, None)


# --- argument validation ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "extra",
    [
        ["--pass", "primary", "--frame-manifest", "{m}", "--sample", "G200-ego"],
        ["--pass", "retest", "--frame-manifest", "{m}", "--retest-from-primary"],
        ["--pass", "primary", "--frame-manifest", "{m}", "--min-separation-days", "7"],
        ["--pass", "retest", "--min-separation-days", "7"],
        ["--pass", "retest", "--frame-manifest", "{m}", "--min-separation-days", "-1"],
        ["--pass", "retest", "--frame-manifest", "{m}", "--min-separation-days", "nan"],
        ["--pass", "retest", "--frame-manifest", "{m}", "--min-separation-days", "inf"],
        ["--pass", "primary", "--frame-manifest", "{missing}"],
    ],
)
def test_invalid_v2_argument_combinations_are_rejected(extra: list[str], labelling: Path, tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path / "V2-TEST.json", [_frame("0")])
    argv = [a.format(m=manifest, missing=tmp_path / "nope.json") for a in extra]
    with pytest.raises(SystemExit) as exc:
        cli_mod.main(["--rater", "r2", *argv])
    assert exc.value.code == 2


def test_main_passes_v2_options_through_and_leaves_the_old_call_shape_alone(
    labelling: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = _write_manifest(tmp_path / "V2-TEST.json", [_frame("0")])
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []

    def _fake(*args: object, **kwargs: object) -> bool:
        calls.append((args, kwargs))
        return False

    monkeypatch.setattr(cli_mod, "_label_one_frame", _fake)
    cli_mod.main(["--rater", "r2", "--pass", "primary"])
    cli_mod.main(["--rater", "r2", "--pass", "primary", "--frame-manifest", str(manifest)])
    cli_mod.main(
        ["--rater", "r2", "--pass", "retest", "--frame-manifest", str(manifest), "--min-separation-days", "7"]
    )

    assert calls[0] == (("r2", "primary", None, False), {})
    assert calls[1] == (("r2", "primary", None, False), {"frame_manifest": manifest})
    assert calls[2] == (("r2", "retest", None, False), {"frame_manifest": manifest, "min_separation_days": 7.0})
