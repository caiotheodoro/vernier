"""Machine-generated integration composition blocks and decision-number mapping control.

The wave-19 integration report's accepted-checkpoint list was written by hand. It put the
waiver-clone lane after the adversarial-audit lane although the merge commits put it before,
and because that lane deliberately carried no decision entry every later ``(D…)`` annotation
was off by one. The integration entry D271 itself carried the correct final mapping. This
module removes the need to transcribe either fact:

* merge order is read from the integration branch's merge commits;
* worker decision numbers are read from each final entry's ``Written on`` provenance in
  ``docs/DECISIONS.md``;
* a lane with no matching final entry is printed as exactly that, never silently renumbered;
* an accepted-checkpoints section of a report is refused when its order, annotations, or a
  universal ``every lane appended`` sentence contradicts that machine-derived mapping.

The merge evidence proves merge order, not acceptance after a later revert. The control is
therefore for integrations whose first-parent worker merges are the accepted checkpoints (as
D271 states for wave 19). A merged-then-reverted lane needs an explicit integration decision
outside this derivation rather than a silent relabelling as accepted.

The committed wave-19 block under ``docs/observations/integration-composition/`` is a
correction artifact for a report that lives outside this repository. Generating it again is
byte-deterministic. The artifact does not rewrite the outside report and does not decide that
a missing entry was right or wrong; it records the final-log state precisely.

Integration use is explicit rather than hard-coded to wave 19::

    python3 scripts/integration_composition_report.py \
      --base BASE --head HEAD --wave NN --integration-entry Dnnn --emit-block
    python3 scripts/integration_composition_report.py \
      --base BASE --head HEAD --wave NN --integration-entry Dnnn --lint-report REPORT.md
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_DECISIONS = Path("docs/DECISIONS.md")
WAVE19_BASE = "aabe389e4964d91ab38764eb3cf306085f792b4f"
WAVE19_HEAD = "7f300c3aa5ced6d8d917c6a1b2703bdc34909585"
WAVE19_INTEGRATION_ENTRY = "D271"
WAVE19_ARTIFACT = Path("docs/observations/integration-composition/w19.md")

# The off-by-one defect this control exists to refuse, reduced to the accepted-checkpoint
# lines and the universal claim. This is report text carried as a labelled negative, not a
# rewritten or hidden version of the outside report.
WAVE19_WRONG_MAPPING_EXCERPT = """## Accepted checkpoints (merge order)

1. `w19/vernier-integration-precision-mirror-hygiene` (D262) — mirror/hygiene precision repairs.
2. `w19/vernier-hf-space-publish-plan-bytes-repair` (D263) — snapshot fixed-point byte repairs.
3. `w19/vernier-adversarial-w18-close-verifier-audit` (D264) — hostile re-audit of the close-verifier path.
4. `w19/vernier-waiver-clone-dependent-judgement-repair` (D265) — waiver clone judgment rule-by-rule.
5. `w19/vernier-hosted-red-15fails-6errors-logical-repair` (D266) — hosted-red evidence.
6. `w19/vernier-history-waiver-owner-followup-logical-repair` (D267) — waiver fixture transitive-closure copy.
7. `w19/vernier-red-ledger-close-chain-continuation` (D268) — red-ledger continuation.
8. `w19/vernier-adversarial-audit-artifact-fixedpoint` (D269) — adversarial audit as a close-chain record.
9. `w19/vernier-close-integration-checklist-fixedpoint` (D270) — checklist fixed-point rendering.
10. `w19/vernier-owner-dossier-availability-order-repair` — owner dossier/availability ordering.

