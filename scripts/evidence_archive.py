"""A tracked, content-addressed archive for evidence written outside the tree (`docs/DECISIONS.md` D151).

An integration report and an independent verifier's report are written beside the repository,
about one commit of it. Until D151 neither could be committed: at the repository root the
fifth integration report failed `make check-release-metadata`, because it names the two dated
snapshots and is neither held to them nor exempted (`scripts/snapshot_claims.py`, rule C), and
the integrator rightly would not exempt a file by hand. So the record of what was merged, what
was refused and what the verifier found lived on one machine, and the runs it cites were in no
committed file.

The conflict is between two kinds of document. A current-state document says what is true now
and is held to the tree. A report says what its author saw at one commit; it is false as a
description of any later tree, and editing it to keep up would destroy it as a record. This
archive holds the second kind so that it cannot be mistaken for the first:

    docs/archive/objects/<sha256><suffix>   the bytes, named by their own digest
    docs/archive/MANIFEST.json              what each object is, and which commit it is about
    docs/archive/README.md                  rendered from the manifest and the objects; nothing typed

    python3 scripts/evidence_archive.py add --file <path> --role <role> --wave <n> \
        --describes-branch <branch> --describes-commit <sha>
    python3 scripts/evidence_archive.py observe-run <run id> [--log-lines <regex>] [--for <object>]
    python3 scripts/evidence_archive.py archive-wave --wave <n> --describes-branch <branch> \
        --describes-commit <sha> [--integration <path>] [--verifier <path>] [--log-lines <regex>]
    python3 scripts/evidence_archive.py settle --report <object> --quote <words of the report> \
        --by <object or run id> [--log-line <n> | --by-quote <words of the other report>]
    python3 scripts/evidence_archive.py close-wave --wave <n> --reports-dir <dir>   # network, read-only
    python3 scripts/evidence_archive.py status [--write]   # offline: the block in docs/HANDOFF.md
    python3 scripts/evidence_archive.py pending      # offline: what a wave's archival still lacks
    python3 scripts/evidence_archive.py add-cited --file <path> --cited-by <report> [--cited-as <words>]   # offline
    python3 scripts/evidence_archive.py --render
    python3 scripts/evidence_archive.py --check      # make check-evidence-archive, in make validate

`add` copies a file byte for byte; it does not read GitHub. `observe-run` is the only command
that uses the network: read-only GETs to api.github.com for one run of the validation workflow
(the run, its jobs and steps, its artifacts' names and digests, and on request the lines of a
failed job's log that match a pattern, with the digest of the whole log as served). What the
API answered is stored as an object like any other. A token in `GITHUB_TOKEN`, if set, is sent
only to api.github.com and is never written; a job's log needs one.

`--check` is offline and exact:

1. **An object is its digest.** Every file under `docs/archive/objects/` is named by the
   SHA-256 of its bytes and is in the manifest with that digest and size; every manifest entry
   has its file; nothing else is in `docs/archive/`. An edited object fails under its own name.
2. **A report is about a commit this history has.** `describes.commit` is a full commit id
   that exists, the report's text names it (by a prefix of seven or more characters), the
   archive was written at a commit that descends from it, and HEAD descends from both. In a
   checkout without history, or a shallow one, the ancestry checks cannot run and say so.
3. **Every run a report names as evidence is backed by an observation in the archive.** Each
   run id in a report's text has a run observation here, apart from an identifier the report
   itself marks in the exact words `hypothetical run <id>`: that is a synthetic control, not a
   hosted-run claim. `docs/CI-RUNS.json` is not accepted in its place:
   it keeps the newest few runs of a branch and drops the rest at the next retake. A run that
   is in both must have the same commit and conclusion in both.
4. **A run observation is of a finished run**, names the full commit it ran on, and is filed
   under the report that names it when it backs a report's words. An observation of a run still
   in progress is refused: it would be the false snapshot this archive exists to avoid. A run on
   a commit this clone does not have (the head of a branch that was not merged) is printed, not
   refused. One narrow second filing is explicit rather than a loosening of the first: a
   *wave-completion* observation carries `closes_wave` and `closure_for`, is valid only when its
   run is completed on exactly the commit and branch those reports describe, and names one
   archived report of each role of that wave. It does not back any sentence of those reports —
   they were written before the run finished and cannot name it — and the index continues to
   list the run as unnamed by them. Without that ordering repair a wave whose final hosted run
   finished after its two reports were written could never be closed at all.
5. **The index is the rendering.** `docs/archive/README.md` equals `render()` of the manifest
   and the objects.
6. **A citation resolves.** Any tracked text file that names `docs/archive/objects/<name>`
   names an object that exists.

`archive-wave` (D159) is `add` for a wave's reports followed by `observe-run` for every run
any archived report names and the archive does not hold, in one command that can be run again:
it skips bytes already archived and runs already observed, writes nothing for a run that has not
finished, and exits non-zero naming what is still missing. `pending` prints the same list
without the network.

A report goes out of date and is never edited, so the index says what later evidence shows,
three ways (D159). Two are derived and nobody chooses their content: every line of a report
that names a run and calls it unfinished is printed with how the run ended, and every observed
run on the commit a report is about that the report does not name is listed under it. The
third is a *settlement*: a manifest record that pairs words of a report with one archived
object. Which sentence to pair is a person's choice; what is printed is not. Rules 7 and 8:

7. **A settlement quotes; it does not paraphrase.** Its `quote` is, character for character,
   part of one line of the report it is filed under. Its evidence is a run observation (the
   index prints the run's commit, conclusion and failed steps from the object), one kept log
   line of a run observation (printed verbatim, by job and line number), or words of another
   archived report (verbatim, part of one line). No field of a settlement is free text.
8. **A settlement's evidence is about the same thing.** A run settles a sentence only if the
   sentence names that run or the run ran on the commit the report is about. Another report
   settles a sentence only if it is about the same commit.

Closing a wave (the wave-8 closure lane; no entry of `docs/DECISIONS.md` yet, the integration
that merges this writes it). The seventh integration report said its head was "expected green
but unobserved" and that a full `make validate` on it was not done. Both were settled within
the hour, by the head's run and by the verifier's rerun, and nothing in the tree said so until
the next wave: archiving was a step somebody had to remember, with five arguments. Three things
now make it one command and make forgetting it visible:

- **`wave_closure`** derives, per wave, what the archive holds and what it lacks, and the index
  prints it as a table. A wave is *closed* when both roles are held, the reports are about one
  commit, every run they name has an observation, and a finished run on that commit is among
  them. Closed says the record is complete. It does not say the run passed: the conclusion is
  printed beside it and nobody types it.
- **A generated block in `docs/HANDOFF.md`** (`status --write`, `make evidence-archive-status`)
  says which wave is the newest in the archive, the commit it is about, how the observed runs
  on that commit ended, whether the wave is closed, and whether a merge commit lies between
  that commit and this one. Rule 9: `--check` fails when the block is not what `status --write`
  would write. So after an integration merges, `make validate` passes only if the handoff says
  the archive predates it, and after `close-wave` only if it says what the archive now holds.
  The block carries no count of commits, so the commit that writes it does not change it. In
  a checkout without history, or one that lacks the commit, nothing is compared and the gate
  says so.
- **`close-wave`** (`make evidence-archive-close WAVE=<n> REPORTS=<dir>`) is `archive-wave`
  with its arguments derived: the two files are `<dir>/vernier-integration.md` and
  `<dir>/vernier-verifier.md`, the branch is `hillclimb/w<n>-integrated-vernier`, and the
  commit is the one full commit id that every report given names and that HEAD descends from.
  With no such id, or more than one, it refuses and asks for `--describes-commit`; it never
  picks. After the runs the reports name, it makes one read-only listing of the workflow runs
  of that branch and commit and archives every finished one not already observed as a
  wave-completion observation under rule 4; unfinished ones are left for a later run of the
  same command. It then rewrites the handoff block and exits non-zero while the wave is open,
  naming why. Run it again once a run has finished.

The words that mark a status line as unfinished now include `in_progress` (GitHub's own
spelling, which the seventh integration report used and the pattern missed), "unobserved" and
"read to completion".

Two additions of the wave-9 archive lane (no entry of `docs/DECISIONS.md` yet: an entry there
makes the post-delete rehearsal stale, D156, so the integration that merges this writes it).

**Files a report cites.** A report says "rc 0, 2188 passed" and points at a log in its
author's work directory, which is on one machine and is deleted with it. `add-cited` copies
such a file byte for byte and files it under the report that cites it:

    python3 scripts/evidence_archive.py add-cited --file <path> --cited-by <report> [--cited-as <words>]

`--cited-as` is the report's own spelling of the file, part of one line of it; by default the
file's name. Rule 10 below holds it. What this does and does not show: the object is what the
file held when it was archived, which is after the report was written, and nothing proves the
author read those bytes. It is the file found under the name the report gives, on the machine
that wrote the report, and the manifest dates the copy. Size is capped (`CITED_MAX_BYTES`):
the archive is for the lines a claim rests on, not for bulk.

10. **A cited file is named by every report it is filed under.** Its `cited_by` is one archived
    report; when two reports cite the same bytes under the same words, the later report is in
    `also_cited_by` rather than duplicating the content-addressed object. When the same bytes
    are cited under another spelling, another file name, or both — repeated attempts can leave
    byte-identical logs — the entry carries an explicit `citations` list of `(report, cited_as,
    file_name)` rows rather than duplicating the object. Every report in the list is archived;
    each spelling is, character for character, part of one line of the report it is filed under,
    and either ends with the file's own name or names a directory (ends with `/`) the file was
    in; the object was archived at a commit that descends from the one the primary report is about.

Three additions of the wave-14 archive lane (w13 verifier N5; no entry of `docs/DECISIONS.md`
yet, for the reason above: the integration that merges this writes it).

12. **A copy of a hosted log is the log GitHub served.** A cited file named
    `hosted-<run id>-<job>.log` says what it is. Where the archive's observation of that run
    kept lines of that job's log, the observation carries the SHA-256, the size and the line
    count of the whole log as the API served it; the cited file must have that digest, size
    and count, and every kept line at its number. So a report author's copy and this
    archive's later download are held to each other, and the kept lines can be read in
    context. A name that claims a run the archive has no log digest for is refused: nothing
    says the bytes are that log.
13. **What a report cites and the archive does not hold is said, in fixed words.** A work
    directory is deleted with its machine; wave 13's verifier's logs were gone before they
    were copied. `declare-not-held` records, per report, the report's own words for a file
    or a directory and one of the reasons in `NOT_HELD_REASONS`; nothing else is typed. The
    gate holds the words to one line of the report, the reason to that list, and refuses a
    declaration for a file the archive does hold under the same words. A declaration is a
    statement of absence by whoever ran the command, dated by its commit. It is not evidence
    of what the file held.
14. **A local validation/orchestrator log names what produced it.** A cited `.log` whose
    name contains a `validate`/`validation` segment, or starts `orchestrator-`, carries the
    `validation-log-v2` envelope of `scripts/validation_log.py`: first line start, full head,
    interpreter version and executable, working directory, dirty bit and command; last line
    return code and end. `add-cited` refuses one without it. Raw hosted logs are the one
    exception because rule 12 requires the bytes GitHub served; their attribution is the run
    observation and artifact provenance, not an edited log. The ten already archived objects
    in `LEGACY_UNPROVENANCED_VALIDATION_LOGS` remain byte-for-byte legacy evidence: the gate
    exempts exactly those digests and never upgrades them into canonical logs.

15. **A hosted validation-log artifact is the zip GitHub served.** `observe-validation-log`
    downloads the one artifact named `validation-log-<run head>` of a finished run, writes the
    zip byte for byte as the object, and records the API's artifact metadata in the manifest.
    The object is never unzipped onto disk. Offline, rule 15 recomputes the zip digest and
    size, requires exactly one member named `validate.log`, parses that member as canonical
    `validation-log-v2`, and requires the log's head, clean worktree bit and `make validate`
    command to agree with the run and artifact name. The recorded validate-step conclusion
    must agree with the log's exit status (`success` exactly when it is zero). If a run
    observation is archived later, the stable run and artifact fields must agree with it.
    This binds artifact bytes to their self-attributing provenance; it is not proof that the
    validation passed, and a nonzero exit is archived red rather than repaired.

`citations` (offline) derives, for one wave, every scratch file or work directory a report
names in backticks (`SCRATCH_CITATION`), and says of each whether it is held, declared not
held, or neither. It exits 1 on a "neither". It is not part of `--check`: which backticked
word is a file is a guess from its spelling, and a guess does not fail a gate. Two narrow
mention forms are not evidence citations at all: a sentence saying the file was absent, and
the citation inventory quoting its own unresolved words. A bare `validate.log` is held when
the same line identifies exactly one archived hosted validation-log artifact whose zip contains
that member; an unidentified or ambiguous member mention remains a scratch citation to resolve.

    python3 scripts/evidence_archive.py declare-not-held --cited-by <report> --cited-as <words> --reason <key>
    python3 scripts/evidence_archive.py citations [--wave <n>]   # offline; default: the newest wave

**An integration cannot close on an unarchived predecessor.** Until now the gate only made
the handoff *say* the archive was behind (rule 9); wave 8 was integrated, verified and built
on by thirty workers with its reports in no commit, and the gate was green throughout. Rule 11
makes that a failure, with a lag of exactly one wave, which is the least the order of events
allows: the verifier's report on wave N is written after wave N's integration closes, so wave
N cannot hold its own.

11. **The tree of wave N's integration holds the closed record of every wave before it.**
    N is derived, not passed: the largest n for which `hillclimb/w<n>-integrated-vernier` is
    a branch `docs/CI-RUNS.json` records runs of (the record an integration retakes when it
    closes, D140), or is the branch checked out, or is the branch a workflow run is for
    (`GITHUB_HEAD_REF`, `GITHUB_REF_NAME`). Every wave from `FIRST_COMPLETE_WAVE` to N - 1
    must be closed in the sense of `wave_closure`. The first is 5: wave 4's integration report
    was never archived (D151 began with the fifth) and the index says so. A worker branch of
    wave N + 1 is not itself held to wave N: it is held when its tree records the closing of
    N + 1. So the one command that cannot be forgotten is `make evidence-archive-close
    WAVE=<N-1> REPORTS=<dir>` before wave N's integrated branch passes `make validate`.
    What it does not do: it cannot tell that an integration happened on a branch with another
    name and no retake of the run record; rule 9's handoff sentence is all that covers that.

What it does not hold. That a report is right: it is evidence of what was reported, and the
index says which later observation settles each thing a report left open. That GitHub still
has the runs: an observation is dated. That a log excerpt is the whole log: it is the lines
that matched, and the digest lets anyone who can still download the log check them.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import validation_log as vlog
import validation_log_zip as vzip

_ROOT = Path(__file__).resolve().parent.parent

ARCHIVE = "docs/archive"
OBJECTS = f"{ARCHIVE}/objects"
MANIFEST = f"{ARCHIVE}/MANIFEST.json"
INDEX = f"{ARCHIVE}/README.md"
CI_RUNS = "docs/CI-RUNS.json"
SCHEMA = "vernier.evidence_archive.v1"
RUN_SCHEMA = "vernier.evidence_archive.ci_run.v1"
ROLES = ("integration-report", "independent-verifier-report")
REPORT = "report"
RUN = "ci-run-observation"
CITED = "cited-file"
CITED_MAX_BYTES = 256 * 1024
CITED_SUFFIXES = (".log", ".txt", ".json", ".md")
CITED_WRITTEN = "outside the repository, on the machine that wrote the report that cites it; copied when archived, which is after the report was written"
# Rule 11. The first wave whose two reports the archive was given (D151 began with the fifth integration).
FIRST_COMPLETE_WAVE = 5
REPO = "caiotheodoro/vernier"
API = "https://api.github.com"
_UA = "vernier-evidence-archive (read-only)"

_HEX64 = re.compile(r"[0-9a-f]{64}")
_FULL_COMMIT = re.compile(r"[0-9a-f]{40}")
# A workflow run id as GitHub writes it today: eleven digits, not part of a longer number, and
# not part of a hexadecimal word (D159): a commit id cut to twelve characters is eleven digits
# and a letter about once in a few hundred times, and no run answers to it.
_RUN_ID = re.compile(r"(?<![\da-f.])\d{11}(?![\da-f.])")
# A report may discuss a synthetic control rather than name a hosted run as evidence. The
# exact phrase is narrow on purpose: only the identifier in `hypothetical run <id>` is
# excluded, never the other run ids in the same report or paragraph.
_HYPOTHETICAL_RUN_ID = re.compile(r"\bhypothetical\s+run\s+(?<![\da-f.])(\d{11})(?![\da-f.])", re.IGNORECASE)
# GitHub artifact ids and workflow-run ids are both eleven-digit decimal identifiers, but they
# are different namespaces. A report that explicitly calls one an artifact is not claiming that
# number as hosted-run evidence, and asking the runs API for it can only produce a spurious 404.
_ARTIFACT_ID = re.compile(r"\bartifact(?:\s+is)?\s+`?(?<![\da-f.])(\d{11})(?![\da-f.])`?", re.IGNORECASE)
# Words by which a report says a run it names had not ended when the report was written.
_UNFINISHED = re.compile(
    r"in[ _-]progress|not (?:yet )?(?:finished|concluded|completed)|unfinished|still running|queued|no conclusion|unobserved|read to completion",
    re.IGNORECASE,
)
HANDOFF = "docs/HANDOFF.md"
STATUS_BEGIN = "<!-- evidence-archive-status:begin (generated by scripts/evidence_archive.py status --write; do not edit) -->"
STATUS_END = "<!-- evidence-archive-status:end -->"
CLOSED = "closed"
CURRENT = "no merge commit lies between that commit and this one"
BEHIND = "predates an integration"
FOREIGN = "of another history"
# The lines of a failed job's log kept for every wave so far: failed tests, pytest's summary,
# make's error line, a byte-gate refusal.
DEFAULT_LOG_LINES = r"(^|\s)(FAILED|ERROR) tests/|=+ .*\d+ (failed|passed).* in [0-9.]+s|make(\[\d+\])?: \*\*\* |deterministic-artifacts: (DRIFT|REFUSING|.*differ)"
PROJECT = "vernier"
# Rule 12: a cited file with this name says it is the whole log of one job of one run.
_HOSTED_LOG = re.compile(r"hosted-(\d{11})-([A-Za-z0-9_.-]+)\.log")
# Rule 15: the zip of a hosted `validation-log-<commit>` artifact, exactly as served.
HOSTED_VALIDATION_LOG = "hosted-validation-log-artifact"
VALIDATION_LOG_ARTIFACT_PREFIX = "validation-log-"
VALIDATION_LOG_MEMBER = "validate.log"
VALIDATE_STEP_NAME = "make validate (self-attributing validation log)"
CASCADE_REJECTIONS = "validation_log_cascade_rejections"
# Rule 14: the unprovenanced validation logs already archived when the rule was adopted.
# Adding a digest here is a deliberate dated decision, never a convenience bypass in add-cited.
LEGACY_UNPROVENANCED_VALIDATION_LOGS = frozenset(
    {
        "73e707c45074e2672b631383a89500d33576fcb96835e450abe6e6572d370d59",  # orchestrator-validate-95d95b8.log
        "8b7e124d5f15e902507024290455a439365afbcdba4f8f4ee2451beac1ed3a86",  # orchestrator-validate-95d95b8.python315-missing-deps-rc2.log
        "7fcce0ced1a406a79b2908596756654f42235cf2d1764c4d5da7b95ec233a383",  # orchestrator-validate-95d95b8.system-python-rc2.log
        "3005a51524a9d45669086cb85281fe42596363b0d81753bdf05b04faba6873c3",  # rehearse-validate-b98baf3.log
        "194f2943d028db8030eae0ceca69ed5d356bc911ed31c7dead5ab0c001eb0d87",  # validate-5350b4c.log
        "514e0c892cb8aa4a7f0f2b7b10b0c68f885eb1b76a82063f94e9b1f34a20510f",  # validate-final-1.log
        "71a715a8db6f6dc49c1134f198442326c12eb852f880539867b121047434232c",  # validate-final.log
        "a6b694ae262406fb83843e78495a5a3b453011f1d2308914ffac2bab25ac00a3",  # validate-final2.log
        "04f9f166596e10461e5e043c3736f23068598b61964b23652776dd383aafd809",  # validate.log
        "4e586c871cfafd3721774acb85f9eb7d4bbee39f97ee3d0f6d481cd6940b2d48",  # validate.log
    }
)
# Rule 13: the reasons a cited file is not held. A key is stored; the sentence is printed.
NOT_HELD_REASONS = {
    "removed": "the directory that held it was removed from the machine before it was copied",
    "too-large": f"it is larger than the {CITED_MAX_BYTES} bytes a cited file may have",
    "not-a-kind": f"it does not end in one of {', '.join(CITED_SUFFIXES)}, or is not text",
    "unprovenanced": "it is a historical validation or orchestrator log without the validation-log-v2 provenance envelope",
}
# A backticked word of a report that is spelled like a scratch file or a work directory: a path
# under .git/, a directory of files written beside the reports, or a bare *.log / *.summary name.
SCRATCH_CITATION = re.compile(r"`((?![^`]*\.\.\.)(?:\.git/[\w./{},-]+)|(?![^`]*\.\.\.)(?:[\w./{},-]*-files/[\w./{},-]*)|(?![^`]*\.\.\.)(?:(?:/[\w./{},-]+|[\w.{},-]+)\.(?:log|summary)))(?::\d+(?:-\d+)?)?`")
# An abbreviated object digest as the reports write one: at least eight lowercase hex digits
# followed by an ellipsis inside backticks, optionally after a sha256: label.
_ABBREVIATED_DIGEST = re.compile(r"`(?:sha256:)?([0-9a-f]{8,63})\.\.\.`")
_INTEGRATED_BRANCH = re.compile(rf"hillclimb/w(\d+)-integrated-{PROJECT}")
SETTLED_BY_RUN = "run"
SETTLED_BY_LOG_LINE = "log-line"
SETTLED_BY_REPORT = "report"
SETTLEMENT_KINDS = (SETTLED_BY_RUN, SETTLED_BY_LOG_LINE, SETTLED_BY_REPORT)
_CITATION = re.compile(re.escape(OBJECTS) + r"/([0-9A-Za-z._-]+)")
_TEXT_SUFFIXES = (".md", ".txt", ".cff", ".tex", ".py", ".json", ".yml", ".toml")


NOT_A_GREEN_HISTORY = "**A closed wave is a complete record, not a chain of green commits.**"
RED_ON_BRANCH_NOTE = (
    "Listed per wave: the observed runs on the wave's own branch, on a commit other than the one its",
    "reports are about, that finished with a conclusion other than `success`. They ran on heads pushed",
    "to the branch before the one reported on. A run is observed only when a report names it, so \"no",
    "such run is observed\" says what the reports named and not what GitHub ran; `docs/CI-RED-HISTORY.md`",
    "keeps the red runs the run record listed.",
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)


def history_available(root: Path) -> str | None:
    """None if commits can be looked up here, else why not."""
    inside = _git(root, "rev-parse", "--show-toplevel")
    if inside.returncode != 0 or Path(inside.stdout.decode().strip()).resolve() != root.resolve():
        return "this checkout has no git history of its own"
    if _git(root, "rev-parse", "--is-shallow-repository").stdout.decode().strip() == "true":
        return "this clone is shallow"
    return None


def _is_commit(root: Path, commit: str) -> bool:
    return _git(root, "cat-file", "-e", f"{commit}^{{commit}}").returncode == 0


def _is_ancestor(root: Path, older: str, newer: str) -> bool:
    return _git(root, "merge-base", "--is-ancestor", older, newer).returncode == 0


def load_manifest(root: Path) -> dict[str, Any]:
    path = root / MANIFEST
    if not path.is_file():
        return {"schema": SCHEMA, "objects": []}
    manifest: dict[str, Any] = json.loads(path.read_text())
    return manifest


def _dump(value: Any) -> str:
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _write_manifest(root: Path, manifest: dict[str, Any]) -> None:
    manifest["objects"] = sorted(manifest["objects"], key=lambda e: (e["kind"], str(e.get("wave", "")), e["title"], e["sha256"]))
    if "settlements" in manifest:
        manifest["settlements"] = sorted(manifest["settlements"], key=_settlement_key)
    if "not_held" in manifest:
        manifest["not_held"] = sorted(manifest["not_held"], key=_not_held_key)
    if CASCADE_REJECTIONS in manifest:
        manifest[CASCADE_REJECTIONS] = sorted(manifest[CASCADE_REJECTIONS], key=lambda row: (int((row.get("run") or {}).get("id") or 0), int((row.get("artifact") or {}).get("id") or 0)))
    (root / MANIFEST).parent.mkdir(parents=True, exist_ok=True)
    (root / MANIFEST).write_text(_dump(manifest))
    (root / INDEX).write_text(render(root, manifest))


def _store(root: Path, data: bytes, suffix: str) -> str:
    rel = f"{OBJECTS}/{sha256(data)}{suffix}"
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(data)
    return rel


def _run_ids(text: str) -> list[str]:
    hypothetical = set(_HYPOTHETICAL_RUN_ID.findall(text))
    artifacts = set(_ARTIFACT_ID.findall(text))
    return sorted(set(_RUN_ID.findall(text)) - hypothetical - artifacts)


def _ci_runs(root: Path) -> dict[str, dict[str, Any]]:
    """run id -> {head_sha, conclusion}, from every place docs/CI-RUNS.json lists a run."""
    path = root / CI_RUNS
    if not path.is_file():
        return {}
    snapshot = json.loads(path.read_text())
    runs: dict[str, dict[str, Any]] = {}
    for record in snapshot.get("branches", {}).values():
        for run in record.get("runs") or []:
            runs[str(run["id"])] = {"head_sha": run.get("head_sha"), "conclusion": run.get("conclusion")}
    for head in snapshot.get("remote_heads", {}).get("heads", []):
        for run in head.get("runs_for_head") or []:
            runs.setdefault(str(run["id"]), {"head_sha": head.get("head_sha"), "conclusion": run.get("conclusion")})
    return runs


def _observations(root: Path, manifest: dict[str, Any]) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    """run id -> (manifest entry, the stored observation), for every readable run observation."""
    found: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    for entry in manifest["objects"]:
        path = root / entry["object"]
        if entry["kind"] == RUN and path.is_file():
            body = json.loads(path.read_text())
            found[str(body.get("run", {}).get("id"))] = (entry, body)
    return found


# --- add -------------------------------------------------------------------------------------


def add_report(root: Path, source: Path, *, role: str, wave: int, branch: str, commit: str, title: str | None, now: str | None = None) -> str:
    if role not in ROLES:
        raise SystemExit(f"evidence-archive: --role is one of {', '.join(ROLES)}")
    if not _FULL_COMMIT.fullmatch(commit):
        raise SystemExit("evidence-archive: --describes-commit takes the full 40-character commit id")
    why_not = history_available(root)
    if why_not:
        raise SystemExit(f"evidence-archive: cannot archive here: {why_not}")
    if not _is_commit(root, commit):
        raise SystemExit(f"evidence-archive: {commit} is not a commit in this clone")
    head = _git(root, "rev-parse", "HEAD").stdout.decode().strip()
    if not _is_ancestor(root, commit, head):
        raise SystemExit(f"evidence-archive: HEAD does not descend from {commit[:12]}: the report is about another line of history")
    data = source.read_bytes()
    text = data.decode("utf-8")  # a report is text; anything else is refused here
    if commit[:7] not in text:
        raise SystemExit(f"evidence-archive: the file does not name {commit[:7]}: it does not say it is about that commit")
    rel = _store(root, data, source.suffix or ".md")
    manifest = load_manifest(root)
    if any(e["sha256"] == sha256(data) for e in manifest["objects"]):
        raise SystemExit(f"evidence-archive: these bytes are already archived as {rel}")
    manifest["objects"].append(
        {
            "object": rel,
            "sha256": sha256(data),
            "bytes": len(data),
            "kind": REPORT,
            "role": role,
            "wave": wave,
            "title": title or f"wave {wave} {role.replace('-', ' ')}",
            "describes": {"branch": branch, "commit": commit},
            "source": {
                "file_name": source.name,
                "written": "outside the repository, about the commit named; not generated from the tree and held to nothing in it",
            },
            "archived": {"at_commit": head, "utc": now or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")},
        }
    )
    _write_manifest(root, manifest)
    return rel


def _citation_rows(entry: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Every `(report, report spelling, file name)` citation row of an entry.

    Entries written before the multi-spelling repair carry the primary spelling in `cited_as` and
    the other reports in `also_cited_by`; those rows are derived here without rewriting history.
    Entries that needed more than that carry explicit `citations` rows. Malformed explicit rows
    are ignored here and reported by rule 10; this helper is for reading, never repair.
    """
    explicit = entry.get("citations")
    if isinstance(explicit, list) and all(isinstance(row, dict) for row in explicit):
        return [(str(row.get("report")), str(row.get("cited_as")), str(row.get("file_name"))) for row in explicit]
    words = str(entry.get("cited_as"))
    name = str((entry.get("source") or {}).get("file_name"))
    return [(str(entry.get("cited_by")), words, name), *[(str(report), words, name) for report in entry.get("also_cited_by") or []]]


