"""A wording control over what a report says the held-run in-history rehearsal showed.

`docs/observations/held-run-owner-packet/history-rehearsal.json` records, disposition by
disposition and phase by phase, what exit code each of four committed gates took in a scratch
clone of history. The wave-17 integration report wrote of it that all three dispositions
reached "0 of 4 gate refusals after rewrites/completion". The committed artifact says the
opposite for `release`: after completion, `scripts/check_ci_observations.py` still exits 1.
The sentence was false precision -- a number asserted about an artifact that the artifact
contradicts -- and the wave-17 independent verifier carried it as nonblocking finding N1
(reporting error inside blocking finding B2's otherwise-repaired substance). D252 discloses
the instance in the open; nothing here rewrites or erases the report or the rehearsal.

This module is the control that keeps the class from recurring, in the pattern of
`scripts/red_run_evidence_rehearsal.py`'s final-report linter: a semantic control, not a
style rule, and not a gate on anybody's prose. It does two things:

- `--summary` prints the canonical wording the artifact supports, generated from the artifact
  itself, so a report can cite numbers the rehearsal produces instead of transcribing a count
  somebody remembers (the repository's rule 2 applied to close evidence).
- `--lint-report FILE` reads a report -- an integration report, a close report, a final
  report -- and refuses wording about the rehearsal that the committed artifact contradicts:
  universal zero-refusal claims when any disposition still refuses, per-disposition counts
  that do not match the artifact, and selective emphasis that quotes refusal counts while
  never naming a gate that actually refuses. It exits 1 and lists each problem.

    python3 scripts/held_run_report_wording.py --summary             # offline: the supported wording
    python3 scripts/held_run_report_wording.py --lint-report FILE    # offline: refuse contradicted wording
    python3 scripts/held_run_report_wording.py --self-test           # offline: the control refuses its own labelled negatives

What it does not show. That a report which passes is complete, honest or sufficient: a report
may say nothing about the rehearsal at all and pass. That the artifact itself is fresh:
`scripts/ci_held_owner_packet.py --check` holds that. That exit code zero means success in
substance: under `retain` the zero exits are the gates' NOT CLOSED / NOT DECIDED states by
design, and `zero_exit_states` below surfaces that distinction rather than letting a count of
zero exits read as a clean bill.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ci_held_owner_packet as packet  # noqa: E402

REHEARSAL = packet.REHEARSAL
DISPOSITIONS = packet.DISPOSITIONS
PHASES = ("gates_after_the_step", "gates_after_the_rewrites", "gates_after_completion")

# The false sentence as written, carried verbatim as a labelled negative: disclosed, not erased.
# `/home/ubuntu/repos/hillclimb-notes/w17-reports/vernier-integration.md:72`, quoted in the
# wave-17 independent verifier's report (its B2/N1). The committed rehearsal contradicts it
# for `release`.
WAVE17_FALSE_CLAIM = "all three dispositions reaching 0 of 4 gate refusals after rewrites/completion"

_ZERO_CLAIM = r"(?:0\s*(?:of|/)\s*4|zero\s+(?:gate\s+)?refusals|no\s+(?:gate\s+)?refusals|all\s+(?:four|4)\s+gates?\s+(?:pass|exit(?:s)?\s+(?:zero|0))|every\s+gate\s+(?:passes|exits\s+(?:zero|0)))"
_UNIVERSAL = r"(?:all\s+(?:three|3|the\s+three)\s+dispositions?|each\s+disposition|every\s+disposition|the\s+three\s+dispositions?|all\s+dispositions?)"
_COUNT_CLAIM = re.compile(r"(\d+)\s*(?:of|/)\s*(\d+)")
# A bare "1 of 4" is not a rehearsal claim; it is one when the segment speaks of gates or refusals.
_CLAIM_CONTEXT = re.compile(r"refus|gate", re.IGNORECASE)
# A count is read against the disposition mentions near it, with benefit of the doubt: the
# claim is refused only when no mention in its window is consistent with it. "`release` reaches
# 1 of 4 and `withdraw` 0 of 4" is correct wording under the committed artifact and passes --
# each number has a consistent reading -- while "`withdraw` reaches 1 of 4" has none and is
# refused. A claim true only under a reading nobody wrote is still caught by rule 1 or 3.
_WINDOW_BEFORE = 160
_WINDOW_AFTER = 60


def _mentions(segment: str) -> list[tuple[str, int]]:
    out: list[tuple[str, int]] = []
    for name in DISPOSITIONS:
        for match in re.finditer(rf"(?<![\w-])`?{name}`?(?![\w-])", segment):
            out.append((name, match.start()))
    return out


def load_rehearsal(root: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((root / REHEARSAL).read_text(encoding="utf-8"))
    return loaded


def rehearsal_problems(rehearsal: dict[str, Any]) -> list[str]:
    """The artifact must be the v3 shape this control reads; a control over a shape it cannot read is no control."""
    problems: list[str] = []
    if rehearsal.get("schema") != packet.REHEARSAL_SCHEMA:
        problems.append(f"schema is {rehearsal.get('schema')!r}, not {packet.REHEARSAL_SCHEMA!r}")
    dispositions = rehearsal.get("dispositions")
    if not isinstance(dispositions, dict) or sorted(dispositions) != sorted(DISPOSITIONS):
        problems.append(f"dispositions are {sorted(dispositions) if isinstance(dispositions, dict) else type(dispositions).__name__}, not {sorted(DISPOSITIONS)}")
        return problems
    for name in DISPOSITIONS:
        for phase in PHASES:
            gates = dispositions[name].get(phase)
            if not isinstance(gates, dict) or len(gates) != len(packet.REHEARSAL_GATES):
                problems.append(f"{name}.{phase} does not hold the {len(packet.REHEARSAL_GATES)} rehearsed gates")
                continue
            for command, outcome in gates.items():
                if not isinstance(outcome, dict) or not isinstance(outcome.get("exit_code"), int) or not isinstance(outcome.get("last_line"), str):
                    problems.append(f"{name}.{phase}.{command} lacks an integer exit_code and a last_line")
    return problems


def refusals(rehearsal: dict[str, Any], phase: str = "gates_after_completion") -> dict[str, list[str]]:
    """Per disposition, the gate commands exiting nonzero in that phase -- what the artifact, not memory, says."""
    return {
        name: sorted(command for command, outcome in rehearsal["dispositions"][name][phase].items() if outcome["exit_code"] != 0)
        for name in DISPOSITIONS
    }


def refusal_counts(rehearsal: dict[str, Any], phase: str = "gates_after_completion") -> dict[str, tuple[int, int]]:
    """Per disposition, (refusing, total) in that phase."""
    out = {}
    for name in DISPOSITIONS:
        gates = rehearsal["dispositions"][name][phase]
        out[name] = (sum(1 for outcome in gates.values() if outcome["exit_code"] != 0), len(gates))
    return out


def zero_exit_states(rehearsal: dict[str, Any]) -> dict[str, list[str]]:
    """Gates exiting zero whose last line is a NOT CLOSED / NOT DECIDED state, per disposition.

    A zero exit here is the gate holding the held-run question open by design. Wording or a
    reader that counts zero exits as pass-in-substance is a second, quieter false precision;
    this surface exists so the distinction is computed, not remembered.
    """
    out: dict[str, list[str]] = {}
    for name in DISPOSITIONS:
        flagged = []
        for command, outcome in rehearsal["dispositions"][name]["gates_after_completion"].items():
            if outcome["exit_code"] == 0 and ("NOT CLOSED" in outcome["last_line"] or "NOT DECIDED" in outcome["last_line"]):
                flagged.append(command)
        out[name] = sorted(flagged)
    return out


def canonical_summary(rehearsal: dict[str, Any]) -> list[str]:
    """The wording the artifact supports, generated from it. Cite this; do not transcribe a count."""
    counts = refusal_counts(rehearsal)
    refusing = refusals(rehearsal)
    open_states = zero_exit_states(rehearsal)
    sentences = []
    for name in DISPOSITIONS:
        refused, total = counts[name]
        sentence = f"after `{name}`, the rewrites and completion, {refused} of {total} gates refuse"
        if refusing[name]:
            sentence += f" ({', '.join(refusing[name])})"
        sentences.append(sentence + ".")
    for name in DISPOSITIONS:
        if open_states[name]:
            sentences.append(
                f"under `{name}` the zero exits are not passes in substance: {', '.join(open_states[name])} exit zero in a NOT CLOSED / NOT DECIDED state because the held-run question is open by design."
            )
    return sentences


def _segments(text: str) -> list[str]:
    """Lines and sentences: the units a numeric claim does not usually cross."""
    segments: list[str] = []
    for line in text.splitlines():
        segments.extend(part for part in re.split(r"(?<=[.!?])\s+", line) if part.strip())
    return segments


def wording_problems(text: str, rehearsal: dict[str, Any]) -> list[str]:
    """Semantic problems in wording about the rehearsal, against the committed artifact. A control, not a style rule."""
    problems: list[str] = []
    completion = refusal_counts(rehearsal)
    rewrites = refusal_counts(rehearsal, "gates_after_the_rewrites")
    refusing_completion = refusals(rehearsal)
    any_completion_refusal = any(count for count, _total in completion.values())
    any_rewrites_refusal = any(count for count, _total in rewrites.values())
    segments = _segments(text)
    makes_count_claim = False
    for segment in segments:
        lower = segment.lower()
        # 1. A universal zero claim contradicted by any disposition, at completion or after the rewrites.
        if re.search(_UNIVERSAL, lower) and re.search(_ZERO_CLAIM, lower):
            if any_completion_refusal or any_rewrites_refusal:
                detail = ", ".join(
                    f"`{name}` still refuses at completion ({', '.join(refusing_completion[name])})" for name in DISPOSITIONS if refusing_completion[name]
                )
                problems.append(f"universal zero-refusal claim contradicted by the artifact: {detail}")
        # 2. A per-disposition count that is not the artifact's count at completion.
        if not _CLAIM_CONTEXT.search(lower):
            continue
        for match in _COUNT_CLAIM.finditer(lower):
            makes_count_claim = True
            claimed_refused, claimed_total = int(match.group(1)), int(match.group(2))
            window = lower[max(0, match.start() - _WINDOW_BEFORE) : match.end() + _WINDOW_AFTER]
            mentioned = sorted({name for name, position in _mentions(window)})
            if not mentioned:
                continue
            consistent = [name for name in mentioned if completion[name] == (claimed_refused, claimed_total)]
            if not consistent:
                detail = "; ".join(
                    f"`{name}` records {completion[name][0]} of {completion[name][1]} at completion"
                    + (f" ({', '.join(refusing_completion[name])})" if refusing_completion[name] else "")
                    for name in mentioned
                )
                problems.append(f"the claim of {claimed_refused} of {claimed_total} refusals has no consistent reading: {detail}")
    # 3. Selective emphasis: refusal counts are quoted while no gate that actually refuses is ever named.
    if makes_count_claim and any_completion_refusal:
        refusing_names = {Path(command).name for name in DISPOSITIONS for command in refusing_completion[name]}
        if not any(script in text for script in refusing_names):
            problems.append(
                "selective emphasis: refusal counts are quoted but no refusing gate is ever named; the artifact records refusals by "
                + ", ".join(sorted(refusing_names))
            )
    return sorted(set(problems))


def self_test(rehearsal: dict[str, Any]) -> list[str]:
    """The control must refuse its labelled negatives and pass the wording it generates. A control that cannot fail is not a check."""
    failures: list[str] = []
    if not wording_problems(WAVE17_FALSE_CLAIM, rehearsal):
        failures.append("the wave-17 false claim is not refused")
    summary = canonical_summary(rehearsal)
    generated = "\n".join(summary)
    if wording_problems(generated, rehearsal):
        failures.append("the canonical generated wording does not pass its own control")
    counts = refusal_counts(rehearsal)
    total = counts[DISPOSITIONS[0]][1]
    refusing_completion = refusals(rehearsal)
    refusing_scripts = sorted({command for name in DISPOSITIONS for command in refusing_completion[name]})
    zero_clean = all(counts[name][0] == 0 for name in ("retain", "withdraw"))
    clean = f"after `retain`, the rewrites and completion, 0 of {total} gates refuse, and the same holds for `withdraw`."
    if zero_clean:
        if refusing_scripts:
            # Counts quoted, no refusing gate named: the wave-17 pattern, refused even though each count is true.
            if not wording_problems(clean, rehearsal):
                failures.append("count-quoting wording that never names a refusing gate is not refused")
            disclosed = clean + f" Under `release`, {refusing_scripts[0]} still refuses."
            if wording_problems(disclosed, rehearsal):
                failures.append("true per-disposition wording that names the refusing gate is refused")
        elif wording_problems(clean, rehearsal):
            failures.append("true per-disposition zero wording is refused when nothing refuses anywhere")
    else:
        if not wording_problems(clean, rehearsal):
            failures.append("a false per-disposition zero claim is not refused")
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--summary", action="store_true", help="print the canonical wording the committed rehearsal supports")
    parser.add_argument("--lint-report", metavar="FILE", type=Path, help="refuse wording in FILE that the committed rehearsal contradicts")
    parser.add_argument("--self-test", action="store_true", help="the control refuses its labelled negatives and passes its generated wording")
    args = parser.parse_args()
    if not (args.summary or args.lint_report or args.self_test):
        parser.error("one of --summary, --lint-report, --self-test is required")
    rehearsal = load_rehearsal(args.root)
    shape = rehearsal_problems(rehearsal)
    if shape:
        for line in shape:
            print(f"held-run-report-wording: REFUSING to read the rehearsal: {line}", file=sys.stderr)
        return 2
    status = 0
    if args.summary:
        for sentence in canonical_summary(rehearsal):
            print(sentence)
    if args.self_test:
        failures = self_test(rehearsal)
        if failures:
            for line in failures:
                print(f"held-run-report-wording: self-test fails: {line}")
            status = 1
        else:
            print("held-run-report-wording: self-test passes: the wave-17 false claim is refused and the generated wording passes")
    if args.lint_report:
        text = args.lint_report.read_text(encoding="utf-8")
        problems = wording_problems(text, rehearsal)
        if problems:
            for line in problems:
                print(f"held-run-report-wording: REFUSING: {line}")
            status = 1
        else:
            print("held-run-report-wording: no wording in the report contradicts the committed rehearsal")
    return status


if __name__ == "__main__":
    sys.exit(main())