Every lane appended D262 to `docs/DECISIONS.md`; entries were renumbered sequentially D262–D270 in merge order, plus D271.
"""


@dataclass(frozen=True)
class DecisionEntry:
    number: str
    title: str
    branch: str | None
    body: str


@dataclass(frozen=True)
class MergeLaneCommit:
    commit: str
    parents: tuple[str, ...]
    branch: str


@dataclass(frozen=True)
class CompositionLane:
    position: int
    branch: str
    merge_commit: str
    decision_entry: str | None
    no_entry_note: str | None


@dataclass(frozen=True)
class Composition:
    wave: int
    base: str
    head: str
    integration_entry: str
    lanes: tuple[CompositionLane, ...]

    @property
    def entry_numbers(self) -> tuple[str, ...]:
        return tuple(lane.decision_entry for lane in self.lanes if lane.decision_entry is not None)

    @property
    def no_entry_lanes(self) -> tuple[CompositionLane, ...]:
        return tuple(lane for lane in self.lanes if lane.decision_entry is None)


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def decision_entries(decisions_text: str) -> tuple[DecisionEntry, ...]:
    """Final decision entries and their worker-branch provenance, without interpreting prose."""
    headings = list(re.finditer(r"(?m)^## (D\d+) — ([^\n]+)$", decisions_text))
    entries: list[DecisionEntry] = []
    for index, match in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(decisions_text)
        body = decisions_text[match.end() : end]
        branch_match = re.search(r"Written on `([^`]+)`", body)
        entries.append(
            DecisionEntry(
                number=match.group(1),
                title=match.group(2).strip(),
                branch=branch_match.group(1) if branch_match else None,
                body=body,
            )
        )
    return tuple(entries)


def integration_entry_text(decisions_text: str, number: str) -> str:
    for entry in decision_entries(decisions_text):
        if entry.number == number:
            return entry.body
    raise ValueError(f"integration entry {number} is not present in docs/DECISIONS.md")


def deliberately_entryless_fragments(integration_body: str) -> tuple[str, ...]:
    """Lane-description fragments the integration entry explicitly says carried no entry."""
    return tuple(re.findall(r"[Tt]he ([a-z0-9-]+) lane deliberately carried no entry", integration_body))


def _merged_branch(subject: str) -> str | None:
    patterns = (
        r"Merge remote-tracking branch '(?:origin/)?([^']+)'",
        r"Merge branch '([^']+)'",
    )
    for pattern in patterns:
        match = re.search(pattern, subject)
        if match:
            return match.group(1)
    return None


def merge_lane_commits(root: Path, base: str, head: str, wave: int) -> tuple[MergeLaneCommit, ...]:
    """Wave worker merges in the integration branch's first-parent merge order."""
    output = _git(root, "log", "--first-parent", "--merges", "--reverse", "--format=%H%x1f%P%x1f%s", f"{base}..{head}")
    lanes: list[MergeLaneCommit] = []
    wave_token = f"/w{wave}/"
    for line in output.splitlines():
        parts = line.split("\x1f")
        if len(parts) != 3:
            raise RuntimeError(f"cannot parse git log line: {line!r}")
        commit, parents_text, subject = parts
        branch = _merged_branch(subject)
        if branch is None:
            raise RuntimeError(f"cannot identify the merged worker branch in merge {commit}: {subject!r}")
        branch = branch.removeprefix("origin/")
        if wave_token not in branch:
            continue
        lanes.append(MergeLaneCommit(commit=commit, parents=tuple(parents_text.split()), branch=branch))
    if not lanes:
        raise RuntimeError(f"no wave-{wave} worker merge commits found in {base}..{head}")
    return tuple(lanes)


