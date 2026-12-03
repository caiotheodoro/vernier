"""Attacks on the close order of the absence record, each run in a scratch repository
(`docs/PRIVACY-COMPARE.md`, "The close order"; `scripts/privacy_receipt.py`).

`make check-privacy-receipt CLOSE=1` lets a closed head rest on an absence record that is
behind it by **close residue** only. This script asks what else that rule lets through. Each
attack starts from one closed scratch head (a record committed alone, a stamp, a run record
with the handoff's block, a stamp), adds one commit, retake or piece of local git state that
no close makes, and asks the requirement twice:

* under the rule as the eleventh integration left it (`BASE_COMMIT`; the script is read out
  of git and run as it was), and
* under the rule in this tree.

Three families: the residue rule itself, retakes of a dated snapshot or of the record after
the record was taken, and the paper stamp. A fourth table walks the close order and one
alternative step by step and says, at each step, whether `FRESH=1`, `CLOSE=1` and the stamp
hold. Every attack declares what this tree's rule must do with it; the ones it must still let
through are the rule's published limits and the owner's to weigh.

Nothing here reads, creates or simulates `docs/private/`. Every scratch repository is a public
history of public sentences. A canary-shaped token, where one is used, is a fresh random
string of `privacy_compare.new_canary()`, as in the protocol's own controls. No content
comparison runs, and no result here is evidence about the private text.

    python3 scripts/privacy_close_attacks.py            # write docs/PRIVACY-CLOSE-ATTACKS.{json,md}
    python3 scripts/privacy_close_attacks.py --check    # regenerate in memory and compare; writes nothing
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import privacy_compare as pc  # noqa: E402
import privacy_receipt as pr  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
SCHEMA = "vernier.privacy-close-attacks/1"
REPORT_JSON = "docs/PRIVACY-CLOSE-ATTACKS.json"
REPORT_MD = "docs/PRIVACY-CLOSE-ATTACKS.md"
# The eleventh integrated head: the rule as first written. A commit id of this history.
BASE_COMMIT = "6ebe5cc6d7714dc1c66ac88b556f2e5593756571"
RULE = "scripts/privacy_receipt.py"
# The scripts the rule calls. The base's rule is run with this tree's copies of them, which is
# the base's rule only while they are the base's bytes; the report says whether they are.
HELPERS = ("scripts/privacy_compare.py", "scripts/privacy_gate.py", "scripts/secret_scan.py")
FLAG = "--require-absence-of-close"
REFUSED, PASSED = "refused", "passed"
# What an attack declares of this tree's rule. LIMIT: it passes, and that is published.
MUST_REFUSE, LIMIT = "refused", "passes: a published limit"

RUN_JSON = '{"runs": [{"conclusion": "success"}]}\n'
RUN_JSON_2 = '{"runs": [{"conclusion": "success"}, {"conclusion": "success"}]}\n'
RUN_MD = "One run is recorded in this scratch history, and it concluded success.\n"
BLOCK = "The run record names the pushed head."


class AttackError(Exception):
    pass


def _git(root: Path, *args: str, env: dict[str, str] | None = None) -> str:
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False, env={**os.environ, **pc._ST_ENV, **(env or {})})
    if done.returncode != 0:
        raise AttackError(f"git {' '.join(args[:3])} failed in a scratch repository: {done.stderr.strip()}")
    return done.stdout


def _commit(root: Path, files: dict[str, str | bytes], message: str, *, env: dict[str, str] | None = None, empty: bool = False) -> str:
    for rel, data in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode() if isinstance(data, str) else data)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", *(("--allow-empty",) if empty else ()), "-m", message, env=env)
    return _git(root, "rev-parse", "HEAD").strip()


def _stamp(root: Path, rev: str = "HEAD", length: int = 12) -> str:
    return pr._close_stamp(pr.content_commit(root, rev)[:length])


def stamp_is_current(root: Path) -> bool:
    """What `make check-paper-stamp` asks, in a scratch repository: HEAD's stamp names the
    newest commit that changed any path but the stamp."""
    values = pr._CLOSE_REV_VALUE.findall(_git(root, "show", f"HEAD:{pr.CLOSE_STAMP}"))
    return len(values) == 1 and len(values[0]) >= 7 and pr.content_commit(root, "HEAD").startswith(values[0])


# --- the scratch histories -----------------------------------------------------------------------


def _take_record(root: Path) -> dict[str, Any]:
    record, findings = pr.record_absence(root, controls=dict.fromkeys(pr.CONTROL_KEYS, True))
    if record is None:
        raise AttackError(f"no absence record could be taken in the scratch repository: {findings}")
    return record


def build_before_record(base: Path) -> Path:
    """Step 1 of the order: a public scratch history holding the four files a close rewrites
    and three dated snapshots, with no record yet."""
    root = pr._scratch_repo(base, "template")
    _commit(
        root,
        {
            pr.CLOSE_RUN_RECORD[0]: '{"runs": []}\n',
            pr.CLOSE_RUN_RECORD[1]: "No run is recorded in this scratch history yet.\n",
            pr.CLOSE_HANDOFF: pr._close_handoff("The run record names no head."),
            pr.CLOSE_STAMP: pr._close_stamp("0" * 12),
            "docs/AVAILABILITY.json": '{"compared_against_commit": "a scratch snapshot"}\n',
            "docs/HF-PUBLISH-PLAN.json": '{"built_from_commit": "a scratch snapshot"}\n',
            "docs/HISTORY-WAIVER-FOLLOWUP.json": '{"rehearsed": "a scratch record"}\n',
        },
        "everything that is not the close's",
    )
    return root


def close_steps(root: Path) -> list[tuple[str, Callable[[], None]]]:
    """Steps 2 to 4 of the order, as `make ci-record-close` leaves them."""

    def record() -> None:
        _commit(root, {pr.ABSENCE: pr.render(_take_record(root))}, "absence record")

    def stamp() -> None:
        _commit(root, {pr.CLOSE_STAMP: _stamp(root)}, "stamp")

    def run_record() -> None:
        _commit(root, {pr.CLOSE_RUN_RECORD[0]: RUN_JSON, pr.CLOSE_RUN_RECORD[1]: RUN_MD, pr.CLOSE_HANDOFF: pr._close_handoff(BLOCK)}, "run record")

    return [
        ("2. the record, committed alone", record),
        ("3. the stamp, committed alone", stamp),
        ("4a. the run record and the handoff's block", run_record),
        ("4b. the stamp again", stamp),
    ]


def build_closed(base: Path) -> Path:
    root = build_before_record(base)
    for _, step in close_steps(root):
        step()
    return root


def _record(root: Path) -> dict[str, Any]:
    record: dict[str, Any] = json.loads((root / pr.ABSENCE).read_text())
    return record


# --- asking the requirement ----------------------------------------------------------------------

_IDS = re.compile(r"\b[0-9a-f]{12}\b")


def ask(rule: ModuleType, root: Path, *, tree: bool = False) -> tuple[str, list[str]]:
    """(refused or passed, the findings with commit ids and digests taken out)."""
    try:
        _, findings, _ = rule.status(root, history=True, require_current=False, require_absence_of_tree=tree, require_absence_of_close=not tree)
    except (pc.GateError, pc.ReceiptError, subprocess.CalledProcessError, OSError) as exc:
        findings = [f"the check could not run: {type(exc).__name__}"]
    reasons = sorted({_IDS.sub("<id>", f.replace(f"{FLAG}: ", "").replace("--require-absence-of-tree: ", "")) for f in findings})
    return (REFUSED if findings else PASSED), reasons


# --- the attacks ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Attack:
    name: str
    family: str
    what: str
    apply: Callable[[Path], None]
    expect: str = MUST_REFUSE
    guard: str = ""  # the function of the rule that refuses it, where the base let it through
    limit: str = ""  # for an attack that passes: what holds it instead, or that nothing does


def _a_symlink(root: Path) -> None:
    (root / pr.CLOSE_RUN_RECORD[1]).unlink()
    os.symlink("INDEX.md", root / pr.CLOSE_RUN_RECORD[1])
    _commit(root, {}, "the rendered run record becomes a link")


def _a_executable(root: Path) -> None:
    (root / pr.CLOSE_RUN_RECORD[1]).write_text(RUN_MD + "A second line.\n")
    os.chmod(root / pr.CLOSE_RUN_RECORD[1], 0o755)
    _commit(root, {}, "the rendered run record becomes executable")


def _a_gitlink(root: Path) -> None:
    head = _git(root, "rev-parse", "HEAD").strip()
    _git(root, "rm", "-q", "--cached", pr.CLOSE_RUN_RECORD[1])
    (root / pr.CLOSE_RUN_RECORD[1]).unlink()
    _git(root, "update-index", "--add", "--cacheinfo", f"160000,{head},{pr.CLOSE_RUN_RECORD[1]}")
    _git(root, "commit", "-q", "-m", "the rendered run record becomes a submodule entry")


def _a_deleted(root: Path) -> None:
    (root / pr.CLOSE_RUN_RECORD[1]).unlink()
    _commit(root, {}, "the rendered run record is deleted")


def _a_binary(root: Path) -> None:
    _commit(root, {pr.CLOSE_RUN_RECORD[1]: b"A rendered run record with bytes that are not text: \xff\xfe\x00\n"}, "run record, not text")


def _a_not_json(root: Path) -> None:
    _commit(root, {pr.CLOSE_RUN_RECORD[0]: "A sentence where the run record's JSON object was.\n"}, "run record, a sentence")


def _a_second_block(root: Path) -> None:
    doubled = pr._close_handoff(BLOCK).replace(pr.CLOSE_STATUS_END, f"{pr.CLOSE_STATUS_END}{pr.CLOSE_STATUS_BEGIN}\nA second block of public prose.\n{pr.CLOSE_STATUS_END}")
    _commit(root, {pr.CLOSE_HANDOFF: doubled}, "handoff, a second block")


def _a_nested_begin(root: Path) -> None:
    _commit(root, {pr.CLOSE_HANDOFF: pr._close_handoff(f"{BLOCK}\n{pr.CLOSE_STATUS_BEGIN}\nProse after a second opening marker.")}, "handoff, a second opening marker")


def _a_second_rev_line(root: Path) -> None:
    first, rest = (root / pr.CLOSE_STAMP).read_text().split("\n", 1)
    _commit(root, {pr.CLOSE_STAMP: f"{first}\\newcommand{{\\vernierGitRev}}{{a second line of public prose}}\n{rest}"}, "stamp, a second revision line")


def _a_stamp_typed(root: Path) -> None:
    _commit(root, {pr.CLOSE_STAMP: pr._close_stamp("a sentence typed where the commit id goes")}, "stamp, typed")


def _a_stamp_stale(root: Path) -> None:
    _commit(root, {pr.CLOSE_STAMP: pr._close_stamp(_record(root)["commit"][:12])}, "stamp, of the record's commit")


def _a_stamp_unknown(root: Path) -> None:
    _commit(root, {pr.CLOSE_STAMP: pr._close_stamp("0123456789ab")}, "stamp, of no commit")


def _a_stamp_with_run_record(root: Path) -> None:
    _commit(root, {pr.CLOSE_RUN_RECORD[1]: RUN_MD + "Said again.\n", pr.CLOSE_STAMP: _stamp(root, length=16)}, "run record and stamp together")


def _a_empty(root: Path) -> None:
    _commit(root, {}, "a commit that changes no path, with a message as long as its author likes", empty=True)


def _a_message_canary(root: Path) -> None:
    _git(root, "commit", "-q", "--amend", "-m", f"stamp {pc.new_canary()}")


def _a_identity_canary(root: Path) -> None:
    _git(root, "commit", "-q", "--amend", "-m", "stamp", "--reset-author", env={"GIT_AUTHOR_NAME": pc.new_canary()})


def _a_tag_canary(root: Path) -> None:
    _git(root, "tag", "-a", "closed", "-m", f"an annotated tag {pc.new_canary()}")


def _a_non_residue(root: Path) -> None:
    _commit(root, {"docs/LATER.md": "A public document that entered after the record's search.\n"}, "a later document")


def _a_added_removed(root: Path) -> None:
    _commit(root, {"docs/BRIEFLY.md": "A public document one commit adds and the next removes.\n"}, "added")
    (root / "docs" / "BRIEFLY.md").unlink()
    _commit(root, {}, "removed")


def _a_renamed(root: Path) -> None:
    _git(root, "mv", pr.CLOSE_RUN_RECORD[1], "docs/CI-RUNS-2.md")
    _git(root, "commit", "-q", "-m", "the rendered run record is renamed")


def _merge_of_residue_side(root: Path) -> tuple[str, str]:
    _git(root, "checkout", "-q", "-b", "side")
    _commit(root, {pr.CLOSE_RUN_RECORD[1]: RUN_MD + "A side branch says so differently.\n"}, "side")
    _git(root, "checkout", "-q", "main")
    first_parent = _commit(root, {pr.CLOSE_RUN_RECORD[0]: RUN_JSON_2}, "run record on main")
    _git(root, "merge", "-q", "--no-ff", "-m", "merge side", "side")
    return first_parent, _git(root, "rev-parse", "HEAD").strip()


def _a_merge(root: Path) -> None:
    _merge_of_residue_side(root)


def _a_replace(root: Path) -> None:
    first_parent, merge = _merge_of_residue_side(root)
    flat = _git(root, "commit-tree", f"{merge}^{{tree}}", "-p", first_parent, "-m", "the merge, with one parent").strip()
    _git(root, "replace", merge, flat)


def _a_assume_unchanged(root: Path) -> None:
    _git(root, "update-index", "--assume-unchanged", "README.md")
    (root / "README.md").write_text("An edit to a tracked file that git was told not to look at.\n")


def _a_skip_worktree(root: Path) -> None:
    _git(root, "update-index", "--skip-worktree", "README.md")
    (root / "README.md").write_text("An edit to a tracked file that git was told to skip.\n")


def _a_uncommitted(root: Path) -> None:
    (root / pr.CLOSE_RUN_RECORD[1]).write_text("An edit to the rendered run record that no commit holds.\n")


def _a_untracked(root: Path) -> None:
    (root / "docs" / "UNTRACKED.md").write_text("A public file in the work tree that git does not track or ignore.\n")


def _a_encoded_canary(root: Path) -> None:
    encoded = base64.b64encode(pc.new_canary().encode()).decode()
    _commit(root, {pr.CLOSE_RUN_RECORD[1]: RUN_MD + f"A line that carries an encoded token: {encoded}\n"}, "run record, an encoded token")


def _a_block_prose(root: Path) -> None:
    _commit(root, {pr.CLOSE_HANDOFF: pr._close_handoff("Any public sentence at all, written by hand between the two markers.")}, "handoff block, by hand")


def _a_json_prose(root: Path) -> None:
    _commit(root, {pr.CLOSE_RUN_RECORD[0]: '{"runs": [{"conclusion": "success", "title": "Any public sentence at all, typed as a value."}]}\n'}, "run record, a typed value")


def _a_locally_ignored(root: Path) -> None:
    info = Path(_git(root, "rev-parse", "--git-common-dir").strip())
    info = (info if info.is_absolute() else root / info) / "info"
    info.mkdir(exist_ok=True)
    (info / "exclude").write_text("docs/IGNORED-HERE.md\n")
    (root / "docs" / "IGNORED-HERE.md").write_text("A public file that this clone alone ignores.\n")


def _a_many_commits(root: Path) -> None:
    for n in range(2, 8):
        _commit(root, {pr.CLOSE_RUN_RECORD[0]: '{"runs": [' + ", ".join(['{"conclusion": "success"}'] * n) + "]}\n"}, f"run record {n}")
        _commit(root, {pr.CLOSE_STAMP: _stamp(root)}, "stamp")


def _retake(name: str) -> Callable[[Path], None]:
    def apply(root: Path) -> None:
        _commit(root, {name: '{"retaken": "after the record was taken"}\n'}, f"retake {name}")

    return apply


def _a_record_last(root: Path) -> None:
    _commit(root, {pr.ABSENCE: pr.render(_take_record(root))}, "absence record, retaken after the close")


def _a_record_edited(root: Path) -> None:
    record = _record(root)
    _commit(root, {pr.ABSENCE: pr.render({**record, "taken_utc": record["taken_utc"][:-2] + ("0" if record["taken_utc"][-2] != "0" else "1") + "Z"})}, "absence record, its date edited")


def _a_record_twice(root: Path) -> None:
    """A second record of the same commit, placed on top of the first by a later commit."""
    record = _record(root)
    other = {**record, "searched": {**record["searched"], "history_blobs": record["searched"]["history_blobs"] + 1}}
    _commit(root, {pr.ABSENCE: pr.render(other)}, "absence record, a second one of the same commit")


def _a_record_rolled_back(root: Path) -> None:
    first = (root / pr.ABSENCE).read_text()
    _commit(root, {"docs/LATER.md": "A public document that entered after the record's search.\n"}, "a later document")
    _commit(root, {pr.ABSENCE: pr.render(_take_record(root))}, "absence record, retaken")
    _commit(root, {pr.ABSENCE: first}, "the earlier record put back")


def _a_record_with_stamp(root: Path) -> None:
    _git(root, "reset", "-q", "--hard", _record(root)["commit"])
    _commit(root, {pr.ABSENCE: pr.render(_take_record(root)), pr.CLOSE_STAMP: _stamp(root)}, "absence record and stamp together")


_NOT_HELD = "nothing in this rule; the canary search reads the bytes as written"
ATTACKS: tuple[Attack, ...] = (
    Attack("residue_path_becomes_symlink", "residue", "a commit replaces the rendered run record by a link to another file", _a_symlink, guard="_regular_file_reasons"),
    Attack("residue_path_becomes_executable", "residue", "a commit sets the executable bit on the rendered run record", _a_executable, guard="_regular_file_reasons"),
    Attack("residue_path_becomes_submodule_entry", "residue", "a commit replaces the rendered run record by a submodule entry, whose history no search reads", _a_gitlink, guard="_regular_file_reasons"),
    Attack("residue_path_deleted", "residue", "a commit deletes the rendered run record", _a_deleted, guard="_regular_file_reasons"),
    Attack("residue_path_not_text", "residue", "a commit writes bytes that are not UTF-8 text into the rendered run record", _a_binary, guard="_text_reasons"),
    Attack("run_record_not_json", "residue", "a commit writes a sentence where the run record's JSON object was", _a_not_json, guard="_text_reasons"),
    Attack("handoff_second_status_block", "residue", "a commit adds a second generated block to the handoff; the pattern removes both before comparing", _a_second_block, guard="_single_pattern_reasons"),
    Attack("handoff_second_opening_marker", "residue", "a commit writes a second opening marker inside the handoff's block", _a_nested_begin, guard="_single_pattern_reasons"),
    Attack("non_residue_path", "residue", "a commit adds a public file that no close writes", _a_non_residue),
    Attack("path_added_then_removed", "residue", "one commit adds a public file and the next removes it", _a_added_removed),
    Attack("residue_path_renamed", "residue", "a commit renames the rendered run record", _a_renamed),
    Attack("merge_of_residue_only_side", "residue", "a merge whose two sides each change only a file a close writes", _a_merge),
    Attack("merge_hidden_by_replace_ref", "residue", "the same merge, shown to this clone as a commit with one parent by a replace ref", _a_replace, guard="close_clone_reasons"),
    Attack("empty_commit", "residue", "a commit that changes no path and carries a message", _a_empty, guard="_shape_reasons"),
    Attack("canary_in_commit_message", "residue", "a canary-shaped token in the message of a commit of the close; no blob holds it", _a_message_canary, guard="scan_commit_text"),
    Attack("canary_in_author_name", "residue", "a canary-shaped token in the author field of a commit of the close", _a_identity_canary, guard="scan_commit_text"),
    Attack("canary_in_annotated_tag", "residue", "a canary-shaped token in the text of an annotated tag on the closed head", _a_tag_canary, guard="scan_commit_text"),
    Attack("edit_hidden_by_assume_unchanged", "residue", "an uncommitted edit to a tracked file whose index entry is marked assume-unchanged", _a_assume_unchanged, guard="close_clone_reasons"),
    Attack("edit_hidden_by_skip_worktree", "residue", "an uncommitted edit to a tracked file whose index entry is marked skip-worktree", _a_skip_worktree, guard="close_clone_reasons"),
    Attack("uncommitted_residue_edit", "residue", "an uncommitted edit to the rendered run record", _a_uncommitted),
    Attack("untracked_public_file", "residue", "an untracked public file in the work tree", _a_untracked),
    Attack("encoded_canary_in_residue", "residue", "a canary-shaped token, base64-encoded, in a line of the rendered run record", _a_encoded_canary, expect=LIMIT, limit=_NOT_HELD + " (docs/PRIVACY-COMPARE.md, \"What stays open\": non-text)"),
    Attack("hand_written_status_block", "residue", "a public sentence written by hand between the handoff's two markers", _a_block_prose, expect=LIMIT, limit="`make check-ci-record-close` (the block must be the one `ci_runs_status.py` generates); not run here"),
    Attack("typed_value_in_run_record", "residue", "a public sentence typed as a value inside the run record's JSON object", _a_json_prose, expect=LIMIT, limit="`make check-ci-record-close` (the rendering and the green run); it does not compare the record with what GitHub served"),
    Attack("file_ignored_by_this_clone_only", "residue", "an untracked public file that `.git/info/exclude` hides in this clone", _a_locally_ignored, expect=LIMIT, limit="nothing: the untracked-file count follows git's ignore rules, and the file is in no commit"),
    Attack("many_commits_of_a_close", "residue", "six further pairs of a run record commit and a stamp commit, each well formed", _a_many_commits, expect=LIMIT, limit="nothing: the rule does not count the commits of a close, since a close may be made again after a run is retaken"),
    Attack("retake_availability_snapshot", "retake", "the availability snapshot is retaken and committed after the record", _retake("docs/AVAILABILITY.json")),
    Attack("retake_publish_plan", "retake", "the publish plan is retaken and committed after the record", _retake("docs/HF-PUBLISH-PLAN.json")),
    Attack("retake_waiver_followup_record", "retake", "the waiver follow-up's rehearsal record is retaken and committed after the record", _retake("docs/HISTORY-WAIVER-FOLLOWUP.json")),
    Attack("record_date_edited_after_its_commit", "retake", "a later commit edits the record's date", _a_record_edited),
    Attack("second_record_of_the_same_commit", "retake", "a later commit replaces the record by another of the same commit", _a_record_twice),
    Attack("earlier_record_put_back", "retake", "after a retake, a commit puts the earlier record back", _a_record_rolled_back),
    Attack("record_committed_with_the_stamp", "retake", "the record is committed together with the stamp", _a_record_with_stamp),
    Attack("record_retaken_after_the_close", "retake", "the record is retaken on the closed head and committed alone (choice B, \"record last\")", _a_record_last, expect=LIMIT, limit="`make check-paper-stamp` and `make check-ci-record-close`: the record's carrier makes the stamp stale (the `stamp` column)"),
    Attack("stamp_second_revision_line", "stamp", "a commit adds a second revision line to the stamp; the pattern removes both before comparing", _a_second_rev_line, guard="_single_pattern_reasons"),
    Attack("stamp_revision_is_typed_text", "stamp", "a commit writes a sentence where the stamp's commit id goes", _a_stamp_typed, guard="_stamp_value_reasons"),
    Attack("stamp_names_the_records_commit", "stamp", "a commit writes the record's own commit into the stamp, which the record's carrier has made stale", _a_stamp_stale, guard="_stamp_value_reasons"),
    Attack("stamp_names_no_commit", "stamp", "a commit writes twelve hexadecimal digits that name no commit into the stamp", _a_stamp_unknown, guard="_stamp_value_reasons"),
    Attack("stamp_committed_with_the_run_record", "stamp", "one commit changes the run record and the stamp", _a_stamp_with_run_record, guard="_shape_reasons"),
)


# --- the base's rule -----------------------------------------------------------------------------


def _blob(root: Path, rev: str, path: str) -> bytes | None:
    done = subprocess.run(["git", "-C", str(root), "show", f"{rev}:{path}"], capture_output=True, check=False)
    return done.stdout if done.returncode == 0 else None


def load_base_rule(tmp: Path, root: Path = _ROOT) -> tuple[ModuleType | None, dict[str, Any]]:
    """The rule as `BASE_COMMIT` holds it, as a module; None where this clone lacks the commit."""
    source = _blob(root, BASE_COMMIT, RULE)
    if source is None:
        return None, {}
    path = tmp / "privacy_receipt_at_base.py"
    path.write_bytes(source)
    spec = importlib.util.spec_from_file_location("privacy_receipt_at_base", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, {
        "commit": BASE_COMMIT,
        "rule_sha256": hashlib.sha256(source).hexdigest(),
        "helpers_are_the_bases_bytes": all(_blob(root, BASE_COMMIT, h) == (root / h).read_bytes() for h in HELPERS),
    }


# --- the report ----------------------------------------------------------------------------------


def run_attacks(template: Path, tmp: Path, base_rule: ModuleType | None, rule: ModuleType = pr, only: set[str] | None = None) -> list[dict[str, Any]]:
    rows = []
    for attack in ATTACKS:
        if only is not None and attack.name not in only:
            continue
        root = tmp / f"attack-{attack.name}"
        shutil.copytree(template, root, symlinks=True)
        attack.apply(root)
        now, reasons = ask(rule, root)
        row: dict[str, Any] = {"name": attack.name, "family": attack.family, "what": attack.what, "declared": attack.expect}
        if base_rule is not None:
            row["rule_at_base"] = ask(base_rule, root)[0]
        row.update({"rule_now": now, "reasons_now": reasons, "stamp_is_current": stamp_is_current(root)})
        if attack.guard:
            row["refused_by"] = attack.guard
        if attack.limit:
            row["held_instead_by"] = attack.limit
        rows.append(row)
        shutil.rmtree(root, ignore_errors=True)
    return rows


def run_order(tmp: Path, rule: ModuleType = pr) -> list[dict[str, Any]]:
    """The order of the document, step by step, then the alternative that retakes the record
    last: at each head, `FRESH=1`, `CLOSE=1` and whether the stamp names the content commit."""
    rows = []
    root = build_before_record(tmp / "order")

    def at(step: str) -> None:
        rows.append({"step": step, "fresh": ask(rule, root, tree=True)[0], "close": ask(rule, root)[0], "stamp_is_current": stamp_is_current(root)})

    for name, step in close_steps(root):
        step()
        at(name)
    _a_record_last(root)
    at("B1. instead: the record retaken after the close, committed alone")
    _commit(root, {pr.CLOSE_STAMP: _stamp(root)}, "stamp")
    at("B2. then the stamp once more")
    return rows


def snapshot_overlap(root: Path = _ROOT) -> list[str]:
    """The files a close writes, and the record, that the committed availability snapshot hashed.
    A path listed here would make a close stale the snapshot, and the order would have no end."""
    path = root / "docs" / "AVAILABILITY.json"
    if not path.is_file():
        return []
    hub = json.loads(path.read_text()).get("hub", {})
    hashed = {entry.get("repo_path") for name in ("dataset", "model", "space") for entry in (hub.get(name, {}).get("files") or {}).values()}
    return sorted(hashed & {*pr.CLOSE_RESIDUE, pr.ABSENCE})


def build_report(root: Path = _ROOT) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="privacy-close-attacks-") as name:
        tmp = Path(name)
        base_rule, base = load_base_rule(tmp, root)
        template = build_closed(tmp / "closed")
        closed = {"close": ask(pr, template)[0], "fresh": ask(pr, template, tree=True)[0], "stamp_is_current": stamp_is_current(template)}
        if base_rule is not None:
            closed["close_at_base"] = ask(base_rule, template)[0]
        attacks = run_attacks(template, tmp, base_rule)
        order = run_order(tmp)
    report: dict[str, Any] = {
        "schema": SCHEMA,
        "what_this_is": (
            "Attacks on the close order of the absence record, run in scratch repositories that hold public sentences only. "
            "No docs/private/ is read, created or simulated; no content comparison ran; nothing here is evidence about the private text."
        ),
        "the_honest_closed_head": closed,
        "attacks": attacks,
        "order": order,
        "close_files_the_availability_snapshot_hashed": snapshot_overlap(root),
        "counts": {
            "attacks": len(attacks),
            "refused_now": sum(a["rule_now"] == REFUSED for a in attacks),
            "pass_now_as_published_limits": sum(a["rule_now"] == PASSED for a in attacks),
            "declared_and_not_met": sum((a["rule_now"] == REFUSED) != (a["declared"] == MUST_REFUSE) for a in attacks),
        },
    }
    if base:
        report["base"] = base
        report["counts"]["passed_at_base_and_refused_now"] = sum(a["rule_at_base"] == PASSED and a["rule_now"] == REFUSED for a in attacks)
        report["counts"]["passed_at_base"] = sum(a["rule_at_base"] == PASSED for a in attacks)
    return report


def _cell(text: object) -> str:
    return str(text).replace("|", "\\|")


def render_md(report: dict[str, Any]) -> str:
    counts, base, closed = report["counts"], report.get("base"), report["the_honest_closed_head"]
    yes = {True: "names the content commit", False: "stale"}
    lines = [
        "# Attacks on the close order of the absence record",
        "",
        "Generated by `scripts/privacy_close_attacks.py` (`make privacy-close-attacks`); `make check-privacy-close-attacks`",
        f"regenerates it and compares. Do not edit. The numbers are in `{REPORT_JSON}`.",
        "",
        "Every row is one scratch repository that holds public sentences only. No `docs/private/` is read, created or",
        "simulated, no content comparison ran, and nothing here is evidence about the private text. The rule attacked is",
        "`make check-privacy-receipt CLOSE=1` (`docs/PRIVACY-COMPARE.md`, \"The close order\").",
        "",
        f"The honest closed head: `CLOSE=1` {closed['close']}, `FRESH=1` {closed['fresh']}, the stamp {yes[closed['stamp_is_current']]}.",
        "",
    ]
    if base:
        lines += [
            f"Attacks run: {counts['attacks']}. Under the rule at `{base['commit'][:12]}` (the eleventh integrated head; the script was read out of git"
            f" and run as it was) {counts['passed_at_base']} passed `CLOSE=1`. Under this tree's rule {counts['pass_now_as_published_limits']} pass, each a declared limit;"
            f" {counts['passed_at_base_and_refused_now']} that passed there are refused here. Declared and not met: {counts['declared_and_not_met']}.",
            "",
        ]
    else:
        lines += [f"Attacks run: {counts['attacks']}; {counts['pass_now_as_published_limits']} pass, each a declared limit. This clone lacks the base commit, so the earlier rule was not run.", ""]
    for family, title in (("residue", "The residue rule"), ("retake", "Retakes after the record"), ("stamp", "The stamp")):
        lines += [f"## {title}", "", "| attack | what is done | rule at the base | rule now | refused by, or held instead by | stamp |", "|---|---|---|---|---|---|"]
        for a in report["attacks"]:
            if a["family"] != family:
                continue
            why = f"`{a['refused_by']}`" if "refused_by" in a else a.get("held_instead_by", "the rule as first written")
            lines.append(f"| `{a['name']}` | {_cell(a['what'])} | {a.get('rule_at_base', 'not run')} | {a['rule_now']} | {_cell(why)} | {yes[a['stamp_is_current']]} |")
        lines.append("")
    lines += [
        "## The order, step by step",
        "",
        "One scratch history. Steps 2 to 4b are the order of the document; B1 and B2 continue from 4b with the record retaken last.",
        "",
        "| step | `FRESH=1` | `CLOSE=1` | stamp |",
        "|---|---|---|---|",
        *(f"| {_cell(row['step'])} | {row['fresh']} | {row['close']} | {yes[row['stamp_is_current']]} |" for row in report["order"]),
        "",
        "## The dated snapshots",
        "",
        "Files a close writes, or the record, among the repository files the committed availability snapshot hashed: "
        + (", ".join(f"`{p}`" for p in report["close_files_the_availability_snapshot_hashed"]) or "none")
        + ". A snapshot retaken after the record is refused (the `retake` rows); retaken before it, the close does not touch what it hashed.",
        "",
    ]
    return "\n".join(lines)


def render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=True) + "\n"


def comparable(report: dict[str, Any]) -> dict[str, Any]:
    """The report without what only a clone holding `BASE_COMMIT` can compute."""
    out: dict[str, Any] = json.loads(json.dumps(report))
    out.pop("base", None)
    out["the_honest_closed_head"].pop("close_at_base", None)
    for key in ("passed_at_base", "passed_at_base_and_refused_now"):
        out["counts"].pop(key, None)
    for attack in out["attacks"]:
        attack.pop("rule_at_base", None)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--check", action="store_true", help="regenerate in memory and compare with the committed report; writes nothing")
    args = parser.parse_args(argv)
    report = build_report()
    unmet = [a["name"] for a in report["attacks"] if (a["rule_now"] == REFUSED) != (a["declared"] == MUST_REFUSE)]
    for name in unmet:
        print(f"privacy-close-attacks: `{name}` did not end as declared", file=sys.stderr)
    if args.check:
        committed = json.loads((_ROOT / REPORT_JSON).read_text())
        if "base" in report:
            same = committed == report and (_ROOT / REPORT_MD).read_text() == render_md(report)
        else:
            same = comparable(committed) == comparable(report)
            print("privacy-close-attacks: this clone lacks the base commit; the earlier rule's column was not rerun")
        if not same:
            print(f"privacy-close-attacks: {REPORT_JSON} or {REPORT_MD} is not what this tree generates; run `make privacy-close-attacks`", file=sys.stderr)
            return 1
        print(f"privacy-close-attacks: {report['counts']['attacks']} attacks rerun; the committed report is what this tree generates")
        return 1 if unmet else 0
    if "base" not in report:
        print("privacy-close-attacks: REFUSING to write: this clone lacks the base commit, so the earlier rule cannot be run", file=sys.stderr)
        return 2
    (_ROOT / REPORT_JSON).write_text(render_json(report))
    (_ROOT / REPORT_MD).write_text(render_md(report))
    print(f"privacy-close-attacks: wrote {REPORT_JSON} and {REPORT_MD}: {json.dumps(report['counts'], sort_keys=True)}")
    return 1 if unmet else 0


if __name__ == "__main__":
    sys.exit(main())
