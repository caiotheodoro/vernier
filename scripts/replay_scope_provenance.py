"""Heavyweight-replay scope provenance control: machine-pin what the offline pass excludes.

Wave-25 verifier findings N3/N5: h2 raw-corpus replay and DINOv2 re-extraction remain outside
the offline deterministic pass, and positive fixed points are not validation-green evidence.
Those exclusions are real and intentional, but before this control they were carried only by
the `slow` flags inside `scripts/check_deterministic_artifacts.py` and by prose habit. Nothing
failed if a future edit deleted one of the heavyweight members from the gate entirely, dropped
its `slow` flag into the plain pass, weakened its argv (for example the `--n 10000` replay
size), or let `docs/REPRODUCTION.md` lose the sentences that say the offline path does not run
these halves. A reproduction claim quoting the plain pass would then silently drop its scope.

This module derives the live scope from the gate itself and byte-pins it, with invariants, in
`docs/observations/replay-scope-provenance/scope.json` and its `.md` rendering:

- every pinned heavyweight member must still exist in the gate;
- every one must still be excluded from the plain (non-`--slow`) selection, and the plain
  pass's loud `not run` list must still name each of them — the skip may not go silent;
- each heavyweight member's argv and outputs are digest-pinned, so weakening the replay
  command fails here before it can be quoted;
- the full non-slow generator/numeric surface is pinned by name, so moving coverage into or
  out of the plain pass is always a deliberate, visible act;
- `docs/REPRODUCTION.md` must still carry the exact scope sentences the artifact pins;
- the artifact states, machine-readably, that neither this control nor any positive fixed
  point is validation-green evidence (N5), and that passing it says nothing about the
  scientific correctness of the heavyweight halves — only that the exclusion is honestly
  carried and cannot be lost without a refusal.

    python3 scripts/replay_scope_provenance.py --write
    python3 scripts/replay_scope_provenance.py --check
    python3 scripts/replay_scope_provenance.py --summary
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
GATE_PATH = "scripts/check_deterministic_artifacts.py"
OUT_JSON = "docs/observations/replay-scope-provenance/scope.json"
OUT_MD = "docs/observations/replay-scope-provenance/scope.md"
SCHEMA = "vernier.replay-scope-provenance/1"

# The heavyweight scientific halves the plain offline pass intentionally does not run
# (wave-25 verifier N3). If one of these names ever leaves the gate, or stops being slow,
# or its argv/outputs move, `--check` refuses and the artifact cannot be quietly regenerated
# without a decision to change the scope.
PINNED_GENERATORS = ("h2-replay-S10k-U", "h2-replay-S10k-S")
PINNED_NUMERIC = ("dinov2-reextraction",)

# Exact sentences in docs/REPRODUCTION.md that carry the scope. Losing or rewording one fails
# `--check`; a deliberate rewording re-pins here, in the open, with a decision entry.
PROSE_PINS: tuple[tuple[str, str], ...] = (
    (
        "docs/REPRODUCTION.md",
        "The registered H2 records can be recomputed offline from their committed judge\n"
        "responses with `make h2-replay` (minutes per arm)",
    ),
    (
        "docs/REPRODUCTION.md",
        "`python3 scripts/check_dinov2_reextraction.py` re-runs the backbone over the network",
    ),
)

N5_STATEMENT = (
    "passing this control is not validation-green evidence: it proves only that the "
    "heavyweight exclusions are present, slow, digest-pinned and prose-carried; it says "
    "nothing about whether the h2 replays or the DINOv2 re-extraction would agree if run, "
    "and no positive fixed point anywhere in this repository is hosted validation evidence"
)


class ScopeError(RuntimeError):
    """The gate or the prose no longer carries the pinned heavyweight scope."""


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_gate(root: Path) -> Any:
    """Import the deterministic gate module by path, so this control reads the same object
    the gate runs, never a copy of its tables."""
    path = root / GATE_PATH
    if not path.is_file():
        raise ScopeError(f"{GATE_PATH} is missing: the gate this control pins does not exist")
    spec = importlib.util.spec_from_file_location("vernier_check_deterministic_artifacts", path)
    if spec is None or spec.loader is None:
        raise ScopeError(f"{GATE_PATH} cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclass introspection needs the module registered
    spec.loader.exec_module(module)
    return module


def _member_record(kind: str, name: str, argv: tuple[str, ...], outputs: tuple[str, ...], slow: bool) -> dict[str, Any]:
    return {
        "argv": list(argv),
        "argv_sha256": _sha256_text("\x00".join(argv)),
        "kind": kind,
        "name": name,
        "outputs": list(outputs),
        "outputs_sha256": _sha256_text("\x00".join(outputs)),
        "slow": slow,
    }


def derive_scope(root: Path) -> tuple[dict[str, Any], list[str]]:
    """Recompute the live heavyweight scope from the gate and the prose. Returns the scope
    record and the list of invariant violations (empty when the scope is honestly carried)."""
    gate = load_gate(root)
    generators = {g.name: g for g in gate.GENERATORS}
    numerics = {n.name: n for n in gate.NUMERIC_CHECKS}
    problems: list[str] = []

    pinned: list[dict[str, Any]] = []
    for name in PINNED_GENERATORS:
        gen = generators.get(name)
        if gen is None:
            problems.append(f"{name}: no longer exists in the deterministic gate; the exclusion is lost, not carried")
            continue
        pinned.append(_member_record("generator", name, gen.argv, gen.outputs, gen.slow))
    for name in PINNED_NUMERIC:
        num = numerics.get(name)
        if num is None:
            problems.append(f"{name}: no longer exists in the deterministic gate; the exclusion is lost, not carried")
            continue
        pinned.append(_member_record("numeric", name, num.argv, (), num.slow))

    # The plain pass selects exactly the members the gate would select with no `--slow` and no
    # `--only`: `args.slow or not g.slow` with args.slow False reduces to `not g.slow`.
    plain_generators = sorted(g.name for g in gate.GENERATORS if not g.slow)
    plain_numerics = sorted(n.name for n in gate.NUMERIC_CHECKS if not n.slow)
    plain_skip = sorted(
        [g.name for g in gate.GENERATORS if g.slow] + [n.name for n in gate.NUMERIC_CHECKS if n.slow]
    )
    for record in pinned:
        name = record["name"]
        if not record["slow"]:
            problems.append(f"{name}: no longer slow; it has moved into the plain offline pass without a scope decision")
        if name in plain_generators or name in plain_numerics:
            problems.append(f"{name}: selected by the plain pass; the offline exclusion is lost")
        if name not in plain_skip:
            problems.append(f"{name}: absent from the plain pass's loud `not run` list; the skip has gone silent")

    prose_results = []
    for rel, phrase in PROSE_PINS:
        path = root / rel
        present = path.is_file() and phrase in path.read_text(encoding="utf-8")
        prose_results.append({"file": rel, "phrase_sha256": _sha256_text(phrase), "phrase": phrase, "present": present})
        if not present:
            problems.append(f"{rel}: the pinned scope sentence is gone or reworded; reproduction prose no longer carries the exclusion")

    scope = {
        "schema": SCHEMA,
        "generated_by": GATE_PATH + " introspected by scripts/replay_scope_provenance.py",
        "n5_boundary": N5_STATEMENT,
        "pinned_heavyweight_members": pinned,
        "plain_pass": {
            "non_slow_generators": plain_generators,
            "non_slow_generator_count": len(plain_generators),
            "non_slow_numeric_checks": plain_numerics,
            "loudly_skipped_in_plain_pass": plain_skip,
        },
        "prose_pins": prose_results,
    }
    return scope, problems


def render_json(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def render_md(record: dict[str, Any]) -> str:
    lines = [
        "# Heavyweight-replay scope provenance",
        "",
        "Machine-generated by `scripts/replay_scope_provenance.py`; do not edit by hand.",
        "Wave-25 verifier findings N3/N5: h2 raw-corpus replay and DINOv2 re-extraction are",
        "outside the plain offline deterministic pass, and no positive fixed point is",
        "validation-green evidence. This artifact byte-pins that scope so it cannot be lost",
        "without a refusal.",
        "",
        "## Pinned heavyweight members (excluded from the plain pass)",
        "",
        "| member | kind | slow | argv sha256 |",
        "|---|---|---|---|",
    ]
    for member in record["pinned_heavyweight_members"]:
        lines.append(f"| `{member['name']}` | {member['kind']} | {member['slow']} | `{member['argv_sha256'][:16]}` |")
    lines += [
        "",
        "## Plain-pass surface",
        "",
        f"- non-slow generators ({record['plain_pass']['non_slow_generator_count']}): "
        + ", ".join(f"`{n}`" for n in record["plain_pass"]["non_slow_generators"]),
        "- non-slow numeric checks: " + ", ".join(f"`{n}`" for n in record["plain_pass"]["non_slow_numeric_checks"]),
        "- loudly skipped (`not run`) in the plain pass: "
        + ", ".join(f"`{n}`" for n in record["plain_pass"]["loudly_skipped_in_plain_pass"]),
        "",
        "## Prose pins",
        "",
    ]
    for pin in record["prose_pins"]:
        lines.append(f"- `{pin['file']}` carries the pinned scope sentence: {pin['present']}")
    lines += [
        "",
        "## Boundary",
        "",
        record["n5_boundary"] + ".",
        "",
    ]
    return "\n".join(lines)


def build(root: Path) -> tuple[str, str, list[str]]:
    scope, problems = derive_scope(root)
    if problems:
        raise ScopeError("; ".join(problems))
    return render_json(scope), render_md(scope), problems


def write(root: Path) -> None:
    json_text, md_text, _ = build(root)
    for rel, text in ((OUT_JSON, json_text), (OUT_MD, md_text)):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"replay-scope-provenance: wrote {rel}")


def check(root: Path) -> list[str]:
    """Zero reasons when the committed artifacts are what the live gate and prose give now."""
    try:
        json_text, md_text, _ = build(root)
    except ScopeError as exc:
        return [str(exc)]
    reasons = []
    for rel, text in ((OUT_JSON, json_text), (OUT_MD, md_text)):
        path = root / rel
        if not path.is_file():
            reasons.append(f"{rel} is missing; run scripts/replay_scope_provenance.py --write")
        elif path.read_text(encoding="utf-8") != text:
            reasons.append(f"{rel} is stale or hand-edited; regenerate with --write under a decision")
    return reasons


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.write:
        try:
            write(root)
        except ScopeError as exc:
            print(f"replay-scope-provenance: REFUSING to write: {exc}", file=sys.stderr)
            return 1
        return 0
    if args.summary:
        scope, problems = derive_scope(root)
        for member in scope["pinned_heavyweight_members"]:
            print(f"{member['name']}: {member['kind']}, slow={member['slow']}")
        print(f"plain pass: {scope['plain_pass']['non_slow_generator_count']} byte generators; "
              f"skipped loudly: {scope['plain_pass']['loudly_skipped_in_plain_pass']}")
        for problem in problems:
            print(f"VIOLATION: {problem}", file=sys.stderr)
        return 1 if problems else 0
    reasons = check(root)
    if reasons:
        for reason in reasons:
            print(f"replay-scope-provenance: STALE {reason}", file=sys.stderr)
        return 1
    print("replay-scope-provenance: the heavyweight exclusions are present, slow, digest-pinned and prose-carried")
    return 0


if __name__ == "__main__":
    sys.exit(main())