def build_composition(root: Path, base: str, head: str, wave: int, integration_entry: str) -> Composition:
    decisions_text = (root / _DECISIONS).read_text(encoding="utf-8")
    entries = decision_entries(decisions_text)
    by_branch: dict[str, list[DecisionEntry]] = {}
    for entry in entries:
        if entry.branch is not None:
            by_branch.setdefault(entry.branch, []).append(entry)
    body = integration_entry_text(decisions_text, integration_entry)
    entryless_fragments = deliberately_entryless_fragments(body)
    lanes: list[CompositionLane] = []
    for position, merge in enumerate(merge_lane_commits(root, base, head, wave), start=1):
        matches = by_branch.get(merge.branch, [])
        if len(matches) > 1:
            numbers = ", ".join(entry.number for entry in matches)
            raise RuntimeError(f"{merge.branch} has ambiguous decision-entry provenance: {numbers}")
        decision = matches[0].number if matches else None
        note = None
        if decision is None:
            if any(fragment in merge.branch for fragment in entryless_fragments):
                note = "the integration composition entry says this lane deliberately carried no entry"
            else:
                note = "no matching worker decision entry in the integrated decision log"
        lanes.append(
            CompositionLane(
                position=position,
                branch=merge.branch,
                merge_commit=merge.commit,
                decision_entry=decision,
                no_entry_note=note,
            )
        )
    return Composition(wave=wave, base=base, head=head, integration_entry=integration_entry, lanes=tuple(lanes))


def _number_token(number: str) -> int:
    return int(number.removeprefix("D"))


def _format_entry_numbers(numbers: tuple[str, ...]) -> str:
    ordered = sorted(numbers, key=_number_token)
    if not ordered:
        return "none"
    numeric = [_number_token(number) for number in ordered]
    if numeric == list(range(numeric[0], numeric[-1] + 1)):
        return f"D{numeric[0]}–D{numeric[-1]}" if len(numeric) > 1 else ordered[0]
    return ", ".join(ordered)


def render_composition_block(composition: Composition) -> str:
    """The precise accepted-checkpoint block an integration report can paste unchanged."""
    lines = [
        "## Accepted checkpoints (machine-generated merge order)",
        "",
        (
            "Generated by `scripts/integration_composition_report.py` from the merge commits in "
            f"`{composition.base[:7]}..{composition.head[:7]}` and from `Written on` provenance in "
            "`docs/DECISIONS.md`; neither the ordering nor the decision numbers are transcribed."
        ),
        "",
    ]
    for lane in composition.lanes:
        if lane.decision_entry is not None:
            mapping = f"worker decision entry {lane.decision_entry}"
        else:
            mapping = lane.no_entry_note or "no matching worker decision entry in the integrated decision log"
        lines.append(f"{lane.position}. `{lane.branch}` — {mapping} (merge `{lane.merge_commit[:7]}`).")
    entry_count = len(composition.entry_numbers)
    missing_count = len(composition.no_entry_lanes)
    missing_verb = "carries" if missing_count == 1 else "carry"
    lines.extend(
        [
            "",
            (
                f"Machine accounting: {len(composition.lanes)} accepted lane merges; {entry_count} carry worker decision entries "
                f"({_format_entry_numbers(composition.entry_numbers)}); {missing_count} {missing_verb} no matching worker decision entry. "
                f"The integration composition entry is {composition.integration_entry}. A no-entry marker is the final decision-log state, "
                "not a rejection finding."
            ),
        ]
    )
    return "\n".join(lines) + "\n"


def _accepted_section(text: str) -> str | None:
    heading = re.search(r"(?im)^##\s+accepted checkpoints[^\n]*$", text)
    if heading is None:
        return None
    rest = text[heading.end() :]
    next_heading = re.search(r"(?m)^##\s+", rest)
    return rest[: next_heading.start()] if next_heading else rest


def _branch_variants(branch: str) -> tuple[str, ...]:
    variants = [branch]
    if branch.startswith("hillclimb/"):
        variants.append(branch.removeprefix("hillclimb/"))
    return tuple(dict.fromkeys(variants))


