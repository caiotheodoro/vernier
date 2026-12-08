"""D324: the spread root-cause record is what the committed reports give, and what it shows is a
difference between vectorization classes, not noise within one."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import dinov2_observations as obs  # noqa: E402
import dinov2_spread_rootcause as rc  # noqa: E402

_RECORD = _REPO / rc.RECORD


def _load() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(_RECORD.read_text()))


def test_the_record_is_what_the_committed_reports_give_now() -> None:
    assert subprocess.run([sys.executable, str(_REPO / "scripts" / "dinov2_spread_rootcause.py"), "--check"], capture_output=True).returncode == 0
    assert _RECORD.read_text() == rc.render(rc.rootcause(_REPO))


def test_the_record_is_a_record_not_a_decision() -> None:
    record = _load()
    assert record["schema"] == rc.SCHEMA and record["decision"] == "D324"
    assert record["rule"] == {"headroom_min": obs.HEADROOM_MIN, "headroom_max": obs.HEADROOM_MAX}
    for machine, entry in record["machines"].items():
        assert len(entry["runs"]) == len(set(entry["runs"]))


def test_every_machine_is_in_exactly_one_flag_class() -> None:
    record = _load()
    feature = record["kinds"]["feature"]["by_flag_class"]
    members = sorted(m for c in feature.values() for m in c["per_machine_largest"])
    assert members == sorted(m for m, e in record["machines"].items())
    for machine, entry in record["machines"].items():
        expected = "equal_to_the_freezing_machines" if entry["flags_equal_the_freezing_machines"] else "different_from_the_freezing_machines"
        assert machine in feature[expected]["per_machine_largest"] or machine not in feature[expected]["machines_with_a_difference"]


def test_the_spread_is_between_vectorization_classes_not_within_one() -> None:
    """The fact D324's review rests on: within the class of machines whose flags differ from the
    freezing machine's, the feature spread is under HEADROOM_MIN; the spread the rule refuses on
    is the ratio across the classes, and the held run's machine is the freezing machine's class."""
    record = _load()
    feature = record["kinds"]["feature"]
    within = feature["by_flag_class"]["different_from_the_freezing_machines"]["largest_over_smallest_within_the_class"]
    assert within is not None and within < obs.HEADROOM_MIN
    cross = feature["across_the_classes"]
    assert cross is not None
    assert feature["largest_over_smallest_all_machines"] > obs.HEADROOM_MIN
    assert cross["largest_in_the_different_class_over_largest_in_the_equal_class"] == feature["largest_over_smallest_all_machines"]
    equal_class = feature["by_flag_class"]["equal_to_the_freezing_machines"]["per_machine_largest"]
    assert len(equal_class) == 1
    machine = next(iter(equal_class))
    assert record["machines"][machine]["filed_under"] == [obs.HELD_DIR]
    assert all(equal_class[m] < v for m in equal_class for v in feature["by_flag_class"]["different_from_the_freezing_machines"]["per_machine_largest"].values())
