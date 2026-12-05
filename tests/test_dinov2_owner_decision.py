"""The owner's decision package on D141's comparison between machines decides nothing and is computed.

`scripts/dinov2_owner_decision.py` writes `docs/DINOV2-OWNER-DECISION.{json,md}`: the evidence,
which way the spread between machines moved, and D141's comparison beside each alternative on
record, all applied to the same committed reports. These tests hold four things:

- the two committed files are what the script computes now;
- the script's reading of D141 is the rule's own (`dinov2_observations.check_tolerances`), and
  agrees with the record D164 committed beside the held run;
- no alternative is stricter than D141 anywhere it was tried, and the record says of each one
  that passes on the held evidence that it is weaker there;
- the package changes nothing: the rule module and the gate do not import it, the held run is
  still held, and the gate still ends with NOT CLOSED;
- a scratch tree with no held-run directory — absent, withdrawn or released — is written and
  checked without an uncaught error, while the committed run stays held.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import check_ci_observations as gate  # noqa: E402
import dinov2_observations as obs  # noqa: E402
import dinov2_owner_decision as pkg  # noqa: E402


@pytest.fixture(scope="module")
def record() -> dict[str, Any]:
    return pkg.build(_REPO)


def _scratch_observation_tree(tmp_path: Path) -> Path:
    """A small copy of everything the package reads, so a disposition can be rehearsed without touching the held run."""
    root = tmp_path / "tree"
    shutil.copytree(_REPO / obs.OBSERVATIONS_DIR, root / obs.OBSERVATIONS_DIR)
    for rel in (gate.SNAPSHOT, obs.TOLERANCE_SOURCE, pkg.RECORD, pkg.RENDERING):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_REPO / rel, root / rel)
    return root


def test_the_present_state_is_the_committed_state_and_is_not_rewritten_here(record: dict[str, Any]) -> None:
    assert obs.held_runs(_REPO) == ["46605091535"]
    assert record["held_runs"] == ["46605091535"]
    assert record["after_the_owner_step"]["runs_moved"] == ["46605091535"]
    assert all(entry["owner_steps"] for entry in record["options"].values())


@pytest.mark.parametrize("state", ["absent", "withdrawn", "released"])
def test_an_absent_held_run_is_written_and_checked_without_an_uncaught_error(
    state: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The disposition is made only in the scratch tree.

    `absent` is a tree without the held directory or the package's own outputs; `withdrawn` removes the
    whole held directory from the committed shape; `released` moves the run beside the admitted runs and
    removes the held directory. The package does not infer or choose either disposition: in each one it
    must compute the tree in front of it, say that nothing is held, and leave refusal wording to its
    ordinary generated-file check."""
    root = _scratch_observation_tree(tmp_path)
    run = "46605091535"
    if state == "absent":
        shutil.rmtree(root / obs.HELD_DIR)
        (root / pkg.RECORD).unlink()
        (root / pkg.RENDERING).unlink()
    elif state == "withdrawn":
        shutil.rmtree(root / obs.HELD_DIR)
    else:
        shutil.move(str(root / obs.HELD_DIR / run), str(root / obs.RUNS_DIR / run))
        shutil.rmtree(root / obs.HELD_DIR)

    assert pkg.main(["--root", str(root), "--check"]) == 1
    first = capsys.readouterr()
    assert "FileNotFoundError" not in first.err + first.out
    assert "Traceback" not in first.err + first.out
    if state == "absent":
        assert "is missing" in first.err
    else:
        assert "is not what the committed reports and the rule give now" in first.err

    assert pkg.main(["--root", str(root), "--write"]) == 0
    written = capsys.readouterr()
    assert "nothing is held" in written.out
    assert "NOT DECIDED" not in written.out
    assert "FileNotFoundError" not in written.err + written.out
    assert "Traceback" not in written.err + written.out

    record = json.loads((root / pkg.RECORD).read_text())
    assert "None: no run is held" in (root / pkg.RENDERING).read_text()
    assert record["held_runs"] == []
    assert record["after_the_owner_step"]["runs_moved"] == []
    assert all(entry["owner_steps"] == [] for entry in record["options"].values())
    if state == "released":
        assert record["evidence"]["runs"][run]["filed_under"] == obs.RUNS_DIR
    else:
        assert run not in record["evidence"]["runs"]