def composition_problems(text: str, composition: Composition) -> list[str]:
    """Contradictions in a report's accepted-checkpoint mapping. A control, not a rewrite."""
    section = _accepted_section(text)
    if section is None:
        return []
    problems: list[str] = []
    found: list[tuple[int, CompositionLane, str, tuple[str, ...]]] = []
    lines = section.splitlines()
    for line_index, line in enumerate(lines):
        if not re.match(r"^\s*\d+\.\s+", line):
            continue
        for lane in composition.lanes:
            if any(variant in line for variant in _branch_variants(lane.branch)):
                decisions = tuple(re.findall(r"\bD\d+\b", line))
                found.append((line_index, lane, line, decisions))
                break
    found_branches = {lane.branch for _, lane, _, _ in found}
    for lane in composition.lanes:
        if lane.branch not in found_branches:
            problems.append(f"accepted-checkpoint mapping omits merge-order lane {lane.position} `{lane.branch}`")
    for _, lane, line, decisions in found:
        if lane.decision_entry is not None:
            if lane.decision_entry not in decisions:
                shown = ", ".join(decisions) if decisions else "no decision number"
                problems.append(
                    f"`{lane.branch}` is annotated with {shown}, but the integrated decision log maps it to {lane.decision_entry}"
                )
            else:
                wrong = tuple(number for number in decisions if number != lane.decision_entry)
                if wrong:
                    problems.append(f"`{lane.branch}` carries contradictory extra decision annotation(s) {', '.join(wrong)}")
        else:
            if decisions:
                problems.append(
                    f"`{lane.branch}` has no worker decision entry in the integrated decision log, but the report annotates {', '.join(decisions)}"
                )
            if not re.search(r"\bno\b[^.!?]{0,60}\bentry\b|\bcarried no entry\b", line, re.IGNORECASE):
                problems.append(f"`{lane.branch}` has no worker decision entry; the report line does not say so precisely")
    ordered = sorted(found, key=lambda item: item[0])
    observed_positions = [lane.position for _, lane, _, _ in ordered]
    expected_positions = sorted(observed_positions)
    if observed_positions != expected_positions:
        problems.append(
            "the accepted-checkpoint lines are not in merge order: "
            f"observed positions {observed_positions}, merge-order positions {expected_positions}"
        )
    if composition.no_entry_lanes and re.search(
        r"\b(?:every|all)\s+(?:of\s+the\s+)?(?:\w+\s+)?lanes?\s+appended\b",
        section,
        re.IGNORECASE,
    ):
        missing = ", ".join(f"`{lane.branch}`" for lane in composition.no_entry_lanes)
        problems.append(f"the universal claim that every lane appended an entry contradicts the entryless lane(s): {missing}")
    return sorted(set(problems))


def wave19_composition(root: Path) -> Composition:
    return build_composition(root, WAVE19_BASE, WAVE19_HEAD, 19, WAVE19_INTEGRATION_ENTRY)


def check_wave19_artifact(root: Path) -> list[str]:
    expected = render_composition_block(wave19_composition(root))
    path = root / WAVE19_ARTIFACT
    if not path.exists():
        return [f"{WAVE19_ARTIFACT} is missing"]
    actual = path.read_text(encoding="utf-8")
    if actual != expected:
        return [f"{WAVE19_ARTIFACT} is not the current machine-generated wave-19 correction block"]
    return []


def write_wave19_artifact(root: Path) -> Path:
    path = root / WAVE19_ARTIFACT
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_composition_block(wave19_composition(root)), encoding="utf-8")
    return path


