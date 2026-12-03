"""D186 says every count it types is in the survivors record. Three no longer are.

`docs/DECISIONS.md` D209; the twelfth verifier's N6. D186 was written on its own branch and
says "Every count below is in `docs/boundary/REGISTERED-BOUNDARY-SURVIVORS.json`". The record
has been retaken on merged trees since (D194, D201) and an entry is never edited, so a count the
entry types can differ from the record. This test reads the entry's sentences and the record and
holds that the counts that differ are exactly the ones D209 names by their place in the record:
a retake that moves another count fails here until an entry says so. It types no count of the
record.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
RECORD = "docs/boundary/REGISTERED-BOUNDARY-SURVIVORS.json"

# (the words of D186 with one group for the count, where the record holds that count)
CLAIMS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (r"on the fuzzer's (\d+) controls", ("families", "control", "n")),
    (r"(\d+) of the fuzzer's \d+ controls", ("families", "control", "refused_by", "prose-clause-closed")),
    (r"\d+ of the fuzzer's (\d+) controls", ("families", "control", "n")),
    (r"and (\d+) clauses of the committed tree in \d+ files", ("candidates", "prose-clause-closed", "standing_findings")),
    (r"and \d+ clauses of the committed tree in (\d+) files", ("candidates", "prose-clause-closed", "standing_files")),
    (r"by digest \((\d+) to read once", ("candidates", "prose-clause-closed", "standing_findings")),
    (r"costs (\d+) standing clauses", ("candidates", "prose-argument-closed", "standing_findings")),
    (r"The fuzz report's (\d+) no-gate survivors", ("n_no_gate_survivors",)),
    (r"refuses (\d+) of\s+the \d+ surviving sentences", ("candidates", "prose-clause-closed", "no_gate_survivors_refused")),
    (r"and (\d+) of \d+ on the third list, where the gate refuses 1", ("families", "prose-heldout-3", "refused_by", "prose-clause-closed")),
    (r"and \d+ of (\d+) on the third list, where the gate refuses 1", ("families", "prose-heldout-3", "n")),
    (r"It also refuses (\d+) of the \d+ neutral\s+sentences", ("families", "prose-neutral-3", "refused_by", "prose-clause-closed")),
    (r"It also refuses \d+ of the (\d+) neutral\s+sentences", ("families", "prose-neutral-3", "n")),
    (r"have (\d+) standing findings\. Together", ("candidates", "read-data-path-closed", "standing_findings")),
)
# The places D209 names as moved by a retake after D186 was written, and the two D210 names: the retake
# on the thirteenth integration's merged tree, whose prose is ten branches' longer.
MOVED_BY_ENTRY = {
    "D209": {("families", "control", "n"), ("candidates", "prose-clause-closed", "standing_findings")},
    "D210": {
        ("candidates", "prose-argument-closed", "standing_findings"),
        ("candidates", "prose-clause-closed", "standing_files"),
    },
}
MOVED = set().union(*MOVED_BY_ENTRY.values())


def _entry(number: str) -> str:
    text = (_REPO / "docs/DECISIONS.md").read_text()
    start = re.search(rf"^## {number} — ", text, re.MULTILINE)
    assert start is not None, number
    end = re.search(r"^## D\d+ — ", text[start.end() :], re.MULTILINE)
    return text[start.start() : start.end() + end.start()] if end else text[start.start() :]


def _at(record: dict[str, object], place: tuple[str, ...]) -> object:
    value: object = record
    for key in place:
        assert isinstance(value, dict)
        value = value[key]
    return value


def test_the_counts_d186_types_differ_from_the_record_only_where_d202_says() -> None:
    entry = _entry("D186")
    assert f"Every count below is in `{RECORD}`" in entry
    record = json.loads((_REPO / RECORD).read_text())
    assert record["decision"] == "D186"
    differing = set()
    for pattern, place in CLAIMS:
        found = re.findall(pattern, entry)
        assert found, f"D186 no longer holds the words {pattern!r}: an entry is not edited"
        for typed in found:
            if int(typed) != _at(record, place):
                differing.add(place)
    assert differing == MOVED


def test_d202_names_each_moved_place_and_the_entry_it_is_about() -> None:
    for number, places in MOVED_BY_ENTRY.items():
        entry = _entry(number)
        assert "D186" in entry, number
        if number == "D209":
            assert f"`{RECORD}`" in entry
        for place in places:
            assert f"`{'.'.join(place)}`" in entry, (number, place)
        assert "is not edited" in entry, number
