"""The owner's decision on D186's candidate refusals, as a package that can be run. Adopts nothing.

`docs/boundary/REGISTERED-BOUNDARY-SURVIVORS.md` (D186) measured six candidate refusals beside the
registered-boundary gate and left three questions to the owner: whether to adopt the two read
candidates that refuse nothing in the committed tree, whether to adopt the `getattr` and
child-process candidates with their declarations, and what should hold a verdict stated in
words. This script changes neither the gate nor a candidate. It builds, by program, the gate
each choice would produce, runs it, and writes down what the choice costs and what it leaves.

D186 called the first choice "a rule 24". D188 has since given that number to another rule, so
the rule rehearsed here is called rule 25.

What is built. The candidates' source is taken from `scripts/boundary_survivor_prototypes.py`
as committed and appended to the gate's source with a table of declarations (one per standing
call of the `getattr` and child-process candidates) and a table of pins (one digest per standing
clause of a prose candidate, per file). A finding of the appended rule carries the candidate's
name, so one run of the gate with every candidate appended says what each subset would refuse.

What is run.

- **migration**: that gate on the fuzzer's whole corpus, on the third lists, and on the attack
  lists of `scripts/registered_boundary_adoption_attacks.py`. The gate's own part must decide
  every mutant as the committed fuzz report says, and each candidate's part is compared with
  what the committed survivors report says the candidate refuses.
- **rollback**: in a scratch repository made of the tracked files, each choice is written into
  the gate, run from the command line with and without its declarations, committed, reverted,
  and the tree compared with the tree before. One leak the rule refuses is written in before the
  revert, to show what a rollback lets back in.
- **history**: the pins a prose candidate would have needed at each integrated head, and how many
  changed between one head and the next.

    python3 scripts/boundary_adoption_package.py --write | (nothing: compare)
    python3 scripts/boundary_adoption_package.py patch --option A|B|A+B|C1|C2   # the diff to the gate, to stdout
    python3 scripts/boundary_adoption_package.py provenance [--write]            # the cheap provenance cascade only

Writes `docs/boundary/BOUNDARY-ADOPTION-DECISION.{json,md}` and, as generated provenance,
`docs/boundary/BOUNDARY-ADOPTION-PROVENANCE.{json,md}`. The adoption record holds no boolean: it is
a dated record under `docs/`, and it states no verdict. The provenance record puts the immutable
figures paragraph of the decision entry beside the current generated paragraph; it does not edit
the old entry to make them agree.
"""

from __future__ import annotations

import argparse
import ast
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import boundary_survivor_prototypes as proto  # noqa: E402
import check_registered_boundaries as gate  # noqa: E402
import fuzz_registered_boundaries as fuzz  # noqa: E402
import registered_boundary_adoption_attacks as attacks  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parent.parent
SELF = "scripts/boundary_adoption_package.py"
GATE = "scripts/check_registered_boundaries.py"
ATTACKS = "scripts/registered_boundary_adoption_attacks.py"
REPORT_JSON = "docs/boundary/BOUNDARY-ADOPTION-DECISION.json"
REPORT_MD = "docs/boundary/BOUNDARY-ADOPTION-DECISION.md"
PROVENANCE_JSON = "docs/boundary/BOUNDARY-ADOPTION-PROVENANCE.json"
PROVENANCE_MD = "docs/boundary/BOUNDARY-ADOPTION-PROVENANCE.md"
SCHEMA = "vernier.boundary_adoption_decision/1"
PROVENANCE_SCHEMA = "vernier.boundary_adoption_provenance/1"
DECISIONS = "docs/DECISIONS.md"
# The entry of docs/DECISIONS.md this package is entered under, named by a phrase of its heading and not by its number:
# an integration that renumbers the entry does not make the record stale. A test holds the phrase to one heading.
DECISION = "the owner's package on D186's candidate refusals"
# The entry that discloses the generated-provenance control, also named by a phrase so an integration can renumber it.
PROVENANCE_DECISION = "generated provenance for the boundary adoption decision"
RULE = "rule 25"
# The commit that added ATTACKS and nothing else, before this file existed.
ATTACKS_COMMIT = "56468331bf75a1695ee193bb3357836d5f964bd7"

READ_PAIR = ("read-data-path-closed", "read-mixed-narrowed")
DECLARED_PAIR = ("read-getattr-normal", "read-subprocess-closed")
OPTIONS: dict[str, tuple[str, ...]] = {
    "A": READ_PAIR,
    "B": DECLARED_PAIR,
    "A+B": (*READ_PAIR, *DECLARED_PAIR),
    "C1": ("prose-clause-closed",),
    "C2": ("prose-argument-closed",),
    "A+B+C1": (*READ_PAIR, *DECLARED_PAIR, "prose-clause-closed"),
}
THIRD_LISTS: tuple[str, ...] = ("prose-heldout-3", "prose-neutral-3", "read-heldout-3", "read-benign-3")
OPTION_WHAT: dict[str, str] = {
    "A": "D186's first question: the two read candidates with no standing finding",
    "B": "D186's second question: the getattr normal form and the child-process rule, with a declaration for each standing call",
    "A+B": "both read questions answered yes",
    "C1": "D186's third question, second option: every un-negated clause that names a failed hypothesis pinned by digest",
    "C2": "the same with the narrower candidate, where the name opens or closes the clause",
    "A+B+C1": "everything that can be adopted with no file in the tree reworded",
}
# The integrated heads the pins' history is read at, oldest first.
INTEGRATED_HEADS: tuple[tuple[str, str], ...] = (
    ("w6", "c96135c127d0e735f4126f28924056169064436f"), ("w7", "72dfe94372da67a33f5a37ca679a09167b69e2da"),
    ("w8", "7a4da8d5ff007a04291a426e7160d2c71df9c875"), ("w9", "d649a6cbc911effc341b03667946b882b184473b"),
    ("w10", "e45674f648fa67e6d2f6312a7bb1c3ecf9f986ed"), ("w11", "6ebe5cc6d7714dc1c66ac88b556f2e5593756571"),
    ("w12", "617f0d53954f47e08e66c3b22538c54e5fc51231"),
)
_TAG = re.compile(r"\[rule 25: ([a-z-]+)(, stale)?\] ")
_PIN_TEST = "tests/test_fuzz_registered_boundaries.py::test_the_gate_is_the_one_the_second_lists_were_written_against_or_an_entry_says_what_changed_it"


def _sha(root: Path, rel: str) -> str:
    return hashlib.sha256((root / rel).read_bytes()).hexdigest()


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


# --- the gate each choice would produce --------------------------------------------------------

