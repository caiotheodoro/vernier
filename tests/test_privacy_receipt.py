"""The absence record and the receipt import (`scripts/privacy_receipt.py`,
`docs/PRIVACY-COMPARE.md`, "Before the first receipt").

Two machines are simulated in scratch repositories: `operator` holds a `docs/private/` with one
synthetic sentence, `clone` is a full clone of it without the directory. No test reads or
creates `docs/private/` in this repository.
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import privacy_compare as pc  # noqa: E402
import privacy_gate  # noqa: E402
import privacy_receipt as pr  # noqa: E402

_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
}
_PRIVATE = "The outreach plan is to contact the vendor's head of data in the second week of the quarter."
_PRIVATE_WORDS = ("outreach", "vendor's", "quarter")
_HELD = dict.fromkeys(pr.CONTROL_KEYS, True)


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, env=_ENV).stdout


def _commit(root: Path, message: str = "c") -> str:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--allow-empty", "-m", message)
    return _git(root, "rev-parse", "HEAD").strip()


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    """A public repository that carries the four tools and has no docs/private/."""
    root = tmp_path / "clone"
    (root / "docs").mkdir(parents=True)
    (root / "scripts").mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / ".gitignore").write_text("docs/private/\n")
    (root / "README.md").write_text("A public sentence that is comfortably longer than forty characters.\n")
    (root / "docs" / "INDEX.md").write_text("A public document, so that the docs directory is tracked.\n")
    for tool in pr.ABSENCE_TOOLS:
        shutil.copy(_ROOT / tool, root / tool)
    _commit(root, "init")
    return root


@pytest.fixture
def operator(clone: Path, tmp_path: Path) -> Path:
    """A second clone of the same history, on the machine that holds docs/private/."""
    root = tmp_path / "operator"
    subprocess.run(["git", "clone", "-q", str(clone), str(root)], check=True, capture_output=True, env=_ENV)
    private = root / "docs" / "private"
    private.mkdir()
    (private / "brief.md").write_text(f"# Brief\n\n{_PRIVATE}\n")
    return root


def _recorded(root: Path) -> dict[str, Any]:
    record, findings = pr.record_absence(root, controls=_HELD)
    assert findings == [] and record is not None
    (root / pr.ABSENCE).write_text(pr.render(record))
    return record


def _status(root: Path, *, require_current: bool = False) -> tuple[str, list[str], list[str]]:
    return pr.status(root, history=True, require_current=require_current)


def _receipt_file(operator: Path, tmp_path: Path, name: str = "receipt.json") -> tuple[Path, dict[str, Any]]:
    receipt, findings = pc.attest(operator)
    assert findings == [] and receipt is not None
    out = tmp_path / name
    out.write_text(pc.render(receipt))
    return out, receipt


def _no_private_text(printed: str) -> bool:
    return not any(word in printed.lower() for word in _PRIVATE_WORDS)


# --- the controls ----------------------------------------------------------------------------------


def test_every_control_of_the_protocol_holds_and_the_command_says_so(capsys: pytest.CaptureFixture[str]) -> None:
    assert pr.main(["controls"]) == 0
    out = capsys.readouterr().out
    assert out.count(": held") == len(pr.CONTROL_KEYS) and "FAILED" not in out


def test_the_scratch_sentence_is_not_typed_in_the_script() -> None:
    """A sentence typed in the script would be found in the scratch repository that carries the
    script, and the scratch operator could take no receipt. The words are suffixed at run time."""
    words, _ = pc._words_by_line((_ROOT / "scripts" / "privacy_receipt.py").read_text())
    runs = {s for _, s in pc._shingles(words, pc.SHINGLE_WORDS)}
    typed = " ".join(pr._SYNTHETIC_WORDS[: pc.SHINGLE_WORDS])
    assert typed in runs  # the list itself is a word run, which is why the suffix is needed
    assert not any(re.search(r"otter[0-9a-f]{8}", run) for run in runs)


# --- recording absence -----------------------------------------------------------------------------


def test_a_machine_without_the_directory_records_absence_and_the_state_is_not_a_comparison(clone: Path) -> None:
    head = _git(clone, "rev-parse", "HEAD").strip()
    assert _status(clone)[0] == "UNATTESTED"
    record = _recorded(clone)
    assert record["commit"] == head
    assert record["private"] == {"present": False, "comparison_ran": False}
    assert record["findings"] == {"gate": 0, "canary": 0} and record["receipt_in_tree"] is False
    state, findings, notes = _status(clone)
    assert (state, findings) == ("ABSENCE-RECORDED", [])
    assert any("no content comparison ran there" in n for n in notes)
    assert any("records no comparison" in n for n in notes)
    # The receipt's own check is not moved by the record, and nothing satisfies --require-current.
    assert pc.check(clone, history=True, require_current=False)[0] == "UNATTESTED"
    state, findings, _ = _status(clone, require_current=True)
    assert state == "ABSENCE-RECORDED" and any("--require-current" in f for f in findings)
    assert pr.main(["--root", str(clone), "status", "--require-current"]) == 1
    _commit(clone, "absence record")
    assert _status(clone)[:2] == ("ABSENCE-RECORDED", [])


def test_the_command_runs_the_controls_itself_and_writes_the_record(clone: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert pr.main(["--root", str(clone), "record-absence"]) == 0
    out = capsys.readouterr().out
    assert "NO content comparison ran" in out and "It is not a receipt" in out
    record = json.loads((clone / pr.ABSENCE).read_text())
    assert record["controls"] == _HELD
    assert pr.main(["--root", str(clone), "status"]) == 0
    assert "ABSENCE-RECORDED" in capsys.readouterr().out


@pytest.mark.parametrize("shape", ["directory", "empty_directory", "file", "dangling_symlink"])
def test_absence_is_refused_where_anything_sits_at_the_private_path(clone: Path, shape: str) -> None:
    private = clone / "docs" / "private"
    if shape == "directory":
        private.mkdir()
        (private / "brief.md").write_text(f"{_PRIVATE}\n")
    elif shape == "empty_directory":
        private.mkdir()
    elif shape == "file":
        private.write_text("x\n")
    else:
        private.symlink_to(clone / "nowhere")
    with pytest.raises(pr.GateError, match="exists here"):
        pr.record_absence(clone, controls=_HELD)
    assert pr.main(["--root", str(clone), "record-absence"]) == 2
    assert not (clone / pr.ABSENCE).exists()


def test_absence_is_refused_on_an_uncommitted_tree_a_shallow_clone_and_an_uncommitted_tool(clone: Path, tmp_path: Path) -> None:
    (clone / "README.md").write_text("An edit nobody committed, which no record could name by a commit.\n")
    with pytest.raises(pr.GateError, match="differ from HEAD"):
        pr.record_absence(clone, controls=_HELD)
    _commit(clone, "edit")
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{clone}", str(shallow)], check=True, capture_output=True, env=_ENV)
    with pytest.raises(pr.GateError, match="shallow"):
        pr.record_absence(shallow, controls=_HELD)
    _git(clone, "rm", "-q", "scripts/privacy_receipt.py")
    _commit(clone, "tool removed")
    with pytest.raises(pr.GateError, match="not committed at HEAD"):
        pr.record_absence(clone, controls=_HELD)


def test_no_record_is_written_over_a_canary_a_missing_ignore_rule_or_a_failed_control(clone: Path) -> None:
    (clone / "leak.bin").write_bytes(b"\x00" + pc.new_canary().encode())
    _commit(clone, "leak")
    record, findings = pr.record_absence(clone, controls=_HELD)
    assert record is None and any("canary in public file: leak.bin" in f for f in findings)
    assert pr.main(["--root", str(clone), "record-absence"]) == 1 and not (clone / pr.ABSENCE).exists()
    _git(clone, "rm", "-q", "leak.bin")
    _commit(clone, "unleak")
    record, findings = pr.record_absence(clone, controls=_HELD)
    assert record is None and any("canary in history" in f for f in findings)


def test_no_record_is_written_without_the_ignore_rule_or_with_a_control_that_failed(clone: Path) -> None:
    record, findings = pr.record_absence(clone, controls={**_HELD, "rollback_refused": False})
    assert record is None and findings == ["control `rollback_refused` did not hold"]
    (clone / ".gitignore").write_text("")
    _commit(clone, "rule deleted")
    record, findings = pr.record_absence(clone, controls=_HELD)
    assert record is None and any("ignore rule missing" in f for f in findings)


def _leaves(obj: Any) -> list[Any]:
    if isinstance(obj, dict):
        return [leaf for v in obj.values() for leaf in _leaves(v)]
    return [obj]


def test_a_record_holds_only_typed_values_and_no_key_a_comparison_result_fits_in(clone: Path) -> None:
    record = _recorded(clone)
    for leaf in _leaves(record):
        assert isinstance(leaf, (bool, int)) or leaf == pr.ABSENCE_SCHEMA or re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}|\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", leaf)
    assert not {"compared", "commitments", "self_test", "parameters"} & set(record)
    assert set(record["findings"]) == {"gate", "canary"}
    with pytest.raises(pc.ReceiptError):
        pc.validate_schema(record)


_MUTANTS: list[tuple[str, Any, str]] = [
    ("says the comparison ran", lambda r: r["private"].update(comparison_ran=True), "cannot say the comparison ran"),
    ("says the directory was present", lambda r: r["private"].update(present=True), "cannot say docs/private/ was present"),
    ("a free-text key", lambda r: r.update(note="compared by hand, nothing found"), "keys differ"),
    ("a receipt block", lambda r: r.update(compared={"public_files": 1}), "keys differ"),
    ("a comparison count among the findings", lambda r: r["findings"].update(line=0), "`findings` keys differ"),
    ("free text for a count", lambda r: r["searched"].update(public_files="all of them"), "not a count"),
    ("a canary finding", lambda r: r["findings"].update(canary=1), "records findings: canary"),
    ("a failed control", lambda r: r["controls"].update(rollback_refused=False), "control that did not hold"),
    ("a control that is not a boolean", lambda r: r["controls"].update(rollback_refused="yes"), "not a boolean"),
    ("another tool", lambda r: r["tools"].update({"scripts/privacy_receipt.py": "0" * 64}), "not the file the record hashed"),
    ("another tree", lambda r: r.update(tree="0" * 40), "not its commit's tree"),
    ("an unknown commit", lambda r: r.update(commit="0" * 40), "does not hold"),
    ("another blob count", lambda r: r["searched"].update(commit_blobs=r["searched"]["commit_blobs"] + 1), "is not this clone's"),
    ("the receipt's schema name", lambda r: r.update(schema=pc.SCHEMA), "unknown schema"),
    ("a time with an offset", lambda r: r.update(taken_utc="2026-12-02T12:00:00+00:00"), "not a UTC second"),
]


@pytest.mark.parametrize(("mutate", "message"), [m[1:] for m in _MUTANTS], ids=[m[0] for m in _MUTANTS])
def test_status_refuses_an_absence_record_the_command_could_not_have_written(clone: Path, mutate: Any, message: str) -> None:
    record = copy.deepcopy(_recorded(clone))
    mutate(record)
    (clone / pr.ABSENCE).write_text(pr.render(record))
    state, findings, _ = _status(clone)
    assert state == "UNATTESTED"
    assert len(findings) == 1 and "invalid absence record" in findings[0] and message in findings[0]
    assert pr.main(["--root", str(clone), "status"]) == 1


def test_status_refuses_a_reformatted_record_and_one_for_a_commit_off_this_history(clone: Path) -> None:
    record = _recorded(clone)
    (clone / pr.ABSENCE).write_text(json.dumps(record))
    assert "not in the form" in _status(clone)[1][0]
    (clone / pr.ABSENCE).unlink()
    _git(clone, "checkout", "-q", "-b", "side")
    (clone / "side.md").write_text("A file on a branch the main line never merges, forty characters.\n")
    _commit(clone, "side")
    side = _recorded(clone)
    _git(clone, "stash", "-q", "--include-untracked")
    _git(clone, "checkout", "-q", "main")
    (clone / pr.ABSENCE).write_text(pr.render(side))
    assert "not an ancestor of HEAD" in _status(clone)[1][0]


def test_a_record_counts_the_public_paths_changed_since_and_stays_a_record(clone: Path) -> None:
    _recorded(clone)
    _commit(clone, "absence record")
    (clone / "README.md").write_text("A later public sentence that no search has read, forty characters and more.\n")
    _commit(clone, "edit")
    state, findings, notes = _status(clone)
    assert (state, findings) == ("ABSENCE-RECORDED", [])
    assert any("1 public path(s) changed since" in n for n in notes)


def test_a_shallow_clone_reads_the_record_and_does_not_place_it(clone: Path, tmp_path: Path) -> None:
    _recorded(clone)
    _commit(clone, "absence record")
    _commit(clone, "later")
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{clone}", str(shallow)], check=True, capture_output=True, env=_ENV)
    state, findings, notes = _status(shallow)
    assert (state, findings) == ("UNATTESTED", [])
    assert any("not placed in history" in n for n in notes)
    (shallow / pr.ABSENCE).write_text("{}\n")
    assert "invalid absence record" in _status(shallow)[1][0]


def test_the_operator_machine_is_told_the_record_is_not_its_own(clone: Path, operator: Path) -> None:
    _recorded(clone)
    _commit(clone, "absence record")
    _git(operator, "pull", "-q", "--ff-only", "origin", "main")
    state, findings, notes = _status(operator)
    assert (state, findings) == ("ABSENCE-RECORDED", [])
    assert any("another machine's statement" in n for n in notes)
    assert _no_private_text("\n".join(notes))


# --- importing a receipt ---------------------------------------------------------------------------


def test_a_receipt_taken_on_the_operator_machine_is_imported_on_a_clone(clone: Path, operator: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source, receipt = _receipt_file(operator, tmp_path)
    assert pr.main(["--root", str(clone), "import", str(source), "--dry-run"]) == 0
    assert not (clone / pc.RECEIPT).exists()
    assert pr.main(["--root", str(clone), "import", str(source)]) == 0
    printed = capsys.readouterr()
    assert _no_private_text(printed.out + printed.err)
    assert (clone / pc.RECEIPT).read_text() == pc.render(receipt)
    assert not list((clone / "docs").glob("*.importing"))
    state, findings, notes = _status(clone, require_current=True)
    assert (state, findings) == ("CURRENT", [])
    assert any("keyed commitment was not verified" in n for n in notes)
    _commit(clone, "receipt")
    # Imported again: nothing to do, and said so.
    _, notes = pr.import_receipt(clone, source)
    assert any("already the one in the tree" in n for n in notes)


def test_a_receipt_imported_later_says_what_it_does_not_cover(clone: Path, operator: Path, tmp_path: Path) -> None:
    source, _ = _receipt_file(operator, tmp_path)
    (clone / "README.md").write_text("A later public sentence that the comparison never read, forty characters.\n")
    (clone / "docs" / "NEW.md").write_text("A document written after the receipt was taken, forty characters.\n")
    _commit(clone, "two edits after the receipt's commit")
    _, notes = pr.import_receipt(clone, source)
    assert any("2 public path(s) changed since and are uncompared" in n for n in notes)
    state, findings, notes = _status(clone)
    assert (state, findings) == ("STALE", [])
    assert "changed since the receipt: README.md" in notes
    assert pr.main(["--root", str(clone), "status", "--require-current"]) == 1


def test_a_record_and_a_receipt_together_the_receipt_governs_and_the_order_is_said(clone: Path, operator: Path, tmp_path: Path) -> None:
    _recorded(clone)
    _commit(clone, "absence record")
    _git(operator, "pull", "-q", "--ff-only", "origin", "main")
    source, _ = _receipt_file(operator, tmp_path)
    pr.import_receipt(clone, source)
    state, findings, notes = _status(clone)
    assert (state, findings) == ("CURRENT", [])
    assert any("the receipt supersedes it" in n for n in notes)
    _commit(clone, "receipt")
    (clone / "README.md").write_text("A public sentence written after the receipt, forty characters and more.\n")
    _commit(clone, "edit")
    (clone / pr.ABSENCE).unlink()
    _commit(clone, "record retired")
    later = _recorded(clone)
    assert later["receipt_in_tree"] is True
    state, findings, notes = _status(clone)
    assert (state, findings) == ("STALE", [])
    assert any("a commit the receipt does not cover" in n for n in notes)


def _refuse(root: Path, source: Path, message: str) -> None:
    before = (root / pc.RECEIPT).read_bytes() if (root / pc.RECEIPT).exists() else None
    with pytest.raises(pr.ReceiptError, match=message):
        pr.import_receipt(root, source)
    assert pr.main(["--root", str(root), "import", str(source)]) == 1
    after = (root / pc.RECEIPT).read_bytes() if (root / pc.RECEIPT).exists() else None
    assert before == after


def test_import_refuses_what_is_not_a_receipt_file(clone: Path, operator: Path, tmp_path: Path) -> None:
    source, receipt = _receipt_file(operator, tmp_path)
    _recorded(clone)
    _refuse(clone, clone / pr.ABSENCE, "absence record")
    (clone / pr.ABSENCE).unlink()
    link = tmp_path / "link.json"
    link.symlink_to(source)
    _refuse(clone, link, "not a regular file")
    _refuse(clone, tmp_path / "missing.json", "not a regular file")
    big = tmp_path / "big.json"
    big.write_text(pc.render(receipt) + " " * pr.MAX_IMPORT_BYTES)
    _refuse(clone, big, "larger than")
    prose = tmp_path / "prose.json"
    prose.write_text("The comparison was run by hand and found nothing.\n")
    _refuse(clone, prose, "not UTF-8 JSON")
    binary = tmp_path / "binary.json"
    binary.write_bytes(b"\xff\xfe{}")
    _refuse(clone, binary, "not UTF-8 JSON")
    noted = tmp_path / "noted.json"
    noted.write_text(pc.render({**receipt, "note": "nothing found"}))
    _refuse(clone, noted, "keys differ")
    compact = tmp_path / "compact.json"
    compact.write_text(json.dumps(receipt))
    _refuse(clone, compact, "not in the form")
    marked = tmp_path / "marked.json"
    marked.write_text(pc.render({**receipt, "taken_utc": pc.new_canary()}))
    _refuse(clone, marked, "canary-shaped")


def test_import_copies_nothing_out_of_the_private_directory(operator: Path, tmp_path: Path) -> None:
    source, _ = _receipt_file(operator, tmp_path)
    inside = operator / "docs" / "private" / "receipt.json"
    shutil.copy(source, inside)
    _refuse(operator, inside, "nothing is copied out")
    _refuse(operator, operator / "docs" / "private" / "brief.md", "nothing is copied out")


def test_import_refuses_a_receipt_this_history_cannot_carry(clone: Path, operator: Path, tmp_path: Path) -> None:
    (operator / "README.md").write_text("A commit the operator made and never pushed, forty characters and more.\n")
    _commit(operator, "unpushed")
    ahead, receipt = _receipt_file(operator, tmp_path, "ahead.json")
    _refuse(clone, ahead, "does not hold")
    vacuous = tmp_path / "vacuous.json"
    head = _git(clone, "rev-parse", "HEAD").strip()
    forged = {**receipt, "commit": head, "tree": _git(clone, "rev-parse", "HEAD^{tree}").strip()}
    forged["tools"] = {tool: pc._sha256((clone / tool).read_bytes()) for tool in pc.TOOLS}
    forged["compared"] = {**receipt["compared"], "commit_blobs": pc._commit_blob_count(clone, head)}
    vacuous.write_text(pc.render({**forged, "private": {**forged["private"], "present": False}}))
    _refuse(clone, vacuous, "vacuous comparison")
    found = tmp_path / "found.json"
    found.write_text(pc.render({**forged, "findings": {**forged["findings"], "word_run": 1}}))
    _refuse(clone, found, "records findings")
    # The same forgery with nothing wrong in it passes on a clone without the key, as the
    # protocol document says, and is refused on the machine that holds the key.
    typed = tmp_path / "typed.json"
    typed.write_text(pc.render(forged))
    _, notes = pr.import_receipt(clone, typed, dry_run=True)
    assert any("keyed commitment was not verified" in n for n in notes)
    _git(operator, "reset", "-q", "--hard", head)
    _refuse(operator, typed, "this machine did not write this receipt")


def test_import_refuses_to_roll_the_comparison_back(clone: Path, operator: Path, tmp_path: Path) -> None:
    first, _ = _receipt_file(operator, tmp_path, "first.json")
    (operator / "README.md").write_text("A later public sentence the first comparison never read, forty characters.\n")
    _commit(operator, "edit")
    second, _ = _receipt_file(operator, tmp_path, "second.json")
    _git(clone, "pull", "-q", str(operator), "main")
    pr.import_receipt(clone, second)
    _refuse(clone, first, "roll the comparison back")
    # Forward is allowed: the first, then the second.
    (clone / pc.RECEIPT).unlink()
    pr.import_receipt(clone, first)
    pr.import_receipt(clone, second)
    assert _status(clone, require_current=True)[:2] == ("CURRENT", [])


def test_import_refuses_an_earlier_receipt_for_the_same_commit_and_a_tree_whose_receipt_is_invalid(clone: Path, operator: Path, tmp_path: Path) -> None:
    receipt, findings = pc.attest(operator)
    assert receipt is not None and findings == []
    again, _ = pc.attest(operator)
    assert again is not None
    stamp = int(receipt["taken_utc"][:4])
    earlier = tmp_path / "earlier.json"
    earlier.write_text(pc.render({**receipt, "taken_utc": f"{stamp - 1}{receipt['taken_utc'][4:]}"}))
    later = tmp_path / "later.json"
    later.write_text(pc.render(again))
    pr.import_receipt(clone, later)
    _refuse(clone, earlier, "later receipt for the same commit")
    (clone / pc.RECEIPT).write_text("{}\n")
    _refuse(clone, later, "is itself invalid")


# --- this repository -------------------------------------------------------------------------------


def test_this_repository_states_a_state_the_protocol_has_and_holds_any_record_it_commits() -> None:
    state, findings, _ = pr.status(_ROOT, history=True, require_current=False)
    assert findings == [], findings
    assert state in {"UNATTESTED", "ABSENCE-RECORDED", "STALE", "CURRENT"}
    if not (_ROOT / pc.RECEIPT).is_file():
        assert state == ("ABSENCE-RECORDED" if (_ROOT / pr.ABSENCE).is_file() and not privacy_gate.is_shallow(_ROOT) else "UNATTESTED")


def test_the_protocol_document_states_whether_an_absence_record_is_committed() -> None:
    """The document may not say a record exists while none does, nor call a record a receipt."""
    doc = (_ROOT / "docs" / "PRIVACY-COMPARE.md").read_text()
    assert ("An absence record is committed" in doc) == (_ROOT / pr.ABSENCE).is_file()
    assert "It is not a receipt" in doc
    if not (_ROOT / pc.RECEIPT).is_file():
        assert "No receipt is committed" in doc


def test_the_committed_record_never_stands_where_a_receipt_would() -> None:
    path = _ROOT / pr.ABSENCE
    if not path.is_file():
        pytest.skip("no absence record is committed")
    record = pr.validate_absence_schema(json.loads(path.read_text()))
    assert path.read_text() == pr.render(record)
    assert record["private"] == {"present": False, "comparison_ran": False}
    assert all(record["controls"].values()) and not any(record["findings"].values())
    with pytest.raises(pc.ReceiptError):
        pc.validate_schema(record)


def test_makefile_targets_run_the_script() -> None:
    makefile = (_ROOT / "Makefile").read_text()
    for target in ("privacy-record-absence", "privacy-import-receipt", "check-privacy-receipt", "privacy-receipt-controls"):
        assert f"\n{target}:" in makefile
    assert "scripts/privacy_receipt.py" in makefile