def test_the_committed_package_is_what_the_script_computes(record: dict[str, Any]) -> None:
    assert pkg.check(_REPO) == []
    assert (_REPO / pkg.RECORD).read_text() == pkg.render_record(record)
    assert (_REPO / pkg.RENDERING).read_text() == pkg.render_markdown(record)
    assert pkg.main(["--check"]) == 0


def test_building_it_twice_gives_the_same_bytes(record: dict[str, Any]) -> None:
    assert pkg.render_record(pkg.build(_REPO)) == pkg.render_record(record)


def test_a_stale_or_missing_file_is_refused(tmp_path: Path) -> None:
    shutil.copytree(_REPO / obs.OBSERVATIONS_DIR, tmp_path / obs.OBSERVATIONS_DIR)
    for rel in (gate.SNAPSHOT, obs.TOLERANCE_SOURCE, pkg.RECORD, pkg.RENDERING):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_REPO / rel, tmp_path / rel)
    assert pkg.check(tmp_path) == []
    stale = json.loads((tmp_path / pkg.RECORD).read_text())
    stale["options"]["affirm-d141"]["closes_the_held_run"] = True
    (tmp_path / pkg.RECORD).write_text(pkg.render_record(stale))
    assert any(pkg.RECORD in finding for finding in pkg.check(tmp_path))
    assert pkg.main(["--root", str(tmp_path), "--check"]) == 1
    (tmp_path / pkg.RENDERING).unlink()
    assert any(pkg.RENDERING in finding and "missing" in finding for finding in pkg.check(tmp_path))


def _copy_observations(tmp_path: Path) -> Path:
    root = tmp_path / "copy"
    shutil.copytree(_REPO / obs.OBSERVATIONS_DIR, root / obs.OBSERVATIONS_DIR)
    for rel in (gate.SNAPSHOT, obs.TOLERANCE_SOURCE):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_REPO / rel, root / rel)
    return root


