"""`scripts/check_registered_boundaries.py` (D118): the committed tree passes, and each way a
post-hoc diagnostic could change a registered verdict unseen is refused.

Every mutation is made in a copy of the files the gate reads; the committed tree is not touched.
The last two tests run the real card, Space and paper generators in a copy of the repository
with the post-hoc artifacts removed or their verdict-shaped fields flipped, and require the
outputs that state registered verdicts to come out byte for byte the same.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import check_registered_boundaries as gate  # noqa: E402
import check_reproduction  # noqa: E402
from distill_rung1 import REGISTERED_RECORD_PATH, refusal_to_replace_registered_record  # noqa: E402

_H6 = "data/rung1_distillation.json"
_ALL = "data/h6_all_labels_posthoc.json"


def _tracked() -> list[str]:
    return gate.tracked_files(_ROOT)


@pytest.fixture(scope="module")
def tracked() -> list[str]:
    return _tracked()


def _mirror(tmp: Path, tracked: list[str]) -> list[str]:
    """Copy what the gate reads: data/ outside the frozen directories, the sources, the outputs."""
    wanted = [
        p for p in tracked
        if (p.startswith("data/") and not gate._is_frozen_data(p))
        or p in (gate.CARD, gate.SPACE_STATS, gate.LOCK, gate.REPORT_JSON, gate.REPORT_MD, "Makefile")
        or p.startswith(("scripts/", "src/vernier/", "cloud/"))
    ]
    wanted += [p for p in (gate.LOCK, gate.REPORT_JSON, gate.REPORT_MD) if p not in wanted]
    for rel in wanted:
        (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_ROOT / rel, tmp / rel)
    return wanted


def _edit(root: Path, rel: str, change: Callable[[Any], None]) -> None:
    payload = json.loads((root / rel).read_text())
    change(payload)
    (root / rel).write_text(json.dumps(payload, indent=2))


def _findings(root: Path, tracked: list[str]) -> list[str]:
    return gate.audit(root, tracked)[1]


def test_the_committed_tree_passes_and_the_report_is_current() -> None:
    assert gate.main([]) == 0
    payload, findings = gate.audit(_ROOT, _tracked())
    assert findings == []
    assert (_ROOT / gate.REPORT_JSON).read_text() == gate.render_json(payload)
    assert (_ROOT / gate.REPORT_MD).read_text() == gate.render_md(payload)


def test_the_lock_verifies_with_sha256sum_alone() -> None:
    proc = subprocess.run(["sha256sum", "-c", "--quiet", gate.LOCK], cwd=_ROOT, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_mirror_of_the_committed_tree_passes(tmp_path: Path, tracked: list[str]) -> None:
    assert _findings(tmp_path, _mirror(tmp_path, tracked)) == []


Mutation = tuple[str, Callable[[Path], object], str]


def _append(rel: str, text: str) -> Callable[[Path], None]:
    def apply(root: Path) -> None:
        with (root / rel).open("a") as handle:
            handle.write(text)
    return apply


def _json(rel: str, change: Callable[[Any], None]) -> Callable[[Path], None]:
    return lambda root: _edit(root, rel, change)


def _set(dotted: str, value: Any) -> Callable[[Any], None]:
    def change(payload: Any) -> None:
        *parents, leaf = dotted.split(".")
        for part in parents:
            payload = payload.setdefault(part, {})
        payload[leaf] = value
    return change


def _card_claim(prefix: str, change: Callable[[dict[str, Any]], None]) -> Callable[[Any], None]:
    def apply(card: Any) -> None:
        claim = next(c for c in card["claims"] if c["statement"].startswith(prefix))
        change(claim)
    return apply


_MUTATIONS: list[Mutation] = [
    ("h6 record verdict flipped", _json(_H6, _set("holds", True)), "data/rung1_distillation.json: locked at"),
    ("h2 arm verdict flipped", _json("data/h2_design_effect.S10k-U.json", _set("h2_holds", True)), "the records disagree on `h2_holds`"),
    ("h2 responses edited", _append("data/h2_design_effect.S10k-S.S10k-S.responses.jsonl", "\n"), "responses.jsonl: locked at"),
    ("probe replaced", _append("data/rung1_probe.joblib", "x"), "data/rung1_probe.joblib: locked at"),
    ("h1 record edited", _append("data/e2_full_n10000.json", "\n"), "data/e2_full_n10000.json: locked at"),
    ("post-hoc label dropped", _json("data/cluster_posthoc.json", lambda p: p.pop("status")), "its `status` field is not 'post_hoc'"),
    ("post-hoc relabelled registered", _json(_ALL, _set("estimand", "registered")), "its `estimand` field is not"),
    ("registered record given a post-hoc label", _json(_H6, _set("status", "post_hoc")), "carries the post-hoc label field"),
    ("mixed section label dropped", _json("data/wave4_analysis.json", _set("vendor_agreement_and_h5.status", "registered")), "does not say `status: post_hoc`"),
    ("copy of the verdict altered", _json("data/h6_negative_diagnostics.json", _set("h6_verdict_unchanged.holds", True)), "the registered H6 record says False"),
    ("copy in uncertainty altered", _json("data/uncertainty_sensitivity.json", _set("abstention_calibration.probe_abstention.registered_result.floor_reached", True)), "the registered H6 record says False"),
    ("post-hoc run says H6 holds", _json(_ALL, _set("all_labels_run.holds", True)), "no decision acknowledges it"),
    ("post-hoc vendor arm says H5 holds", _json("data/wave4_analysis.json", _set("vendor_agreement_and_h5.H5.holds", True)), "no decision acknowledges it"),
    ("acknowledged divergence gone", _json(_ALL, _set("all_labels_run.floor_reached", False)), "it no longer does; remove the acknowledgement"),
    ("undeclared verdict field", _json("data/cluster_posthoc.json", _set("rerun.h2_holds", True)), "verdict-shaped field `rerun.h2_holds`"),
    ("undeclared verdict field in a supporting file", _json("data/judge_test_retest.json", _set("summary.holds", True)), "verdict-shaped field `summary.holds`"),
    ("new lookalike of the H6 record", _json("data/h6_a8_predictions.json", lambda p: p.update(holds=True, floor_reached=True)), "is not declared in LOOKALIKES"),
    ("lookalike overwritten with the record", lambda root: shutil.copyfile(root / _H6, root / "data/h6_all_labels_refit_check.json"), "byte-identical to the registered record"),
    ("card generator names a post-hoc file", _append("scripts/emit_card.py", '\n_X = "data/h6_all_labels_posthoc.json"\n'), "scripts/emit_card.py: on the path of a registered verdict"),
    ("space exporter names a post-hoc file", _append("scripts/export_space_data.py", '\n_X = "uncertainty_sensitivity.json"\n'), "scripts/export_space_data.py: on the path"),
    ("package names a post-hoc file", _append("src/vernier/models.py", '\n_X = "cluster_posthoc.json"\n'), "src/vernier/models.py: on the path"),
    ("another script reads the lookalike", _append("scripts/export_hf_dataset.py", '\n_X = "h6_all_labels_refit_check.json"\n'), "only scripts/h6_all_labels_posthoc.py"),
    ("card cites a post-hoc file", _json(gate.CARD, _card_claim("H6", lambda c: c.update(record_ref=_ALL + "#all_labels_run"))), "a claim cites the post-hoc artifact"),
    ("card says H6 holds", _json(gate.CARD, _card_claim("H6", lambda c: c.update(statement=c["statement"].replace("does not hold", "holds")))), "the claim does not say so"),
    ("card says H2 holds", _json(gate.CARD, _card_claim("H2", lambda c: c.update(statement=c["statement"].replace("H2 does NOT hold", "H2 holds")))), "the claim does not say so"),
    ("space says H2 holds", _json(gate.SPACE_STATS, _set("h2.holds", True)), "h2.holds is True"),
    ("space changes the H2 threshold", _json(gate.SPACE_STATS, _set("h2.threshold", 1.5)), "h2.threshold is 1.5"),
    ("post-hoc script repins the record", lambda root: (root / gate.H6_POSTHOC_SCRIPT).write_text((root / gate.H6_POSTHOC_SCRIPT).read_text().replace('REGISTERED_RECORD_SHA256 = "5', 'REGISTERED_RECORD_SHA256 = "6')), "is not the one in"),
    ("lock line deleted", lambda root: (root / gate.LOCK).write_text("".join(line for line in (root / gate.LOCK).read_text().splitlines(keepends=True) if _H6 not in line)), "registered, but has no line"),
]


@pytest.mark.parametrize("mutation", _MUTATIONS, ids=[m[0] for m in _MUTATIONS])
def test_each_mutation_is_refused(tmp_path: Path, tracked: list[str], mutation: Mutation) -> None:
    _name, apply, expected = mutation
    mirrored = _mirror(tmp_path, tracked)
    apply(tmp_path)
    findings = _findings(tmp_path, mirrored)
    assert any(expected in finding for finding in findings), findings


def test_an_unclassified_artifact_is_refused(tmp_path: Path, tracked: list[str]) -> None:
    mirrored = _mirror(tmp_path, tracked)
    (tmp_path / "data/h2_factory_rerun.json").write_text('{"h2_holds": true}')
    findings = _findings(tmp_path, [*mirrored, "data/h2_factory_rerun.json"])
    assert any("data/h2_factory_rerun.json: tracked under data/ and not classified" in f for f in findings)


def test_write_adds_a_line_but_never_replaces_one(tmp_path: Path, tracked: list[str]) -> None:
    mirrored = _mirror(tmp_path, tracked)
    before = (tmp_path / gate.LOCK).read_text()
    _edit(tmp_path, _H6, _set("holds", True))
    assert gate.write_lock(tmp_path) == 0
    assert (tmp_path / gate.LOCK).read_text() == before
    assert any("locked at" in f for f in _findings(tmp_path, mirrored))
    (tmp_path / gate.LOCK).write_text("".join(line for line in before.splitlines(keepends=True) if "e5_full" not in line))
    assert gate.write_lock(tmp_path) == 1
    assert (tmp_path / gate.LOCK).read_text() == before


def _git(root: Path, *args: str) -> None:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    subprocess.run(["git", "-C", str(root), "-c", "commit.gpgsign=false", *args], check=True, capture_output=True, env=env)


def test_base_check_refuses_a_changed_record_even_with_a_rewritten_lock(tmp_path: Path, tracked: list[str]) -> None:
    _mirror(tmp_path, tracked)
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "tag", "base")
    assert gate.check_against_base(tmp_path, "base") == []
    _edit(tmp_path, _H6, _set("holds", True))
    lock = tmp_path / gate.LOCK
    lock.write_text("".join(
        f"{gate.sha256(tmp_path / _H6)}  {_H6}\n" if line.endswith(f"  {_H6}\n") else line
        for line in lock.read_text().splitlines(keepends=True)
    ))
    _git(tmp_path, "commit", "-qam", "flip the verdict and rewrite the lock")
    assert gate.check_lock(tmp_path)[0] == []  # the work-tree check alone is satisfied
    findings = gate.check_against_base(tmp_path, "base")
    assert any(f.startswith(f"{_H6}: a registered record") for f in findings)
    assert any("line removed or rewritten since base" in f for f in findings)


def test_reproduction_steps_may_not_rewrite_a_registered_record(tmp_path: Path) -> None:
    assert set(check_reproduction.PROTECTED) == set(gate.locked_paths()) - set(gate.LOOKALIKES)
    (tmp_path / "data").mkdir()
    (tmp_path / "out.json").write_text("{}")
    (tmp_path / _H6).write_text('{"holds": false}')
    (tmp_path / "step.py").write_text(
        "from pathlib import Path\nPath('out.json').write_text('{}')\n"
        f"Path('{_H6}').write_text('{{\"holds\": true}}')\n"
    )
    step = check_reproduction.Step("post-hoc", ("step.py",), ("out.json",))
    result = check_reproduction.run_step(step, tmp_path, keep=True, protected=(_H6,))
    assert not result.ok
    assert any(d.startswith(_H6) for d in result.drifted)
    assert json.loads((tmp_path / _H6).read_text()) == {"holds": False}  # put back, even with keep


def test_a_run_on_other_gold_may_not_replace_the_registered_h6_record(tmp_path: Path) -> None:
    record = json.loads((_ROOT / REGISTERED_RECORD_PATH).read_text())
    n_cal, n_eval = record["n_calibration_gold"], record["n_eval_gold"]
    registered = _ROOT / REGISTERED_RECORD_PATH
    assert refusal_to_replace_registered_record(registered, n_cal, n_eval, registered) is None
    refusal = refusal_to_replace_registered_record(registered, n_cal + 30, n_eval + 30, registered)
    assert refusal is not None and "registered H6 record" in refusal and f"--first-n-gold {n_cal + n_eval}" in refusal
    assert refusal_to_replace_registered_record(tmp_path / "other.json", n_cal + 30, n_eval + 30, registered) is None
    assert refusal_to_replace_registered_record(tmp_path / "absent.json", 1, 1, tmp_path / "absent.json") is None


def test_the_gate_is_the_last_step_of_validate_and_in_the_ci_freeze_step() -> None:
    makefile = (_ROOT / "Makefile").read_text()
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert validate.split("##")[0].split()[-1] == "check-registered-boundaries"
    workflow = (_ROOT / ".github/workflows/ci.yml").read_text()
    assert 'python scripts/check_registered_boundaries.py --base "$base"' in workflow


def _copy_repository(tmp: Path, tracked: list[str]) -> None:
    for rel in [*tracked, gate.LOCK, gate.REPORT_JSON, gate.REPORT_MD]:
        if rel.startswith(("space/public/thumbs", "space/src", "docs/upstream", ".github")):
            continue
        (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_ROOT / rel, tmp / rel)


def _run(root: Path, *argv: str, ok: tuple[int, ...] = (0,)) -> None:
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
    proc = subprocess.run([sys.executable, *argv], cwd=root, env=env, capture_output=True, text=True, check=False)
    assert proc.returncode in ok, (argv, proc.stdout[-2000:], proc.stderr[-2000:])


_CARD_RC = (0, 1)  # emit_card exits 1 while the verdict is NOT_VERIFIED; the bytes decide


@pytest.mark.skipif(sys.version_info[:2] != (3, 11), reason="byte identity is claimed on Python 3.11 only (D102)")
def test_card_space_and_model_card_do_not_read_any_post_hoc_artifact(tmp_path: Path, tracked: list[str]) -> None:
    """With every post-hoc file deleted, the outputs that state registered verdicts are unchanged."""
    _copy_repository(tmp_path, tracked)
    for derived in gate.DERIVED:
        if derived.kind == "post_hoc":
            (tmp_path / derived.path).unlink()
    _run(tmp_path, "scripts/emit_card.py", ok=_CARD_RC)
    _run(tmp_path, "scripts/export_space_data.py", "--stats-only")
    _run(tmp_path, "scripts/export_hf_model.py")
    assert (tmp_path / gate.CARD).read_bytes() == (_ROOT / gate.CARD).read_bytes()
    assert (tmp_path / gate.SPACE_STATS).read_bytes() == (_ROOT / gate.SPACE_STATS).read_bytes()
    exported = json.loads((tmp_path / "hf/model/rung1_distillation.json").read_text())
    assert exported == json.loads((_ROOT / _H6).read_text())


def _flip_verdict_fields(obj: Any) -> int:
    flipped = 0
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in gate.VERDICT_KEYS and isinstance(value, bool):
                obj[key] = not value
                flipped += 1
            else:
                flipped += _flip_verdict_fields(value)
    elif isinstance(obj, list):
        flipped += sum(_flip_verdict_fields(item) for item in obj)
    return flipped


@pytest.mark.skipif(sys.version_info[:2] != (3, 11), reason="byte identity is claimed on Python 3.11 only (D102)")
def test_flipping_every_post_hoc_verdict_field_changes_nothing_the_paper_prints(tmp_path: Path, tracked: list[str]) -> None:
    """The paper's generator reads post-hoc files by design. None of their verdict-shaped
    fields may reach a generated table or macro: with all of them inverted, `paper/generated`
    is the same, the build stamp's revision line aside."""
    _copy_repository(tmp_path, tracked)
    flipped = 0
    for derived in gate.DERIVED:
        if derived.kind != "post_hoc":
            continue
        payload = json.loads((tmp_path / derived.path).read_text())
        flipped += _flip_verdict_fields(payload)
        (tmp_path / derived.path).write_text(json.dumps(payload, indent=2))
    assert flipped > 0
    _run(tmp_path, "scripts/export_paper_tables.py")
    before = check_reproduction.snapshot(_ROOT, ("paper/generated",))
    after = check_reproduction.snapshot(tmp_path, ("paper/generated",))
    # source_digests.tex prints the digest of every file the generator read, so it must differ
    # for the files inverted above, and for nothing else.
    assert check_reproduction.drifted_paths(before, after) == ("paper/generated/source_digests.tex",)
