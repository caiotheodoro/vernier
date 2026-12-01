"""The determinism gate measures a drift and keeps it; it never forgives one (docs/DECISIONS.md D126).

The first drift GitHub's runner reported was two digests. These tests pin what the gate now
adds on a refusal (how many values moved, whether any of them is not a float, the regenerated
bytes) and that none of it reaches the verdict: the smallest float difference still refuses.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import check_deterministic_artifacts as cda  # noqa: E402

_COMMITTED: dict[str, Any] = {"reproduced": 0.5, "rows": [{"id": "a", "cls": 1, "p": 0.25}, {"id": "b", "cls": 0, "p": 0.75}]}


def _doc(value: object) -> bytes:
    return (json.dumps(value, indent=2) + "\n").encode()


def _moved(**changes: object) -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(json.dumps(_COMMITTED))
    for path, value in changes.items():
        index, key = path.split("_")
        doc["rows"][int(index)][key] = value
    return doc


def test_identical_documents_have_nothing_to_report() -> None:
    size = cda.json_drift(_doc(_COMMITTED), _doc(_COMMITTED))
    assert size is not None
    assert (size["floats_differing"], size["non_float_values_differing"]) == (0, 0)
    assert size["largest_float_difference"] is None
    assert size["values_compared"] == 7


def test_a_float_that_moved_is_counted_apart_from_a_class_that_flipped() -> None:
    last_digit = cda.json_drift(_doc(_COMMITTED), _doc(_moved(**{"0_p": 0.25 + 2**-50})))
    assert last_digit is not None
    assert (last_digit["floats_differing"], last_digit["non_float_values_differing"]) == (1, 0)
    assert last_digit["largest_float_difference"] == 2**-50
    assert last_digit["largest_float_difference_at"] == "$.rows[0].p"

    flipped = cda.json_drift(_doc(_COMMITTED), _doc(_moved(**{"1_cls": 1, "1_p": 0.5})))
    assert flipped is not None
    assert (flipped["floats_differing"], flipped["non_float_values_differing"]) == (1, 1)
    assert flipped["non_float_examples"] == ["$.rows[1].cls"]


def test_an_integer_that_became_a_float_and_a_true_that_became_one_are_not_float_drift() -> None:
    size = cda.json_drift(_doc({"n": 1, "ok": True}), _doc({"n": 1.0, "ok": 1}))
    assert size is not None
    assert (size["floats_differing"], size["non_float_values_differing"]) == (0, 2)


def test_a_row_on_one_side_only_is_structure_not_a_value() -> None:
    shorter = {**_COMMITTED, "rows": _COMMITTED["rows"][:1]}
    size = cda.json_drift(_doc(_COMMITTED), _doc(shorter))
    assert size is not None
    assert (size["paths_only_committed"], size["paths_only_regenerated"]) == (3, 0)
    assert "$.rows[1].cls" in size["structure_examples"]


def test_bytes_that_are_not_json_have_no_size() -> None:
    assert cda.json_drift(b"\\newcommand", _doc(_COMMITTED)) is None


def test_the_environment_record_names_no_host_and_no_user() -> None:
    record = cda.environment()
    assert {"python", "machine", "cpu_model", "cpu_simd_flags", "distributions", "thread_environment"} <= record.keys()
    assert not {"host", "hostname", "node", "user"} & record.keys()


def _scratch(tmp_path: Path, regenerated: dict[str, Any]) -> Path:
    """A repository whose one generator writes `regenerated` over a committed `out.json`."""
    root = tmp_path / "repo"
    (root / "data").mkdir(parents=True)
    (root / "data" / "out.json").write_bytes(_doc(_COMMITTED))
    (root / "gen.py").write_text(
        "import json, pathlib\n"
        f"pathlib.Path('data/out.json').write_text(json.dumps({regenerated!r}, indent=2) + '\\n')\n"
    )
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "c"]):
        subprocess.run(["git", "-C", str(root), *args], check=True)
    return root


@pytest.fixture
def one_generator(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cda, "GENERATORS", (cda.Generator("scratch", ("gen.py",), ("data/out.json",)),))
    monkeypatch.setattr(cda, "NUMERIC_CHECKS", ())  # the scratch tree has no probe to replay (D129)
    monkeypatch.setattr(cda, "_CLAIMED_PYTHON", sys.version_info[:2])


@pytest.mark.usefixtures("one_generator")
def test_the_smallest_float_drift_still_refuses_and_is_measured_and_kept(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    regenerated = _moved(**{"0_p": 0.25 + 2**-50})
    root = _scratch(tmp_path, regenerated)
    kept = tmp_path / "kept"
    assert cda.main(["--root", str(root), "--keep-drift", str(kept)]) == 1
    err = capsys.readouterr().err
    assert "DRIFT data/out.json: committed " in err
    assert "DRIFT-SIZE data/out.json: of 7 values on both sides, 1 float(s) differ (largest difference 8.882e-16), 0 non-float value(s) differ, 0 path(s) are on one side only" in err
    assert "REFUSING, 1 of 1 generator(s) drifted" in err
    # The tree is restored; the regenerated bytes survive only where they were asked for.
    assert (root / "data" / "out.json").read_bytes() == _doc(_COMMITTED)
    assert (kept / "regenerated" / "data" / "out.json").read_bytes() == _doc(regenerated)
    record = json.loads((kept / "drift.json").read_text())
    assert record["generators_refused"] == ["scratch"]
    entry = record["files"]["data/out.json"]
    assert entry["generator"] == "scratch"
    assert entry["size"]["floats_differing"] == 1
    assert entry["committed_sha256"] != entry["regenerated_sha256"]
    assert "regenerated_bytes" not in entry


@pytest.mark.usefixtures("one_generator")
def test_keeping_the_drift_does_not_change_the_verdict(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _scratch(tmp_path, _moved(**{"1_cls": 1}))
    assert cda.main(["--root", str(root)]) == 1
    assert "1 non-float value(s) differ" in capsys.readouterr().err
    assert cda.main(["--root", str(root), "--keep-drift", str(tmp_path / "kept")]) == 1


@pytest.mark.usefixtures("one_generator")
def test_a_run_that_reproduces_writes_no_evidence(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _scratch(tmp_path, _COMMITTED)
    kept = tmp_path / "kept"
    assert cda.main(["--root", str(root), "--keep-drift", str(kept)]) == 0
    assert "1 generator(s) reproduce the committed bytes" in capsys.readouterr().out
    assert not kept.exists()


def test_the_workflow_keeps_the_drift_where_the_upload_reads_it() -> None:
    workflow = (_REPO / ".github" / "workflows" / "ci.yml").read_text()
    assert "check_deterministic_artifacts.py --slow --require-claimed-python --keep-drift ci-provenance/drift " in workflow
    assert "          path: ci-provenance/\n" in workflow
    assert "ci_provenance.py --out ci-provenance/provenance.json" in workflow


@pytest.mark.usefixtures("one_generator")
def test_keep_drift_defaults_to_the_environment_variable_the_workflow_sets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """D151: `make validate` passes the gate no arguments. The job-level variable makes its
    refusal keep the regenerated bytes, where the upload step finds them; the verdict is the same."""
    workflow = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yml").read_text()
    job = workflow[workflow.index("\n  validate:\n"):]
    assert f"    env:\n      {cda.KEEP_DRIFT_ENV}: ci-provenance/drift\n" in job[: job.index("    steps:")]
    assert "          path: ci-provenance/\n" in job
    regenerated = _moved(**{"0_p": 0.25 + 2**-50})
    root = _scratch(tmp_path, regenerated)
    kept = tmp_path / "from-env"
    monkeypatch.setenv(cda.KEEP_DRIFT_ENV, str(kept))
    assert cda.main(["--root", str(root)]) == 1
    assert (kept / "regenerated" / "data" / "out.json").read_bytes() == _doc(regenerated)
    # an explicit flag wins, and without either nothing is kept
    assert cda.main(["--root", str(root), "--keep-drift", str(tmp_path / "flag")]) == 1
    assert (tmp_path / "flag" / "drift.json").exists()
    monkeypatch.delenv(cda.KEEP_DRIFT_ENV)
    before = sorted(p.name for p in tmp_path.iterdir())
    assert cda.main(["--root", str(root)]) == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == before
