"""The operator-local privacy comparison (`scripts/privacy_compare.py`, `docs/PRIVACY-COMPARE.md`).

Every private sentence here is synthetic and lives in a scratch repository. Canary tokens are
built at run time: no file of this repository may hold a string of the canary's shape, and one
test below holds the repository to that.
"""

from __future__ import annotations

import copy
import json
import os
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

_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
}
_PRIVATE = "The outreach plan is to contact the vendor's head of data in the second week of the quarter."
_PRIVATE_WORDS = ("outreach", "vendor's", "quarter")


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, env=_ENV).stdout


def _commit(root: Path, message: str = "c") -> str:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--allow-empty", "-m", message)
    return _git(root, "rev-parse", "HEAD").strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A public repository that carries the three tools, as a receipt hashes them at its commit."""
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (root / "scripts").mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / ".gitignore").write_text("docs/private/\n")
    (root / "README.md").write_text("A public sentence that is comfortably longer than forty characters.\n")
    for tool in (*pc.TOOLS, *pc.TOOL_DEPENDENCIES):
        shutil.copy(_ROOT / tool, root / tool)
    _commit(root, "init")
    return root


@pytest.fixture
def operator(repo: Path) -> Path:
    """The same repository on the machine that holds docs/private/."""
    private = repo / "docs" / "private"
    private.mkdir()
    (private / "brief.md").write_text(f"# Brief\n\n{_PRIVATE}\n")
    return repo


def _attested(root: Path) -> dict[str, Any]:
    receipt, findings = pc.attest(root)
    assert findings == [] and receipt is not None
    (root / pc.RECEIPT).write_text(pc.render(receipt))
    _commit(root, "receipt")
    return receipt


def _status(root: Path, **kwargs: bool) -> tuple[str, list[str], list[str]]:
    return pc.check(root, history=kwargs.get("history", True), require_current=kwargs.get("require_current", False))


def _rewrite(root: Path, receipt: dict[str, Any]) -> None:
    (root / pc.RECEIPT).write_text(pc.render(receipt))


def _no_private_text(printed: str) -> bool:
    return not any(word in printed.lower() for word in _PRIVATE_WORDS)


# --- the detectors fire ----------------------------------------------------------------------------


def test_self_test_shows_every_detector_firing_and_the_control_silent() -> None:
    tested = pc.self_test()
    assert set(tested) == set(pc._SELF_TEST_KEYS)
    assert all(tested.values()), tested


def test_attest_refuses_a_verbatim_quote_and_writes_no_receipt(operator: Path) -> None:
    (operator / "notes.md").write_text(f"As planned: {_PRIVATE}\n")
    _commit(operator)
    receipt, findings = pc.attest(operator)
    assert receipt is None
    assert any("notes.md:1" in f for f in findings)
    assert _no_private_text("\n".join(findings))
    assert pc.main(["--root", str(operator), "attest"]) == 1
    assert not (operator / pc.RECEIPT).exists()


def test_attest_refuses_a_sentence_reflowed_across_lines_which_the_gate_alone_passes(operator: Path) -> None:
    words = _PRIVATE.upper().replace(".", "").split()
    (operator / "notes.md").write_text("> " + " ".join(words[:7]) + "\n> " + " ".join(words[7:]) + "!\n")
    _commit(operator)
    assert privacy_gate.check_content_leak(operator) == []  # the limit docs/PRIVACY-CI.md publishes
    receipt, findings = pc.attest(operator)
    assert receipt is None
    assert any(f.startswith("private word run in notes.md:1") for f in findings)
    assert _no_private_text("\n".join(findings))


def test_attest_refuses_a_quote_that_was_committed_and_then_removed(operator: Path) -> None:
    (operator / "notes.md").write_text(f"{_PRIVATE}\n")
    _commit(operator, "leak")
    (operator / "notes.md").unlink()
    _commit(operator, "remove")
    assert privacy_gate.run(operator, require_history=True)[0] == []  # the gate reads the work tree's text only
    receipt, findings = pc.attest(operator)
    assert receipt is None
    assert any(f.startswith("private line in blob") and "(notes.md)" in f for f in findings)
    assert _no_private_text("\n".join(findings))


def test_attest_refuses_a_quote_on_another_branch(operator: Path) -> None:
    _git(operator, "checkout", "-q", "-b", "side")
    (operator / "notes.md").write_text(f"{_PRIVATE}\n")
    _commit(operator, "leak")
    _git(operator, "checkout", "-q", "main")
    receipt, findings = pc.attest(operator)
    assert receipt is None and any("private line in blob" in f for f in findings)


def test_a_word_run_shorter_than_the_window_or_than_forty_characters_is_not_a_finding(operator: Path) -> None:
    (operator / "notes.md").write_text("we will contact the vendor's head of data soon\n" "a b c d e f g h i j k l\n")
    (operator / "docs" / "private" / "short.md").write_text("a b c d e f g h i j k l\n")
    _commit(operator)
    receipt, findings = pc.attest(operator)
    assert findings == [] and receipt is not None


# --- canaries --------------------------------------------------------------------------------------


def test_plant_refuses_where_the_directory_is_absent_or_not_ignored(repo: Path) -> None:
    with pytest.raises(pc.GateError, match="absent"):
        pc.plant(repo, per_file=False)
    assert not (repo / "docs" / "private").exists()
    (repo / "docs" / "private").mkdir()
    (repo / ".gitignore").write_text("")
    with pytest.raises(pc.GateError, match="ignore rule missing"):
        pc.plant(repo, per_file=False)
    assert list((repo / "docs" / "private").iterdir()) == []


def test_plant_is_idempotent_and_changes_only_text_notes(operator: Path) -> None:
    private = operator / "docs" / "private"
    (private / "sheet.csv").write_text("a,b\n1,2\n")
    before = (private / "brief.md").read_text()
    assert pc.canary_state(operator) == (False, False)
    pc.plant(operator, per_file=False)
    assert pc.canary_state(operator) == (True, False)
    assert (private / "brief.md").read_text() == before
    pc.plant(operator, per_file=True)
    assert pc.canary_state(operator) == (True, True)
    after = (private / "brief.md").read_text()
    assert after.startswith(before) and pc.CANARY_PREFIX in after
    marker = (operator / pc.CANARY_FILE).read_text()
    pc.plant(operator, per_file=True)
    assert (private / "brief.md").read_text() == after and (operator / pc.CANARY_FILE).read_text() == marker
    assert (private / "sheet.csv").read_text() == "a,b\n1,2\n"
    assert _git(operator, "status", "--porcelain") == ""  # all of it is ignored


def test_check_refuses_a_canary_in_a_tracked_file_a_binary_a_release_tree_and_history(repo: Path) -> None:
    token = pc.new_canary()
    assert _status(repo)[1] == []

    (repo / "copied.md").write_text(f"line one\n<!-- {token} -->\n")
    _commit(repo, "leak")
    status, findings, _ = _status(repo)
    assert any("copied.md:2" in f for f in findings) and token not in "\n".join(findings)
    assert pc.main(["--root", str(repo), "check"]) == 1

    (repo / "copied.md").unlink()
    _commit(repo, "remove")
    assert _status(repo, history=False)[1] == []
    assert any("canary in history" in f and "(copied.md)" in f for f in _status(repo)[1])

    other = pc.new_canary()
    (repo / "hf").mkdir()
    (repo / "hf" / "bundle.bin").write_bytes(b"\x00\xff\xfe" + other.encode() + b"\x00")
    assert any("hf/bundle.bin" in f for f in _status(repo, history=False)[1])


def test_a_canary_shape_needs_all_thirty_two_hex_digits(repo: Path) -> None:
    (repo / "doc.md").write_text(f"The shape is {pc.CANARY_PREFIX}<32 hex> and {pc.CANARY_PREFIX}{'0' * 31}.\n")
    _commit(repo)
    assert _status(repo)[1] == []


# --- the receipt -----------------------------------------------------------------------------------


def test_attest_refuses_a_vacuous_or_unbound_comparison(repo: Path, tmp_path: Path) -> None:
    with pytest.raises(pc.GateError, match="absent"):
        pc.attest(repo)
    private = repo / "docs" / "private"
    private.mkdir()
    (private / "empty.md").write_text("# short\n")
    with pytest.raises(pc.GateError, match="vacuous"):
        pc.attest(repo)
    (private / "brief.md").write_text(f"{_PRIVATE}\n")
    (repo / "README.md").write_text("An uncommitted edit to a tracked public file, longer than forty characters.\n")
    with pytest.raises(pc.GateError, match="differ from HEAD"):
        pc.attest(repo)
    _git(repo, "checkout", "--", "README.md")
    with pytest.raises(pc.GateError, match="window"):
        pc.attest(repo, k=pc.SHINGLE_WORDS_MAX + 1)
    _commit(repo, "second")
    shallow = tmp_path / "shallow"
    _git(tmp_path, "clone", "-q", "--depth", "1", f"file://{repo}", str(shallow))
    shutil.copytree(private, shallow / "docs" / "private")
    with pytest.raises(pc.GateError, match="shallow"):
        pc.attest(shallow)
    assert pc.main(["--root", str(shallow), "attest"]) == 2


def test_a_clean_comparison_writes_a_receipt_that_is_current_until_a_public_file_changes(operator: Path) -> None:
    pc.plant(operator, per_file=True)
    head = _git(operator, "rev-parse", "HEAD").strip()
    assert _status(operator)[0] == "UNATTESTED"
    assert pc.main(["--root", str(operator), "check", "--require-current"]) == 1
    assert pc.main(["--root", str(operator), "attest"]) == 0
    receipt = json.loads((operator / pc.RECEIPT).read_text())
    assert receipt["commit"] == head and receipt["private"] == {
        "present": True, "distinctive_lines": True, "canary_directory": True, "canary_every_text_file": True,
    }
    assert _status(operator)[0] == "CURRENT"  # written, not yet committed
    _commit(operator, "receipt")
    status, findings, notes = _status(operator, require_current=True)
    assert (status, findings) == ("CURRENT", [])
    assert any("keyed commitment verified" in n for n in notes)

    (operator / "README.md").write_text("A later public sentence that no comparison has read, forty characters and more.\n")
    status, findings, notes = _status(operator)
    assert (status, findings) == ("STALE", []) and "changed since the receipt: README.md" in notes
    _commit(operator, "edit")
    assert _status(operator)[0] == "STALE"
    assert pc.main(["--root", str(operator), "check", "--require-current"]) == 1
    _attested(operator)
    assert _status(operator, require_current=True)[:2] == ("CURRENT", [])


def test_a_receipt_carries_no_private_text_and_no_free_text_field(operator: Path) -> None:
    receipt = _attested(operator)
    text = (operator / pc.RECEIPT).read_text()
    assert _no_private_text(text) and "brief" not in text

    def leaves(value: object) -> list[object]:
        if isinstance(value, dict):
            return [leaf for v in value.values() for leaf in leaves(v)]
        return [value]

    for leaf in leaves(receipt):
        assert (
            leaf is None or isinstance(leaf, (bool, int))
            or (isinstance(leaf, str) and (leaf == pc.SCHEMA or pc._UTC.fullmatch(leaf) or pc._HEX40.fullmatch(leaf) or pc._HEX64.fullmatch(leaf)))
        ), leaf
    # Neither commitment is a plain digest of anything in the private directory.
    private_lines = privacy_gate._private_lines(operator)
    assert receipt["commitments"]["private_corpus"] not in {pc._sha256(line.encode()) for line in private_lines}


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda r: r.update(note="the plan is on track"), "keys differ"),
        (lambda r: r["private"].update(files=["brief.md"]), "`private` keys differ"),
        (lambda r: r["compared"].update(public_files="many"), "not a count"),
        (lambda r: r["findings"].update(line=-1), "non-negative"),
        (lambda r: r["findings"].update(history=1), "records findings: history"),
        (lambda r: r["self_test"].update(reflow=False), "did not fire: reflow"),
        (lambda r: r["private"].update(distinctive_lines=False), "vacuous"),
        (lambda r: r["parameters"].update(shingle_words=pc.SHINGLE_WORDS_MAX + 1), "window"),
        (lambda r: r["parameters"].update(min_leak_chars=400), "threshold"),
        (lambda r: r.update(tree="0" * 40), "tree"),
        (lambda r: r.update(commit="1" * 40), "does not hold"),
        (lambda r: r["tools"].update({"scripts/privacy_gate.py": "0" * 64}), "not the file the receipt hashed"),
        (lambda r: r["compared"].update(commit_blobs=1), "count of blobs"),
        (lambda r: r.update(taken_utc="last Tuesday, after the call"), "UTC second"),
        (lambda r: r["commitments"].update(private_corpus="see docs/private/brief.md"), "keyed SHA-256"),
    ],
)
def test_check_refuses_a_receipt_attest_could_not_have_written(operator: Path, tmp_path: Path, mutate: Any, message: str) -> None:
    receipt = _attested(operator)
    public = tmp_path / "public"
    _git(tmp_path, "clone", "-q", f"file://{operator}", str(public))  # no docs/private/, no key
    assert _status(public)[:2] == ("CURRENT", [])
    forged = copy.deepcopy(receipt)
    mutate(forged)
    _rewrite(public, forged)
    status, findings, _ = _status(public)
    assert status == "INVALID" and len(findings) == 1 and message in findings[0], findings
    assert pc.main(["--root", str(public), "check"]) == 1


def test_check_refuses_a_receipt_for_a_commit_outside_this_history_or_reformatted(operator: Path) -> None:
    receipt = _attested(operator)
    (operator / pc.RECEIPT).write_text(json.dumps(receipt))
    assert "not in the form" in _status(operator)[1][0]
    _rewrite(operator, receipt)
    assert _status(operator)[0] == "CURRENT"
    _git(operator, "checkout", "-q", "--orphan", "elsewhere")
    _commit(operator, "unrelated root")
    assert "not an ancestor" in _status(operator)[1][0]


def test_a_clone_without_the_key_says_the_commitment_is_unverified_and_the_operator_machine_refuses_a_forgery(
    operator: Path, tmp_path: Path
) -> None:
    receipt = _attested(operator)
    forged = copy.deepcopy(receipt)
    forged["taken_utc"] = "2031-01-01T00:00:00Z"  # schema-valid, and not what this machine signed
    public = tmp_path / "public"
    _git(tmp_path, "clone", "-q", f"file://{operator}", str(public))
    _rewrite(public, forged)
    status, findings, notes = _status(public)
    assert findings == [] and any("was not verified" in n for n in notes)  # the published limit
    _rewrite(operator, forged)
    status, findings, _ = _status(operator)
    assert status == "INVALID" and "did not write this receipt" in findings[0]


def test_the_operator_machine_sees_that_the_private_notes_changed_after_the_receipt(operator: Path) -> None:
    _attested(operator)
    assert _status(operator)[0] == "CURRENT"
    (operator / "docs" / "private" / "later.md").write_text("A later private note that no comparison has read, and it is long enough.\n")
    status, _, notes = _status(operator)
    assert status == "STALE" and any("docs/private/ changed since the receipt" in n for n in notes)


def test_a_release_tree_built_after_the_receipt_is_uncompared(operator: Path) -> None:
    _attested(operator)
    (operator / "hf").mkdir()
    (operator / "hf" / "card.md").write_text("A built release file that the comparison never read, forty characters long.\n")
    status, _, notes = _status(operator)
    assert status == "STALE" and "release tree hf/ was absent when the receipt was taken" in notes


def test_check_in_a_shallow_clone_notes_what_it_skipped_and_refuses_a_receipt_it_cannot_place(operator: Path, tmp_path: Path) -> None:
    _attested(operator)
    shallow = tmp_path / "shallow"
    _git(tmp_path, "clone", "-q", "--depth", "1", f"file://{operator}", str(shallow))
    status, findings, notes = _status(shallow)
    assert any("shallow clone: history was not searched" in n for n in notes)
    assert status == "INVALID" and "shallow" in findings[0]


def test_check_refuses_outside_a_git_work_tree(tmp_path: Path) -> None:
    assert pc.main(["--root", str(tmp_path), "check"]) == 2


# --- a directory that is not a checkout ------------------------------------------------------------


def test_scan_tree_finds_a_canary_in_a_download_that_is_not_a_checkout(repo: Path, tmp_path: Path) -> None:
    download = tmp_path / "download"
    (download / "nested").mkdir(parents=True)
    (download / "README.md").write_text("A published sentence that has nothing private in it at all.\n")
    findings, notes = pc.scan_tree(repo, download)
    assert findings == [] and any("canaries only" in n for n in notes)
    assert pc.main(["--root", str(repo), "scan-tree", str(download)]) == 0

    token = pc.new_canary()
    (download / "nested" / "packed.bin").write_bytes(b"\x00\xfe" + token.encode() + b"\x00")
    findings, _ = pc.scan_tree(repo, download)
    assert any("nested/packed.bin" in f for f in findings) and token not in "\n".join(findings)
    assert pc.main(["--root", str(repo), "scan-tree", str(download)]) == 1


def test_scan_tree_on_the_operator_machine_compares_text_and_prints_none_of_it(operator: Path, tmp_path: Path) -> None:
    download = tmp_path / "download"
    download.mkdir()
    (download / "card.md").write_text("intro\n" + _PRIVATE + "\n")
    words = _PRIVATE.split()
    (download / "reflowed.txt").write_text(" ".join(words[:6]).upper() + "\n" + " ".join(words[6:]) + "\n")
    findings, notes = pc.scan_tree(operator, download)
    assert any("private line in card.md:2" in f for f in findings)
    assert any("private word run in reflowed.txt" in f for f in findings)
    assert _no_private_text("\n".join([*findings, *notes]))
    assert any("also compared" in n for n in notes)


def test_scan_tree_refuses_an_empty_or_missing_or_private_directory(operator: Path, tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    for target in (empty, tmp_path / "absent", operator / "docs" / "private"):
        with pytest.raises(pc.GateError):
            pc.scan_tree(operator, target)
        assert pc.main(["--root", str(operator), "scan-tree", str(target)]) == 2


# --- this repository -------------------------------------------------------------------------------


def test_this_repository_carries_no_canary_and_any_receipt_it_commits_is_valid() -> None:
    status, findings, _ = pc.check(_ROOT, history=True, require_current=False)
    assert findings == [], findings
    assert status in {"UNATTESTED", "STALE", "CURRENT"}
    if not (_ROOT / pc.RECEIPT).is_file():
        assert status == "UNATTESTED"


def test_the_protocol_document_states_the_receipt_state_this_tree_is_in() -> None:
    """The document may not say a comparison has been recorded while no receipt is committed."""
    doc = (_ROOT / "docs" / "PRIVACY-COMPARE.md").read_text()
    sentence = "No receipt is committed"
    assert (sentence in doc) == (not (_ROOT / pc.RECEIPT).is_file())


def test_makefile_targets_and_hook_run_the_script() -> None:
    makefile = (_ROOT / "Makefile").read_text()
    for target in ("privacy-plant", "privacy-attest", "check-privacy-compare", "privacy-compare-self-test", "privacy-scan-tree"):
        assert f"\n{target}:" in makefile
    assert "check-privacy-compare" in (_ROOT / "scripts" / "pre-commit").read_text()

def test_scratch_operators_receive_the_validation_log_zip_dependency() -> None:
    """privacy_gate and secret_scan import the zip reader; scratch operators must receive it."""
    assert "scripts/validation_log_zip.py" in pc.TOOL_DEPENDENCIES
    assert "scripts/validation_log_zip.py" not in pc.TOOLS