@pytest.mark.parametrize("disposition", ["release", "withdraw"])
def test_nothing_held_is_a_first_class_post_decision_state(tmp_path: Path, capsys: pytest.CaptureFixture[str], disposition: str) -> None:
    """D218's uncaught path: once the held directory is gone, the package regenerates and says so."""
    root = _copy_observations(tmp_path)
    if disposition == "release":
        shutil.move(str(root / obs.HELD_DIR / "46605091535"), str(root / obs.RUNS_DIR / "46605091535"))
    shutil.rmtree(root / obs.HELD_DIR)
    built = pkg.build(root)
    assert built["held_runs"] == [] and f"No run is held under {obs.HELD_DIR}/" in built["what_this_is"]
    assert built["after_the_owner_step"]["runs_moved"] == []
    assert all(not entry["owner_steps"] for entry in built["options"].values())
    assert pkg.main(["--root", str(root), "--write"]) == 0
    assert "nothing is held" in capsys.readouterr().out
    assert pkg.check(root) == []
    assert pkg.main(["--root", str(root), "--check"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[-1] == f"dinov2-owner-decision: nothing is held under {obs.HELD_DIR}/."
    assert "passes on everything committed" in (root / pkg.RENDERING).read_text()


def test_its_reading_of_d141_is_the_rules_own(record: dict[str, Any]) -> None:
    admitted = obs.collect(_REPO)
    everything = admitted + obs.collect_held(_REPO)
    for observed in (admitted, everything):
        assert pkg.rule_findings(_REPO, observed) == obs.check_tolerances(_REPO, observed)
        assert pkg.findings_under(pkg.D141_OPTION, _REPO, observed) == obs.check_tolerances(_REPO, observed)
    d141 = record["options"][pkg.D141_OPTION]
    assert d141["edits_the_rule"] is False
    assert d141["applied_to"]["admitted_only"]["findings"] == obs.check_tolerances(_REPO, admitted)
    assert d141["applied_to"]["everything_committed"]["findings"] == obs.check_tolerances(_REPO, everything)


def test_it_agrees_with_the_record_committed_beside_the_held_run(record: dict[str, Any]) -> None:
    held = json.loads((_REPO / obs.HELD_DIR / obs.HELD_RECORD).read_text())
    d141 = record["options"][pkg.D141_OPTION]["applied_to"]
    assert d141["admitted_only"]["findings"] == held["admitted_only"]["findings"]
    assert d141["everything_committed"]["findings"] == held["with_held_admitted"]["findings"]
    for run, entry in held["leave_one_run_out"].items():
        assert d141[f"everything_less_run_{run}"]["findings"] == entry["findings"]
    assert record["held_runs"] == sorted(held["held_runs"])
    for kind in pkg.COMPARED_KINDS:
        assert record["evidence"]["per_machine_largest"][kind] == held["with_held_admitted"]["kinds"][kind]["per_machine_largest"]
        assert record["direction"][kind]["spread"] == held["with_held_admitted"]["kinds"][kind]["machine_spread"]["factor"]


def test_d141_refuses_the_held_evidence_and_the_package_says_no_more_than_that(record: dict[str, Any]) -> None:
    assert record["d141_refuses"]["admitted_only"] is False
    assert record["d141_refuses"]["everything_committed"] is True
    d141 = record["options"][pkg.D141_OPTION]
    assert d141["closes_the_held_run"] is False
    assert d141["weaker_than_d141_on_the_committed_evidence"] is False
    assert "No option is recommended" in record["what_this_is"]
    assert "recommend" not in json.dumps({k: v for k, v in record.items() if k != "what_this_is"})


def test_no_alternative_is_stricter_than_d141_and_each_that_passes_is_called_weaker(record: dict[str, Any]) -> None:
    for option, entry in record["options"].items():
        assert entry["refuses_where_d141_passes"] == [], option
        assert entry["refused_no_hypothetical_machine_d141_accepts"] is True, option
        # Passing on the evidence that made D141 refuse is what D157 and D161 declined to merge;
        # an option that does it is named as doing it.
        assert entry["weaker_than_d141_on_the_committed_evidence"] == entry["closes_the_held_run"], option
        if entry["closes_the_held_run"]:
            assert "everything_committed" in entry["passes_where_d141_refuses"], option
            assert entry["edits_the_rule"] is True, option
    assert record["options"]["no-comparison"]["closes_the_held_run"] is True
    assert {o for o, e in record["options"].items() if not e["closes_the_held_run"]} >= {pkg.D141_OPTION}


def test_the_direction_is_the_spread_factored(record: dict[str, Any]) -> None:
    for kind in pkg.COMPARED_KINDS:
        d = record["direction"][kind]
        assert d["from_raising_the_largest"] * d["from_lowering_the_smallest"] == pytest.approx(d["spread"])
        assert d["from_raising_the_largest"] >= 1 and d["from_lowering_the_smallest"] >= 1
        assert d["steps"][-1]["spread_after"] == pytest.approx(d["spread"])
        assert [s["run"] for s in d["steps"]] == list(record["evidence"]["runs"])
    observed = [e["observed_at"] for e in record["evidence"]["runs"].values()]
    assert observed == sorted(observed) and all(observed)


def test_the_reference_bounds_contain_the_spread_as_frozen_and_obey_the_triangle_inequality(record: dict[str, Any]) -> None:
    per_machine = record["evidence"]["per_machine_largest"]["feature"]
    reference = record["reference"]["had_this_machine_frozen_the_features"]
    assert set(reference) == set(per_machine)
    for machine, entry in reference.items():
        d_r = per_machine[machine]
        assert 1 <= entry["spread_at_least"]
        assert entry["spread_at_most"] is None or entry["spread_at_least"] <= entry["spread_at_most"]
        for other, (low, high) in entry["distance_bounds"].items():
            if other in per_machine:
                assert low == pytest.approx(abs(per_machine[other] - d_r)) and high == pytest.approx(per_machine[other] + d_r)
            else:
                assert low == high == d_r
        verdict = entry["d141_would"]
        assert (verdict == "refuse") == (entry["spread_at_least"] > obs.HEADROOM_MIN)
        assert (verdict == "pass") == (entry["spread_at_most"] is not None and entry["spread_at_most"] <= obs.HEADROOM_MIN)


def test_what_d171_reads_from_the_record_is_in_the_record(record: dict[str, Any]) -> None:
    """D173 states these in words and types no figure; if a report changes one, the entry needs a later one."""
    feature = record["direction"]["feature"]
    assert feature["share_of_log_spread_from_lowering_the_smallest"] > 0.5
    assert feature["refuses_from_raising_alone"] is False and feature["refuses_from_lowering_alone"] is False
    runs = record["evidence"]["runs"]
    held = record["held_runs"]
    assert all(runs[run]["flags_equal_the_freezing_machines"] for run in held)
    assert not any(e["flags_equal_the_freezing_machines"] for run, e in runs.items() if run not in held)
    for run in runs:  # the refusal needs both new runs: leaving out either of two clears it
        assert record["d141_refuses"][f"everything_less_run_{run}"] == (run not in ("46605091535", "46611510692"))
    assert record["options"]["implied-machine-within-tolerance"]["applied_to"]["everything_committed"]["refuses"] is True
    reference = record["reference"]["had_this_machine_frozen_the_features"]
    held_machines = {runs[run]["machine"] for run in held}
    for machine, entry in reference.items():
        assert (entry["d141_would"] == "refuse") == (machine in held_machines), machine
        assert entry["d141_would"] != "pass", machine
    passing = {o for o, e in record["options"].items() if e["closes_the_held_run"]}
    assert passing and passing != set(record["options"])


def test_the_refit_is_the_arithmetic_d164_recorded(record: dict[str, Any]) -> None:
    refit = record["affirm_and_refit"]
    held = json.loads((_REPO / obs.HELD_DIR / obs.HELD_RECORD).read_text())
    none_in_band = held["with_held_admitted"]["kinds"]["feature"]["if_lower_factor_were_the_spread"]["one_two_five_values_in_band"] == []
    assert refit["fits_under_the_present_upper_factor"] is not none_in_band
    for kind in refit["kinds"].values():
        assert kind["over_largest"] >= refit["lower_factor_needed"]
        assert kind["over_largest"] <= refit["upper_factor_needed"]
        assert kind["tightest_round_value"] >= kind["now"]


def test_the_owners_step_rehearsed_is_refused_by_the_unchanged_gate_for_one_reason(record: dict[str, Any]) -> None:
    after = record["after_the_owner_step"]
    assert after["runs_moved"] == obs.held_runs(_REPO) != []
    findings = after["unchanged_gate"]["findings"]
    assert len(findings) == 1 and findings[0].endswith(obs.REOPEN)
    for option, entry in record["options"].items():
        assert after["options"][option]["refuses"] == entry["applied_to"]["everything_committed"]["refuses"], option


def test_the_package_changed_nothing_it_describes() -> None:
    # The rule and the gate do not know the package exists.
    for rel in ("scripts/dinov2_observations.py", "scripts/check_ci_observations.py", "scripts/check_dinov2_reextraction.py"):
        assert "dinov2_owner_decision" not in (_REPO / rel).read_text(), rel
    assert obs.HEADROOM_MIN == 5.0 and obs.HEADROOM_MAX == 10.0
    # The run is still held, the admitted tree still passes, and admitting it is still refused.
    assert obs.held_runs(_REPO) == ["46605091535"]
    findings, _ = gate.check(_REPO)
    assert findings == []
    refused, _ = gate.check(_REPO, admit_held=True)
    assert [f for f in refused if f.endswith(obs.REOPEN)] == refused != []


def test_the_gate_still_ends_with_not_closed_and_the_package_with_not_decided(capsys: pytest.CaptureFixture[str]) -> None:
    assert gate.main([]) == 0
    assert "NOT CLOSED" in capsys.readouterr().out.strip().splitlines()[-1]
    assert pkg.main(["--check"]) == 0
    assert "NOT DECIDED" in capsys.readouterr().out.strip().splitlines()[-1]


@pytest.mark.parametrize("option", sorted(pkg.OPTIONS))
def test_each_option_has_a_template_that_leaves_the_reason_to_the_owner(option: str, record: dict[str, Any]) -> None:
    text = pkg.template(option, record)
    assert f"`{option}`" in text and "<the owner's reason" in text and "Decided by the repository's owner" in text
    assert record["options"][option]["owner_steps"]


def test_the_makefile_target_is_not_a_prerequisite_of_validate() -> None:
    makefile = (_REPO / "Makefile").read_text()
    assert "\ncheck-dinov2-owner-decision:" in makefile
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "check-dinov2-owner-decision" not in validate