def _cited_reports(entry: dict[str, Any]) -> list[str]:
    """Every report object a cited-file entry is filed under, primary first, without repeats."""
    return list(dict.fromkeys(report for report, _words, _name in _citation_rows(entry)))


def add_cited(root: Path, source: Path, *, cited_by: str, cited_as: str | None, now: str | None = None) -> str:
    """Archive one file a report cites, byte for byte, filed under that report. Offline."""
    why_not = history_available(root)
    if why_not:
        raise SystemExit(f"evidence-archive: cannot archive here: {why_not}")
    if not source.is_file():
        raise SystemExit(f"evidence-archive: not a file: {source}")
    manifest = load_manifest(root)
    report = _resolve(manifest, cited_by, REPORT)
    data = source.read_bytes()
    if len(data) > CITED_MAX_BYTES:
        raise SystemExit(f"evidence-archive: {source.name} is {len(data)} bytes; a cited file is at most {CITED_MAX_BYTES}")
    if source.suffix not in CITED_SUFFIXES:
        raise SystemExit(f"evidence-archive: a cited file ends in one of {', '.join(CITED_SUFFIXES)}")
    text_data = data.decode("utf-8")  # text only; anything else is refused here
    if vlog.is_validation_log_name(source.name):
        provenance = vlog.validate_text(text_data)
        if provenance:
            raise SystemExit(
                "evidence-archive: a local validation/orchestrator log must carry the validation-log-v2 envelope "
                f"(first failure: {provenance[0]}); take it with `python3 scripts/validation_log.py run --output <log> -- <command>`. "
                "A historical log is declared not held, or its digest is added to the legacy list only by a dated decision."
            )
    words = cited_as if cited_as is not None else source.name
    entry = {
        "sha256": sha256(data),
        "bytes": len(data),
        "kind": CITED,
        "title": f"{source.name}, cited by the {report['title']}",
        "cited_by": report["object"],
        "cited_as": words,
        "source": {"file_name": source.name, "written": CITED_WRITTEN},
        "archived": {"at_commit": _git(root, "rev-parse", "HEAD").stdout.decode().strip(), "utc": now or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")},
    }
    entry["object"] = f"{OBJECTS}/{entry['sha256']}{source.suffix}"
    existing = next((e for e in manifest["objects"] if e["sha256"] == entry["sha256"]), None)
    if existing is not None:
        if existing.get("kind") != CITED or str(existing.get("object")) != str(entry["object"]):
            raise SystemExit(f"evidence-archive: these bytes are already archived as {entry['object']}")
        rows = _citation_rows(existing)
        this_row = (str(report["object"]), words, source.name)
        if this_row in rows:
            raise SystemExit(f"evidence-archive: these bytes are already filed under that report and spelling as {entry['object']}")
        before_entry = copy.deepcopy(existing)
        if "citations" not in existing:
            existing["citations"] = [
                {"report": cited_report, "cited_as": cited_words, "file_name": file_name}
                for cited_report, cited_words, file_name in rows
            ]
            existing.pop("also_cited_by", None)
        existing["citations"].append({"report": str(report["object"]), "cited_as": words, "file_name": source.name})
        reports = {e["object"]: e for e in manifest["objects"] if e.get("kind") == REPORT}
        refused = _cited_entry_errors(root, reports, existing, head=str(entry["archived"]["at_commit"]))
        if refused:
            existing.clear()
            existing.update(before_entry)
            raise SystemExit("evidence-archive: " + "; ".join(refused))
        _write_manifest(root, manifest)
        return str(existing["object"])
    refused = _cited_entry_errors(root, {report["object"]: report}, entry, head=str(entry["archived"]["at_commit"]))
    if refused:
        raise SystemExit("evidence-archive: " + "; ".join(refused))
    _store(root, data, source.suffix)
    manifest["objects"].append(entry)
    _write_manifest(root, manifest)
    return str(entry["object"])


def _cited_entry_errors(root: Path, reports: dict[str, dict[str, Any]], entry: dict[str, Any], *, head: str | None) -> list[str]:
    """Rule 10, for one entry. `reports` is object path -> manifest entry of every archived report."""
    rel = str(entry.get("object"))
    rows = _citation_rows(entry)
    errors: list[str] = []
    if not rows or not rows[0][0] or rows[0][0] == "None":
        return [f"{rel}: a cited file is filed under one archived report, and {entry.get('cited_by')!r} is not one"]

    explicit = entry.get("citations")
    if explicit is not None:
        shape = (
            isinstance(explicit, list)
            and bool(explicit)
            and all(isinstance(row, dict) for row in explicit)
            and all(set(row) == {"report", "cited_as", "file_name"} and all(isinstance(row[key], str) for key in ("report", "cited_as", "file_name")) for row in explicit)
        )
        if not shape:
            errors.append(f"{rel}: citations is not a non-empty list of exact report/cited_as/file_name string rows")
        if entry.get("also_cited_by"):
            errors.append(f"{rel}: explicit citations and legacy also_cited_by coexist")
        primary = (str(entry.get("cited_by")), str(entry.get("cited_as")), str((entry.get("source") or {}).get("file_name")))
        if rows and rows[0] != primary:
            errors.append(f"{rel}: the first explicit citation is not the entry's primary cited_by/cited_as/source.file_name")
    else:
        reports_in_rows = [report for report, _words, _name in rows]
        if len(set(reports_in_rows)) != len(reports_in_rows) or not isinstance(entry.get("also_cited_by") or [], list):
            errors.append(f"{rel}: the reports a cited file is filed under repeat or are not a list")
    if len(set(rows)) != len(rows):
        errors.append(f"{rel}: the same report, spelling and file-name citation row repeats")

    if entry.get("source", {}).get("written") != CITED_WRITTEN or Path(rel).suffix not in CITED_SUFFIXES or int(entry.get("bytes") or 0) > CITED_MAX_BYTES:
        errors.append(f"{rel}: not a cited file as `add-cited` writes one (the provenance sentence, the suffix or the size)")

    at = str(entry.get("archived", {}).get("at_commit"))
    primary_report = reports.get(rows[0][0])
    if primary_report is None:
        errors.append(f"{rel}: a cited file is filed under one archived report, and {rows[0][0]!r} is not one")
    else:
        about = str(primary_report.get("describes", {}).get("commit"))
        if not _FULL_COMMIT.fullmatch(at):
            errors.append(f"{rel}: the manifest does not give the commit it was archived at as a full id")
        elif head is not None:
            if not _is_commit(root, at) or not _is_ancestor(root, at, head):
                errors.append(f"{rel}: HEAD does not descend from the commit it was archived at, {at[:12]}")
            elif _is_commit(root, about) and not _is_ancestor(root, about, at):
                errors.append(f"{rel}: archived at {at[:12]}, which does not descend from the commit its report is about, {about[:12]}")

    for report_key, words, name in rows:
        if not name or "/" in name or not (words.endswith("/") or words.endswith(name)):
            errors.append(f"{rel}: the words it is cited as, {words!r}, neither end with the file's name ({name!r}) nor name a directory")
        report = reports.get(report_key)
        if report is None:
            errors.append(f"{rel}: a cited file is filed under one archived report, and {report_key!r} is not one")
            continue
        text = (root / report["object"]).read_text() if (root / report["object"]).is_file() else ""
        if _quoted_line(text, words) is None:
            errors.append(f"{rel}: the {report['title']} does not have the words {words!r} on one line: it does not cite this file under that name")
    return errors


def cited_errors(root: Path, manifest: dict[str, Any], *, head: str | None) -> list[str]:
    """Rule 10."""
    reports = {e["object"]: e for e in manifest["objects"] if e.get("kind") == REPORT}
    return [error for entry in manifest["objects"] if entry.get("kind") == CITED for error in _cited_entry_errors(root, reports, entry, head=head)]


def validation_log_provenance_errors(root: Path, manifest: dict[str, Any]) -> tuple[list[str], int]:
    """Rule 14: (findings, how many archived validation logs are exactly the legacy exceptions)."""
    findings: list[str] = []
    legacy = 0
    for entry in manifest["objects"]:
        if entry.get("kind") != CITED or not vlog.is_validation_log_name(str(entry.get("source", {}).get("file_name"))):
            continue
        rel = str(entry["object"])
        path = root / rel
        text = path.read_text(errors="replace") if path.is_file() else ""
        problems = vlog.validate_text(text)
        if not problems:
            continue
        if str(entry.get("sha256")) in LEGACY_UNPROVENANCED_VALIDATION_LOGS:
            legacy += 1
            continue
        findings.append(
            f"{rel}: a local validation/orchestrator log does not carry the validation-log-v2 head/interpreter/command envelope "
            f"(first failure: {problems[0]}), and its digest is not one of the ten legacy objects"
        )
    return findings, legacy


def hosted_log_errors(root: Path, manifest: dict[str, Any]) -> tuple[list[str], list[dict[str, Any]]]:
    """Rule 12: (findings, one record per cited file that is a hosted log and is the log the archive saw served)."""
    observations = _observations(root, manifest)
    findings: list[str] = []
    held: list[dict[str, Any]] = []
    for entry in manifest["objects"]:
        match = _HOSTED_LOG.fullmatch(str(entry.get("source", {}).get("file_name"))) if entry.get("kind") == CITED else None
        if match is None:
            continue
        rel, run_id, job = str(entry["object"]), match.group(1), match.group(2)
        blocks = [b for b in (observations.get(run_id, ({}, {}))[1].get("log_excerpts") or []) if b.get("job") == job]
        if len(blocks) != 1:
            findings.append(
                f"{rel}: its name says it is the log of job {job!r} of run {run_id}, and the archive's observation of that run "
                f"{'has no digest of that log' if not blocks else 'has more than one'}: nothing holds these bytes to what GitHub served"
            )
            continue
        block = blocks[0]
        path = root / rel
        data = path.read_bytes() if path.is_file() else b""
        lines = data.decode("utf-8", errors="replace").splitlines()
        if sha256(data) != block.get("log_sha256") or len(data) != block.get("log_bytes") or len(lines) != block.get("log_lines"):
            findings.append(
                f"{rel}: named as the log of job {job!r} of run {run_id}, and its digest, size or line count is not the one "
                f"the observation recorded when GitHub served that log (SHA-256 {block.get('log_sha256')})"
            )
            continue
        wrong = [m["line"] for m in block.get("matched") or [] if not (1 <= int(m["line"]) <= len(lines) and lines[int(m["line"]) - 1] == m["text"])]
        if wrong:
            findings.append(f"{rel}: kept line(s) {', '.join(str(n) for n in wrong)} of run {run_id}'s job {job!r} are not at those numbers in it")
            continue
        held.append({"object": rel, "run": run_id, "job": job, "log_sha256": block["log_sha256"], "served_utc": observations[run_id][1].get("retrieved_utc"), "kept_lines": len(block.get("matched") or [])})
    return findings, held


# --- rule 15: a hosted validation-log artifact -----------------------------------------------


def inspect_hosted_validation_log_zip(data: bytes) -> tuple[dict[str, Any], list[str]]:
    """The facts one served artifact zip carries inside itself, and why it is not acceptable.

    Nothing is extracted to disk. The only acceptable member layout today is exactly one file
    named `validate.log`; an extra member is not ignored, because it would be evidence smuggled
    into an artifact this rule vouches for.
    """
    facts: dict[str, Any] = {"zip_sha256": sha256(data), "zip_bytes": len(data)}
    payload, container_error = vzip.single_member_payload(data, VALIDATION_LOG_MEMBER)
    if container_error is not None or payload is None:
        return facts, [container_error or "the artifact bytes are not a readable zip"]
    facts["member"] = {
        "name": VALIDATION_LOG_MEMBER,
        "sha256": sha256(payload),
        "bytes": len(payload),
        "lines": len(payload.splitlines()),
    }
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        return facts, [f"{VALIDATION_LOG_MEMBER} is not UTF-8 text: {exc}"]
    findings = [f"{VALIDATION_LOG_MEMBER} is not canonical {vlog.FORMAT}: {finding}" for finding in vlog.validate_text(text)]
    fields = vlog.parse_provenance(text)
    if fields is not None:
        facts["provenance"] = fields
    return facts, findings


def _dict_block(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def hosted_validation_log_fields_errors(entry: dict[str, Any], data: bytes, observations: dict[str, tuple[dict[str, Any], dict[str, Any]]]) -> list[str]:
    """Rule 15's internal consistency checks for one manifest entry and its zip bytes."""
    rel = str(entry.get("object"))
    findings: list[str] = []
    expected: dict[str, set[str]] = {
        "": {"object", "sha256", "bytes", "kind", "title", "run", "artifact", "validation_log", "source"},
        "run": {"id", "head_branch", "head_sha", "status", "conclusion", "validate_job"},
        "run.validate_job": {"name", "conclusion", "step", "step_conclusion"},
        "artifact": {"id", "name", "size_in_bytes", "digest", "expired", "created_at", "expires_at"},
        "validation_log": {"member", "sha256", "bytes", "lines", "provenance"},
        "source": {"api", "zip_api", "retrieved_utc"},
    }
    run_block = _dict_block(entry.get("run"))
    blocks: dict[str, dict[str, Any]] = {
        "": entry,
        "run": run_block,
        "run.validate_job": _dict_block(run_block.get("validate_job")),
        "artifact": _dict_block(entry.get("artifact")),
        "validation_log": _dict_block(entry.get("validation_log")),
        "source": _dict_block(entry.get("source")),
    }
    for label, keys in expected.items():
        if set(blocks[label]) != keys:
            name = "the entry" if not label else f"its {label} block"
            findings.append(f"{rel}: {name} does not have exactly the fields rule 15 records")
    if entry.get("kind") != HOSTED_VALIDATION_LOG:
        findings.append(f"{rel}: kind {entry.get('kind')!r} is not {HOSTED_VALIDATION_LOG!r}")

    run = blocks["run"]
    job = blocks["run.validate_job"]
    artifact = blocks["artifact"]
    recorded_log = blocks["validation_log"]
    source = blocks["source"]
    run_id = str(run.get("id"))
    if not isinstance(run.get("id"), int) or not re.fullmatch(r"\d{11}", run_id):
        findings.append(f"{rel}: the run id is not the eleven-digit integer the API gives")
    if not rel.endswith(".zip"):
        findings.append(f"{rel}: a hosted validation-log artifact object is the served zip and ends in .zip")
    if entry.get("title") != f"validation log artifact of run {run_id}":
        findings.append(f"{rel}: its title is not the fixed title of run {run_id}'s validation-log artifact")
    if run.get("status") != "completed" or not run.get("conclusion"):
        findings.append(f"{rel}: run {run_id} was {run.get('status')} when its artifact was observed; an unfinished run is not evidence")
    head = str(run.get("head_sha"))
    if not _FULL_COMMIT.fullmatch(head):
        findings.append(f"{rel}: run {run_id} names no full head commit")
    if job.get("name") != "validate" or job.get("step") != VALIDATE_STEP_NAME:
        findings.append(f"{rel}: it does not record the validate job's `{VALIDATE_STEP_NAME}` step")
    conclusions = {"success", "failure", "neutral", "cancelled", "skipped", "timed_out", "action_required"}
    if job.get("conclusion") not in conclusions or job.get("step_conclusion") not in conclusions:
        findings.append(f"{rel}: the validate job or step conclusion is not a GitHub conclusion")
    if not isinstance(artifact.get("id"), int) or not isinstance(artifact.get("size_in_bytes"), int) or not isinstance(artifact.get("expired"), bool):
        findings.append(f"{rel}: the artifact id, size or expired flag is not the type the API gives")
    expected_name = f"{VALIDATION_LOG_ARTIFACT_PREFIX}{head}"
    if artifact.get("name") != expected_name:
        findings.append(f"{rel}: the artifact is named {artifact.get('name')!r}, not {expected_name!r}")
    if not str(source.get("api", "")).endswith(f"/actions/artifacts/{artifact.get('id')}") or not str(source.get("zip_api", "")).endswith(f"/actions/artifacts/{artifact.get('id')}/zip"):
        findings.append(f"{rel}: the recorded API URLs are not the URLs of artifact {artifact.get('id')}")
    try:
        datetime.strptime(str(source.get("retrieved_utc")), "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        findings.append(f"{rel}: the retrieval time is not UTC in YYYY-MM-DDTHH:MM:SSZ form")

    facts, internal = inspect_hosted_validation_log_zip(data)
    findings += [f"{rel}: {finding}" for finding in internal]
    if artifact.get("digest") != f"sha256:{facts['zip_sha256']}":
        findings.append(f"{rel}: the API digest is not the SHA-256 of the zip bytes archived")
    if artifact.get("size_in_bytes") != facts["zip_bytes"]:
        findings.append(f"{rel}: the API size is not the size of the zip bytes archived")
    member = facts.get("member") or {}
    if recorded_log.get("member") != VALIDATION_LOG_MEMBER or recorded_log.get("sha256") != member.get("sha256") or recorded_log.get("bytes") != member.get("bytes") or recorded_log.get("lines") != member.get("lines"):
        findings.append(f"{rel}: the manifest's member digest, size or line count is not the validate.log inside the zip")
    provenance = facts.get("provenance") if isinstance(facts.get("provenance"), dict) else {}
    if recorded_log.get("provenance") != provenance:
        findings.append(f"{rel}: the manifest's validation-log provenance is not the provenance inside validate.log")
    if provenance:
        if provenance.get("head") != head:
            findings.append(f"{rel}: validate.log is of head {str(provenance.get('head'))[:12]}, while the run is of {head[:12]}")
        if provenance.get("worktree") != "clean":
            findings.append(f"{rel}: the hosted validation log says worktree={provenance.get('worktree')}, not clean")
        if provenance.get("command") != "make validate":
            findings.append(f"{rel}: the hosted validation log's command is {provenance.get('command')!r}, not 'make validate'")
        try:
            rc = int(str(provenance.get("rc")))
        except ValueError:
            rc = 0 if job.get("step_conclusion") == "failure" else 1
            findings.append(f"{rel}: the validation-log return code is not an integer")
        if (job.get("step_conclusion") == "success") != (rc == 0):
            findings.append(f"{rel}: the validate step is {job.get('step_conclusion')} while validation-log-v2 rc={rc}")

    held = observations.get(run_id)
    if held is not None:
        body = held[1]
        observed_run = body.get("run") or {}
        for key in ("head_branch", "head_sha", "status", "conclusion"):
            if observed_run.get(key) != run.get(key):
                findings.append(f"{rel}: the archived run observation gives {key} as {observed_run.get(key)!r}, not {run.get(key)!r}")
        same = [a for a in body.get("artifacts") or [] if a.get("id") == artifact.get("id")]
        if len(same) != 1:
            findings.append(f"{rel}: the archived run observation does not name artifact {artifact.get('id')} once")
        else:
            for key in ("name", "size_in_bytes", "digest", "created_at", "expires_at"):
                if same[0].get(key) != artifact.get(key):
                    findings.append(f"{rel}: the archived run observation gives artifact {key} as {same[0].get(key)!r}, not {artifact.get(key)!r}")
    return findings


def hosted_validation_log_errors(root: Path, manifest: dict[str, Any]) -> tuple[list[str], list[dict[str, Any]]]:
    """Rule 15: (findings, one record per hosted validation-log artifact that passes)."""
    observations = _observations(root, manifest)
    findings: list[str] = []
    held: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in manifest["objects"]:
        if entry.get("kind") != HOSTED_VALIDATION_LOG:
            continue
        rel = str(entry["object"])
        run_id = str((entry.get("run") or {}).get("id"))
        if run_id in seen:
            findings.append(f"{rel}: a second hosted validation-log artifact of run {run_id}")
        seen.add(run_id)
        path = root / rel
        data = path.read_bytes() if path.is_file() else b""
        before = len(findings)
        findings += hosted_validation_log_fields_errors(entry, data, observations)
        if len(findings) == before:
            provenance = (entry.get("validation_log") or {}).get("provenance") or {}
            held.append(
                {
                    "object": rel,
                    "run": run_id,
                    "head": str((entry.get("run") or {}).get("head_sha")),
                    "artifact": (entry.get("artifact") or {}).get("name"),
                    "rc": provenance.get("rc"),
                    "conclusion": (entry.get("run") or {}).get("conclusion"),
                    "retrieved_utc": (entry.get("source") or {}).get("retrieved_utc"),
                }
            )
    return findings, held


def _cascade_rejection_key(row: dict[str, Any]) -> tuple[str, str]:
    return (str((row.get("run") or {}).get("id")), str((row.get("artifact") or {}).get("id")))


def _cascade_rejections(manifest: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    rows = manifest.get(CASCADE_REJECTIONS) or []
    return {_cascade_rejection_key(row): row for row in rows if isinstance(row, dict)}


def record_validation_log_cascade_rejection(root: Path, row: dict[str, Any], refusal: str, *, now: str | None = None) -> dict[str, Any]:
    """Record that the served validation-log artifact of one run failed rule 15.

    This is negative cascade evidence, not validation evidence and not an archived log. It exists
    so a malformed artifact does not become either an endless duplicate work item or a silent
    hole. The artifact zip is not stored under the rule-15 kind, because it is precisely not an
    acceptable validation-log artifact.
    """
    artifact = row.get("listed_artifact") or {}
    if row.get("state") != "artifact-listed-not-archived" or not artifact.get("id"):
        raise SystemExit("evidence-archive: a cascade rejection needs a run observation row whose exact validation-log artifact is listed and not archived")
    marker = "the artifact GitHub served is not acceptable under rule 15"
    if marker not in refusal:
        raise SystemExit("evidence-archive: only a structural rule-15 refusal of the served artifact is a cascade rejection; a network or ordering failure remains pending")
    first_failure = refusal.split("first failure: ", 1)[1] if "first failure: " in refusal else refusal
    if first_failure.endswith(")"):
        first_failure = first_failure[:-1]
    head_proc = _git(root, "rev-parse", "HEAD")
    if head_proc.returncode != 0:
        raise SystemExit("evidence-archive: cannot record a cascade rejection without a git head")
    manifest = load_manifest(root)
    entry = {
        "run": {"id": int(row["run"]), "head_sha": row.get("head_sha"), "head_branch": row.get("head_branch")},
        "artifact": {"id": int(artifact["id"]), "name": artifact.get("name"), "digest": artifact.get("digest")},
        "first_failure": first_failure,
        "meaning": "the served artifact was rejected under rule 15; it is not validation evidence",
        "recorded": {"at_commit": head_proc.stdout.decode().strip(), "utc": now or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")},
    }
    rows = [existing for existing in manifest.get(CASCADE_REJECTIONS) or [] if _cascade_rejection_key(existing) != _cascade_rejection_key(entry)]
    rows.append(entry)
    manifest[CASCADE_REJECTIONS] = rows
    _write_manifest(root, manifest)
    return entry


def validation_log_cascade_rejection_errors(root: Path, manifest: dict[str, Any], *, head: str | None) -> list[str]:
    """Rejections cannot hide a missing valid artifact or attach to an artifact GitHub did not list."""
    findings: list[str] = []
    rows = manifest.get(CASCADE_REJECTIONS) or []
    if not isinstance(rows, list):
        return [f"{MANIFEST}: {CASCADE_REJECTIONS} is not a list"]
    observations = _observations(root, manifest)
    held = {str((e.get("run") or {}).get("id")) for e in manifest["objects"] if e.get("kind") == HOSTED_VALIDATION_LOG}
    seen: set[tuple[str, str]] = set()
    for index, row in enumerate(rows):
        name = f"{CASCADE_REJECTIONS}[{index}]"
        if set(row) != {"run", "artifact", "first_failure", "meaning", "recorded"}:
            findings.append(f"{name}: fields are run, artifact, first_failure, meaning and recorded, and no other")
            continue
        key = _cascade_rejection_key(row)
        if key in seen:
            findings.append(f"{name}: duplicate run/artifact rejection")
        seen.add(key)
        run = row.get("run") or {}
        artifact = row.get("artifact") or {}
        recorded = row.get("recorded") or {}
        if set(run) != {"id", "head_sha", "head_branch"} or set(artifact) != {"id", "name", "digest"} or set(recorded) != {"at_commit", "utc"}:
            findings.append(f"{name}: run, artifact and recorded blocks have fixed fields")
            continue
        run_id = str(run.get("id"))
        if row.get("meaning") != "the served artifact was rejected under rule 15; it is not validation evidence":
            findings.append(f"{name}: the fixed meaning sentence changed")
        if not isinstance(row.get("first_failure"), str) or not row["first_failure"]:
            findings.append(f"{name}: first_failure is empty")
        try:
            datetime.strptime(str(recorded.get("utc")), "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            findings.append(f"{name}: recorded UTC is not in YYYY-MM-DDTHH:MM:SSZ form")
        if head is not None and (not _FULL_COMMIT.fullmatch(str(recorded.get("at_commit"))) or not _is_commit(root, str(recorded.get("at_commit"))) or not _is_ancestor(root, str(recorded.get("at_commit")), head)):
            findings.append(f"{name}: HEAD does not descend from the commit the rejection was recorded at")
        held_pair = observations.get(run_id)
        if held_pair is None:
            findings.append(f"{name}: no archived run observation of run {run_id}; an explicit run cannot be rejected from thin air")
            continue
        body = held_pair[1]
        observed_run = body.get("run") or {}
        expected = f"{VALIDATION_LOG_ARTIFACT_PREFIX}{observed_run.get('head_sha')}"
        exact = [a for a in body.get("artifacts") or [] if a.get("name") == expected]
        if len(exact) != 1:
            findings.append(f"{name}: the archived observation of run {run_id} does not list exactly one validation-log artifact of its head")
            continue
        listed = exact[0]
        if observed_run.get("head_sha") != run.get("head_sha") or observed_run.get("head_branch") != run.get("head_branch"):
            findings.append(f"{name}: run head or branch is not the archived observation's")
        if artifact.get("id") != listed.get("id") or artifact.get("name") != listed.get("name") or artifact.get("digest") != listed.get("digest"):
            findings.append(f"{name}: artifact id, name or digest is not the archived observation's")
        if run_id in held:
            findings.append(f"{name}: run {run_id} also has an accepted rule-15 artifact; it cannot be both accepted and rejected")
    return findings


def validation_log_cascade_plan(root: Path, manifest: dict[str, Any], extra_run_ids: list[int] | tuple[int, ...] = ()) -> list[dict[str, Any]]:
    """Which hosted validation-log artifacts the archive holds, lacks, or cannot infer.

    The plan is derived only from already archived run observations plus explicitly supplied run
    ids. A run observation is never rewritten to close a gap: when its artifact listing names
    `validation-log-<head>` and no rule-15 zip of that run is archived, the state is
    `artifact-listed-not-archived`. That row is the repeatable cascade's work item. Older runs
    whose artifact listing has no validation-log artifact are historical absence, not a defect
    the cascade can repair by invention.
    """
    observations = _observations(root, manifest)
    held = {str((e.get("run") or {}).get("id")): e for e in manifest["objects"] if e.get("kind") == HOSTED_VALIDATION_LOG}
    rejections = _cascade_rejections(manifest)
    rows: list[dict[str, Any]] = []
    for run_id, (observation_entry, body) in sorted(observations.items(), key=lambda item: int(item[0])):
        run = body.get("run") or {}
        head = str(run.get("head_sha") or "")
        artifacts = body.get("artifacts") or []
        expected = f"{VALIDATION_LOG_ARTIFACT_PREFIX}{head}" if _FULL_COMMIT.fullmatch(head) else ""
        exact = [a for a in artifacts if a.get("name") == expected] if expected else []
        prefixed = [a for a in artifacts if str(a.get("name", "")).startswith(VALIDATION_LOG_ARTIFACT_PREFIX)]
        row: dict[str, Any] = {
            "run": int(run_id),
            "head_sha": head,
            "head_branch": run.get("head_branch"),
            "run_conclusion": run.get("conclusion"),
            "run_status": run.get("status"),
            "run_observation": str(observation_entry.get("object")),
            "expected_artifact": expected or None,
            "listed_artifact": None,
            "state": "no-validation-log-artifact-in-observation",
            "object": None,
        }
        if run_id in held:
            entry = held[run_id]
            row.update(
                {
                    "state": "archived",
                    "object": str(entry.get("object")),
                    "listed_artifact": {"id": (entry.get("artifact") or {}).get("id"), "name": (entry.get("artifact") or {}).get("name"), "digest": (entry.get("artifact") or {}).get("digest")},
                }
            )
        elif len(exact) == 1:
            artifact = exact[0]
            row.update(
                {
                    "state": "artifact-listed-not-archived",
                    "listed_artifact": {"id": artifact.get("id"), "name": artifact.get("name"), "digest": artifact.get("digest")},
                }
            )
            rejection = rejections.get((run_id, str(artifact.get("id"))))
            if rejection is not None:
                row["state"] = "artifact-rejected-not-validation-evidence"
                row["first_failure"] = rejection.get("first_failure")
        elif not expected:
            row["state"] = "run-observation-has-no-full-head"
        elif prefixed:
            row["state"] = "validation-artifact-name-does-not-match-run-head"
            artifact = prefixed[0]
            row["listed_artifact"] = {"id": artifact.get("id"), "name": artifact.get("name"), "digest": artifact.get("digest")}
        rows.append(row)

    known = set(observations) | set(held)
    for explicit_run_id in sorted(set(int(run) for run in extra_run_ids)):
        if str(explicit_run_id) in known:
            continue
        rows.append(
            {
                "run": explicit_run_id,
                "head_sha": None,
                "head_branch": None,
                "run_conclusion": None,
                "run_status": None,
                "run_observation": None,
                "expected_artifact": None,
                "listed_artifact": None,
                "state": "explicit-run-not-yet-observed",
                "object": None,
            }
        )
    return rows


def cascade_validation_logs(
    root: Path,
    *,
    run_ids: list[int] | tuple[int, ...] = (),
    dry_run: bool = False,
    now: str | None = None,
    get: Callable[..., tuple[int, Any]] | None = None,
) -> dict[str, Any]:
    """NETWORK, read-only: archive every validation-log artifact a committed run observation lists.

    `observe_validation_log_artifact` remains the single writer and rule-15 gate. This cascade
    only chooses work items, repeats safely, and reports what remains. An explicit run id is for
    evidence whose run observation is not archived yet; the artifact itself is still read from
    GitHub and held to the same served-bytes rule. Failures are returned, not hidden, and a
    failure never deletes or edits an earlier object.
    """
    before = validation_log_cascade_plan(root, load_manifest(root), run_ids)
    targets = [row for row in before if row["state"] in {"artifact-listed-not-archived", "explicit-run-not-yet-observed"}]
    result: dict[str, Any] = {"planned": before, "targets": targets, "archived": [], "rejected": [], "failed": [], "remaining": [], "dry_run": dry_run}
    if dry_run:
        result["remaining"] = targets
        return result
    for row in targets:
        run_id = int(row["run"])
        try:
            rel = observe_validation_log_artifact(root, run_id, now=now, get=get)
        except SystemExit as exc:
            refusal = str(exc)
            if row["state"] == "artifact-listed-not-archived" and "the artifact GitHub served is not acceptable under rule 15" in refusal:
                try:
                    rejection = record_validation_log_cascade_rejection(root, row, refusal, now=now)
                except SystemExit as record_exc:
                    result["failed"].append({"run": run_id, "refusal": refusal + "; cascade rejection was not recorded: " + str(record_exc)})
                else:
                    result["rejected"].append({"run": run_id, "first_failure": rejection["first_failure"]})
            else:
                result["failed"].append({"run": run_id, "refusal": refusal})
        else:
            result["archived"].append({"run": run_id, "object": rel})
    after = validation_log_cascade_plan(root, load_manifest(root), run_ids)
    result["remaining"] = [
        row for row in after if row["state"] == "artifact-listed-not-archived" or (row["state"] == "explicit-run-not-yet-observed" and int(row["run"]) in set(run_ids))
    ]
    result["planned"] = after
    return result


def file_hosted_validation_log_artifact(root: Path, entry: dict[str, Any], data: bytes) -> str:
    """Store one already verified artifact zip and list it in the manifest."""
    manifest = load_manifest(root)
    run_id = str((entry.get("run") or {}).get("id"))
    if any(e.get("kind") == HOSTED_VALIDATION_LOG and str((e.get("run") or {}).get("id")) == run_id for e in manifest["objects"]):
        raise SystemExit(f"evidence-archive: run {run_id} already has a hosted validation-log artifact; a second one would be a second answer")
    if any(e["sha256"] == sha256(data) for e in manifest["objects"]):
        raise SystemExit("evidence-archive: these artifact bytes are already archived")
    rel = _store(root, data, ".zip")
    entry["object"] = rel
    entry["sha256"] = sha256(data)
    entry["bytes"] = len(data)
    manifest["objects"].append(entry)
    _write_manifest(root, manifest)
    return rel


def _validate_step_from_jobs(jobs: list[dict[str, Any]]) -> dict[str, Any]:
    matches = []
    for job in jobs:
        if job.get("name") != "validate":
            continue
        steps = [step for step in job.get("steps") or [] if step.get("name") == VALIDATE_STEP_NAME]
        if len(steps) == 1:
            matches.append((job, steps[0]))
    if len(matches) != 1:
        raise SystemExit(f"evidence-archive: the run has {len(matches)} validate job(s) with the step `{VALIDATE_STEP_NAME}`; nothing written")
    job, step = matches[0]
    return {"name": str(job.get("name")), "conclusion": job.get("conclusion"), "step": VALIDATE_STEP_NAME, "step_conclusion": step.get("conclusion")}


def observe_validation_log_artifact(root: Path, run_id: int, *, now: str | None = None, get: Callable[..., tuple[int, Any]] | None = None) -> str:
    """NETWORK, read-only: archive the zip of the validation-log artifact of one finished run."""
    get = get or _get
    code, run = get(f"{API}/repos/{REPO}/actions/runs/{run_id}")
    if code != 200 or not isinstance(run, dict):
        raise SystemExit(f"evidence-archive: GitHub answered {code} for run {run_id}; nothing written")
    if run.get("status") != "completed":
        raise SystemExit(f"evidence-archive: run {run_id} is {run.get('status')}, not completed; an artifact observation of it would be stale when it ends. Nothing written")
    head = str(run.get("head_sha"))
    expected_name = f"{VALIDATION_LOG_ARTIFACT_PREFIX}{head}"
    code_artifacts, artifacts = get(f"{API}/repos/{REPO}/actions/runs/{run_id}/artifacts?per_page=100")
    code_jobs, jobs = get(f"{API}/repos/{REPO}/actions/runs/{run_id}/jobs?per_page=100")
    if code_artifacts != 200 or code_jobs != 200:
        raise SystemExit(f"evidence-archive: GitHub answered {code_artifacts} for artifacts and {code_jobs} for jobs of run {run_id}; nothing written")
    listed = [a for a in artifacts.get("artifacts") or [] if a.get("name") == expected_name]
    if len(listed) != 1:
        raise SystemExit(f"evidence-archive: run {run_id} has {len(listed)} artifact(s) named {expected_name}; nothing written")
    artifact_id = listed[0].get("id")
    code_meta, meta = get(f"{API}/repos/{REPO}/actions/artifacts/{artifact_id}")
    if code_meta != 200 or not isinstance(meta, dict):
        raise SystemExit(f"evidence-archive: GitHub answered {code_meta} for artifact {artifact_id}; nothing written")
    for key in ("id", "name", "size_in_bytes", "digest", "created_at", "expires_at"):
        if meta.get(key) != listed[0].get(key):
            raise SystemExit(f"evidence-archive: GitHub's artifact listing and artifact record disagree on {key} for artifact {artifact_id}; nothing written")
    code_zip, data = get(f"{API}/repos/{REPO}/actions/artifacts/{artifact_id}/zip", raw=True)
    if code_zip != 200 or not isinstance(data, bytes):
        raise SystemExit(f"evidence-archive: GitHub answered {code_zip} for the zip of artifact {artifact_id} (expired: {meta.get('expired')}; a download needs GITHUB_TOKEN); nothing written")
    validate_job = _validate_step_from_jobs(jobs.get("jobs") or [])
    retrieved = now or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    facts, internal = inspect_hosted_validation_log_zip(data)
    member = facts.get("member") or {}
    entry = {
        "object": f"{OBJECTS}/{facts['zip_sha256']}.zip",
        "sha256": str(facts["zip_sha256"]),
        "bytes": len(data),
        "kind": HOSTED_VALIDATION_LOG,
        "title": f"validation log artifact of run {run_id}",
        "run": {
            "id": int(run_id),
            "head_branch": run.get("head_branch"),
            "head_sha": head,
            "status": run.get("status"),
            "conclusion": run.get("conclusion"),
            "validate_job": validate_job,
        },
        "artifact": {key: meta.get(key) for key in ("id", "name", "size_in_bytes", "digest", "expired", "created_at", "expires_at")},
        "validation_log": {
            "member": VALIDATION_LOG_MEMBER,
            "sha256": member.get("sha256"),
            "bytes": member.get("bytes"),
            "lines": member.get("lines"),
            "provenance": facts.get("provenance") or {},
        },
        "source": {
            "api": f"{API}/repos/{REPO}/actions/artifacts/{artifact_id}",
            "zip_api": f"{API}/repos/{REPO}/actions/artifacts/{artifact_id}/zip",
            "retrieved_utc": retrieved,
        },
    }
    errors = internal + hosted_validation_log_fields_errors(entry, data, {})
    if errors:
        raise SystemExit(f"evidence-archive: the artifact GitHub served is not acceptable under rule 15; nothing written (first failure: {errors[0]})")
    return file_hosted_validation_log_artifact(root, entry, data)


def _not_held_key(declaration: dict[str, Any]) -> tuple[str, str]:
    return (str(declaration.get("cited_by")), str(declaration.get("cited_as")))


def not_held_errors(root: Path, manifest: dict[str, Any], *, head: str | None) -> list[str]:
    """Rule 13."""
    reports = {e["object"]: e for e in manifest["objects"] if e.get("kind") == REPORT}
    held = {(report, words) for e in manifest["objects"] if e.get("kind") == CITED for report, words, _name in _citation_rows(e)}
    findings: list[str] = []
    seen: set[tuple[str, str]] = set()
    for declaration in manifest.get("not_held") or []:
        key = _not_held_key(declaration)
        name = f"not-held declaration {key[1]!r}"
        if set(declaration) != {"cited_by", "cited_as", "reason", "recorded"}:
            findings.append(f"{name}: a declaration has the fields cited_by, cited_as, reason and recorded, and no other: nothing in it is free text")
        report = reports.get(key[0])
        if report is None:
            findings.append(f"{name}: filed under {key[0]!r}, which is not an archived report")
            continue
        text = (root / report["object"]).read_text() if (root / report["object"]).is_file() else ""
        if _quoted_line(text, key[1]) is None:
            findings.append(f"{name}: the {report['title']} does not have those words on one line")
        if declaration.get("reason") not in NOT_HELD_REASONS:
            findings.append(f"{name}: reason {declaration.get('reason')!r} is not one of {', '.join(NOT_HELD_REASONS)}")
        if key in seen:
            findings.append(f"{name}: declared twice under one report")
        seen.add(key)
        if not key[1].endswith("/") and key in held:
            findings.append(f"{name}: the archive holds a file under those words of that report; it cannot also be declared not held")
        at = str((declaration.get("recorded") or {}).get("at_commit"))
        about = str(report.get("describes", {}).get("commit"))
        if not _FULL_COMMIT.fullmatch(at):
            findings.append(f"{name}: no full commit id says when it was recorded")
        elif head is not None:
            if not _is_commit(root, at) or not _is_ancestor(root, at, head):
                findings.append(f"{name}: HEAD does not descend from the commit it was recorded at, {at[:12]}")
            elif _is_commit(root, about) and not _is_ancestor(root, about, at):
                findings.append(f"{name}: recorded at {at[:12]}, which does not descend from the commit its report is about, {about[:12]}")
    return findings


def declare_not_held(root: Path, *, cited_by: str, cited_as: str, reason: str, now: str | None = None) -> dict[str, Any]:
    """Record that a file or directory a report cites is not in the archive, and why. Offline."""
    why_not = history_available(root)
    if why_not:
        raise SystemExit(f"evidence-archive: cannot record here: {why_not}")
    manifest = load_manifest(root)
    report = _resolve(manifest, cited_by, REPORT)
    declaration = {
        "cited_by": report["object"],
        "cited_as": cited_as,
        "reason": reason,
        "recorded": {"at_commit": _git(root, "rev-parse", "HEAD").stdout.decode().strip(), "utc": now or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")},
    }
    candidate = {**manifest, "not_held": [*(manifest.get("not_held") or []), declaration]}
    refused = [f for f in not_held_errors(root, candidate, head=declaration["recorded"]["at_commit"]) if f.startswith(f"not-held declaration {cited_as!r}")]
    if refused:
        raise SystemExit("evidence-archive: " + "; ".join(refused))
    manifest["not_held"] = candidate["not_held"]
    _write_manifest(root, manifest)
    return declaration


def _non_evidentiary_scratch_mention(line: str, words: str) -> bool:
    """True when a spelling-shaped backticked path is a mention, not a file the claim rests on.

    The inventory itself may quote a citation while saying it is unaccounted for; archiving or
    declaring that quoted mention would only make the inventory recursively self-contradictory.
    Likewise, a sentence saying a file was absent is evidence *of absence*: there is no file
    byte-string to archive, and inventing an absence reason would be false precision.
    """
    quoted = re.escape(words)
    if "citation inventory" in line and ("neither held nor declared not held" in line or "remains unresolved" in line):
        return True
    return bool(
        re.search(rf"\bhas no\s+`{quoted}`", line)
        or re.search(rf"\bno\s+`{quoted}`\s+exists\b", line)
        or re.search(rf"`{quoted}`\s+is absent\b", line)
    )


def scratch_citation_lines(text: str) -> dict[str, list[str]]:
    """Evidentiary scratch citations in *text*, mapped to the lines carrying them.

    This is still spelling-based and deliberately narrow. It does not try to parse prose; it
    only declines the two mention forms `_non_evidentiary_scratch_mention` names explicitly.
    Every evidentiary line is kept: two artifact members with the same file name each need their
    own backing rather than the first one standing in for the rest.
    """
    found: dict[str, list[str]] = {}
    for line in text.splitlines():
        for match in SCRATCH_CITATION.finditer(line):
            words = str(match.group(1))
            if not _non_evidentiary_scratch_mention(line, words) and line not in found.setdefault(words, []):
                found[words].append(line)
    return found


def hosted_validation_log_backing(line: str, manifest: dict[str, Any]) -> list[str]:
    """Archived hosted-validation artifact objects a report line identifies exactly enough.

    A bare `validate.log` inside such an artifact is not a local scratch file. It is backed
    when the same line names the artifact id GitHub assigned, the artifact zip's full digest,
    the report's unambiguous abbreviated zip digest, or the full digest of the artifact's single
    `validate.log` member. If the identifiers on one line resolve to different artifacts, there
    is no backing: the line is ambiguous or inconsistent rather than loosely matched.
    """
    entries = [e for e in manifest["objects"] if e.get("kind") == HOSTED_VALIDATION_LOG]
    abbreviated = set(_ABBREVIATED_DIGEST.findall(line))
    matched: set[str] = set()
    for entry in entries:
        obj = str(entry.get("object"))
        artifact_id = str((entry.get("artifact") or {}).get("id") or "")
        zip_sha = str(entry.get("sha256") or "")
        if artifact_id and re.search(rf"(?<!\d){re.escape(artifact_id)}(?!\d)", line):
            matched.add(obj)
        if zip_sha and zip_sha in line:
            matched.add(obj)
        elif zip_sha and any(zip_sha.startswith(prefix) for prefix in abbreviated):
            matched.add(obj)
        member_sha = str((entry.get("validation_log") or {}).get("sha256") or "")
        if member_sha and member_sha in line:
            matched.add(obj)
    return sorted(matched) if len(matched) == 1 else []


def citation_coverage(root: Path, manifest: dict[str, Any], wave: int | None = None) -> list[dict[str, Any]]:
    """For one wave (default: the newest), every scratch file or directory its reports name, and what the archive says of it.

    `state` is `held` (a cited file is filed under those words, under a directory they are in,
    or has that name; or the words are the `validate.log` member of a hosted artifact the same
    line identifies), `declared not held`, or `neither`. Derived from spelling; see the docstring.
    Absence statements and inventory self-references are mentions, not evidentiary citations.
    """
    reports = [e for e in manifest["objects"] if e.get("kind") == REPORT and (root / e["object"]).is_file()]
    if not reports:
        return []
    wave = max(int(e["wave"]) for e in reports) if wave is None else wave
    out: list[dict[str, Any]] = []
    for report in sorted((e for e in reports if int(e["wave"]) == wave), key=lambda e: str(e.get("role"))):
        cited = [e for e in manifest["objects"] if e.get("kind") == CITED and report["object"] in _cited_reports(e)]
        declared = {str(d.get("cited_as")): str(d.get("reason")) for d in manifest.get("not_held") or [] if d.get("cited_by") == report["object"]}
        mentions = scratch_citation_lines((root / report["object"]).read_text())
        for words in sorted(mentions):
            objects = sorted(
                str(e["object"])
                for e in cited
                if any(
                    citation_report == report["object"]
                    and (spelling == words or (not words.endswith("/") and "/" not in words and file_name == words) or (words.endswith("/") and spelling.endswith(words)))
                    for citation_report, spelling, file_name in _citation_rows(e)
                )
            )
            artifact_rows = [hosted_validation_log_backing(line, manifest) for line in mentions[words]] if words == VALIDATION_LOG_MEMBER else []
            artifact_objects = sorted({obj for row in artifact_rows for obj in row})
            artifact_complete = bool(artifact_rows) and all(artifact_rows)
            covering = next((d for d in declared if d == words or (d.endswith("/") and words.startswith(d))), None)
            state = "held" if objects or artifact_complete else "declared not held" if covering is not None else "neither"
            out.append(
                {
                    "wave": wave,
                    "role": str(report.get("role")),
                    "report": report["object"],
                    "cited_as": words,
                    "state": state,
                    "objects": objects,
                    "artifact_objects": artifact_objects,
                    "reason": declared.get(covering) if covering is not None and not objects and not artifact_complete else None,
                }
            )
    return out


# --- rule 11: which integration this tree is of, and what it must therefore hold -------------


def _same_path(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return False


def _branch_names(root: Path, env: dict[str, str] | None = None) -> list[tuple[str, str]]:
    """(branch, where the name was read) for every place this tree or this process names a branch it is of."""
    names: list[tuple[str, str]] = []
    path = root / CI_RUNS
    if path.is_file():
        snapshot = json.loads(path.read_text())
        names += [(str(branch), f"{CI_RUNS} records its runs") for branch in snapshot.get("branches", {})]
        contained = snapshot.get("remote_heads", {}).get("contained_in", {}).get("branch")
        if contained:
            names.append((str(contained), f"{CI_RUNS} was taken on it"))
    env = dict(os.environ) if env is None else env
    # The workflow variables name the branch of the workflow's own checkout (`GITHUB_WORKSPACE`),
    # not of any root this checker is pointed at. A synthetic fixture root evaluated under hosted CI
    # must not inherit the integration wave of the real repository, so the variables count only when
    # no workspace is named (a local shell exporting them by hand) or the workspace is this root.
    workspace = env.get("GITHUB_WORKSPACE")
    workflow_is_this_root = not workspace or _same_path(root, Path(workspace))
    for variable in ("GITHUB_HEAD_REF", "GITHUB_REF_NAME"):
        if env.get(variable) and workflow_is_this_root:
            names.append((env[variable], f"${variable}"))
    if history_available(root) is None:
        checked_out = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
        if checked_out.returncode == 0 and checked_out.stdout.decode().strip() not in ("", "HEAD"):
            names.append((checked_out.stdout.decode().strip(), "the branch checked out"))
    return names


def integration_wave(root: Path, env: dict[str, str] | None = None) -> tuple[int | None, str]:
    """(N, how it was read): the newest wave whose integrated branch this tree is of or records the closing of."""
    found = [(int(match.group(1)), where) for branch, where in _branch_names(root, env) if (match := _INTEGRATED_BRANCH.fullmatch(branch))]
    if not found:
        return None, "no integrated branch is named by the run record, the workflow or the checkout"
    wave = max(n for n, _ in found)
    return wave, "; ".join(sorted({where for n, where in found if n == wave}))


def lag_errors(root: Path, manifest: dict[str, Any], env: dict[str, str] | None = None) -> tuple[list[str], list[str]]:
    """Rule 11: (findings, notes)."""
    wave, where = integration_wave(root, env)
    if wave is None:
        return [], [f"rule 11 had nothing to hold: {where}"]
    closures = {int(c["wave"]): c for c in wave_closure(root, manifest)}
    required = list(range(FIRST_COMPLETE_WAVE, wave))
    findings = []
    for earlier in required:
        closure = closures.get(earlier)
        if closure is None or closure["state"] != CLOSED:
            why = "no report of it is in the archive" if closure is None else str(closure["state"])
            findings.append(
                f"this tree is of the integration of wave {wave} (hillclimb/w{wave}-integrated-{PROJECT}: {where}) and the record of wave {earlier} is not closed "
                f"in {ARCHIVE}/ ({why}). An integration does not close on an unarchived predecessor: "
                f"`make evidence-archive-close WAVE={earlier} REPORTS=<dir holding {PROJECT}-integration.md and {PROJECT}-verifier.md>` (network, read-only)"
            )
    held = f"waves {required[0]} to {required[-1]} are closed in the archive" if required else f"no wave from {FIRST_COMPLETE_WAVE} on precedes it"
    return findings, ([] if findings else [f"the newest integration this tree is of is wave {wave} ({where}); {held}"])


# --- observe-run (network, read-only) --------------------------------------------------------


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _get(url: str, *, raw: bool = False) -> tuple[int, Any]:
    """One GET. A redirect (a job's log is served from another host) is followed once, without the token."""
    headers = {"User-Agent": _UA, "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith(API + "/"):
        headers["Authorization"] = f"Bearer {token}"
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(urllib.request.Request(url, headers=headers), timeout=120) as response:
            body = response.read()
            return response.status, body if raw else json.loads(body)
    except urllib.error.HTTPError as exc:
        location = exc.headers.get("Location") if exc.code in (301, 302, 303, 307, 308) else None
        if location and url.startswith(API + "/"):
            try:
                with opener.open(urllib.request.Request(location, headers={"User-Agent": _UA}), timeout=120) as response:
                    body = response.read()
                    return response.status, body if raw else json.loads(body)
            except urllib.error.HTTPError as inner:
                return inner.code, None
        return exc.code, None


def trim_run(run: dict[str, Any], jobs: list[dict[str, Any]], artifacts: list[dict[str, Any]]) -> dict[str, Any]:
    """What is kept of the API's answers: what ran, on which commit, and how it ended. No person's name."""
    return {
        "run": {
            key: run.get(key)
            for key in ("id", "html_url", "event", "head_branch", "head_sha", "status", "conclusion", "run_attempt", "run_number", "created_at", "updated_at", "path")
        },
        "jobs": [
            {
                "id": job.get("id"),
                "name": job.get("name"),
                "status": job.get("status"),
                "conclusion": job.get("conclusion"),
                "started_at": job.get("started_at"),
                "completed_at": job.get("completed_at"),
                "steps": [{"name": step.get("name"), "conclusion": step.get("conclusion")} for step in job.get("steps") or []],
            }
            for job in sorted(jobs, key=lambda j: str(j.get("name")))
        ],
        "artifacts": [
            {key: artifact.get(key) for key in ("id", "name", "size_in_bytes", "digest", "expired", "created_at", "expires_at")}
            for artifact in sorted(artifacts, key=lambda a: str(a.get("name")))
        ],
    }


def excerpt(log: bytes, pattern: str) -> dict[str, Any]:
    """The lines of a job log that match, verbatim, with the digest of the whole log as served."""
    regex = re.compile(pattern)
    lines = log.decode("utf-8", errors="replace").splitlines()
    return {
        "pattern": pattern,
        "log_sha256": sha256(log),
        "log_bytes": len(log),
        "log_lines": len(lines),
        "matched": [{"line": number, "text": line} for number, line in enumerate(lines, start=1) if regex.search(line)],
    }


def observe_run(root: Path, run_id: int, *, log_lines: str | None, for_object: str | None, closes_wave: int | None = None) -> str:
    code, run = _get(f"{API}/repos/{REPO}/actions/runs/{run_id}")
    if code != 200 or not isinstance(run, dict):
        raise SystemExit(f"evidence-archive: GitHub answered {code} for run {run_id}; nothing written")
    if run.get("status") != "completed":
        raise SystemExit(f"evidence-archive: run {run_id} is {run.get('status')}, not completed; an observation of it would be stale when it ends. Nothing written")
    code_jobs, jobs = _get(f"{API}/repos/{REPO}/actions/runs/{run_id}/jobs?per_page=100")
    code_artifacts, artifacts = _get(f"{API}/repos/{REPO}/actions/runs/{run_id}/artifacts?per_page=100")
    if code_jobs != 200 or code_artifacts != 200:
        raise SystemExit(f"evidence-archive: GitHub answered {code_jobs} for the jobs and {code_artifacts} for the artifacts of run {run_id}; nothing written")
    body = trim_run(run, jobs.get("jobs") or [], artifacts.get("artifacts") or [])
    body = {"schema": RUN_SCHEMA, "repository": REPO, "retrieved_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), **body, "log_excerpts": []}
    if log_lines:
        for job in body["jobs"]:
            if job["conclusion"] != "failure":
                continue
            code_log, log = _get(f"{API}/repos/{REPO}/actions/jobs/{job['id']}/logs", raw=True)
            if code_log != 200 or not isinstance(log, bytes):
                raise SystemExit(f"evidence-archive: GitHub answered {code_log} for the log of job {job['id']} (a log needs GITHUB_TOKEN); nothing written")
            body["log_excerpts"].append({"job": job["name"], "job_id": job["id"], **excerpt(log, log_lines)})
    return file_observation(root, body, for_object=for_object, closes_wave=closes_wave)


def closure_filing_errors(manifest: dict[str, Any], entry: dict[str, Any], body: dict[str, Any]) -> list[str]:
    """Errors in the explicit wave-completion filing of one run observation.

    This is not a relaxation of report backing: `backs` still means the report names the run.
    A completion filing answers a different, narrower question — whether a finished run exists
    on exactly the commit and branch one wave's two reports describe. It is valid only with one
    report of each role, named in `closure_for`, and with the run's own head fields exact.
    """
    errors: list[str] = []
    wave = entry.get("closes_wave")
    closure_for = entry.get("closure_for")
    if not isinstance(wave, int) or isinstance(wave, bool):
        errors.append("closes_wave is not one integer wave")
    if not isinstance(closure_for, list) or not closure_for or len(set(closure_for)) != len(closure_for) or any(not isinstance(x, str) for x in closure_for):
        errors.append("closure_for is not a non-empty list of distinct report objects")
        closure_for = []
    by_object = {str(e.get("object")): e for e in manifest.get("objects") or []}
    reports = [by_object.get(str(rel)) for rel in closure_for or []]
    if any(report is None for report in reports):
        errors.append("closure_for names an object that is not in the manifest")
    present = [report for report in reports if report is not None]
    if any(report.get("kind") != REPORT or report.get("wave") != wave for report in present):
        errors.append("closure_for names an object that is not a report of the wave it closes")
    if len(present) != 2 or sorted(str(report.get("role")) for report in present) != sorted(ROLES):
        errors.append("a wave-completion filing does not name one report of each role")
    commits = sorted({str((report.get("describes") or {}).get("commit")) for report in present})
    branches = sorted({str((report.get("describes") or {}).get("branch")) for report in present})
    if len(commits) != 1 or len(branches) != 1:
        errors.append("the closure reports are not about exactly one commit and one branch")
    run = body.get("run") or {}
    if len(commits) == 1 and str(run.get("head_sha")) != commits[0]:
        errors.append(f"the run's head commit is not the wave commit {commits[0][:12]}")
    if len(branches) == 1 and str(run.get("head_branch")) != branches[0]:
        errors.append(f"the run's head branch is not the wave branch {branches[0]}")
    if run.get("status") != "completed" or not run.get("conclusion"):
        errors.append("the run is not completed with a conclusion")
    return errors


def _closure_entry_fields(root: Path, manifest: dict[str, Any], body: dict[str, Any], wave: int) -> dict[str, Any]:
    """The deterministic closure filing for one body, or refuse with every reason it is not one."""
    candidates = [e for e in manifest["objects"] if e["kind"] == REPORT and int(e["wave"]) == wave]
    chosen = []
    for role in ROLES:
        named = sorted((e for e in candidates if e.get("role") == role), key=lambda e: str(e["object"]))
        if named:
            chosen.append(named[0])
    fields: dict[str, Any] = {"closes_wave": wave, "closure_for": sorted(e["object"] for e in chosen)}
    errors = closure_filing_errors(manifest, fields, body)
    if errors:
        raise SystemExit(f"evidence-archive: run {body['run']['id']} cannot close wave {wave}: " + "; ".join(errors))
    return fields


def file_observation(root: Path, body: dict[str, Any], *, for_object: str | None, closes_wave: int | None = None) -> str:
    """Store one run observation.

    When it backs words of a report it is filed under every archived report that names the run.
    When the report cannot name it because the run finished after the report was written, an
    explicit `closes_wave` filing is stored instead; the gate holds that filing to the wave's
    exact commit, branch and two roles rather than accepting an unsupported report backing.
    """
    manifest = load_manifest(root)
    run_id = str(body["run"]["id"])
    reports = [e for e in manifest["objects"] if e["kind"] == REPORT and run_id in _run_ids((root / e["object"]).read_text())]
    if for_object:
        reports = [e for e in reports if e["object"] == for_object or e["sha256"].startswith(for_object)]
    closure_fields = _closure_entry_fields(root, manifest, body, closes_wave) if closes_wave is not None else {}
    if not reports and (for_object or closes_wave is None):
        raise SystemExit(f"evidence-archive: no archived report names run {run_id}; an observation is filed under the report it backs")
    if run_id in _observations(root, manifest):
        raise SystemExit(f"evidence-archive: run {run_id} already has an observation in the archive; a second one would be a second answer")
    data = _dump(body).encode()
    rel = _store(root, data, ".json")
    manifest["objects"].append(
        {
            "object": rel,
            "sha256": sha256(data),
            "bytes": len(data),
            "kind": RUN,
            "title": f"run {run_id}",
            "backs": sorted(e["object"] for e in reports),
            **closure_fields,
            "source": {"api": f"{API}/repos/{REPO}/actions/runs/{run_id}", "retrieved_utc": body["retrieved_utc"]},
        }
    )
    _write_manifest(root, manifest)
    return rel


def list_runs_on_commit(branch: str, commit: str, *, get: Callable[..., tuple[int, Any]] | None = None) -> list[dict[str, Any]]:
    """NETWORK, read-only: every workflow-run summary GitHub lists for one branch and head commit."""
    get = get or _get
    page = 1
    out: list[dict[str, Any]] = []
    while True:
        query = urllib.parse.urlencode({"branch": branch, "head_sha": commit, "per_page": 100, "page": page})
        code, payload = get(f"{API}/repos/{REPO}/actions/runs?{query}")
        if code != 200 or not isinstance(payload, dict) or not isinstance(payload.get("workflow_runs"), list):
            raise SystemExit(f"evidence-archive: GitHub answered {code} for the runs of {branch} at {commit[:12]}; nothing written")
        batch = [run for run in payload["workflow_runs"] if isinstance(run, dict)]
        out.extend(batch)
        total = payload.get("total_count")
        if not batch or (isinstance(total, int) and len(out) >= total) or len(batch) < 100:
            return out
        page += 1


def observe_completion_runs(
    root: Path,
    *,
    wave: int,
    branch: str,
    commit: str,
    log_lines: str | None,
    list_runs: Callable[[str, str], list[dict[str, Any]]],
    observe: Callable[[int], str] | None = None,
) -> tuple[list[str], list[str]]:
    """Archive every finished run of one wave's exact branch/commit not already observed."""
    if observe is None:

        def observe(run_id: int) -> str:
            return observe_run(root, run_id, log_lines=log_lines, for_object=None, closes_wave=wave)

    done: list[str] = []
    missing: list[str] = []
    try:
        summaries = list_runs(branch, commit)
    except SystemExit as refused:
        return done, [str(refused)]
    ids = sorted({int(run["id"]) for run in summaries if isinstance(run.get("id"), int)})
    for run_id in ids:
        summary = next(run for run in summaries if run.get("id") == run_id)
        if summary.get("status") != "completed" or not summary.get("conclusion"):
            continue
        if str(run_id) in _observations(root, load_manifest(root)):
            continue
        try:
            done.append(f"run {run_id} observed for wave-{wave} completion as {observe(run_id)}")
        except SystemExit as refused:
            missing.append(f"run {run_id}: {refused}")
    return done, missing


# --- what later evidence says of a report (D159) ---------------------------------------------


def unfinished_lines(root: Path, manifest: dict[str, Any]) -> list[tuple[dict[str, Any], int, str, list[str]]]:
    """(report entry, line number, the line, the runs it names) for each line that names a run and calls it unfinished."""
    found = []
    for entry in manifest["objects"]:
        path = root / entry["object"]
        if entry["kind"] != REPORT or not path.is_file():
            continue
        for number, line in enumerate(path.read_text().splitlines(), start=1):
            named = _run_ids(line)
            if named and _UNFINISHED.search(line):
                found.append((entry, number, line, named))
    return found


def unnamed_runs_on_commit(root: Path, manifest: dict[str, Any]) -> list[tuple[dict[str, Any], list[str]]]:
    """(report entry, run ids) for observed runs on the commit a report is about that its text does not name."""
    observations = _observations(root, manifest)
    found = []
    for entry in manifest["objects"]:
        path = root / entry["object"]
        if entry["kind"] != REPORT or not path.is_file():
            continue
        named = set(_run_ids(path.read_text()))
        commit = entry.get("describes", {}).get("commit")
        runs = sorted(run_id for run_id, (_, body) in observations.items() if body["run"].get("head_sha") == commit and run_id not in named)
        if runs:
            found.append((entry, runs))
    return found


def missing_observations(root: Path, manifest: dict[str, Any]) -> list[str]:
    """Run ids an archived report names and the archive holds no observation of."""
    observations = _observations(root, manifest)
    named: set[str] = set()
    for entry in manifest["objects"]:
        path = root / entry["object"]
        if entry["kind"] == REPORT and path.is_file():
            named |= set(_run_ids(path.read_text()))
    return sorted(named - set(observations))


def waves_without_a_role(manifest: dict[str, Any]) -> list[tuple[int, str]]:
    """(wave, role) for each wave that has a report in the archive under one role and none under the other."""
    held = {(int(e["wave"]), str(e["role"])) for e in manifest["objects"] if e["kind"] == REPORT}
    return sorted((wave, role) for wave in {w for w, _ in held} for role in ROLES if (wave, role) not in held)


def _settlement_key(settlement: dict[str, Any]) -> tuple[str, str, str, str, int, str]:
    return (
        str(settlement.get("report")),
        str(settlement.get("quote")),
        str(settlement.get("kind")),
        str(settlement.get("by")),
        int(settlement.get("log_line") or 0),
        str(settlement.get("by_quote") or ""),
    )


def _quoted_line(text: str, quote: str) -> int | None:
    """The number of the first line of `text` that contains `quote`, if `quote` is part of one line."""
    if not quote or "\n" in quote or "\r" in quote or quote != quote.strip():
        return None
    for number, line in enumerate(text.splitlines(), start=1):
        if quote in line:
            return number
    return None


def _log_line(body: dict[str, Any], job: str, number: int) -> str | None:
    for block in body.get("log_excerpts") or []:
        if block.get("job") == job:
            for match in block.get("matched") or []:
                if match.get("line") == number:
                    return str(match.get("text"))
    return None


def settlement_errors(root: Path, manifest: dict[str, Any]) -> list[str]:
    """Rules 7 and 8."""
    by_object = {e["object"]: e for e in manifest["objects"]}
    errors: list[str] = []
    seen: set[tuple[str, str, str, str, int, str]] = set()
    for index, settlement in enumerate(manifest.get("settlements") or []):
        where = f"settlement {index + 1}"
        extra = sorted(set(settlement) - {"report", "quote", "kind", "by", "job", "log_line", "by_quote", "recorded"})
        if extra:
            errors.append(f"{where}: field(s) {', '.join(extra)} are not part of a settlement; it holds quotations and pointers, no free text")
        report = by_object.get(str(settlement.get("report")))
        if report is None or report["kind"] != REPORT or not (root / report["object"]).is_file():
            errors.append(f"{where}: {settlement.get('report')!r} is not an archived report")
            continue
        where = f"{where} (on {report['sha256'][:12]})"
        quote = str(settlement.get("quote") or "")
        if _quoted_line((root / report["object"]).read_text(), quote) is None:
            errors.append(f"{where}: its quote is not, character for character, part of one line of the report: {quote!r}")
        key = _settlement_key(settlement)
        if key in seen:
            errors.append(f"{where}: recorded twice")
        seen.add(key)
        kind = settlement.get("kind")
        by = by_object.get(str(settlement.get("by")))
        if kind not in SETTLEMENT_KINDS:
            errors.append(f"{where}: kind {kind!r} is not one of {', '.join(SETTLEMENT_KINDS)}")
            continue
        if by is None or not (root / by["object"]).is_file():
            errors.append(f"{where}: its evidence, {settlement.get('by')!r}, is not an object of this archive")
            continue
        if kind == SETTLED_BY_REPORT:
            other_quote = str(settlement.get("by_quote") or "")
            if by["kind"] != REPORT or by["object"] == report["object"]:
                errors.append(f"{where}: a report is settled by another archived report, not by itself or by a run observation")
            elif by.get("describes", {}).get("commit") != report.get("describes", {}).get("commit"):
                errors.append(f"{where}: {by['sha256'][:12]} is about another commit; it says nothing about the commit this report is about")
            elif _quoted_line((root / by["object"]).read_text(), other_quote) is None:
                errors.append(f"{where}: its evidence quote is not, character for character, part of one line of {by['sha256'][:12]}: {other_quote!r}")
            continue
        if by["kind"] != RUN:
            errors.append(f"{where}: kind {kind!r} takes a run observation as evidence")
            continue
        body = json.loads((root / by["object"]).read_text())
        run = body.get("run", {})
        if str(run.get("id")) not in _run_ids(quote) and run.get("head_sha") != report.get("describes", {}).get("commit"):
            errors.append(f"{where}: run {run.get('id')} is not named in the quoted words and did not run on the commit the report is about")
        if kind == SETTLED_BY_LOG_LINE and (
            not isinstance(settlement.get("log_line"), int) or _log_line(body, str(settlement.get("job")), settlement["log_line"]) is None
        ):
            errors.append(f"{where}: line {settlement.get('log_line')!r} of job {settlement.get('job')!r} is not a kept log line of run {run.get('id')}")
    return errors


def _resolve(manifest: dict[str, Any], name: str, kind: str | None = None) -> dict[str, Any]:
    """The one manifest entry `name` means: an object path, a digest prefix, or (for a run observation) a run id."""
    matches = [
        e
        for e in manifest["objects"]
        if (kind is None or e["kind"] == kind) and (e["object"] == name or (len(name) >= 7 and e["sha256"].startswith(name)) or e["title"] == f"run {name}")
    ]
    if len(matches) != 1:
        raise SystemExit(f"evidence-archive: {name!r} names {len(matches)} object(s) of the archive, not one")
    found: dict[str, Any] = matches[0]
    return found


def settle(root: Path, *, report: str, quote: str, by: str, log_line: int | None, job: str | None, by_quote: str | None, now: str | None = None) -> dict[str, Any]:
    """Record that an archived object settles words of an archived report. Offline. Refused unless rules 7 and 8 hold."""
    why_not = history_available(root)
    if why_not:
        raise SystemExit(f"evidence-archive: cannot record here: {why_not}")
    manifest = load_manifest(root)
    report_entry = _resolve(manifest, report, REPORT)
    by_entry = _resolve(manifest, by)
    settlement: dict[str, Any] = {"report": report_entry["object"], "quote": quote, "by": by_entry["object"]}
    if by_quote is not None:
        settlement |= {"kind": SETTLED_BY_REPORT, "by_quote": by_quote}
    elif log_line is not None:
        body = json.loads((root / by_entry["object"]).read_text()) if by_entry["kind"] == RUN else {}
        jobs = sorted({str(block.get("job")) for block in body.get("log_excerpts") or [] if any(m.get("line") == log_line for m in block.get("matched") or [])})
        if job is None and len(jobs) != 1:
            raise SystemExit(f"evidence-archive: line {log_line} is a kept line of {len(jobs)} job log(s) of that run; name one with --job")
        settlement |= {"kind": SETTLED_BY_LOG_LINE, "job": job or jobs[0], "log_line": log_line}
    else:
        settlement["kind"] = SETTLED_BY_RUN
    settlement["recorded"] = {
        "at_commit": _git(root, "rev-parse", "HEAD").stdout.decode().strip(),
        "utc": now or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    trial = {**manifest, "settlements": [*(manifest.get("settlements") or []), settlement]}
    errors = settlement_errors(root, trial)
    if errors:
        raise SystemExit("evidence-archive: not recorded:\n  " + "\n  ".join(errors))
    _write_manifest(root, trial)
    return settlement


# --- archive-wave: add and observe-run for a whole wave, repeatable (D159) -------------------


def archive_wave(
    root: Path,
    *,
    wave: int,
    branch: str,
    commit: str,
    files: list[tuple[Path, str]],
    log_lines: str | None,
    observe: Callable[[int], str] | None = None,
    now: str | None = None,
) -> tuple[list[str], list[str]]:
    """Archive a wave's reports and observe every run the archive names and does not hold.

    Returns (lines saying what was done, lines saying what is still missing). It can be run
    again: bytes already archived and runs already observed are skipped. A run that has not
    finished, or that GitHub does not answer for, is left out and named in the second list.
    """
    done: list[str] = []
    for source, role in files:
        digest = sha256(source.read_bytes())
        if any(e["sha256"] == digest for e in load_manifest(root)["objects"]):
            done.append(f"{source.name} is already archived ({digest[:12]})")
            continue
        rel = add_report(root, source, role=role, wave=wave, branch=branch, commit=commit, title=None, now=now)
        done.append(f"archived {source.name} as {rel}")
    if observe is None:

        def observe(run_id: int) -> str:
            return observe_run(root, run_id, log_lines=log_lines, for_object=None)

    missing: list[str] = []
    for run_id in missing_observations(root, load_manifest(root)):
        try:
            done.append(f"run {run_id} observed and archived as {observe(int(run_id))}")
        except SystemExit as refused:
            missing.append(f"run {run_id}: {refused}")
    (root / INDEX).write_text(render(root, load_manifest(root)))
    return done, missing


def pending(root: Path) -> list[str]:
    """Offline: what the archive, by its own rules, still lacks."""
    manifest = load_manifest(root)
    lines = [f"run {run_id} is named by an archived report and has no observation: `archive-wave` or `observe-run {run_id}`" for run_id in missing_observations(root, manifest)]
    lines += [f"wave {wave} has no {role.replace('-', ' ')} in the archive" for wave, role in waves_without_a_role(manifest)]
    return lines


# --- closing a wave: what is held, what is lacking, and the handoff's statement of it ---------


def wave_closure(root: Path, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """Per wave, oldest first: what the archive holds of it and why it is open, if it is. Derived; nothing is chosen."""
    observations = _observations(root, manifest)
    by_wave: dict[int, list[dict[str, Any]]] = {}
    for entry in manifest["objects"]:
        if entry["kind"] == REPORT:
            by_wave.setdefault(int(entry["wave"]), []).append(entry)
    closures = []
    for wave in sorted(by_wave):
        entries = by_wave[wave]
        commits = sorted({str(e.get("describes", {}).get("commit")) for e in entries})
        branches = sorted({str(e.get("describes", {}).get("branch")) for e in entries})
        named: set[str] = set()
        for entry in entries:
            if (root / entry["object"]).is_file():
                named |= set(_run_ids((root / entry["object"]).read_text()))
        lacking = sorted(named - set(observations))
        on_commit = sorted(run_id for run_id, (_, body) in observations.items() if body["run"].get("head_sha") in commits)
        finished = [r for r in on_commit if observations[r][1]["run"].get("status") == "completed" and observations[r][1]["run"].get("conclusion")]
        reasons = [f"no {role.replace('-', ' ')}" for role in ROLES if not any(e.get("role") == role for e in entries)]
        if len(commits) > 1:
            reasons.append("its reports are about different commits")
        if lacking:
            reasons.append(f"run(s) {', '.join(lacking)} named and not observed")
        if not finished:
            reasons.append("no finished run on the commit it is about is observed")
        closures.append(
            {
                "wave": wave,
                "commits": commits,
                "branches": branches,
                "roles": sorted({str(e.get("role")) for e in entries}),
                "runs_named": len(named),
                "runs_lacking": lacking,
                "red_runs_on_branch": [
                    {"id": r, "head_sha": str(body["run"].get("head_sha")), "conclusion": body["run"].get("conclusion")}
                    for r, (_, body) in sorted(observations.items())
                    if body["run"].get("head_branch") in branches
                    and body["run"].get("head_sha") not in commits
                    and body["run"].get("status") == "completed"
                    and body["run"].get("conclusion") != "success"
                ],
                "runs_on_commit": [{"id": r, "status": observations[r][1]["run"].get("status"), "conclusion": observations[r][1]["run"].get("conclusion")} for r in on_commit],
                "open": reasons,
                "state": CLOSED if not reasons else "open: " + "; ".join(reasons),
            }
        )
    return closures


def _runs_phrase(runs: list[dict[str, Any]]) -> str:
    return ", ".join(f"{run['id']} {run['status']} / {run['conclusion']}" for run in runs) if runs else "none observed"


def evaluated_rev(root: Path) -> str:
    """HEAD, or the pull request's head when HEAD is the merge commit GitHub made for one (as `ci_runs_status.py`)."""
    if os.environ.get("GITHUB_EVENT_NAME", "").startswith("pull_request") and _git(root, "rev-parse", "--verify", "--quiet", "HEAD^2").returncode == 0:
        return "HEAD^2"
    return "HEAD"


def status_block(root: Path, manifest: dict[str, Any]) -> tuple[str | None, str]:
    """(the block `docs/HANDOFF.md` has to carry, one word for where the archive stands).

    The text is None when nothing can be compared here; the word then says why. A function of
    the manifest, the objects, and whether a merge commit lies between the commit the newest
    wave is about and the commit evaluated: it holds no count and no date of its own.
    """
    closures = wave_closure(root, manifest)
    if not closures:
        body = ["`docs/archive/` holds no report: no integration or verifier report is on record in this tree."]
        return "\n".join([STATUS_BEGIN, *body, STATUS_END]), "empty"
    newest = closures[-1]
    why_not = history_available(root)
    if why_not:
        return None, why_not
    commits = newest["commits"]
    if any(not _is_commit(root, c) for c in commits):
        return None, f"a commit wave {newest['wave']} is about is not in this clone"
    rev = evaluated_rev(root)
    if any(not _is_ancestor(root, c, rev) for c in commits):
        where = FOREIGN
    else:
        merges = sum(int(_git(root, "rev-list", "--merges", "--count", f"{c}..{rev}").stdout.decode().strip() or 0) for c in commits)
        where = BEHIND if merges else CURRENT
    held = " and ".join(role.replace("-", " ") for role in ROLES if role in newest["roles"])
    body = [
        f"The newest wave in `docs/archive/` is wave {newest['wave']}: its {held} {'are' if ' and ' in held else 'is'} about "
        f"{', '.join(f'`{c[:12]}`' for c in commits)} (`{'`, `'.join(newest['branches'])}`).",
        f"Runs on that commit, as GitHub answered once each had finished: {_runs_phrase(newest['runs_on_commit'])}.",
        f"The wave's record is **{newest['state']}** ({newest['runs_named'] - len(newest['runs_lacking'])} of {newest['runs_named']} named run(s) observed). "
        "Closed says the record is complete, not that a run passed.",
    ]
    if where == CURRENT:
        body += [f"**No integration since:** {CURRENT}, so these reports are of this line of history, before the commits made after it."]
    elif where == BEHIND:
        body += [
            f"**The archive {BEHIND}:** at least one merge commit lies between that commit and this one, and no report",
            "of the merged tree is archived. When its two reports exist: `make evidence-archive-close WAVE=<n> REPORTS=<dir>`",
            "(network, read-only), which rewrites this block.",
        ]
    else:
        body += [f"**The archive is {FOREIGN}:** this commit does not descend from that one, so these reports are not about an ancestor of this tree."]
    body += ["None of this describes the tree it sits in; `docs/archive/README.md` has the objects and what later evidence says of each report."]
    return "\n".join([STATUS_BEGIN, *body, STATUS_END]), where


def _split_handoff(text: str) -> tuple[str, str, str] | None:
    if text.count(STATUS_BEGIN) != 1 or text.count(STATUS_END) != 1:
        return None
    before, rest = text.split(STATUS_BEGIN, 1)
    block, after = rest.split(STATUS_END, 1)
    return before, STATUS_BEGIN + block + STATUS_END, after


def write_status(root: Path) -> str:
    """Rewrite the block in `docs/HANDOFF.md`. Offline. Refused when it cannot be computed or the handoff has no block."""
    want, word = status_block(root, load_manifest(root))
    if want is None:
        raise SystemExit(f"evidence-archive: the status cannot be computed here: {word}")
    path = root / HANDOFF
    parts = _split_handoff(path.read_text()) if path.is_file() else None
    if parts is None:
        raise SystemExit(f"evidence-archive: {HANDOFF} does not hold exactly one evidence-archive-status block to rewrite")
    path.write_text(parts[0] + want + parts[2])
    return want


def status_errors(root: Path, manifest: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Rule 9: (findings, notes). The handoff's block is the one the archive and the history support."""
    path = root / HANDOFF
    if not path.is_file():
        return [], [f"{HANDOFF} is not in this checkout: the archive's status block was NOT compared"]
    parts = _split_handoff(path.read_text())
    if parts is None:
        return [f"{HANDOFF} does not hold exactly one evidence-archive-status block: `python3 scripts/evidence_archive.py status` prints it"], []
    want, word = status_block(root, manifest)
    if want is None:
        return [], [f"the archive's status block in {HANDOFF} was NOT compared: {word}"]
    if parts[1] != want:
        return [f"{HANDOFF} does not say what the archive holds at this commit (`make evidence-archive-status`, offline). It should read:\n\n{want}\n"], []
    return [], [f"the handoff says where the archive stands: {word}"]


def derive_commit(root: Path, files: list[Path]) -> str:
    """The one full commit id every given report names and HEAD descends from. Refuses rather than pick."""
    why_not = history_available(root)
    if why_not:
        raise SystemExit(f"evidence-archive: cannot derive the commit here: {why_not}")
    common: set[str] | None = None
    for source in files:
        ids = set(_FULL_COMMIT.findall(source.read_text()))
        common = ids if common is None else common & ids
    head = _git(root, "rev-parse", "HEAD").stdout.decode().strip()
    candidates = sorted(c for c in common or set() if _is_commit(root, c) and _is_ancestor(root, c, head))
    if len(candidates) != 1:
        raise SystemExit(
            f"evidence-archive: {len(candidates)} full commit id(s) are named by every report given and are ancestors of HEAD"
            f"{' (' + ', '.join(c[:12] for c in candidates) + ')' if candidates else ''}; say which the wave is about with --describes-commit"
        )
    return candidates[0]


def close_wave(
    root: Path,
    *,
    wave: int,
    files: list[tuple[Path, str]],
    branch: str | None,
    commit: str | None,
    log_lines: str | None,
    observe: Callable[[int], str] | None = None,
    now: str | None = None,
    completion_runs: Callable[[str, str], list[dict[str, Any]]] | None = None,
    observe_completion: Callable[[int], str] | None = None,
) -> tuple[list[str], list[str]]:
    """`archive_wave` with the branch and commit derived, then the handoff block. Returns (done, why the wave is still open)."""
    absent = [str(source) for source, _ in files if not source.is_file()]
    if absent:
        raise SystemExit(f"evidence-archive: not a file: {', '.join(absent)}")
    commit = commit or derive_commit(root, [source for source, _ in files])
    branch = branch or f"hillclimb/w{wave}-integrated-{PROJECT}"
    done, missing = archive_wave(root, wave=wave, branch=branch, commit=commit, files=files, log_lines=log_lines, observe=observe, now=now)
    done.append(f"wave {wave} is about {commit[:12]} of {branch}")
    if completion_runs is not None:
        completion_done, completion_missing = observe_completion_runs(
            root,
            wave=wave,
            branch=branch,
            commit=commit,
            log_lines=log_lines,
            list_runs=completion_runs,
            observe=observe_completion,
        )
        done += completion_done
        missing += completion_missing
        (root / INDEX).write_text(render(root, load_manifest(root)))
    if (root / HANDOFF).is_file() and _split_handoff((root / HANDOFF).read_text()) is not None:
        write_status(root)
        done.append(f"rewrote the status block of {HANDOFF}")
    closure = next((c for c in wave_closure(root, load_manifest(root)) if c["wave"] == wave), None)
    still_open = list(missing) + (list(closure["open"]) if closure else [f"wave {wave} has no report in the archive"])
    return done, still_open


# --- render ----------------------------------------------------------------------------------


def _short(rel: str) -> str:
    name = rel.rsplit("/", 1)[-1]
    return f"[`{name[:12]}`](objects/{name})"


def _failed(body: dict[str, Any]) -> str:
    failed = [f"{job['name']}: {step['name']}" for job in body["jobs"] for step in job["steps"] if step["conclusion"] == "failure"]
    return "; ".join(failed) if failed else "none"


def _verbatim(text: str) -> list[str]:
    """`text` in a fenced block no run of backticks inside it can close."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return [fence, text, fence]


def _run_sentence(body: dict[str, Any], entry: dict[str, Any]) -> str:
    run = body["run"]
    return (
        f"Run {run['id']} on `{str(run['head_sha'])[:12]}` (`{run['head_branch']}`): {run['status']} / {run['conclusion']}; "
        f"failed steps: {_failed(body)}. Observation {_short(entry['object'])}, taken {body['retrieved_utc']}."
    )


def _render_later_evidence(root: Path, manifest: dict[str, Any]) -> list[str]:
    """The three sections that say what later evidence shows of a report. Empty if there is nothing to say."""
    observations = _observations(root, manifest)
    by_object = {e["object"]: e for e in manifest["objects"]}
    lines: list[str] = []
    unfinished = unfinished_lines(root, manifest)
    if unfinished:
        lines += [
            "",
            "## Lines of a report that call a run unfinished, and how the run ended",
            "",
            "Derived, not chosen: every line of an archived report that names a workflow run and matches the",
            "pattern below (case ignored), verbatim, followed by what the archive holds of each run the line",
            "names. A line may name finished runs beside the unfinished one; all of them are listed.",
            "",
            *_verbatim(_UNFINISHED.pattern),
        ]
        for entry, number, line, named in unfinished:
            lines += ["", f"**{entry['title']}** {_short(entry['object'])}, line {number}:", "", *_verbatim(line), ""]
            for run_id in named:
                held = observations.get(run_id)
                lines.append(f"- {_run_sentence(held[1], held[0])}" if held else f"- Run {run_id}: **no observation is held**.")
    unnamed = unnamed_runs_on_commit(root, manifest)
    if unnamed:
        lines += [
            "",
            "## Runs on the commit a report is about that the report does not name",
            "",
            "Derived, not chosen: a run the archive has an observation of (because another report names it),",
            "on exactly the commit this report is about, which this report's text does not mention. The report",
            "could not have said how it ended.",
            "",
        ]
        for entry, runs in unnamed:
            for run_id in runs:
                held = observations[run_id]
                lines.append(f"- **{entry['title']}** {_short(entry['object'])} about `{entry['describes']['commit'][:12]}`: {_run_sentence(held[1], held[0])}")
    settlements = [s for s in manifest.get("settlements") or [] if s.get("report") in by_object and s.get("by") in by_object]
    if settlements:
        lines += [
            "",
            "## Sentences of a report that a later archived object settles",
            "",
            "Recorded with `python3 scripts/evidence_archive.py settle`. Which sentence is paired with which",
            "object was a person's choice; the words are not. The first block is part of one line of the report,",
            "character for character. What follows it is read from the object named: a run observation's fields,",
            "one kept line of a job's log, or part of one line of another archived report about the same commit.",
            "The gate refuses a pairing whose words are not in the objects, a run that neither is named in the",
            "quoted words nor ran on the commit the report is about, and a report about another commit. The",
            "later object is evidence of what it observed, at its own date; it is not a statement about this tree.",
        ]
        previous = None
        for settlement in settlements:
            report = by_object[settlement["report"]]
            by = by_object[settlement["by"]]
            text = (root / report["object"]).read_text() if (root / report["object"]).is_file() else ""
            if (settlement["report"], settlement["quote"]) != previous:
                quoted_at = _quoted_line(text, str(settlement.get("quote")))
                lines += ["", f"**{report['title']}** {_short(report['object'])}, line {quoted_at}, said:", "", *_verbatim(str(settlement.get("quote"))), ""]
            previous = (settlement["report"], settlement["quote"])
            if settlement.get("kind") == SETTLED_BY_REPORT:
                other = (root / by["object"]).read_text() if (root / by["object"]).is_file() else ""
                lines += [
                    f"- The {by['title']} {_short(by['object'])}, about the same commit, line {_quoted_line(other, str(settlement.get('by_quote')))}, says:",
                    "",
                    *[f"  {row}" for row in _verbatim(str(settlement.get("by_quote")))],
                ]
            elif by["kind"] == RUN and (root / by["object"]).is_file():
                body = json.loads((root / by["object"]).read_text())
                if settlement.get("kind") == SETTLED_BY_LOG_LINE:
                    kept = _log_line(body, str(settlement.get("job")), int(settlement.get("log_line") or 0))
                    lines += [
                        (
                            f"- Run {body['run']['id']} on `{str(body['run']['head_sha'])[:12]}`, job `{settlement.get('job')}`, log line {settlement.get('log_line')} "
                            f"(observation {_short(by['object'])}, taken {body['retrieved_utc']}):"
                        ),
                        "",
                        *[f"  {row}" for row in _verbatim(str(kept))],
                    ]
                else:
                    lines.append(f"- {_run_sentence(body, by)}")
    return lines


def render(root: Path, manifest: dict[str, Any]) -> str:
    observations = _observations(root, manifest)
    reports = [e for e in manifest["objects"] if e["kind"] == REPORT]
    lines = [
        "# Evidence archive",
        "",
        "Generated by `scripts/evidence_archive.py` from `docs/archive/MANIFEST.json` and the objects it",
        "lists; nothing here is typed, and `make check-evidence-archive` (in `make validate`) fails if this",
        "page is not that rendering (`docs/DECISIONS.md` D151, D159).",
        "",
        "**None of these files describes the tree it sits in.** Each report was written outside the",
        "repository about the one commit named beside it, and is kept byte for byte under the SHA-256 of",
        "its bytes. It is evidence of what was reported at that commit. Where a report says a run had not",
        "finished, the run table below gives how it ended; the report itself is not edited. Three sections",
        "after the run table say, from archived objects only, what later evidence shows of a report's own",
        "status lines. For what is true now, read `docs/HANDOFF.md`.",
        "",
        "## Reports",
        "",
        "| Wave | Role | About branch | About commit | Object | Bytes | Archived at commit |",
        "|---|---|---|---|---|---|---|",
    ]
    for entry in reports:
        lines.append(
            f"| {entry['wave']} | {entry['role'].replace('-', ' ')} | `{entry['describes']['branch']}` | `{entry['describes']['commit']}` "
            f"| {_short(entry['object'])} | {entry['bytes']} | `{entry['archived']['at_commit'][:12]}` |"
        )
    lines += [
        "",
        "## Waves: what is held of each, and whether its record is complete",
        "",
        "Derived, not chosen. A wave is closed when both reports are held, they are about one commit, every",
        "run they name has an observation, and a finished run on that commit is among the observations.",
        "Closed says the record is complete; how the run ended is in its own column.",
        "",
        "| Wave | About commit | Reports held | Runs named / observed | Observed runs on that commit | Record |",
        "|---|---|---|---|---|---|",
    ]
    for closure in wave_closure(root, manifest):
        lines.append(
            f"| {closure['wave']} | {', '.join(f'`{c[:12]}`' for c in closure['commits'])} | {', '.join(r.replace('-', ' ') for r in closure['roles'])} "
            f"| {closure['runs_named']} / {closure['runs_named'] - len(closure['runs_lacking'])} | {_runs_phrase(closure['runs_on_commit'])} | {closure['state']} |"
        )
    lines += ["", NOT_A_GREEN_HISTORY, *RED_ON_BRANCH_NOTE, ""]
    for closure in wave_closure(root, manifest):
        red = closure["red_runs_on_branch"]
        runs = ", ".join(f"{r['id']} on `{r['head_sha'][:12]}` (`{r['conclusion']}`)" for r in red)
        lines.append(f"- wave {closure['wave']}: {len(red)} such run(s) observed: {runs}." if red else f"- wave {closure['wave']}: no such run is observed.")
    named_by: dict[str, list[str]] = {}
    lines += ["", "## What each report is, and the runs it names", ""]
    for entry in reports:
        path = root / entry["object"]
        named = _run_ids(path.read_text()) if path.is_file() else []
        for run_id in named:
            named_by.setdefault(run_id, []).append(entry["sha256"][:12])
        missing = [run_id for run_id in named if run_id not in observations]
        lines.append(
            f"- **{entry['title']}**, {_short(entry['object'])}: SHA-256 `{entry['sha256']}`, source file name `{entry['source']['file_name']}`, "
            f"written {entry['source']['written']}. It names {len(named)} workflow run(s); {len(named) - len(missing)} have an observation below"
            + (f"; **none is held for {', '.join(missing)}**." if missing else ".")
        )
    cited = [e for e in manifest["objects"] if e["kind"] == CITED]
    if cited:
        by_object = {e["object"]: e for e in reports}
        lines += [
            "",
            "## Files a report cites, as found on the machine that wrote it",
            "",
            "Each was copied byte for byte from the work directory of the report's author, under the name the",
            "report gives it, when it was archived: after the report was written. The object is what the file held",
            "then. That the author read these bytes is not shown; that the report has the words in the second",
            "column on one line is held by the gate.",
            "",
            "| Cited by | As (the report's words) | Line | File name | Object | Bytes | Archived (UTC) |",
            "|---|---|---|---|---|---|---|",
        ]
        for entry in sorted(cited, key=lambda e: (str(e.get("cited_by")), str(e.get("cited_as")), e["source"]["file_name"], e["sha256"])):
            for report_key, words, file_name in _citation_rows(entry):
                report = by_object.get(report_key)
                report_names = report["title"] + " " + _short(report["object"]) if report else "**no such report**"
                text = (root / report["object"]).read_text() if report and (root / report["object"]).is_file() else ""
                lines.append(
                    f"| {report_names} | `{words}` | {_quoted_line(text, words)} "
                    f"| `{file_name}` | {_short(entry['object'])} | {entry['bytes']} | {entry['archived']['utc']} |"
                )
    _, hosted = hosted_log_errors(root, manifest)
    if hosted:
        lines += [
            "",
            "A cited file named `hosted-<run>-<job>.log` is held to the archive's own observation of that run (rule 12):",
            "",
            *[
                f"- {_short(h['object'])} is the whole log of job `{h['job']}` of run {h['run']}: its SHA-256 is the one the API served "
                f"{h['served_utc']} (`{h['log_sha256']}`), and the {h['kept_lines']} line(s) kept below are at their numbers in it."
                for h in hosted
            ],
        ]
    _, validation_artifacts = hosted_validation_log_errors(root, manifest)
    if validation_artifacts:
        lines += [
            "",
            "## Hosted validation-log artifacts",
            "",
            "The object is the artifact zip exactly as GitHub served it, named by the zip's own SHA-256.",
            "The gate opens it only in memory: it must hold exactly one canonical `validation-log-v2`",
            "`validate.log`, whose head, clean-worktree bit, command and exit status agree with the run",
            "and validate-step metadata recorded when the artifact was fetched (rule 15). The conclusion",
            "below is the workflow run's, not a validation verdict typed here.",
            "",
            "| Run | Head | Artifact | validate.log rc | Run conclusion | Zip object | Retrieved (UTC) |",
            "|---|---|---|---|---|---|---|",
        ]
        for artifact in validation_artifacts:
            lines.append(
                f"| {artifact['run']} | `{artifact['head'][:12]}` | `{artifact['artifact']}` | {artifact['rc']} | {artifact['conclusion']} "
                f"| {_short(artifact['object'])} | {artifact['retrieved_utc']} |"
            )
    cascade_rejections = manifest.get(CASCADE_REJECTIONS) or []
    if cascade_rejections:
        lines += [
            "",
            "## Validation-log artifacts rejected by the cascade",
            "",
            "These served artifacts failed rule 15 when the cascade read them. The zip is not archived",
            "as a validation-log artifact and the row is not validation evidence: it is negative evidence",
            "that GitHub's artifact could not carry the canonical log it promised. The artifact id, name",
            "and digest are held to the archived run observation; the first failure is the cascade's.",
            "",
            "| Run | Head | Artifact | First failure | Recorded at commit | Recorded (UTC) |",
            "|---|---|---|---|---|---|",
        ]
        for row in sorted(cascade_rejections, key=lambda item: int((item.get("run") or {}).get("id") or 0)):
            run = row.get("run") or {}
            artifact = row.get("artifact") or {}
            recorded = row.get("recorded") or {}
            lines.append(
                f"| {run.get('id')} | `{str(run.get('head_sha'))[:12]}` | `{artifact.get('name')}` (`{artifact.get('digest')}`) "
                f"| {row.get('first_failure')} | `{str(recorded.get('at_commit'))[:12]}` | {recorded.get('utc')} |"
            )
    not_held = manifest.get("not_held") or []
    if not_held:
        by_report = {e["object"]: e for e in reports}
        lines += [
            "",
            "## Cited and not held",
            "",
            "What a report names and this archive does not have, in the report's words, with one of a fixed",
            "list of reasons (rule 13). A statement of absence, dated by its commit; it shows nothing of what",
            "the file held. The claims that rested on these files rest on the report alone.",
            "",
            "| Cited by | As (the report's words) | Line | Why it is not held | Recorded at commit | Recorded (UTC) |",
            "|---|---|---|---|---|---|",
        ]
        for declaration in sorted(not_held, key=_not_held_key):
            report = by_report.get(str(declaration.get("cited_by")))
            text = (root / report["object"]).read_text() if report and (root / report["object"]).is_file() else ""
            recorded = declaration.get("recorded") or {}
            lines.append(
                f"| {report['title'] + ' ' + _short(report['object']) if report else '**no such report**'} | `{declaration.get('cited_as')}` | {_quoted_line(text, str(declaration.get('cited_as')))} "
                f"| {NOT_HELD_REASONS.get(str(declaration.get('reason')), '**no such reason**')} | `{str(recorded.get('at_commit'))[:12]}` | {recorded.get('utc')} |"
            )
    completion_observations = [(run_id, obs_entry, body) for run_id, (obs_entry, body) in sorted(observations.items()) if obs_entry.get("closes_wave") is not None]
    if completion_observations:
        lines += [
            "",
            "## Wave-completion observations",
            "",
            "These observations answer the wave-closure question only. The reports they are filed against were",
            "written before the run finished and do not name it; `closure_for` is therefore not report backing,",
            "and the run table below still leaves the report digest out of its Named-by column. The gate holds",
            "each row to exactly the commit and branch one report of each role describes (rule 4).",
            "",
            "| Wave | Run | Commit | Branch | Conclusion | Closure reports | Observation |",
            "|---|---|---|---|---|---|---|",
        ]
        for run_id, obs_entry, body in completion_observations:
            run = body["run"]
            lines.append(
                f"| {obs_entry['closes_wave']} | {run_id} | `{str(run['head_sha'])[:12]}` | `{run['head_branch']}` | {run['status']} / {run['conclusion']} "
                f"| {', '.join(_short(rel) for rel in obs_entry.get('closure_for') or [])} | {_short(obs_entry['object'])} |"
            )
    lines += [
        "",
        "## Runs, as GitHub reported them once finished",
        "",
        "One object per run: the run, its jobs and steps, and its artifacts' names and digests, as the API",
        "answered at the time shown. A run a report calls unfinished or does not conclude on is concluded here.",
        "",
        "| Run | Branch | Commit | Conclusion | Failed steps | Observation | Observed (UTC) | Named by |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for run_id, (obs_entry, body) in sorted(observations.items()):
        run = body["run"]
        lines.append(
            f"| {run_id} | `{run['head_branch']}` | `{str(run['head_sha'])[:12]}` | {run['status']} / {run['conclusion']} | {_failed(body)} "
            f"| {_short(obs_entry['object'])} | {body['retrieved_utc']} | {', '.join(f'`{d}`' for d in named_by.get(run_id, []))} |"
        )
    lines += _render_later_evidence(root, manifest)
    excerpts = [(run_id, body, block) for run_id, (_, body) in sorted(observations.items()) for block in body.get("log_excerpts") or []]
    if excerpts:
        lines += ["", "## Log lines kept", ""]
        for run_id, body, block in excerpts:
            lines += [
                f"Run {run_id} on `{str(body['run']['head_sha'])[:12]}`, job `{block['job']}`: the {len(block['matched'])} line(s) matching",
                f"`{block['pattern']}` of a log of {block['log_lines']} lines and {block['log_bytes']} bytes (SHA-256 `{block['log_sha256']}`,",
                f"as served {body['retrieved_utc']}).",
                "",
                "```",
                *[f"{match['line']}: {match['text']}" for match in block["matched"]],
                "```",
                "",
            ]
        lines.pop()
    artifacts = [(run_id, body, a) for run_id, (_, body) in sorted(observations.items()) for a in body.get("artifacts") or []]
    if artifacts:
        lines += [
            "",
            "## Artifacts the observed runs uploaded",
            "",
            "Names and digests as GitHub listed them. The files are not copied here: a run's reports, when",
            "committed, are under `docs/observations/ci-runs/` and held by `make check-ci-observations`.",
            "",
            "| Run | Artifact | Bytes | Digest | Expires |",
            "|---|---|---|---|---|",
        ]
        for run_id, _, artifact in artifacts:
            lines.append(f"| {run_id} | `{artifact['name']}` | {artifact['size_in_bytes']} | `{artifact['digest']}` | {artifact['expires_at']} |")
    return "\n".join(lines) + "\n"


# --- check -----------------------------------------------------------------------------------


def object_name_errors(root: Path) -> list[str]:
    """Rule 1's first half, usable alone: a file under the objects directory is named by its digest."""
    directory = root / OBJECTS
    errors = []
    for path in sorted(directory.iterdir()) if directory.is_dir() else []:
        rel = path.relative_to(root).as_posix()
        if not path.is_file():
            errors.append(f"{rel} is not a file")
        elif path.name.split(".", 1)[0] != sha256(path.read_bytes()):
            errors.append(f"{rel} is not named by the SHA-256 of its bytes: an archived object is never edited; archive the new bytes as a new object")
    return errors


def is_object(root: Path, rel: str) -> bool:
    """True if `rel` is a file under the objects directory named by the digest of its own bytes."""
    path = root / rel
    return rel.startswith(OBJECTS + "/") and path.is_file() and path.name.split(".", 1)[0] == sha256(path.read_bytes())


def _tracked(root: Path) -> list[str]:
    listed = _git(root, "ls-files", "-z")
    if listed.returncode == 0 and history_available(root) is None:
        return [p for p in listed.stdout.decode().split("\0") if p]
    return [p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and ".git" not in p.parts]


def citation_errors(root: Path) -> list[str]:
    """Rule 6."""
    errors = []
    for rel in sorted(_tracked(root)):
        path = root / rel
        if rel.startswith(ARCHIVE + "/") or path.suffix not in _TEXT_SUFFIXES or not path.is_file():
            continue
        for name in sorted(set(_CITATION.findall(path.read_text(errors="replace")))):
            if _HEX64.match(name) and not (root / OBJECTS / name).is_file():
                errors.append(f"{rel} cites {OBJECTS}/{name}, which is not in the archive")
    return errors


def check(root: Path) -> tuple[list[str], list[str]]:
    """(findings, lines to print)."""
    notes: list[str] = []
    manifest_path = root / MANIFEST
    if not manifest_path.is_file():
        return [f"{MANIFEST} is missing"], notes
    manifest = load_manifest(root)
    findings = object_name_errors(root)
    if manifest.get("schema") != SCHEMA:
        findings.append(f"{MANIFEST} has schema {manifest.get('schema')!r}, not {SCHEMA!r}")
    entries: list[dict[str, Any]] = manifest.get("objects") or []

    # 1. objects and manifest are the same set, with the digests and sizes recorded.
    listed = {e["object"] for e in entries}
    present = {p.relative_to(root).as_posix() for p in (root / OBJECTS).iterdir()} if (root / OBJECTS).is_dir() else set()
    findings += [f"{rel} is in {OBJECTS}/ and not in the manifest: nothing says what it is" for rel in sorted(present - listed)]
    findings += [f"{rel} is in the manifest and not in {OBJECTS}/" for rel in sorted(listed - present)]
    if len(listed) != len(entries):
        findings.append("the manifest lists an object twice")
    stray = sorted(
        p.relative_to(root).as_posix()
        for p in (root / ARCHIVE).rglob("*")
        if p.is_file() and p.relative_to(root).as_posix() not in {MANIFEST, INDEX} and not p.relative_to(root).as_posix().startswith(OBJECTS + "/")
    )
    findings += [f"{rel} is in {ARCHIVE}/ and is neither the manifest, the index nor an object" for rel in stray]
    for entry in entries:
        path = root / entry["object"]
        if not path.is_file():
            continue
        data = path.read_bytes()
        if entry.get("sha256") != sha256(data) or entry.get("bytes") != len(data) or not entry["object"].startswith(f"{OBJECTS}/{entry.get('sha256')}"):
            findings.append(f"{entry['object']}: the manifest's digest, size or path is not the file's")
        if entry.get("kind") not in (REPORT, RUN, CITED, HOSTED_VALIDATION_LOG):
            findings.append(f"{entry['object']}: kind {entry.get('kind')!r} is not one this archive holds")

    why_not = history_available(root)
    head = None if why_not else _git(root, "rev-parse", "HEAD").stdout.decode().strip()
    if why_not:
        notes.append(f"commits NOT checked against history: {why_not}")
    ci_runs = _ci_runs(root)
    observations = _observations(root, manifest)
    reports = [e for e in entries if e.get("kind") == REPORT and (root / e["object"]).is_file()]

    # 2. a report is about a commit this history has.
    for entry in reports:
        rel = entry["object"]
        text = (root / rel).read_text()
        commit = str(entry.get("describes", {}).get("commit"))
        at = str(entry.get("archived", {}).get("at_commit"))
        if entry.get("role") not in ROLES:
            findings.append(f"{rel}: role {entry.get('role')!r} is not one of {', '.join(ROLES)}")
        if not _FULL_COMMIT.fullmatch(commit) or not _FULL_COMMIT.fullmatch(at):
            findings.append(f"{rel}: the manifest does not give the commit it is about and the commit it was archived at as full ids")
            continue
        if commit[:7] not in text:
            findings.append(f"{rel}: the manifest says it is about {commit[:12]}, and its text does not name that commit")
        if head is not None:
            for name, value in (("the commit it is about", commit), ("the commit it was archived at", at)):
                if not _is_commit(root, value):
                    findings.append(f"{rel}: {name}, {value[:12]}, is not in this clone")
                elif not _is_ancestor(root, value, head):
                    findings.append(f"{rel}: HEAD does not descend from {name}, {value[:12]}")
            if _is_commit(root, commit) and _is_commit(root, at) and not _is_ancestor(root, commit, at):
                findings.append(f"{rel}: archived at {at[:12]}, which does not descend from the commit it is about, {commit[:12]}")
        # 3. every run it names has a committed observation.
        named = _run_ids(text)
        unbacked = [run_id for run_id in named if run_id not in observations]
        if unbacked:
            findings.append(
                f"{rel} names run(s) {', '.join(unbacked)} and the archive holds no observation of them: "
                f"`python3 scripts/evidence_archive.py observe-run <id>`"
            )
        notes.append(f"{entry.get('title')} ({rel.rsplit('/', 1)[-1][:12]}) about {commit[:12]}: {len(named)} run(s) named, {len(named) - len(unbacked)} with an observation in the archive")

    # 4. a run observation is of a finished run on a commit this history has, filed under a report that names it.
    report_runs = {e["object"]: set(_run_ids((root / e["object"]).read_text())) for e in reports}
    seen: set[str] = set()
    absent: list[str] = []
    for entry in entries:
        if entry.get("kind") != RUN or not (root / entry["object"]).is_file():
            continue
        rel = entry["object"]
        body = json.loads((root / rel).read_text())
        run = body.get("run", {})
        run_id = str(run.get("id"))
        if body.get("schema") != RUN_SCHEMA or body.get("repository") != REPO:
            findings.append(f"{rel}: not a {RUN_SCHEMA} record of {REPO}")
        if run_id in seen:
            findings.append(f"{rel}: a second observation of run {run_id}")
        seen.add(run_id)
        if run.get("status") != "completed" or not run.get("conclusion"):
            findings.append(f"{rel}: run {run_id} was {run.get('status')} when observed; an observation of an unfinished run is not archived")
        if not _FULL_COMMIT.fullmatch(str(run.get("head_sha"))):
            findings.append(f"{rel}: run {run_id} names no full commit")
        elif head is not None and not _is_commit(root, str(run["head_sha"])):
            # Not a finding: a run on the head of a branch that was never merged is on a commit
            # a clone of one branch does not have, and the owner may delete such a branch.
            absent.append(run_id)
        if entry.get("source", {}).get("retrieved_utc") != body.get("retrieved_utc"):
            findings.append(f"{rel}: the manifest's retrieval time is not the observation's")
        backs = entry.get("backs") or []
        has_closure_filing = entry.get("closes_wave") is not None or entry.get("closure_for") is not None
        if backs and any(run_id not in report_runs.get(report, set()) for report in backs):
            findings.append(f"{rel}: run {run_id} is not named by the report(s) the manifest files it under")
        if not backs and not has_closure_filing:
            findings.append(f"{rel}: run {run_id} is not named by the report(s) the manifest files it under")
        if has_closure_filing:
            for error in closure_filing_errors(manifest, entry, body):
                findings.append(f"{rel}: wave-completion filing is invalid: {error}")
        listed_run = ci_runs.get(run_id)
        if listed_run is not None and (listed_run["head_sha"] != run.get("head_sha") or listed_run["conclusion"] != run.get("conclusion")):
            findings.append(
                f"{rel}: run {run_id} is {run.get('conclusion')} on {str(run.get('head_sha'))[:12]} here and "
                f"{listed_run['conclusion']} on {str(listed_run['head_sha'])[:12]} in {CI_RUNS}"
            )
        for block in body.get("log_excerpts") or []:
            if not _HEX64.fullmatch(str(block.get("log_sha256"))) or any(not re.search(block["pattern"], m["text"]) for m in block.get("matched") or []):
                findings.append(f"{rel}: a kept log line does not match the pattern it was kept for, or the log has no digest")

    if absent:
        notes.append(f"run(s) {', '.join(sorted(absent))} ran on commits this clone does not have (branches not fetched, or not merged and since deleted)")

    # 5. the index is the rendering.
    index = root / INDEX
    if not index.is_file() or index.read_text() != render(root, manifest):
        findings.append(f"{INDEX} is not the rendering of the manifest and the objects: `python3 scripts/evidence_archive.py --render`")
    # 6. citations resolve.
    findings += citation_errors(root)
    # 7, 8. a settlement quotes, and its evidence is about the same thing.
    findings += settlement_errors(root, manifest)
    # 9. the handoff's block is what the archive and the history support.
    status_findings, status_notes = status_errors(root, manifest)
    findings += status_findings
    notes += status_notes
    # 10. a cited file is named by the report it is filed under.
    findings += cited_errors(root, manifest, head=head)
    # 12. a copy of a hosted log is the log GitHub served.
    hosted_findings, hosted = hosted_log_errors(root, manifest)
    findings += hosted_findings
    # 14. a local validation/orchestrator log names what produced it.
    validation_findings, legacy_validation_logs = validation_log_provenance_errors(root, manifest)
    findings += validation_findings
    # 15. a hosted validation-log artifact is the zip GitHub served, with its v2 provenance.
    validation_artifact_findings, validation_artifacts = hosted_validation_log_errors(root, manifest)
    findings += validation_artifact_findings
    # A structural refusal of a served validation-log artifact is negative cascade evidence;
    # it can never masquerade as either an accepted artifact or an unrelated run.
    findings += validation_log_cascade_rejection_errors(root, manifest, head=head)
    # 13. what is cited and not held is said in fixed words.
    findings += not_held_errors(root, manifest, head=head)
    # 11. the tree of an integration holds the closed record of every wave before it.
    lag_findings, lag_notes = lag_errors(root, manifest)
    findings += lag_findings
    notes += lag_notes
    for wave, role in waves_without_a_role(manifest):
        notes.append(f"wave {wave} has no {role.replace('-', ' ')} in the archive")
    for closure in wave_closure(root, manifest):
        notes.append(f"wave {closure['wave']}: record {closure['state']}; runs on its commit: {_runs_phrase(closure['runs_on_commit'])}")
    notes.append(
        f"{len(unfinished_lines(root, manifest))} report line(s) call a run unfinished; "
        f"{sum(len(runs) for _, runs in unnamed_runs_on_commit(root, manifest))} observed run(s) on a report's commit are not named by it; "
        f"{len(manifest.get('settlements') or [])} settlement(s)"
    )
    cited = sum(1 for e in entries if e.get("kind") == CITED)
    notes.append(
        f"{len(entries)} object(s): {len(reports)} report(s), {len(observations)} run observation(s)"
        + (f", {cited} cited file(s)" if cited else "")
        + (f", {len(validation_artifacts)} hosted validation-log artifact(s)" if validation_artifacts else "")
    )
    if hosted or manifest.get("not_held"):
        notes.append(f"{len(hosted)} cited file(s) are whole hosted logs with the digest GitHub served; {len(manifest.get('not_held') or [])} citation(s) declared not held")
    if legacy_validation_logs:
        notes.append(f"{legacy_validation_logs} validation/orchestrator log(s) are legacy evidence without the v2 envelope; exempt by digest, not upgraded")
    return findings, notes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    parser.add_argument("--check", action="store_true", help="offline: hold the archive to its digests, its commits and the run record")
    parser.add_argument("--render", action="store_true", help="offline: rewrite the index from the manifest and the objects")
    commands = parser.add_subparsers(dest="command")
    add = commands.add_parser("add", help="offline: archive one report byte for byte")
    add.add_argument("--file", type=Path, required=True)
    add.add_argument("--role", required=True, choices=ROLES)
    add.add_argument("--wave", type=int, required=True)
    add.add_argument("--describes-branch", required=True)
    add.add_argument("--describes-commit", required=True)
    add.add_argument("--title")
    cite = commands.add_parser("add-cited", help="offline: archive one file a report cites, byte for byte, filed under that report")
    cite.add_argument("--file", type=Path, required=True)
    cite.add_argument("--cited-by", required=True, help="the report: object path or digest prefix")
    cite.add_argument("--cited-as", help="the report's words for the file, part of one line of it; default: the file's name")
    observe = commands.add_parser("observe-run", help="NETWORK, read-only: archive what GitHub says of one finished run")
    observe.add_argument("run_id", type=int)
    observe.add_argument("--log-lines", help="regex; keep the matching lines of each failed job's log (needs GITHUB_TOKEN)")
    observe.add_argument("--for", dest="for_object", help="file it under this report only (object path or digest prefix)")
    observe_vlog = commands.add_parser("observe-validation-log", help="NETWORK, read-only: archive the validation-log artifact zip of one finished run")
    observe_vlog.add_argument("run_id", type=int)
    cascade_vlogs = commands.add_parser(
        "cascade-validation-logs",
        help="NETWORK, read-only: archive every validation-log artifact listed by archived run observations; repeatable",
    )
    cascade_vlogs.add_argument("--run", dest="run_ids", type=int, action="append", default=[], help="also cascade this explicit run id (repeatable), even before its run observation is archived")
    cascade_vlogs.add_argument("--dry-run", action="store_true", help="print the work items and write nothing")
    wave = commands.add_parser("archive-wave", help="NETWORK, read-only: archive a wave's reports and observe every run the archive names and lacks; repeatable")
    wave.add_argument("--wave", type=int, required=True)
    wave.add_argument("--describes-branch", required=True)
    wave.add_argument("--describes-commit", required=True)
    wave.add_argument("--integration", type=Path, help="the integration report, as written")
    wave.add_argument("--verifier", type=Path, help="the independent verifier's report, as written")
    wave.add_argument("--log-lines", help="regex; keep the matching lines of each failed job's log of the runs observed now (needs GITHUB_TOKEN)")
    settled = commands.add_parser("settle", help="offline: record that an archived object settles words of an archived report")
    settled.add_argument("--report", required=True, help="the report: object path or digest prefix")
    settled.add_argument("--quote", required=True, help="part of one line of the report, character for character")
    settled.add_argument("--by", required=True, help="the evidence: object path, digest prefix, or a run id")
    settled.add_argument("--log-line", type=int, help="with a run: the number of one kept log line")
    settled.add_argument("--job", help="with --log-line: the job whose log it is, if more than one kept that line number")
    settled.add_argument("--by-quote", help="with a report: part of one line of it, character for character")
    declare = commands.add_parser("declare-not-held", help="offline: record that a file or directory a report cites is not in the archive, with a reason from a fixed list")
    declare.add_argument("--cited-by", required=True, help="the report: object path or digest prefix")
    declare.add_argument("--cited-as", required=True, help="the report's words for it, part of one line of it")
    declare.add_argument("--reason", required=True, choices=sorted(NOT_HELD_REASONS))
    citations = commands.add_parser("citations", help="offline: the scratch files a wave's reports name, and whether each is held, declared not held, or neither (exit 1)")
    citations.add_argument("--wave", type=int, help="default: the newest wave in the archive")
    commands.add_parser("pending", help="offline: runs named without an observation, waves with one role only")
    close = commands.add_parser("close-wave", help="NETWORK, read-only: archive-wave with the files, branch and commit derived, then the handoff block; exits 1 while the wave is open")
    close.add_argument("--wave", type=int, required=True)
    close.add_argument("--reports-dir", type=Path, help=f"holds {PROJECT}-integration.md and {PROJECT}-verifier.md")
    close.add_argument("--integration", type=Path, help="the integration report, if not in --reports-dir under that name")
    close.add_argument("--verifier", type=Path, help="the independent verifier's report, likewise")
    close.add_argument("--describes-branch", help="default: hillclimb/w<wave>-integrated-" + PROJECT)
    close.add_argument("--describes-commit", help="default: the one full commit id every report names and HEAD descends from")
    close.add_argument("--log-lines", help="regex for failed jobs' logs; default: the pattern kept for every wave so far, when GITHUB_TOKEN is set")
    status = commands.add_parser("status", help="offline: print where the archive stands; --write rewrites the block in docs/HANDOFF.md")
    status.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()

    if args.command == "archive-wave":
        files = [(path, role) for path, role in ((args.integration, ROLES[0]), (args.verifier, ROLES[1])) if path is not None]
        if not files:
            raise SystemExit("evidence-archive: archive-wave takes --integration, --verifier or both")
        done, missing = archive_wave(root, wave=args.wave, branch=args.describes_branch, commit=args.describes_commit, files=files, log_lines=args.log_lines)
        for line in done:
            print(f"evidence-archive: {line}")
        for line in missing:
            print(f"evidence-archive: NOT ARCHIVED: {line}", file=sys.stderr)
        if missing:
            print(f"evidence-archive: {len(missing)} run(s) still lack an observation; run the same command again once they have finished.", file=sys.stderr)
            return 1
        print("evidence-archive: every run the archived reports name has an observation; commit docs/archive/ and run `make check-evidence-archive`.")
        return 0
    if args.command == "close-wave":
        integration = args.integration or (args.reports_dir / f"{PROJECT}-integration.md" if args.reports_dir else None)
        verifier = args.verifier or (args.reports_dir / f"{PROJECT}-verifier.md" if args.reports_dir else None)
        if integration is None or verifier is None:
            raise SystemExit("evidence-archive: close-wave takes both reports: --reports-dir, or --integration and --verifier")
        log_lines = args.log_lines or (DEFAULT_LOG_LINES if os.environ.get("GITHUB_TOKEN") else None)
        done, still_open = close_wave(
            root,
            wave=args.wave,
            files=[(integration, ROLES[0]), (verifier, ROLES[1])],
            branch=args.describes_branch,
            commit=args.describes_commit,
            log_lines=log_lines,
            completion_runs=list_runs_on_commit,
        )
        for line in done:
            print(f"evidence-archive: {line}")
        if still_open:
            for line in still_open:
                print(f"evidence-archive: OPEN: {line}", file=sys.stderr)
            print(f"evidence-archive: wave {args.wave} is not closed; run the same command again once that is so.", file=sys.stderr)
            return 1
        print(f"evidence-archive: wave {args.wave} is closed. `settle` pairs any sentence of a report that later evidence answers; then commit docs/archive/ and {HANDOFF}.")
        return 0
    if args.command == "status":
        if args.write:
            print(write_status(root))
            return 0
        want, word = status_block(root, load_manifest(root))
        print(want if want is not None else f"evidence-archive: nothing can be said here: {word}")
        return 0
    if args.command == "settle":
        if args.log_line is not None and args.by_quote is not None:
            raise SystemExit("evidence-archive: --log-line is for a run observation and --by-quote for a report; give one")
        settlement = settle(root, report=args.report, quote=args.quote, by=args.by, log_line=args.log_line, job=args.job, by_quote=args.by_quote)
        print(f"evidence-archive: recorded ({settlement['kind']}) on {settlement['report'].rsplit('/', 1)[-1][:12]} by {settlement['by'].rsplit('/', 1)[-1][:12]}")
        return 0
    if args.command == "pending":
        lines = pending(root)
        for line in lines:
            print(f"evidence-archive: {line}")
        if not lines:
            print("evidence-archive: nothing pending: every named run has an observation and every archived wave has both reports.")
        return 1 if any(line.startswith("run ") for line in lines) else 0

    if args.command == "add-cited":
        rel = add_cited(root, args.file, cited_by=args.cited_by, cited_as=args.cited_as)
        print(f"evidence-archive: archived {args.file.name} as {rel}")
        return 0
    if args.command == "add":
        rel = add_report(root, args.file, role=args.role, wave=args.wave, branch=args.describes_branch, commit=args.describes_commit, title=args.title)
        print(f"evidence-archive: archived {args.file.name} as {rel}")
        return 0
    if args.command == "declare-not-held":
        declaration = declare_not_held(root, cited_by=args.cited_by, cited_as=args.cited_as, reason=args.reason)
        print(f"evidence-archive: recorded that `{declaration['cited_as']}` is not held: {NOT_HELD_REASONS[declaration['reason']]}")
        return 0
    if args.command == "citations":
        coverage = citation_coverage(root, load_manifest(root), args.wave)
        for c in coverage:
            if c["objects"]:
                detail = f" ({len(c['objects'])} object(s))"
            elif c.get("artifact_objects"):
                detail = f" (artifact member in {len(c['artifact_objects'])} hosted validation-log artifact(s))"
            else:
                detail = f": {NOT_HELD_REASONS.get(str(c['reason']), c['reason'])}" if c["reason"] else ""
            print(f"evidence-archive: wave {c['wave']} {c['role'].replace('-', ' ')} names `{c['cited_as']}`: {c['state']}{detail}")
        neither = [c for c in coverage if c["state"] == "neither"]
        print(f"evidence-archive: {len(coverage)} scratch citation(s) read from spelling; {len(neither)} neither held nor declared not held.")
        return 1 if neither else 0
    if args.command == "observe-run":
        rel = observe_run(root, args.run_id, log_lines=args.log_lines, for_object=args.for_object)
        print(f"evidence-archive: run {args.run_id} observed and archived as {rel}")
        return 0
    if args.command == "observe-validation-log":
        rel = observe_validation_log_artifact(root, args.run_id)
        print(f"evidence-archive: validation-log artifact of run {args.run_id} observed and archived as {rel}")
        return 0
    if args.command == "cascade-validation-logs":
        result = cascade_validation_logs(root, run_ids=args.run_ids, dry_run=args.dry_run)
        for row in result["targets"]:
            artifact = row.get("listed_artifact") or {}
            detail = f" artifact {artifact.get('id')} `{artifact.get('name')}`" if artifact else ""
            print(f"evidence-archive: cascade work item: run {row['run']} ({row['state']}){detail}")
        for row in result["archived"]:
            print(f"evidence-archive: validation-log artifact of run {row['run']} observed and archived as {row['object']}")
        for row in result["rejected"]:
            print(f"evidence-archive: validation-log artifact of run {row['run']} REJECTED as not validation evidence: {row['first_failure']}")
        for row in result["failed"]:
            print(f"evidence-archive: cascade REFUSED run {row['run']}: {row['refusal']}", file=sys.stderr)
        if args.dry_run:
            print(f"evidence-archive: dry run; {len(result['targets'])} validation-log artifact(s) would be observed, nothing written")
            return 1 if result["targets"] else 0
        if result["remaining"] or result["failed"]:
            print(f"evidence-archive: cascade incomplete: {len(result['remaining'])} listed artifact(s) still not archived, {len(result['failed'])} refusal(s)", file=sys.stderr)
            return 1
        print("evidence-archive: validation-log cascade complete for every artifact the archived run observations list")
        return 0
    if args.render:
        (root / INDEX).write_text(render(root, load_manifest(root)))
        print(f"evidence-archive: wrote {INDEX}")
        return 0
    if args.check:
        findings, notes = check(root)
        for note in notes:
            print(f"check-evidence-archive: {note}")
        if findings:
            for finding in findings:
                print(f"check-evidence-archive: {finding}", file=sys.stderr)
            print(f"check-evidence-archive: REFUSING, {len(findings)} finding(s).", file=sys.stderr)
            return 1
        print(f"check-evidence-archive: every object under {OBJECTS}/ is its digest, is about a commit of this history, and has its runs on record; every settlement quotes its objects.")
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