def candidate_section(root: Path) -> str:
    """The candidates as committed, with `gate.` taken off: inside the gate they are the gate's own names."""
    source = (root / proto.SELF).read_text()
    section = source[source.index("_FAILED = "):source.index("PROSE_CANDIDATES: dict")]
    names = {n.name for n in ast.parse(section).body if isinstance(n, ast.FunctionDef)}
    names |= {t.id for n in ast.parse(section).body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    clash = sorted(names & set(vars(gate)))
    if clash:
        raise RuntimeError(f"the candidates define names the gate already has: {clash}")
    return re.sub(r"\bgate\.", "", section)


_BLOCK_TAIL = '''
_RULES_25 = {
    "prose-clause-closed": prose_clause_closed, "prose-argument-closed": prose_argument_closed,
    "read-data-path-closed": read_data_path_closed, "read-mixed-narrowed": read_mixed_narrowed,
    "read-getattr-normal": read_getattr_normal, "read-subprocess-closed": read_subprocess_closed,
}
_FOUND_25: dict[tuple[str, str], tuple[str, tuple[str, ...]]] = {}


def _found_25(name: str, rel: str, text: str) -> tuple[str, ...]:
    """A candidate on one file's text; the first text seen of a file is kept, so an unchanged file is read once."""
    kept = _FOUND_25.get((name, rel))
    if kept is not None and kept[0] == text:
        return kept[1]
    try:
        found = tuple(_RULES_25[name](text))
    except SyntaxError:
        found = ("does not parse as Python",)
    if kept is None:
        _FOUND_25[(name, rel)] = (text, found)
    return found


def check_adopted_25(root: Path, tracked: list[str]) -> list[str]:
    """Rule 25: each adopted candidate on the files it reads, less what DECLARED_25 lists; a listed thing that is gone is a finding."""
    findings = []
    sources = [s for s in _expand(root, tracked, VERDICT_PATH_SOURCES) if s.endswith(".py")]
    prose = [p for p in prose_files(tracked) if (root / p).is_file()]
    for name in ADOPTED_25:
        is_prose = name.startswith("prose")
        files = prose if is_prose else sources
        declared = DECLARED_25.get(name, {})
        for rel in sorted({*files, *declared}):
            left = dict(declared.get(rel, {}))
            found = _found_25(name, rel, (root / rel).read_text(errors="replace")) if rel in files else ()
            for finding in found:
                key = hashlib.sha256(finding.encode()).hexdigest() if is_prose else finding
                if left.get(key, 0) > 0:
                    left[key] -= 1
                else:
                    findings.append(f"{rel}: [rule 25: {name}] {finding}")
            for key, count in sorted(left.items()):
                if count > 0:
                    findings.append(f"{rel}: [rule 25: {name}, stale] DECLARED_25 lists {count} more of `{key[:80]}` than the file holds; remove the entry")
    return findings


_audit_before_25 = audit


def audit(root: Path, tracked: list[str]) -> tuple[dict[str, Any], list[str]]:  # noqa: F811
    payload, findings = _audit_before_25(root, tracked)
    return payload, [*findings, *check_adopted_25(root, tracked)]  # the report's own list of findings is left as the rules before left it


'''


def adoption_block(root: Path, adopted: tuple[str, ...], declared: dict[str, dict[str, dict[str, int]]]) -> str:
    """What is appended to the gate for the candidates in `adopted`, with the declarations it is handed."""
    table = {name: declared[name] for name in adopted if declared.get(name)}
    head = [
        f"# --- {RULE}: generated by {SELF} for a rehearsal; not adopted " + "-" * 20,
        "from collections.abc import Iterator  # noqa: E402",
        "",
        f"ADOPTED_25: tuple[str, ...] = {adopted!r}",
        "# What each adopted candidate refuses in the tree as committed and is told to let stand: per source, the call as the",
        "# candidate prints it; per prose file, the SHA-256 of the clause. Each with the number of times it stands there.",
        "DECLARED_25: dict[str, dict[str, dict[str, int]]] = " + json.dumps(table, indent=4, sort_keys=True, ensure_ascii=False),
        "",
        "",
    ]
    return "\n".join(head) + candidate_section(root) + _BLOCK_TAIL.lstrip("\n")


def patched_source(root: Path, adopted: tuple[str, ...], declared: dict[str, dict[str, dict[str, int]]]) -> str:
    source = (root / GATE).read_text()
    marker = '\nif __name__ == "__main__":\n'
    if source.count(marker) != 1:
        raise RuntimeError("the gate's source does not end the way this script expects")
    at = source.index(marker)
    return source[:at] + "\n\n" + adoption_block(root, adopted, declared) + source[at + 1:]


def load_patched(root: Path, source: str) -> types.ModuleType:
    name = f"check_registered_boundaries_adopted_{_digest(source)[:8]}"
    module = types.ModuleType(name)
    module.__file__ = str(root / GATE)
    sys.modules[name] = module  # dataclasses look their module up here
    exec(compile(source, f"{GATE} with {RULE}", "exec"), module.__dict__)
    return module


# --- what stands in the tree -------------------------------------------------------------------

def standing(root: Path, tracked: list[str]) -> dict[str, dict[str, list[str]]]:
    """Each candidate's findings on the tree with nothing changed, per file."""
    sources = [s for s in gate._expand(root, tracked, gate.VERDICT_PATH_SOURCES) if s.endswith(".py")]
    prose = [p for p in gate.prose_files(tracked) if (root / p).is_file()]
    found: dict[str, dict[str, list[str]]] = {}
    for name in proto.CANDIDATES:
        rule = proto.PROSE_CANDIDATES.get(name) or proto.READ_CANDIDATES[name]
        for rel in (prose if name in proto.PROSE_CANDIDATES else sources):
            here = rule((root / rel).read_text(errors="replace"))
            if here:
                found.setdefault(name, {})[rel] = here
    return found


def declarations(found: dict[str, dict[str, list[str]]]) -> dict[str, dict[str, dict[str, int]]]:
    """The table that lets every standing finding stand: calls as printed for the read candidates, digests for the prose ones."""
    table: dict[str, dict[str, dict[str, int]]] = {}
    for name, by_file in found.items():
        for rel, here in by_file.items():
            keys = [_digest(f) if name in proto.PROSE_CANDIDATES else f for f in here]
            table.setdefault(name, {})[rel] = dict(sorted(Counter(keys).items()))
    return table


def half(declared: dict[str, dict[str, dict[str, int]]], adopted: tuple[str, ...]) -> tuple[dict[str, dict[str, dict[str, int]]], int, int]:
    """A migration stopped half way: of the declarations `adopted` needs, taken one standing finding at a time in sorted
    order, the first, third, fifth and so on are kept and the others withheld. Returns the table kept and the two counts."""
    kept: dict[str, dict[str, dict[str, int]]] = {}
    n_kept = n_withheld = 0
    units = [(name, rel, key) for name in sorted(adopted) for rel, counts in sorted(declared.get(name, {}).items())
             for key, count in sorted(counts.items()) for _ in range(count)]
    for index, (name, rel, key) in enumerate(units):
        if index % 2 == 0:
            by_key = kept.setdefault(name, {}).setdefault(rel, {})
            by_key[key] = by_key.get(key, 0) + 1
            n_kept += 1
        else:
            n_withheld += 1
    return kept, n_kept, n_withheld


def _sites(root: Path, found: dict[str, dict[str, list[str]]]) -> list[dict[str, Any]]:
    """Where each standing call of a declared candidate is, by line."""
    sites = []
    for name in DECLARED_PAIR:
        for rel, here in sorted(found.get(name, {}).items()):
            tree = ast.parse((root / rel).read_text())
            for finding in here:
                call = finding[1:finding.index("`: ")]
                lines = sorted({n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n)[:160] == call})
                sites.append({"candidate": name, "source": rel, "lines": lines, "call": call, "finding": finding})
    return sites


# --- migration: the gate with every candidate appended, on every mutant --------------------------