def self_test(root: Path) -> list[str]:
    failures: list[str] = []
    composition = wave19_composition(root)
    if len(composition.lanes) != 10:
        failures.append(f"wave-19 composition has {len(composition.lanes)} lanes, not 10")
    expected = {
        "hillclimb/w19/vernier-integration-precision-mirror-hygiene": "D262",
        "hillclimb/w19/vernier-hf-space-publish-plan-bytes-repair": "D263",
        "hillclimb/w19/vernier-waiver-clone-dependent-judgement-repair": None,
        "hillclimb/w19/vernier-adversarial-w18-close-verifier-audit": "D264",
        "hillclimb/w19/vernier-hosted-red-15fails-6errors-logical-repair": "D265",
        "hillclimb/w19/vernier-history-waiver-owner-followup-logical-repair": "D266",
        "hillclimb/w19/vernier-red-ledger-close-chain-continuation": "D267",
        "hillclimb/w19/vernier-adversarial-audit-artifact-fixedpoint": "D268",
        "hillclimb/w19/vernier-close-integration-checklist-fixedpoint": "D269",
        "hillclimb/w19/vernier-owner-dossier-availability-order-repair": "D270",
    }
    actual = {lane.branch: lane.decision_entry for lane in composition.lanes}
    if actual != expected:
        failures.append(f"wave-19 machine-derived mapping differs from the pinned correction: {actual!r}")
    canonical = render_composition_block(composition)
    canonical_problems = composition_problems(canonical, composition)
    if canonical_problems:
        failures.append(f"the generated block does not pass its own control: {canonical_problems!r}")
    negative_problems = composition_problems(WAVE19_WRONG_MAPPING_EXCERPT, composition)
    if not negative_problems:
        failures.append("the wave-19 off-by-one mapping excerpt is not refused")
    return failures


def _require_composition_args(args: argparse.Namespace) -> tuple[str, str, int, str]:
    missing = [
        name
        for name in ("base", "head", "wave", "integration_entry")
        if getattr(args, name) is None
    ]
    if missing:
        raise ValueError("--base, --head, --wave and --integration-entry are required for this action")
    return str(args.base), str(args.head), int(args.wave), str(args.integration_entry)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--base", help="base commit of the integration range")
    parser.add_argument("--head", help="integrated head commit of the range")
    parser.add_argument("--wave", type=int, help="wave number used in hillclimb/wNN worker branch names")
    parser.add_argument("--integration-entry", help="final integration composition entry, for example D271")
    parser.add_argument("--emit-block", action="store_true", help="print the machine-generated accepted-checkpoint block")
    parser.add_argument("--lint-report", type=Path, help="refuse an accepted-checkpoint section contradicting the mapping")
    parser.add_argument("--self-test", action="store_true", help="run the committed wave-19 positive and negative controls")
    parser.add_argument("--write-wave19-artifact", action="store_true", help="write the committed wave-19 correction block")
    parser.add_argument("--check-wave19-artifact", action="store_true", help="check the committed wave-19 correction block byte for byte")
    args = parser.parse_args(argv)
    if not (args.emit_block or args.lint_report or args.self_test or args.write_wave19_artifact or args.check_wave19_artifact):
        parser.error("one action is required")
    status = 0
    try:
        if args.self_test:
            failures = self_test(args.root)
            if failures:
                for failure in failures:
                    print(f"integration-composition-report: self-test fails: {failure}")
                status = 1
            else:
                print("integration-composition-report: self-test passes: generated wave-19 mapping passes and the off-by-one excerpt is refused")
        if args.write_wave19_artifact:
            path = write_wave19_artifact(args.root)
            print(f"integration-composition-report: wrote {path.relative_to(args.root)}")
        if args.check_wave19_artifact:
            failures = check_wave19_artifact(args.root)
            if failures:
                for failure in failures:
                    print(f"integration-composition-report: {failure}")
                status = 1
            else:
                print("integration-composition-report: wave-19 correction block is current")
        if args.emit_block or args.lint_report:
            base, head, wave, integration_entry = _require_composition_args(args)
            composition = build_composition(args.root, base, head, wave, integration_entry)
            if args.emit_block:
                print(render_composition_block(composition), end="")
            if args.lint_report:
                problems = composition_problems(args.lint_report.read_text(encoding="utf-8"), composition)
                if problems:
                    for problem in problems:
                        print(f"integration-composition-report: REFUSING: {problem}")
                    status = 1
                else:
                    print("integration-composition-report: accepted-checkpoint decision mapping passes")
    except (RuntimeError, ValueError) as exc:
        print(f"integration-composition-report: REFUSING to derive the mapping: {exc}", file=sys.stderr)
        return 2
    return status


if __name__ == "__main__":
    sys.exit(main())
