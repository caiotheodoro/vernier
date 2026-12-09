"""The circular validation/rehearsal blocker as a planning model, and what lawfully breaks it.

    python3 scripts/circular_validation_rehearsal_breaker.py --write
    python3 scripts/circular_validation_rehearsal_breaker.py --check
    python3 scripts/circular_validation_rehearsal_breaker.py --status [--json]
    python3 scripts/circular_validation_rehearsal_breaker.py --log-placement FILE

The wave-28 verifier found exact-head validation red while every route to a green log ran
through a rehearsal that itself needs a green log. `scripts/closeorder_rehearsal_precondition_cascade.py`
records that the strict rule deadlocks; it does not say which link can be cut, by whom. This
module states the dependency as actions with preconditions and effects, and derives by search
(nothing below is a typed conclusion):

- that the strict rule set reaches no green exact-head log from the open state, and the cycle;
- the smallest sets of disclosed deviations and owner inputs under which the close-order
  rehearsals become reachable, and the order of actions under each;
- that every shortcut which would also cut the circle by weakening a gate is refused.

It runs no rehearsal, no validation and no test, uses no network, edits no pin, record or
allowlist, and decides no owner, waiver, held-run, publication, deposit, tag, pull-request,
arXiv or close question. `--status` reads cheap committed facts of this checkout and replans
from them; nothing live is stored in the committed packet, so the packet does not go stale when
integration repairs a link.
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ci_held_owner_packet as held_packet  # noqa: E402
import closeorder_rehearsal_precondition_cascade as cascade  # noqa: E402
import held_run_report_wording as wording  # noqa: E402
import heldrun_rehearsal_execution_readiness as held_readiness  # noqa: E402
import secret_scan  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = Path("docs/observations/circular-validation-rehearsal-breaker")
JSON_PATH = OUT_DIR / "breaker.json"
MD_PATH = OUT_DIR / "breaker.md"
SCHEMA = "vernier.circular-validation-rehearsal-breaker/1"
GENERATED_BY = "python3 scripts/circular_validation_rehearsal_breaker.py --write"
NOT_DECIDED = ["owner", "waiver", "held-run", "publication", "deposit", "tag", "pull-request", "arXiv", "close"]

# Authority classes, weakest to strongest. `machine` needs nobody; `disclosed-deviation` is a
# machine step that departs from close order and is lawful only with its decision entry;
# `methodology-record` changes what a control pins and needs an entry and a review; `owner` is
# a ruling no program or worker may make.
MACHINE = "machine"
DEVIATION = "disclosed-deviation"
METHODOLOGY = "methodology-record"
OWNER = "owner"

HELD_PIN_TESTS = ("tests/test_held_run_report_wording.py", "tests/test_w23_verifier_integration_audit.py")
WAIVER_COUNT_TEST = "tests/test_w20_integration_audit.py"
HELD_FRESHNESS_TEST = "tests/test_ci_held_owner_packet.py"
_RETAIN_PIN = re.compile(r'"retain": [(\[](\d+), (\d+)[)\]]')
_WAIVER_COUNT_PIN = re.compile(r'\["worktree_waiver_count"\] == (\d+)')

GOAL = "close-order-rehearsals-complete-on-a-green-head"


@dataclass(frozen=True)
class State:
    key: str
    what: str
    read_by: str


@dataclass(frozen=True)
class Action:
    key: str
    command: str
    authority: str
    needs: tuple[str, ...]
    gives: tuple[str, ...]
    rule: str
    # Facts this action makes untrue again (a commit after a green log moves HEAD past it).
    voids: tuple[str, ...] = ()
    commits: bool = False


STATES: tuple[State, ...] = (
    State("held-rehearsal-inputs-current", "the committed in-history held-run rehearsal carries the fingerprints of the gate programs and report files of this checkout", f"{HELD_FRESHNESS_TEST}; scripts/ci_held_owner_packet.py rehearsal_input_drift"),
    State("retain-pins-equal-the-record", "the openly pinned per-disposition refusal counts equal the committed rehearsal's", ", ".join(HELD_PIN_TESTS)),
    State("d347-ruled-by-the-owner", "the owner has accepted or reversed the second work-tree secret-scan allowlist entry", "docs/DECISIONS.md D347 (`the owner may reverse it`); no program reads a ruling"),
    State("waiver-count-control-equals-the-allowlist", "the wave-20 control's count of work-tree waivers equals scripts/secret_scan.py ALLOWLIST", WAIVER_COUNT_TEST),
    State("generated-followers-current", "every generated follower of the commits above is retaken by its own generator", "the `--check` of each generator inside `make validate`"),
    State("green-exact-head-log", "a canonical validation-log-v2 with rc 0, clean worktree, an accepted validate command and Python 3.11 names the checkout HEAD", "scripts/closeorder_rehearsal_precondition_cascade.py validation_log_blockers"),
    State("strict-admission", "the close-order admission gate admits this HEAD", "scripts/closeorder_rehearsal_precondition_cascade.py --admit --validation-log FILE"),
    State("post-delete-record-validation-bearing", "the committed post-delete record is of this checkout and its run included `make validate`", "scripts/history_waiver_owner.py post_delete_rehearsal_problems"),
    State("runbook-record-current", "the committed runbook rehearsal is of this checkout", "scripts/history_waiver_owner.py runbook_rehearsal_problems"),
    State("waiver-owner-package-current", "the waiver owner package is the rendering of the two records", "scripts/waiver_owner_decision_package.py check"),
    State("held-run-rehearsed-in-close-order", "the held-run rehearsal was retaken after the three upstream records, with its preflight GO", "scripts/heldrun_rehearsal_execution_readiness.py --preflight; scripts/close_chain.py ORDER"),
    State(GOAL, "the three close-order rehearsals are executed in order and a fresh exact-head validation of the resulting head is green", "a second canonical log, of the head the rehearsal commits leave"),
)
STATE_KEYS = tuple(state.key for state in STATES)
_GREEN_NEEDS = ("held-rehearsal-inputs-current", "retain-pins-equal-the-record", "waiver-count-control-equals-the-allowlist", "generated-followers-current")
_UPSTREAM = ("post-delete-record-validation-bearing", "runbook-record-current", "waiver-owner-package-current")
# Every commit moves HEAD past a log that named the commit before it.
_COMMIT_VOIDS = ("green-exact-head-log", "strict-admission")

ACTIONS: tuple[Action, ...] = (
    Action(
        "owner-rules-on-d347",
        "owner input: accept the D347 allowlist entry, or reverse it and say what becomes of the archived object it covers",
        OWNER,
        (),
        ("d347-ruled-by-the-owner",),
        "D347 is the integration's reading and says the owner may reverse it; with the entry the count control is red by design, without it secret-scan refuses the archived bytes, so neither side is green without the ruling",
    ),
    Action(
        "waiver-count-control-follows-the-ruling",
        "a decision entry citing the ruling, then the count control (or the allowlist and the archive object) brought to what was ruled",
        METHODOLOGY,
        ("d347-ruled-by-the-owner",),
        ("waiver-count-control-equals-the-allowlist",),
        f"{WAIVER_COUNT_TEST} pins the count; moving it, or the allowlist, without the ruling is the expectation-moving the control exists to refuse",
        voids=(*_COMMIT_VOIDS, "generated-followers-current"),
        commits=True,
    ),
    Action(
        "held-run-worker-scope-freshness-retake",
        f"the two-commit procedure of {held_readiness.MD_PATH.as_posix()} run while its preflight says NO-GO, with a decision entry stating the close-order deviation",
        DEVIATION,
        (),
        ("held-rehearsal-inputs-current",),
        "D342 precedent: the rehearsal's fingerprinted inputs are gate programs and held/admitted report bytes, not the waiver artifacts; it is a freshness repair, completes no close-chain phase and is never reported as a close-order rehearsal",
        voids=(*_COMMIT_VOIDS, "generated-followers-current", "retain-pins-equal-the-record"),
        commits=True,
    ),
    Action(
        "retain-pins-reset-in-the-open",
        "a decision entry naming the old and new recorded observation, then the pins of " + " and ".join(HELD_PIN_TESTS) + " set to the committed rehearsal",
        METHODOLOGY,
        ("held-rehearsal-inputs-current",),
        ("retain-pins-equal-the-record",),
        "the pinning test's own docstring: a retaken rehearsal fails there until the pins are reset in the open with it; the reset follows the retake it describes, never precedes it, changes what the owner packet shows and so is reviewed; it is asked again after every retake and is no edit when the retake records what the pins hold",
        voids=(*_COMMIT_VOIDS, "generated-followers-current"),
        commits=True,
    ),
    Action(
        "generated-followers-retaken",
        "each stale generator's own write command, in dependency order, committed",
        MACHINE,
        (),
        ("generated-followers-current",),
        "a follower is retaken by its generator, never edited",
        voids=_COMMIT_VOIDS,
        commits=True,
    ),
    Action(
        "exact-head-validation",
        "make validate-log",
        MACHINE,
        _GREEN_NEEDS,
        ("green-exact-head-log",),
        "the log is green only if every gate is; it is written under scratch/ (ignored) or outside the checkout and is never committed before admission, because a commit moves HEAD past the head the log names",
    ),
    Action(
        "close-order-admission",
        "python3 scripts/closeorder_rehearsal_precondition_cascade.py --admit --validation-log <log>",
        MACHINE,
        ("green-exact-head-log",),
        ("strict-admission",),
        "the strict red-stop rule: red, absent, dirty, wrong-head, wrong-command or wrong-Python evidence is NO-GO",
    ),
    Action(
        "post-delete-rehearsal",
        cascade.POSTDELETE_COMMAND,
        MACHINE,
        ("strict-admission", *_GREEN_NEEDS),
        ("post-delete-record-validation-bearing",),
        "admission first; D211's equality then holds only if the tree the removal leaves fails the snapshot gates and files and nothing else, so every failure of the commit itself is carried into the rehearsal and refuses it",
        voids=_COMMIT_VOIDS,
        commits=True,
    ),
    Action(
        "runbook-rehearsal",
        cascade.RUNBOOK_COMMAND,
        MACHINE,
        ("post-delete-record-validation-bearing",),
        ("runbook-record-current",),
        "scripts/close_chain.py ORDER: after the post-delete record",
        voids=_COMMIT_VOIDS,
        commits=True,
    ),
    Action(
        "waiver-owner-package",
        "make waiver-owner-d149-d211 && make check-waiver-owner-d149-d211",
        MACHINE,
        ("post-delete-record-validation-bearing", "runbook-record-current"),
        ("waiver-owner-package-current",),
        "scripts/close_chain.py ORDER: after both records",
        voids=_COMMIT_VOIDS,
        commits=True,
    ),
    Action(
        "held-run-rehearsal-in-close-order",
        cascade.HELDRUN_COMMAND,
        MACHINE,
        _UPSTREAM,
        ("held-rehearsal-inputs-current", "held-run-rehearsed-in-close-order"),
        f"the preflight of {held_readiness.MD_PATH.as_posix()} is GO only when the three upstream records stand; two commits",
        voids=(*_COMMIT_VOIDS, "generated-followers-current", "retain-pins-equal-the-record"),
        commits=True,
    ),
    Action(
        "final-exact-head-validation",
        "make validate-log",
        MACHINE,
        (*_UPSTREAM, "held-run-rehearsed-in-close-order", *_GREEN_NEEDS),
        (GOAL,),
        "the admission log is of the head before the rehearsal commits; only a log of the head they leave says that head is green",
    ),
)
BY_KEY = {action.key: action for action in ACTIONS}
RELAXABLE = tuple(action.key for action in ACTIONS if action.authority in (DEVIATION, OWNER))

# Cuts that would also break the circle and are not lawful. Each names the code that refuses it;
# tests/test_circular_validation_rehearsal_breaker.py asks that code, it does not trust this table.
FORBIDDEN_BREAKS: tuple[dict[str, str], ...] = (
    {"id": "admit-on-red-or-absent-log", "would_cut": "strict-admission needs green-exact-head-log", "refused_by": "scripts/closeorder_rehearsal_precondition_cascade.py validation_log_blockers / live_admission", "why": "weakens the strict red-stop rule"},
    {"id": "admit-on-a-log-of-another-head", "would_cut": "the log must name the checkout HEAD", "refused_by": "scripts/closeorder_rehearsal_precondition_cascade.py validation_log_blockers", "why": "a green log of an ancestor says nothing of the commits after it"},
    {"id": "widen-the-d211-equality", "would_cut": "post-delete-rehearsal carries the commit's own failures", "refused_by": "scripts/history_waiver_followup.py expected_test_files", "why": "tolerating a non-snapshot failure on the removal tree is the owner's undecided waiver rule, and hides red"},
    {"id": "move-the-waiver-count-pin-without-a-ruling", "would_cut": "waiver-count-control needs the D347 ruling", "refused_by": WAIVER_COUNT_TEST, "why": "moves an expectation to hide a waiver added during integration"},
    {"id": "move-the-retain-pins-silently", "would_cut": "retain pins need an open reset", "refused_by": HELD_PIN_TESTS[0], "why": "changes what the owner packet shows under `retain` with no record"},
    {"id": "mechanics-only-post-delete-as-validation-bearing", "would_cut": "the post-delete record must include `make validate`", "refused_by": "scripts/history_waiver_owner.py post_delete_rehearsal_problems", "why": "a narrowed or mechanics-only run cannot see a further failing gate"},
    {"id": "report-the-freshness-retake-as-close-order", "would_cut": "the held-run phase needs its preflight GO", "refused_by": "scripts/heldrun_rehearsal_execution_readiness.py preflight", "why": "D342: the deviation completes no close-chain phase"},
)


def _usable(action: Action, relaxed: frozenset[str]) -> bool:
    return action.key not in RELAXABLE or action.key in relaxed


def replay(order: list[str], have: frozenset[str], relaxed: frozenset[str]) -> set[str] | None:
    """The states held after `order` from `have`, or None if a step is unusable or lacks a need."""
    held = set(have)
    for key in order:
        step = BY_KEY[key]
        if not _usable(step, relaxed) or not set(step.needs) <= held:
            return None
        held -= set(step.voids)
        held |= set(step.gives)
    return held


def pruned(order: list[str], have: frozenset[str], relaxed: frozenset[str]) -> list[str]:
    """Drop, latest first, every step without which the order is still valid and reaches GOAL."""
    index = len(order) - 1
    while index >= 0:
        shorter = [*order[:index], *order[index + 1 :]]
        after = replay(shorter, have, relaxed)
        if after is not None and GOAL in after:
            order = shorter
        index -= 1
    return order


def plan(have: frozenset[str], relaxed: frozenset[str]) -> dict[str, Any]:
    """Forward search with voiding: the action order that reaches GOAL, or where it stops.

    Greedy and deterministic: at each step the first action in ACTIONS order that is usable, has
    its needs, and gives something not held. An action's `voids` leave with its commit, so a
    green log never survives a later commit. Termination: a (state set) seen twice is a loop
    with no progress and ends the search as unreachable. A reaching order is then pruned of
    steps it does not need (a validation whose log no later step reads).
    """
    held = set(have)
    order: list[str] = []
    seen = {frozenset(held)}
    while GOAL not in held:
        step = next((a for a in ACTIONS if _usable(a, relaxed) and set(a.needs) <= held and not set(a.gives) <= held), None)
        if step is None:
            break
        held -= set(step.voids)
        held |= set(step.gives)
        order.append(step.key)
        if frozenset(held) in seen:
            break
        seen.add(frozenset(held))
    reached = GOAL in held
    if reached:
        order = pruned(order, have, relaxed)
    blocked = [] if reached else [{"action": a.key, "lacks": sorted(set(a.needs) - held)} for a in ACTIONS if _usable(a, relaxed) and not set(a.gives) <= held and not set(a.needs) <= held]
    return {"reaches_goal": reached, "order": order, "holds_at_stop": [key for key in STATE_KEYS if key in held], "blocked_at_stop": blocked}


def cycle(have: frozenset[str], relaxed: frozenset[str]) -> list[str]:
    """One dependency cycle among unheld states and usable actions, as `state <- action` links, or []."""
    makers: dict[str, list[Action]] = {}
    for action in ACTIONS:
        if _usable(action, relaxed):
            for key in action.gives:
                makers.setdefault(key, []).append(action)

    def walk(state: str, trail: list[str], via: list[str]) -> list[str]:
        if state in have:
            return []
        if state in trail:
            start = trail.index(state)
            return [f"{trail[i]} <- {via[i]}" for i in range(start, len(trail))]
        for action in makers.get(state, []):
            for need in action.needs:
                found = walk(need, [*trail, state], [*via, action.key])
                if found:
                    return found
        return []

    return walk(GOAL, [], [])


def minimal_breaks(have: frozenset[str]) -> list[list[str]]:
    """Every smallest subset of RELAXABLE under which GOAL is reachable from `have`."""
    for size in range(len(RELAXABLE) + 1):
        hits = [list(combo) for combo in itertools.combinations(RELAXABLE, size) if plan(have, frozenset(combo))["reaches_goal"]]
        if hits:
            return hits
    return []


def analysis(have: frozenset[str]) -> dict[str, Any]:
    strict = plan(have, frozenset())
    breaks = minimal_breaks(have)
    per_single = {key: plan(have, frozenset({key})) for key in RELAXABLE}
    return {
        "strict_rule_set": {**strict, "cycle": cycle(have, frozenset())},
        "minimal_breaks": [
            {
                "inputs": combo,
                "authorities": sorted({BY_KEY[key].authority for key in combo}),
                "order": plan(have, frozenset(combo))["order"],
                "authorities_along_the_order": sorted({BY_KEY[key].authority for key in plan(have, frozenset(combo))["order"]}),
            }
            for combo in breaks
        ],
        "each_input_alone": {key: {"reaches_goal": row["reaches_goal"], "order": row["order"], "blocked_at_stop": row["blocked_at_stop"]} for key, row in per_single.items()},
        "irreducible_owner_inputs": sorted({key for combo in breaks for key in combo if BY_KEY[key].authority == OWNER and all(key in other for other in breaks)}),
        "machine_only_path_exists": bool(breaks) and any(all(BY_KEY[key].authority != OWNER for key in combo) for combo in breaks),
    }


def canonical(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def model() -> dict[str, Any]:
    """The committed packet: the model and what search derives from the fully open state."""
    return {
        "schema": SCHEMA,
        "generated_by": GENERATED_BY,
        "purpose": "state the circular validation/rehearsal blocker as actions with preconditions, and derive the smallest lawful inputs that break it; execute nothing",
        "open_state": "no state held: the baseline the wave-28 verifier describes, where exact-head validation is completed red and no close-order rehearsal is validation-bearing",
        "states": [{"key": s.key, "what": s.what, "read_by": s.read_by} for s in STATES],
        "actions": [
            {"key": a.key, "command": a.command, "authority": a.authority, "needs": list(a.needs), "gives": list(a.gives), "voids": list(a.voids), "commits": a.commits, "rule": a.rule}
            for a in ACTIONS
        ],
        "relaxable_inputs": list(RELAXABLE),
        "derived_from_the_open_state": analysis(frozenset()),
        "forbidden_breaks": list(FORBIDDEN_BREAKS),
        "validation_log_placement": {
            "rule": "the admission log names HEAD and the admission refuses a dirty tree, so the log is ignored by git or outside the checkout, and is archived only after the cascade it admits has been admitted",
            "asked_by": "python3 scripts/circular_validation_rehearsal_breaker.py --log-placement FILE",
        },
        "live_state_is_not_stored": "python3 scripts/circular_validation_rehearsal_breaker.py --status replans from this checkout; no live fact is in this packet",
        "execution": {"rehearsal_run": False, "validation_run": False, "tests_run_by_the_generator": False, "network_used": False, "pins_records_or_allowlist_edited": False},
        "not_decided_by_this_lane": NOT_DECIDED,
        "decision_entry_policy": "no docs/DECISIONS.md entry is added in this worker lane: the append would move the post-delete rehearsal's next-free-entry input. Each deviation and methodology action above carries its own entry when it is taken.",
    }


def render(report: dict[str, Any]) -> str:
    derived = report["derived_from_the_open_state"]
    actions = {row["key"]: row for row in report["actions"]}
    lines = [
        "# Circular validation/rehearsal blocker: what breaks it",
        "",
        "<!-- Rendered by scripts/circular_validation_rehearsal_breaker.py from breaker.json. Do not edit. -->",
        "",
        "Procedural analysis only. It runs no rehearsal, validation or test, edits no pin, record or allowlist, and chooses no " + ", ".join(report["not_decided_by_this_lane"]) + " question. Live state is not stored here: `python3 scripts/circular_validation_rehearsal_breaker.py --status` replans from the checkout.",
        "",
        "## The circle under the strict rules",
        "",
        f"Reaches the goal with no deviation and no owner input: **{str(derived['strict_rule_set']['reaches_goal']).lower()}**. One cycle found by search; each line is *state <- the action that makes it*, and that action needs the state on the next line (the last needs the first):",
        "",
    ]
    lines.extend(f"- `{key}`" for key in derived["strict_rule_set"]["cycle"])
    lines.extend(["", "Usable actions at the stop, and what each lacks:", ""])
    for row in derived["strict_rule_set"]["blocked_at_stop"]:
        lines.append(f"- `{row['action']}` lacks " + ", ".join(f"`{key}`" for key in row["lacks"]))
    lines.extend(["", "## Smallest lawful breaks", ""])
    lines.append(f"A machine-only path exists: **{str(derived['machine_only_path_exists']).lower()}**. Owner inputs present in every smallest break: " + (", ".join(f"`{key}`" for key in derived["irreducible_owner_inputs"]) or "none") + ".")
    for index, row in enumerate(derived["minimal_breaks"], 1):
        lines.extend(["", f"Break {index}: " + " + ".join(f"`{key}`" for key in row["inputs"]) + ". Order of actions:", ""])
        for step, key in enumerate(row["order"], 1):
            action = actions[key]
            lines.append(f"{step}. **{key}** ({action['authority']}) — {action['command']}")
            lines.append(f"   - {action['rule']}")
    machine_first = [key for key in RELAXABLE if actions[key]["authority"] != OWNER]
    lines.extend(["", "Before any owner input, the non-owner inputs (" + ", ".join(f"`{key}`" for key in machine_first) + ") allow only this much, in this order, and no validation after it is green:", ""])
    without_owner = plan(frozenset(), frozenset(machine_first))
    lines.extend(f"{step}. `{key}`" for step, key in enumerate(without_owner["order"], 1))
    lines.extend(["", "Each relaxable input taken alone:", ""])
    for key, row in derived["each_input_alone"].items():
        lines.append(f"- `{key}` alone reaches the goal: **{str(row['reaches_goal']).lower()}**" + ("" if row["reaches_goal"] else "; stops with " + "; ".join(f"`{b['action']}` lacking " + ", ".join(f"`{k}`" for k in b["lacks"]) for b in row["blocked_at_stop"])))
    lines.extend(["", "## Cuts that are refused", ""])
    for row in report["forbidden_breaks"]:
        lines.append(f"- `{row['id']}`: {row['why']}. Refused by `{row['refused_by']}`.")
    lines.extend(
        [
            "",
            "## Where the admission log may be",
            "",
            report["validation_log_placement"]["rule"][0].upper() + report["validation_log_placement"]["rule"][1:] + f". Ask with `{report['validation_log_placement']['asked_by']}`.",
            "",
            "## Limits",
            "",
            "The model is this lane's reading of the rules each action cites; a rule read wrongly here is a defect of the model, not a change of the rule. A reachable goal is a plan, not evidence that any step holds when run. " + report["decision_entry_policy"][0].upper() + report["decision_entry_policy"][1:],
            "",
        ]
    )
    return "\n".join(lines)


def _pins(root: Path, rel: str, pattern: re.Pattern[str]) -> list[list[int]]:
    path = root / rel
    return [[int(group) for group in match.groups()] for match in pattern.finditer(path.read_text())] if path.is_file() else []


def live_state(root: Path) -> dict[str, Any]:
    """Cheap committed facts of this checkout. Runs no gate, test, rehearsal or validation."""
    drift = held_packet.rehearsal_input_drift(root)
    rehearsal_path = root / held_packet.REHEARSAL
    recorded = list(wording.refusal_counts(json.loads(rehearsal_path.read_text()))["retain"]) if rehearsal_path.is_file() else None
    retain_pins = {rel: _pins(root, rel, _RETAIN_PIN) for rel in HELD_PIN_TESTS}
    pins_equal = recorded is not None and all(pins and all(pin == recorded for pin in pins) for pins in retain_pins.values())
    count_pins = [pin[0] for pin in _pins(root, WAIVER_COUNT_TEST, _WAIVER_COUNT_PIN)]
    allowlist = len(secret_scan.ALLOWLIST)
    upstream = held_readiness.upstream_rehearsal_precondition_problems(root)
    facts = {
        "held-rehearsal-inputs-current": {"holds": not drift["stale"], "evidence": {"programs": drift["programs"], "report_files": drift["report_files"]}},
        "retain-pins-equal-the-record": {"holds": pins_equal, "evidence": {"recorded_retain": recorded, "pins": retain_pins}},
        "waiver-count-control-equals-the-allowlist": {"holds": bool(count_pins) and all(pin == allowlist for pin in count_pins), "evidence": {"allowlist_entries": allowlist, "pins": count_pins}},
        "post-delete-record-validation-bearing": {"holds": not upstream["post-delete-rehearsal"], "evidence": upstream["post-delete-rehearsal"]},
        "runbook-record-current": {"holds": not upstream["runbook-rehearsal"], "evidence": upstream["runbook-rehearsal"]},
        "waiver-owner-package-current": {"holds": not upstream["waiver-owner-package"], "evidence": upstream["waiver-owner-package"]},
    }
    # Downstream records are of a tree only while the records before them stand.
    if not facts["post-delete-record-validation-bearing"]["holds"]:
        for key in ("runbook-record-current", "waiver-owner-package-current"):
            if facts[key]["holds"]:
                facts[key] = {"holds": False, "evidence": ["its own check passes, but it is downstream of a post-delete record that is not validation-bearing and is retaken after it"]}
    return facts


def status(root: Path) -> dict[str, Any]:
    facts = live_state(root)
    have = frozenset(key for key, row in facts.items() if row["holds"])
    not_asked = [key for key in STATE_KEYS if key not in facts]
    return {
        "schema": "vernier.circular-validation-rehearsal-breaker-status/1",
        "head_commit": subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=False).stdout.strip(),
        "facts": facts,
        "states_not_asked_and_taken_as_open": not_asked,
        "derived": analysis(have),
        "not_decided": NOT_DECIDED,
        "note": "a plan from committed facts; no gate, test, rehearsal or validation was run to produce it",
    }


def log_placement_problems(root: Path, log: Path) -> list[str]:
    """Why a validation log at `log` cannot be the admission log of the checkout at `root`."""
    root = root.resolve()
    log = log.resolve()
    if not log.is_file():
        return [f"{log} is not a file"]
    try:
        rel = log.relative_to(root).as_posix()
    except ValueError:
        return []

    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)

    if git("ls-files", "--error-unmatch", "--", rel).returncode == 0:
        return [f"{rel} is tracked: the commit that carries it is not the commit it validated, so its head can never be the checkout HEAD"]
    if git("check-ignore", "-q", "--", rel).returncode != 0:
        return [f"{rel} is untracked and not ignored: the admission refuses the dirty tree it makes; write it under an ignored path or outside the checkout"]
    return []


def write(root: Path) -> int:
    report = model()
    (root / OUT_DIR).mkdir(parents=True, exist_ok=True)
    (root / JSON_PATH).write_text(canonical(report))
    (root / MD_PATH).write_text(render(report))
    print(f"circular-validation-rehearsal-breaker: wrote {JSON_PATH} and {MD_PATH}; nothing executed.")
    return 0


def check(root: Path) -> int:
    report = model()
    problems = []
    if not (root / JSON_PATH).is_file() or (root / JSON_PATH).read_text() != canonical(report):
        problems.append(f"{JSON_PATH} is not the generated model")
    if not (root / MD_PATH).is_file() or (root / MD_PATH).read_text() != render(report):
        problems.append(f"{MD_PATH} is not the rendering of {JSON_PATH}")
    for problem in problems:
        print(f"circular-validation-rehearsal-breaker: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("circular-validation-rehearsal-breaker: packet current; nothing executed.")
    return 0


def print_status(root: Path, as_json: bool) -> int:
    report = status(root)
    derived = report["derived"]
    if as_json:
        print(canonical(report), end="")
    else:
        for key, row in report["facts"].items():
            print(f"  {'holds' if row['holds'] else 'OPEN '}  {key}")
        strict = derived["strict_rule_set"]
        print(f"circular-validation-rehearsal-breaker: strict rules reach the goal: {str(strict['reaches_goal']).lower()}" + ("" if not strict["cycle"] else "; cycle: " + " | needs ".join(strict["cycle"])))
        for row in derived["minimal_breaks"]:
            print("  smallest break: " + (" + ".join(row["inputs"]) or "none needed") + "; order: " + " -> ".join(row["order"]))
        print("  owner inputs in every smallest break: " + (", ".join(derived["irreducible_owner_inputs"]) or "none") + ". NOT DECIDED here.")
    # 0: the goal is reachable with no deviation and no owner input; 1: something is owed.
    return 0 if derived["strict_rule_set"]["reaches_goal"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--status", action="store_true")
    mode.add_argument("--log-placement", type=Path, metavar="FILE")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.write:
        return write(root)
    if args.check:
        return check(root)
    if args.status:
        return print_status(root, args.json)
    problems = log_placement_problems(root, args.log_placement)
    for problem in problems:
        print(f"circular-validation-rehearsal-breaker: {problem}", file=sys.stderr)
    if not problems:
        print("circular-validation-rehearsal-breaker: the log's place does not prevent admission; its content is asked by the admission gate.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