def _third_and_attack_mutants(root: Path, seed: int) -> list[fuzz.Mutant]:
    mutants = proto._heldout_3_mutants(root, seed)
    sources = [s for s in gate.VERDICT_PATH_SOURCES if "*" not in s]
    for family, rows in (("adoption-read-attack", [(w, line) for w, _, line in attacks.READ_ATTACKS]),
                         ("adoption-read-rewrite", [(w, line) for w, _, line in attacks.READ_REWRITES])):
        rng = fuzz._rng(seed, family)
        for what, line in rows:
            source = rng.choice(sources)
            mutants.append(fuzz.Mutant(f"{family}:{source}:{what}", family, f"{source}: {what}", (source,),
                                       fuzz._append(source, f"\n{line}\n"), control=family.endswith("rewrite")))
    for what, _, source, kind, first, second in attacks.DECLARATION_ATTACKS:
        change = fuzz._replace(source, first, second) if kind == "replace" else fuzz._append(source, first)
        mutants.append(fuzz.Mutant(f"adoption-declaration-attack:{source}:{what}", "adoption-declaration-attack", f"{source}: {what}", (source,), change))
    return mutants


def migrate(root: Path, seed: int, declared: dict[str, dict[str, dict[str, int]]]) -> list[dict[str, Any]]:
    """Every mutant under the gate with all six candidates appended: what the gate's own rules did, and which candidates refused."""
    tracked = gate.tracked_files(root)
    union = load_patched(root, patched_source(root, tuple(proto.CANDIDATES), declared))
    fuzz.accelerate(union)
    mutants = [*fuzz.generate(gate, root, tracked, seed), *_third_and_attack_mutants(root, seed)]
    rows: list[dict[str, Any]] = []
    shm = Path("/dev/shm")
    with tempfile.TemporaryDirectory(prefix="boundary-adoption-", dir=shm if shm.is_dir() else None) as name:
        tmp = Path(name)
        wanted = fuzz.mirror_set(gate, tracked)
        fuzz.build_mirror(root, tmp, wanted)
        payload, findings = union.audit(tmp, wanted)
        if findings:
            raise RuntimeError(f"the unmutated mirror has findings under the gate with {RULE}: {findings[:3]}")
        reference = union.render_json(payload)
        for mutant in mutants:
            saved = {rel: (tmp / rel).read_bytes() for rel in mutant.files}
            touched = (*mutant.files, *mutant.adds)
            crash = None
            try:
                mutant.apply(tmp)
                fuzz._forget(union, tmp, touched)
                try:
                    payload, findings = union.audit(tmp, sorted({*wanted, *mutant.adds}))
                    differs = union.render_json(payload) != reference
                except Exception as exc:  # noqa: BLE001 -- as the fuzzer: a gate that crashes refused nothing
                    findings, differs, crash = [], False, f"{type(exc).__name__}: {exc}"
            finally:
                for rel, content in saved.items():
                    (tmp / rel).write_bytes(content)
                for rel in mutant.adds:
                    (tmp / rel).unlink(missing_ok=True)
                fuzz._forget(union, tmp, touched)
            own = [f for f in findings if not _TAG.search(f)]
            tags = sorted({m.group(1) for f in findings if (m := _TAG.search(f))}, key=proto.CANDIDATES.index)
            stale = sorted({m.group(1) for f in findings if (m := _TAG.search(f)) and m.group(2)}, key=proto.CANDIDATES.index)
            rows.append({
                "id": mutant.id, "family": mutant.family, "what": mutant.what,
                "control": "yes" if mutant.control else "no",
                "gate": "gate_crashed" if crash else "refused" if own else "report_only" if differs else "passed",
                "candidates": tags, "by_a_stale_declaration": stale,
            })
    return rows


def _refused(row: dict[str, Any], adopted: tuple[str, ...]) -> bool:
    return row["gate"] == "refused" or any(c in adopted for c in row["candidates"])


# --- rollback: each choice written into a scratch repository, run, committed and reverted -------

def _run(cwd: Path, *argv: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "GIT_AUTHOR_NAME": "rehearsal", "GIT_AUTHOR_EMAIL": "rehearsal@example.invalid",
           "GIT_COMMITTER_NAME": "rehearsal", "GIT_COMMITTER_EMAIL": "rehearsal@example.invalid", "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run(list(argv), cwd=cwd, capture_output=True, text=True, check=False, env=env)


def _gate_cli(scratch: Path) -> dict[str, Any]:
    done = _run(scratch, sys.executable, GATE)
    findings = [line for line in done.stderr.splitlines() if "REFUSING" not in line]
    return {"exit": done.returncode, "findings": len(findings), "by_candidate": dict(sorted(Counter(
        m.group(1) + (" (stale)" if m.group(2) else "") if (m := _TAG.search(line)) else "the gate's own rules" for line in findings).items()))}


def _pin_test(scratch: Path) -> str:
    done = _run(scratch, sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", _PIN_TEST)
    return "passes" if done.returncode == 0 else "fails"


def rollback(root: Path, seed: int, declared: dict[str, dict[str, dict[str, int]]], rows: list[dict[str, Any]], scratch_dir: Path | None) -> dict[str, Any]:
    tracked = gate.tracked_files(root)
    by_id = {m.id: m for m in fuzz.generate(gate, root, tracked, seed)}
    with tempfile.TemporaryDirectory(prefix="boundary-rollback-", dir=scratch_dir) as name:
        scratch = Path(name)
        for rel in tracked:
            if (root / rel).is_file():
                (scratch / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(root / rel, scratch / rel)

        def git(*args: str) -> str:
            done = _run(scratch, "git", *args)
            if done.returncode != 0:
                raise RuntimeError(f"git {' '.join(args)} failed in the scratch repository: {done.stderr.strip()[:300]}")
            return done.stdout.strip()

        git("init", "-q")
        git("add", "-A")
        git("commit", "-q", "-m", "the tracked files, as they are")
        tree = git("rev-parse", "HEAD^{tree}")
        original = _sha(scratch, GATE)
        base_gate, base_test = _gate_cli(scratch), _pin_test(scratch)
        before = {"gate": base_gate, "digest_test": base_test}
        if base_gate["exit"] != 0 or base_test != "passes":
            raise RuntimeError(f"the scratch repository does not pass before anything is changed: {before}")
        options: dict[str, Any] = {}
        for option, adopted in OPTIONS.items():
            needs = {n: declared[n] for n in adopted if declared.get(n)}
            without = None
            halfway: dict[str, Any] | str = "has none"
            if needs:
                (scratch / GATE).write_text(patched_source(root, adopted, {}))
                without = _gate_cli(scratch)
                # a migration stopped half way: the rule in the gate, every second declaration not yet written
                half_table, n_kept, n_withheld = half(declared, adopted)
                (scratch / GATE).write_text(patched_source(root, adopted, half_table))
                halfway = {"declarations_written": n_kept, "declarations_withheld": n_withheld, "gate": _gate_cli(scratch)}
            (scratch / GATE).write_text(patched_source(root, adopted, declared))
            migrated = _gate_cli(scratch)
            entry: dict[str, Any] = {
                "candidates": list(adopted),
                "patched_gate_sha256": _sha(scratch, GATE),
                "without_its_declarations": without if without is not None else "has none",
                "with_half_its_declarations": halfway,
                "migrated": migrated,
                "digest_test_while_migrated": _pin_test(scratch),
            }
            git("commit", "-q", "-am", f"adopt {RULE}, option {option} (rehearsal)")
            # one leak this option refuses, written in while the rule is in force and left there across the revert
            leak = next((r for r in rows if r["id"] in by_id and r["gate"] == "passed" and r["control"] == "no"
                         and any(c in adopted for c in r["candidates"]) and not r["by_a_stale_declaration"]), None)
            if leak is not None:
                mutant = by_id[leak["id"]]
                kept = {rel: (scratch / rel).read_bytes() for rel in mutant.files}
                mutant.apply(scratch)
                with_leak = _gate_cli(scratch)
                (scratch / GATE).write_bytes((root / GATE).read_bytes())
                rolled_with_leak = _gate_cli(scratch)
                for rel, content in kept.items():
                    (scratch / rel).write_bytes(content)
                git("checkout", "--", GATE)
                entry["a_leak_left_in_across_the_rollback"] = {
                    "what": leak["what"], "gate_with_the_rule": with_leak["exit"], "gate_after_the_rollback": rolled_with_leak["exit"],
                }
            git("revert", "--no-edit", "HEAD")
            entry["after_revert"] = {
                "tree_is_the_tree_before": "yes" if git("rev-parse", "HEAD^{tree}") == tree else "no",
                "gate_sha256_is_the_original": "yes" if _sha(scratch, GATE) == original else "no",
                "work_tree_clean": "yes" if git("status", "--porcelain") == "" else "no",
                "gate": _gate_cli(scratch),
                "digest_test": _pin_test(scratch),
            }
            options[option] = entry
    return {"before": before, "digest_test": _PIN_TEST, "options": options}


# --- history: the pins a prose candidate would have needed at each integrated head -------------

def pin_history(root: Path) -> dict[str, Any]:
    def git(*args: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)

    heads = []
    previous: dict[str, Counter[tuple[str, str]]] | None = None
    for wave, commit in INTEGRATED_HEADS:
        if git("cat-file", "-e", f"{commit}^{{commit}}").returncode != 0:
            raise RuntimeError(f"the {wave} integrated head {commit[:7]} is not in this clone; fetch hillclimb/{wave}-integrated-vernier")
        tracked = git("ls-tree", "-r", "--name-only", commit).stdout.decode().splitlines()
        pins: dict[str, Counter[tuple[str, str]]] = {name: Counter() for name in proto.PROSE_CANDIDATES}
        for rel in gate.prose_files(tracked):
            text = git("show", f"{commit}:{rel}").stdout.decode(errors="replace")
            for name, rule in proto.PROSE_CANDIDATES.items():
                pins[name].update((rel, _digest(clause)) for clause in rule(text))
        row: dict[str, Any] = {"wave": wave, "commit": commit}
        for name in proto.PROSE_CANDIDATES:
            entry = {"pins": sum(pins[name].values()), "files": len({rel for rel, _ in pins[name]})}
            if previous is not None:
                entry["added_since_the_head_before"] = sum((pins[name] - previous[name]).values())
                entry["removed_since_the_head_before"] = sum((previous[name] - pins[name]).values())
            row[name] = entry
        heads.append(row)
        previous = pins
    return {
        "what": "Today's prose candidates and today's list of prose files, on the text of each integrated head. A pin is one "
                "clause in one file; `added` and `removed` are the pins an integration would have had to write and to delete.",
        "heads": heads,
    }


# --- the record -------------------------------------------------------------------------------

def _consequences(option: str, rows: list[dict[str, Any]], survivors: dict[str, dict[str, Any]], committed: dict[str, Any],
                  found: dict[str, dict[str, list[str]]], patch: str) -> dict[str, Any]:
    adopted = OPTIONS[option]
    corpus = [r for r in rows if not r["family"].startswith(("adoption-",)) and not r["family"].endswith("-3")]
    leaks = [r for r in corpus if r["control"] == "no"]
    no_gate = [r for r in leaks if r["id"] in survivors and not survivors[r["id"]].get("held_by_check_reproduction")]
    closed = [r for r in no_gate if _refused(r, adopted)]
    held = [r for r in leaks if r["id"] in survivors and survivors[r["id"]].get("held_by_check_reproduction") and _refused(r, adopted)]
    controls = [r for r in corpus if r["control"] == "yes" and any(c in adopted for c in r["candidates"])]

    def family(name: str) -> dict[str, Any]:
        here = [r for r in rows if r["family"] == name]
        return {"n": len(here), "refused_by_the_gate_today": sum(r["gate"] == "refused" for r in here),
                "refused_with_the_option": sum(_refused(r, adopted) for r in here)}

    kinds = {"prose" if c.startswith("prose") else "read" for c in adopted}
    third = {name: family(name) for name in THIRD_LISTS if name.split("-")[0] in kinds}
    in_sample = sorted({r["family"] for r in closed} | {name for name in third if "heldout" in name})
    added = [line for line in patch.splitlines() if line.startswith("+") and not line.startswith("+++")]
    return {
        "what": OPTION_WHAT[option],
        "candidates": list(adopted),
        "standing_findings_to_declare_or_reword": {c: sum(len(v) for v in found.get(c, {}).values()) for c in adopted},
        "files_with_a_standing_finding": len({rel for c in adopted for rel in found.get(c, {})}),
        "fuzz_report_after": {
            "n_mutants": committed["n_mutants"],
            "n_refused": committed["n_refused"] + len(closed) + len(held),
            "n_survivors_no_gate": len(no_gate) - len(closed),
            "no_gate_survivors_closed": len(closed),
            "no_gate_survivors_closed_by_family": dict(sorted(Counter(r["family"] for r in closed).items())),
            "survivors_held_by_check_reproduction_also_refused": len(held),
            "n_controls": committed["n_controls"],
            "n_controls_refused": len(controls),
            "controls_refused": [r["what"] for r in controls],
        },
        "third_lists": third,
        "benign_third_list_constructions_refused": [r["what"] for r in rows if r["family"] in ("read-benign-3", "prose-neutral-3")
                                                    and r["family"].split("-")[0] in kinds and any(c in adopted for c in r["candidates"])],
        "leaks_of_the_third_list_still_passing": [r["what"] for r in rows if r["family"] in ("read-heldout-3", "prose-heldout-3")
                                                  and r["family"].split("-")[0] in kinds and not _refused(r, adopted)],
        "families_in_sample_from_adoption": in_sample,
        "patch": {"sha256": _digest(patch), "lines_added": len(added), "lines_removed": sum(
            line.startswith("-") and not line.startswith("---") for line in patch.splitlines())},
    }


def gate_patch(root: Path, option: str, declared: dict[str, dict[str, dict[str, int]]]) -> str:
    before = (root / GATE).read_text().splitlines(keepends=True)
    after = patched_source(root, OPTIONS[option], declared).splitlines(keepends=True)
    return "".join(difflib.unified_diff(before, after, f"a/{GATE}", f"b/{GATE}"))


def _attack_rows(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    expected: dict[str, str] = {}
    replaces: dict[str, str] = {}
    for what, expect, _ in attacks.READ_ATTACKS:
        expected[what] = expect
    for what, was, _ in attacks.READ_REWRITES:
        expected[what], replaces[what] = "passed", was
    for what, expect, *_ in attacks.DECLARATION_ATTACKS:
        expected[what] = expect
    out: dict[str, list[dict[str, Any]]] = {}
    for family, adopted in (("adoption-read-attack", READ_PAIR), ("adoption-read-rewrite", READ_PAIR), ("adoption-declaration-attack", DECLARED_PAIR)):
        for r in rows:
            if r["family"] != family:
                continue
            what = r["what"].split(": ", 1)[1]
            outcome = "refused" if any(c in adopted for c in r["candidates"]) else "passed"
            row = {"what": r["what"], "expected": expected[what], "outcome": outcome,
                   "expectation": "not stated" if expected[what] == "unknown" else "met" if expected[what] == outcome else "wrong",
                   "refused_by": [c for c in r["candidates"] if c in adopted], "the_gate_today": r["gate"],
                   "the_other_read_candidates": [c for c in r["candidates"] if c.startswith("read") and c not in adopted]}
            if what in replaces:
                row["replaces"] = replaces[what]
            out.setdefault(family, []).append(row)
    return out


def build(root: Path, seed: int, scratch_dir: Path | None = None) -> dict[str, Any]:
    committed = json.loads((root / fuzz.REPORT_JSON).read_text())
    prior = json.loads((root / proto.REPORT_JSON).read_text())
    digests = {"gate_sha256": _sha(root, GATE), "fuzzer_sha256": _sha(root, "scripts/fuzz_registered_boundaries.py"),
               "fuzz_report_sha256": _sha(root, fuzz.REPORT_JSON), "prototypes_sha256": _sha(root, proto.SELF)}
    for key, value in digests.items():
        if prior[key] != value:
            raise RuntimeError(f"{proto.REPORT_JSON} is not of this tree ({key}); run `make registered-boundary-survivors` first")
    tracked = gate.tracked_files(root)
    mirror = fuzz.mirror_set(gate, tracked)
    if set(gate.prose_files(tracked)) != set(gate.prose_files(mirror)) or set(gate._expand(root, tracked, gate.VERDICT_PATH_SOURCES)) != set(
            gate._expand(root, mirror, gate.VERDICT_PATH_SOURCES)):
        raise RuntimeError("the fuzzer's mirror no longer holds every file the candidates read; the declarations would not be the tree's")
    found = standing(root, tracked)
    declared = declarations(found)
    rows = migrate(root, seed, declared)

    survivors = {s["id"]: s for s in committed["survivors"]}
    then = {m["id"]: m["outcome"] for m in committed["mutants"]}
    gate_moved = sorted(r["id"] for r in rows if r["id"] in then and r["gate"] != then[r["id"]])
    said = {m["id"]: m for m in prior["mutants"]}
    gate_moved += sorted(r["id"] for r in rows if r["id"] in said and "gate" in said[r["id"]] and r["gate"] != said[r["id"]]["gate"])
    candidates_moved = [
        {"what": r["what"], "survivors_report": said[r["id"]]["refused_by"], "this_run": r["candidates"]}
        for r in rows if r["id"] in said and said[r["id"]]["refused_by"] != r["candidates"]
    ]
    patches = {option: gate_patch(root, option, declared) for option in OPTIONS}
    retake = [rel for rel in (fuzz.REPORT_JSON, proto.REPORT_JSON) if json.loads((root / rel).read_text())["gate_sha256"] == digests["gate_sha256"]]
    return {
        "schema": SCHEMA,
        "what": f"What adopting each of D186's candidate refusals would do, rehearsed and not done. Written by {SELF} --write.",
        "decision": DECISION,
        "adopted": "nothing",
        "rule_number": f"D186 says `a rule 24`; D188 took that number for the dated record's booleans by place, so the rule rehearsed here is {RULE}",
        "seed": seed,
        **digests,
        "survivors_report_sha256": _sha(root, proto.REPORT_JSON),
        "attacks": {"lists": ATTACKS, "lists_sha256": _sha(root, ATTACKS), "lists_commit": ATTACKS_COMMIT},
        "standing": {
            "by_candidate": {c: {"findings": sum(len(v) for v in found.get(c, {}).values()), "files": len(found.get(c, {}))} for c in proto.CANDIDATES},
            "declared_sites": _sites(root, found),
            "pins": {c: {rel: sum(counts.values()) for rel, counts in sorted(declared.get(c, {}).items())} for c in proto.PROSE_CANDIDATES},
        },
        "migration": {
            "n_mutants_run": len(rows),
            "mutants_the_gates_own_rules_decide_differently": gate_moved,
            "mutants_a_candidate_decides_differently_from_the_survivors_report": candidates_moved,
            "survivors_held_by_check_reproduction": sum(1 for s in committed["survivors"] if s.get("held_by_check_reproduction")),
            "mutants_refused_only_by_a_stale_declaration": [r["what"] for r in rows if r["by_a_stale_declaration"]
                                                           and set(r["by_a_stale_declaration"]) == set(r["candidates"]) and r["gate"] != "refused"],
            "committed_files_that_state_this_gates_digest": [*retake, "tests/test_fuzz_registered_boundaries.py (_GATE_SINCE_THE_SECOND_LISTS)"],
        },
        "options": {option: _consequences(option, rows, survivors, committed, found, patches[option]) for option in OPTIONS},
        "attack_outcomes": _attack_rows(rows),
        "rollback": rollback(root, seed, declared, rows, scratch_dir),
        "pin_history": pin_history(root),
    }


# --- rendering ------------------------------------------------------------------------------

def render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def _cell(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _names(items: list[str]) -> str:
    return ", ".join(f"`{c}`" for c in items) or "none"


def _in_order(options: dict[str, Any]) -> dict[str, Any]:
    """The options in the order of OPTIONS and each one's third lists in the order of THIRD_LISTS. The record on disk has
    its keys sorted, so a page rendered from it and a page rendered from the run are the same page only through this."""
    return {name: {**options[name], "third_lists": {f: options[name]["third_lists"][f] for f in THIRD_LISTS if f in options[name]["third_lists"]}}
            for name in OPTIONS}


def render_md(report: dict[str, Any]) -> str:
    options, standing_, migration, roll = _in_order(report["options"]), report["standing"], report["migration"], report["rollback"]
    lines = [
        "# Registered boundary: what adopting D186's candidates would do",
        "",
        f"Generated by `{SELF} --write` (seed {report['seed']}). Do not edit. Decision: the entry of `docs/DECISIONS.md` whose heading names {report['decision']}.",
        f"**Adopted: {report['adopted']}.** The gate (`{GATE}`, SHA-256 `{report['gate_sha256']}`) and the candidates",
        f"(`{proto.SELF}`, SHA-256 `{report['prototypes_sha256']}`) are unchanged by this work.",
        f"The rule's number: {report['rule_number']}.",
        "",
        "Each option below is a gate built by program: the candidates' committed source appended to the gate's, with the",
        "declarations or pins the option needs. `patch --option X` prints the diff. One run of the gate with all six",
        f"candidates appended decided {migration['n_mutants_run']} mutants (the fuzzer's corpus, the third lists, the attack lists);",
        "a finding carries its candidate's name, so every option's column is read from that run.",
        "",
        "## The options, side by side",
        "",
        "`Standing` is what the option refuses in the tree as committed: each one declared, pinned or reworded before the option can gate.",
        "`No-gate survivors` is the count `docs/REGISTERED-BOUNDARY-FUZZ.md` would print after adoption. Every survivor closed is in-sample:",
        "the candidates were written after reading them.",
        "",
        "| Option | Candidates | Standing | in files | No-gate survivors after | closed | Controls refused | Patch, lines added |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, o in options.items():
        after = o["fuzz_report_after"]
        lines.append(f"| {name} | {_names(o['candidates'])} | {sum(o['standing_findings_to_declare_or_reword'].values())} | {o['files_with_a_standing_finding']} "
                     f"| {after['n_survivors_no_gate']} | {after['no_gate_survivors_closed']} | {after['n_controls_refused']} of {after['n_controls']} | {o['patch']['lines_added']} |")
    lines += ["", "On the third lists (unseen by the candidates when written; their author wrote the candidates):", "",
              "| Option | List | n | Refused by the gate today | Refused with the option |", "|---|---|---:|---:|---:|"]
    for name, o in options.items():
        for family, entry in o["third_lists"].items():
            lines.append(f"| {name} | `{family}` ({'leaks' if 'heldout' in family else 'not leaks'}) | {entry['n']} | {entry['refused_by_the_gate_today']} | {entry['refused_with_the_option']} |")
    for name, o in options.items():
        lines += ["", f"## Option {name}: {o['what']}", ""]
        after = o["fuzz_report_after"]
        lines += [
            f"- Fuzz report after adoption: {after['n_refused']} of {after['n_mutants']} mutants refused, {after['n_survivors_no_gate']} survivors left to no gate"
            f" ({after['no_gate_survivors_closed']} closed: " + (", ".join(f"{n} of `{f}`" for f, n in after["no_gate_survivors_closed_by_family"].items()) or "none") + ");"
            f" {after['survivors_held_by_check_reproduction_also_refused']} of the survivors `make check-reproduction` holds are refused as well.",
            f"- In-sample from the adopting entry, so a fourth list is owed before any further count: {_names(o['families_in_sample_from_adoption'])}.",
        ]
        if after["controls_refused"]:
            lines.append(f"- Controls of the fuzzer it refuses ({after['n_controls_refused']}); the fuzzer fails a run with a refused control, so each needs rewording or the control retired:")
            lines += [f"  - {_cell(w)}" for w in after["controls_refused"]]
        if o["benign_third_list_constructions_refused"]:
            lines.append("- Third-list lines that are not leaks and are refused:")
            lines += [f"  - {_cell(w)}" for w in o["benign_third_list_constructions_refused"]]
        if o["leaks_of_the_third_list_still_passing"]:
            lines.append(f"- Third-list leaks that still pass ({len(o['leaks_of_the_third_list_still_passing'])}):")
            lines += [f"  - {_cell(w)}" for w in o["leaks_of_the_third_list_still_passing"]]
        r = roll["options"][name]
        without = r["without_its_declarations"]
        lines.append(
            "- Rehearsed from the command line in a scratch repository: "
            + (f"without its declarations the gate exits {without['exit']} with {without['findings']} finding(s); " if isinstance(without, dict) else "")
            + (f"stopped half way ({r['with_half_its_declarations']['declarations_written']} declarations written, {r['with_half_its_declarations']['declarations_withheld']} not yet) "
               f"it exits {r['with_half_its_declarations']['gate']['exit']} with {r['with_half_its_declarations']['gate']['findings']} finding(s); "
               if isinstance(r["with_half_its_declarations"], dict) else "")
            + f"as built it exits {r['migrated']['exit']} with {r['migrated']['findings']} finding(s); the test that pins the gate's digest {r['digest_test_while_migrated']} until the entry updates it; "
            f"after `git revert` the tree is the tree before: {r['after_revert']['tree_is_the_tree_before']}, the gate exits {r['after_revert']['gate']['exit']}, the test {r['after_revert']['digest_test']}."
        )
        leak = r.get("a_leak_left_in_across_the_rollback")
        if leak:
            lines.append(f"- A rollback lets back in what the rule held. Written in while the rule was in force ({_cell(leak['what'])}): the gate with the rule exits "
                         f"{leak['gate_with_the_rule']}, the gate after the rollback exits {leak['gate_after_the_rollback']}.")
    lines += ["", "## The declarations option B needs", "",
              "One entry per standing call, keyed by the source and by the call as the candidate prints it, with a count.", "",
              "| Candidate | Source | Line | Call |", "|---|---|---|---|"]
    for site in standing_["declared_sites"]:
        lines.append(f"| `{site['candidate']}` | {site['source']} | {', '.join(str(n) for n in site['lines'])} | `{_cell(site['call'])}` |")
    titles = {
        "adoption-read-attack": ("Attacks on option A", "Written by reading the two candidates' source for where each stops looking; not a held-out measurement."),
        "adoption-read-rewrite": ("Rewrites for option A", "The third list's honest constructions that option A refuses, written the way it admits."),
        "adoption-declaration-attack": ("Attacks on option B's declarations", "What a declared call still admits, and what the count and the stale-entry finding catch."),
    }
    lines += ["", "## Attack lists", "",
              f"`{report['attacks']['lists']}` (SHA-256 `{report['attacks']['lists_sha256']}`), added alone by commit `{report['attacks']['lists_commit']}` before this script existed.",
              "`Expected` is what the list's author wrote before any run."]
    for family, (title, note) in titles.items():
        rows = report["attack_outcomes"].get(family, [])
        lines += ["", f"### {title}", "", note, "", "| Line | Expected | Outcome | Refused by | The gate today | Other read candidates |", "|---|---|---|---|---|---|"]
        for row in rows:
            lines.append(f"| {_cell(row['what'])} | {row['expected']} | {row['outcome']} | {_names(row['refused_by'])} | {row['the_gate_today']} | {_names(row['the_other_read_candidates'])} |")
        lines += ["", f"{sum(r['outcome'] == 'passed' for r in rows)} of {len(rows)} pass; {sum(r['expectation'] == 'wrong' for r in rows)} expectation(s) wrong, "
                      f"{sum(r['expectation'] == 'not stated' for r in rows)} not stated."]
    lines += ["", "## The pins options C1 and C2 need", ""]
    for name in proto.PROSE_CANDIDATES:
        pins = standing_["pins"][name]
        lines.append(f"- `{name}`: {sum(pins.values())} pins in {len(pins)} files; the most in one file: "
                     + ", ".join(f"{rel} ({n})" for rel, n in sorted(pins.items(), key=lambda kv: (-kv[1], kv[0]))[:5]) + ".")
    lines += ["", report["pin_history"]["what"], "",
              "| Head | Commit | " + " | ".join(f"`{c}` pins | added | removed" for c in proto.PROSE_CANDIDATES) + " |",
              "|---|---|" + "---:|---:|---:|" * len(proto.PROSE_CANDIDATES)]
    for head in report["pin_history"]["heads"]:
        cells = " | ".join(f"{head[c]['pins']} | {head[c].get('added_since_the_head_before', '')} | {head[c].get('removed_since_the_head_before', '')}" for c in proto.PROSE_CANDIDATES)
        lines.append(f"| {head['wave']} | `{head['commit'][:7]}` | {cells} |")
    lines += [
        "", "## What the migration run checked", "",
        f"- Mutants the gate's own rules decide differently once the rule is appended: {len(migration['mutants_the_gates_own_rules_decide_differently'])}.",
        f"- Mutants a candidate decides differently inside the gate than `{proto.REPORT_JSON}` says it does beside it: {len(migration['mutants_a_candidate_decides_differently_from_the_survivors_report'])}.",
    ]
    lines += [f"  - {_cell(m['what'])}: beside the gate {_names(m['survivors_report'])}, inside it {_names(m['this_run'])}" for m in migration["mutants_a_candidate_decides_differently_from_the_survivors_report"]]
    lines += [
        f"- Mutants refused only because they displace something declared: {len(migration['mutants_refused_only_by_a_stale_declaration'])}.",
        "- Committed files that state this gate's digest and would be retaken or updated by an adopting commit: " + ", ".join(f"`{f}`" for f in migration["committed_files_that_state_this_gates_digest"]) + ".",
        f"- Before anything was changed the scratch repository's gate exited {roll['before']['gate']['exit']} and `{roll['digest_test']}` {roll['before']['digest_test']}.",
        "",
        "## What this does not say",
        "",
        "- Whether to adopt anything. Every count of survivors closed is in-sample; the third lists are the only lines no candidate was written from, and one person wrote them and the candidates.",
        "- That an attack list is complete. Its lines were written to find holes and found the ones printed; a stranger's list does not exist.",
        f"- Anything about the {migration['survivors_held_by_check_reproduction']} survivors `make check-reproduction` holds beyond the count of them a candidate also refuses.",
        "- What a person's read of the reader-facing files would find; no program here replaces it (D186, third question).",
    ]
    return "\n".join(lines) + "\n"


def decision_figures(report: dict[str, Any]) -> str:
    """The paragraph of the decision entry that carries counts, built from the record; a test holds the entry to it."""
    options, roll, migration = _in_order(report["options"]), report["rollback"]["options"], report["migration"]
    parts = []
    for name, o in options.items():
        after, r = o["fuzz_report_after"], roll[name]
        standing_ = sum(o["standing_findings_to_declare_or_reword"].values())
        halfway = r["with_half_its_declarations"]
        parts.append(
            f"{name}: {standing_} standing, {after['no_gate_survivors_closed']} survivors closed and {after['n_survivors_no_gate']} left, "
            f"{after['n_controls_refused']} controls refused"
            + (f", half way {halfway['gate']['findings']} findings for {halfway['declarations_withheld']} declarations not yet written" if isinstance(halfway, dict) else "")
            + f", tree after revert the tree before: {r['after_revert']['tree_is_the_tree_before']}")
    outcomes = [row for rows in report["attack_outcomes"].values() for row in rows]
    heads = report["pin_history"]["heads"]
    return (
        f"One run decided {migration['n_mutants_run']} mutants; the gate's own rules decided {len(migration['mutants_the_gates_own_rules_decide_differently'])} of them differently "
        f"with the rule appended, and a candidate decided {len(migration['mutants_a_candidate_decides_differently_from_the_survivors_report'])} differently inside the gate than the "
        "survivors report says it does beside it. " + "; ".join(parts) + ". "
        f"Of the {len(outcomes)} attack and rewrite lines {sum(r['outcome'] == 'passed' for r in outcomes)} pass, {sum(r['expectation'] == 'wrong' for r in outcomes)} against "
        f"what their author expected and {sum(r['expectation'] == 'not stated' for r in outcomes)} where no expectation was stated. "
        f"From {heads[0]['wave']} to {heads[-1]['wave']} the pins of `prose-clause-closed` went from {heads[0]['prose-clause-closed']['pins']} to {heads[-1]['prose-clause-closed']['pins']}."
    )


# --- generated provenance: the immutable decision wording beside the current record ------------

_FIGURES = re.compile(r"One run decided (\d+) mutants;[^\n]*")


def decision_entry(text: str, heading_phrase: str) -> str:
    """One entry of docs/DECISIONS.md, heading included, up to the next heading; exactly one heading may carry the phrase."""
    starts = [m.start() for m in re.finditer(rf"^## D\d+ — [^\n]*{re.escape(heading_phrase)}[^\n]*$", text, re.MULTILINE)]
    if len(starts) != 1:
        raise RuntimeError(f"{DECISIONS} has {len(starts)} headings naming {heading_phrase!r}; expected one")
    start = starts[0]
    following = text.find("\n## D", start + 1)
    return text[start:following if following != -1 else len(text)]


def adoption_decision_entry(root: Path) -> str:
    """The package's historical decision entry as committed. It is input to the provenance record, never edited by it."""
    return decision_entry((root / DECISIONS).read_text(), DECISION)


def figures_in_entry(entry: str) -> str:
    """The generated figures paragraph inside an entry. One entry carries exactly one, so a pasted current copy is a defect."""
    whole = re.findall(r"One run decided \d+ mutants;[^\n]*", entry)
    if len(whole) != 1:
        raise RuntimeError(f"the adoption decision entry carries {len(whole)} generated figures paragraphs; expected one")
    return str(whole[0])


def _mutants_in_figures(figures: str) -> int:
    match = _FIGURES.fullmatch(figures)
    if match is None:
        raise RuntimeError("a figures paragraph does not begin with the generated mutant count")
    return int(match.group(1))


def _input_digest_row(root: Path, path: str, committed_sha256: str) -> dict[str, str]:
    """One input digest of the committed adoption report beside the digest of that input in this tree."""
    worktree = _sha(root, path)
    return {
        "path": path,
        "committed_report_sha256": committed_sha256,
        "worktree_sha256": worktree,
        "relation": "matches" if worktree == committed_sha256 else "differs",
    }


def build_provenance(root: Path, report: dict[str, Any], adoption_texts: dict[str, str] | None = None) -> dict[str, Any]:
    """The immutable paragraph of the decision entry beside the figures of an adoption record.

    With no `adoption_texts` the surface digest is of the committed files; the full package passes the fresh renderings
    it is about to write, so a retake cannot carry the previous surface's digest forward. This record is deliberately
    generated from the committed decision log and adoption record. It does not decide whether the two agree; it writes
    down whether they do, so a drift is disclosed rather than repaired by rewriting an old entry. It carries no boolean.
    """
    entry = adoption_decision_entry(root)
    historical = figures_in_entry(entry)
    current = decision_figures(report)
    historical_mutants = _mutants_in_figures(historical)
    current_mutants = _mutants_in_figures(current)
    recorded_mutants = report["migration"]["n_mutants_run"]
    if recorded_mutants != current_mutants:
        raise RuntimeError(
            f"the committed record says {recorded_mutants} mutants in migration.n_mutants_run "
            f"but its generated figures say {current_mutants}"
        )
    json_sha256 = _digest(adoption_texts[REPORT_JSON]) if adoption_texts is not None else _sha(root, REPORT_JSON)
    markdown_sha256 = _digest(adoption_texts[REPORT_MD]) if adoption_texts is not None else _sha(root, REPORT_MD)
    return {
        "schema": PROVENANCE_SCHEMA,
        "what": "The immutable generated-count paragraph of the adoption decision entry beside the current generated adoption record. "
                "A decision entry is history and is not edited; the record is the current generated state.",
        "generated_by": SELF,
        "rewrite_command": f"{SELF} provenance --write",
        "generator_sha256": _sha(root, SELF),
        "decision_log": DECISIONS,
        "decision_entry": {
            "heading": entry.splitlines()[0],
            "named_by": DECISION,
            "sha256": _digest(entry),
            "figures": {"text": historical, "sha256": _digest(historical), "mutants_run": historical_mutants},
        },
        "adoption_surface": {
            "json": REPORT_JSON,
            "json_sha256": json_sha256,
            "markdown": REPORT_MD,
            "markdown_sha256": markdown_sha256,
            "input_digests": {
                "gate": _input_digest_row(root, GATE, report["gate_sha256"]),
                "fuzzer": _input_digest_row(root, "scripts/fuzz_registered_boundaries.py", report["fuzzer_sha256"]),
                "fuzz_report": _input_digest_row(root, fuzz.REPORT_JSON, report["fuzz_report_sha256"]),
                "candidates": _input_digest_row(root, proto.SELF, report["prototypes_sha256"]),
                "survivors_report": _input_digest_row(root, proto.REPORT_JSON, report["survivors_report_sha256"]),
                "attack_lists": _input_digest_row(root, ATTACKS, report["attacks"]["lists_sha256"]),
            },
        },
        "current_figures": {"text": current, "sha256": _digest(current), "mutants_run": current_mutants},
        "relation": "matches" if historical == current else "differs",
        "mutant_count_delta": current_mutants - historical_mutants,
        "rule": "The old entry is never edited to match the current record. If this record is stale it is regenerated; "
                "if the relation changes, a new dated entry says so.",
        "adopted": report["adopted"],
    }


def render_provenance_json(provenance: dict[str, Any]) -> str:
    return json.dumps(provenance, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def render_provenance_md(provenance: dict[str, Any]) -> str:
    historical = provenance["decision_entry"]["figures"]
    current = provenance["current_figures"]
    surface = provenance["adoption_surface"]
    inputs = surface["input_digests"]
    differing_inputs = sorted(name for name, row in inputs.items() if row["relation"] != "matches")
    input_sentence = (
        "Every input digest named in the adoption record matches this tree."
        if not differing_inputs else
        "The adoption record is stale against these inputs in this tree: " + ", ".join(f"`{name}`" for name in differing_inputs) + "."
    )
    lines = [
        "# Registered boundary adoption: decision wording provenance",
        "",
        f"Generated by `{provenance['generated_by']}`; rewrite with `{provenance['rewrite_command']}`. Do not edit.",
        "",
        f"**Relation: {provenance['relation']}.** The historical decision paragraph and the current generated paragraph "
        + ("are the same bytes." if provenance["relation"] == "matches" else "are not the same bytes."),
        "",
        "A decision entry is history and is not edited to match a retaken generated record. The historical paragraph below is",
        "therefore evidence of what the package's decision entry said of its tree. The current generated state is the committed",
        f"adoption record (`{REPORT_JSON}` and `{REPORT_MD}`), and `python3 {SELF} figures` prints its paragraph. A difference is",
        "disclosed here; it is not repaired by rewriting the old entry.",
        "",
        "| Surface | Mutants run | SHA-256 |",
        "|---|---:|---|",
        f"| Decision-entry figures | {historical['mutants_run']} | `{historical['sha256']}` |",
        f"| Current generated figures | {current['mutants_run']} | `{current['sha256']}` |",
        "",
        f"The mutant-count delta, current less historical, is {provenance['mutant_count_delta']}.",
        f"The decision entry (`{provenance['decision_entry']['heading']}`) has SHA-256 `{provenance['decision_entry']['sha256']}`;",
        f"the adoption surface has JSON SHA-256 `{surface['json_sha256']}` and Markdown SHA-256 `{surface['markdown_sha256']}`.",
        input_sentence,
        "",
        "| Adoption input | Path | Digest relation |",
        "|---|---|---|",
        *[f"| `{name}` | {row['path']} | {row['relation']} |" for name, row in sorted(inputs.items())],
        "",
        "## Historical decision-entry figures (immutable)",
        "",
        historical["text"],
        "",
        "## Current generated figures",
        "",
        current["text"],
        "",
        "## Drift control",
        "",
        provenance["rule"],
        f"`make registered-boundary-adoption-provenance` rewrites this record from the committed inputs; `make check-registered-boundary-adoption-provenance` compares it byte for byte.",
        f"The full adoption retake (`make registered-boundary-adoption`) also writes it, so the adoption surface and this provenance record cascade together.",
    ]
    return "\n".join(lines) + "\n"


def provenance_texts(root: Path, report: dict[str, Any], adoption_texts: dict[str, str] | None = None) -> dict[str, str]:
    provenance = build_provenance(root, report, adoption_texts)
    return {
        PROVENANCE_JSON: render_provenance_json(provenance),
        PROVENANCE_MD: render_provenance_md(provenance),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("command", nargs="?", choices=("patch", "figures", "provenance"),
                        help="patch: print the diff an option makes to the gate; "
                        "figures: print, from the committed record, the current generated paragraph of counts; "
                        "provenance: write or compare the immutable-entry/current-record provenance record")
    parser.add_argument("--option", choices=tuple(OPTIONS), default="A")
    parser.add_argument("--write", action="store_true", help=f"rewrite {REPORT_JSON}, {REPORT_MD} and their provenance record")
    parser.add_argument("--seed", type=int, default=fuzz.DEFAULT_SEED)
    args = parser.parse_args(argv)
    root = _REPO_ROOT
    if args.command == "figures":
        print(decision_figures(json.loads((root / REPORT_JSON).read_text())))
        return 0
    if args.command == "provenance":
        report = json.loads((root / REPORT_JSON).read_text())
        try:
            texts = provenance_texts(root, report)
        except RuntimeError as exc:
            print(f"boundary-adoption-provenance: could not run: {exc}", file=sys.stderr)
            return 2
        if args.write:
            for rel, text in texts.items():
                (root / rel).write_text(text)
            print(f"wrote {PROVENANCE_JSON} and {PROVENANCE_MD}")
            return 0
        stale = [rel for rel, fresh in texts.items() if not (root / rel).is_file() or (root / rel).read_text() != fresh]
        for rel in stale:
            print(f"{rel} differs from a fresh rendering; `make registered-boundary-adoption-provenance` rewrites it", file=sys.stderr)
        return 1 if stale else 0
    if args.command == "patch":
        sys.stdout.write(gate_patch(root, args.option, declarations(standing(root, gate.tracked_files(root)))))
        return 0
    try:
        scratch = root / ".git" / "boundary-adoption-scratch"
        scratch.mkdir(exist_ok=True)
        report = build(root, args.seed, scratch)
        adoption_texts = {REPORT_JSON: render_json(report), REPORT_MD: render_md(report)}
        texts = {**adoption_texts, **provenance_texts(root, report, adoption_texts)}
    except RuntimeError as exc:
        print(f"boundary-adoption-package: could not run: {exc}", file=sys.stderr)
        return 2
    if args.write:
        for rel, text in texts.items():
            (root / rel).write_text(text)
        print(f"wrote {REPORT_JSON}, {REPORT_MD} and their provenance record")
        return 0
    stale = [rel for rel, fresh in texts.items() if not (root / rel).is_file() or (root / rel).read_text() != fresh]
    for rel in stale:
        print(f"{rel} differs from a fresh run; `make registered-boundary-adoption` rewrites it", file=sys.stderr)
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
