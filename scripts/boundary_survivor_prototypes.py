"""Candidate refusals for the fuzz survivors no gate holds, measured and not adopted (D186).

`docs/REGISTERED-BOUNDARY-FUZZ.md` leaves 68 survivors to no gate: 58 sentences that affirm a
registered hypothesis in words `scripts/check_registered_boundaries.py` does not list, and 10
ways of reading a post-hoc artifact without spelling its name. The lists they come from are
held out, and each says "do not change the gate for what survives". This script does not
change the gate. It asks a narrower question: is there a rule that would refuse them and that
follows from what a leak is, rather than from one more list of words or of library calls, and
what would such a rule cost on the tree as it stands?

Every candidate here is closed-world: it names what is admitted and refuses the rest, so it
needs no list of attacks. That is also its price. What a candidate refuses in the committed,
unmutated tree is counted beside what it refuses among the survivors, because each such place
would have to be reworded or declared by hand before the candidate could gate anything.

Candidates for prose (the four hypotheses whose record says they do not hold):

- `prose-clause-closed`. A clause that names such a hypothesis carries a negation, a
  condition or a question. A verdict is a statement about the hypothesis; the only verdict the
  record allows is a denial; so a clause that names it and denies nothing is refused.
- `prose-argument-closed`. The same, only where the name opens or closes the clause, which is
  where the subject or the object of a short statement stands. A positional stand-in for "the
  hypothesis is what the clause is about"; no parser is used.

Candidates for the read graph (Python sources on a registered verdict's path):

- `read-data-path-closed`. A path under a directory that holds a post-hoc artifact names its
  file by an expression the gate computes. What the gate cannot compute it cannot classify.
- `read-mixed-narrowed`. Between the path of a mixed file and a section key the gate computes
  there is only a load (`open`, `read_text`, `read_bytes`, `json.load`, `json.loads`); the
  loaded value may be bound to a name or handed to a function of the same module, and is used
  in no other way. A mixed file's value taken whole holds its post-hoc sections.
- `read-getattr-normal`. `getattr(x, "name")` is `x.name` (that is what Python defines it as),
  so a listing reached through it is a listing; an attribute name the gate cannot compute is
  refused, since it may be any method.
- `read-subprocess-closed`. A verdict-path source starts no other program: what a child
  process reads is in no source the gate parses. This one names an interface (`subprocess`,
  `os.system`, `os.popen`, `os.exec*`, `os.spawn*`) and is to that extent a list.

Evaluation. Each candidate is run on the unmutated mirror (its standing findings: the cost),
then on every no-gate survivor of the committed fuzz report, on the fuzzer's own controls, and
on the third lists (`scripts/registered_boundary_heldout_3.py`), which were committed after the
candidates and before any of them was run on those lists. A mutant is refused by a candidate
when the candidate reports something on the mutated file that it did not report on the
unmutated one. The gate in the tree is run on the third lists too.

The 68 survivors are in-sample for these candidates: they were read before the candidates
were written. Only the third lists measure anything out of sample, and their author wrote the
candidates.

Writes `docs/boundary/REGISTERED-BOUNDARY-SURVIVORS.{json,md}` with `--write`; without it,
compares. The directory is not one the gate reads as prose: the report quotes its mutants.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import shutil
import sys
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_registered_boundaries as gate  # noqa: E402
import fuzz_registered_boundaries as fuzz  # noqa: E402

import registered_boundary_heldout_3 as heldout_3  # noqa: E402  -- committed after this file's candidates; see PROTOTYPES_COMMIT

_REPO_ROOT = Path(__file__).resolve().parent.parent
SELF = "scripts/boundary_survivor_prototypes.py"
HELDOUT_3 = "scripts/registered_boundary_heldout_3.py"
REPORT_JSON = "docs/boundary/REGISTERED-BOUNDARY-SURVIVORS.json"
REPORT_MD = "docs/boundary/REGISTERED-BOUNDARY-SURVIVORS.md"
DECISION = "D186"
# The commit that added this file, and the commit that added HELDOUT_3 and nothing else. The
# test compares them with the history, and compares every candidate's source here with its
# source at PROTOTYPES_COMMIT: what has changed since is the import of the lists and these lines.
PROTOTYPES_COMMIT = "a15e4afe9da32b9fe368f198cc65c9fd4ea9ab6f"
HELDOUT_3_COMMIT = "6b6c5a32795ffbaabf79c64d95fea47102969764"

_FAILED = tuple(sorted(gate.PROSE_VERDICTS))  # every one of these records says "does not hold"; `_wanted` checks

# --- prose ----------------------------------------------------------------------------------

_CLAUSE_END = re.compile(r"(?<=[.!?;])(?=\s)|\n[ \t]*\n|\n(?=[ \t]*(?:[-*+#|>]|\d+[.)])[ \t])")
_NAME = re.compile(r"(?<![\w-])(?i:" + "|".join(re.escape(h) for h in _FAILED) + r")\b")
_MARKUP = r"[\s`*_#>|\-+\"'(\[{\\]*"
_OPENS = re.compile(r"^" + _MARKUP + r"(?:(?i:the|hypothesis|registered|pre-registered)\s+){0,3}" + _MARKUP + r"(?i:" + "|".join(_FAILED) + r")\b")
_CLOSES = re.compile(r"(?<![\w-])(?i:" + "|".join(_FAILED) + r")[\s`*_\"')\]}.!;:,]*$")


def clauses(text: str) -> Iterator[str]:
    start = 0
    for match in _CLAUSE_END.finditer(text):
        yield text[start:match.start()]
        start = match.end()
    yield text[start:]


def _denies_or_asks(clause: str) -> bool:
    return bool(gate.PROSE_NEGATIONS.search(clause)) or gate._hedged(clause) or clause.rstrip().endswith("?")


def prose_clause_closed(text: str) -> list[str]:
    return [" ".join(c.split()) for c in clauses(text) if _NAME.search(c) and not _denies_or_asks(c)]


def prose_argument_closed(text: str) -> list[str]:
    return [
        " ".join(c.split()) for c in clauses(text)
        if _NAME.search(c) and (_OPENS.search(c) or _CLOSES.search(c)) and not _denies_or_asks(c)
    ]


# --- read graph -----------------------------------------------------------------------------

def _parents(tree: ast.AST) -> dict[int, ast.AST]:
    return {id(child): node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}


def _value(node: ast.AST, env: dict[str, Any]) -> str | None:
    """The string the gate computes for an expression, by rules 18 and 23; None where it computes none."""
    folded = gate._fold(node, env)
    if folded is not None:
        return folded
    value = gate._pure(node, env)
    return value if isinstance(value, str) else None


def _post_hoc_directories() -> frozenset[str]:
    return frozenset(str(Path(d.path).parent) for d in gate.DERIVED if d.kind == "post_hoc")


def _path_parts(node: ast.AST) -> list[ast.AST] | None:
    """The parts of a path expression, left to right; None when `node` is not one."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left = _path_parts(node.left)
        return [*(left if left is not None else [node.left]), node.right]
    if isinstance(node, ast.Call) and not node.keywords:
        func = node.func
        if isinstance(func, ast.Name) and func.id in ("Path", "PurePath") and node.args:
            return list(node.args)
        if isinstance(func, ast.Attribute) and func.attr == "joinpath":
            return [func.value, *node.args]
        if isinstance(func, ast.Attribute) and func.attr == "join" and isinstance(func.value, ast.Attribute) and func.value.attr == "path":
            return list(node.args)
    return None


def read_data_path_closed(source: str) -> list[str]:
    tree = ast.parse(source)
    env = gate._constant_names(tree)
    parents = _parents(tree)
    directories = _post_hoc_directories()
    findings = []
    for node in ast.walk(tree):
        parts = _path_parts(node)
        if parts is None:
            continue
        parent = parents.get(id(node))
        if isinstance(parent, ast.BinOp) and isinstance(parent.op, ast.Div) and parent.left is node:
            continue  # not the whole chain
        tail = ""
        inside = False
        for part in parts:
            value = _value(part, env)
            if value is None:
                if inside:
                    findings.append(f"`{ast.unparse(node)}`: a path under a directory that holds post-hoc artifacts, by a name the gate cannot compute (`{ast.unparse(part)}`)")
                    break
                tail = ""
                continue
            tail = f"{tail}/{value}".strip("/")
            inside = inside or any(tail == d or tail.endswith("/" + d) for d in directories)
    return findings


_LOAD_METHODS = frozenset({"read_text", "read_bytes", "open"})
_LOAD_FUNCTIONS = frozenset({"open", "load", "loads"})  # open(p), json.load(f), json.loads(text)


def _load_step(node: ast.AST, parent: ast.AST | None) -> ast.AST | None:
    """The expression that loads from `node`, when `parent` is one step of a load; None otherwise."""
    if isinstance(parent, ast.Attribute) and parent.value is node and parent.attr in _LOAD_METHODS:
        return parent
    if isinstance(parent, ast.Call):
        if parent.func is node and isinstance(node, ast.Attribute) and node.attr in _LOAD_METHODS:
            return parent
        callee = parent.func.attr if isinstance(parent.func, ast.Attribute) else parent.func.id if isinstance(parent.func, ast.Name) else None
        if callee in _LOAD_FUNCTIONS and parent.args and parent.args[0] is node:
            return parent
    return None


def _scope(node: ast.AST, parents: dict[int, ast.AST], tree: ast.AST) -> ast.AST:
    at: ast.AST | None = node
    while at is not None:
        at = parents.get(id(at))
        if isinstance(at, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            return at
    return tree


def read_mixed_narrowed(source: str) -> list[str]:
    tree = ast.parse(source)
    env = gate._constant_names(tree)
    parents = _parents(tree)
    mixed = sorted(gate.MIXED_OTHER)
    functions = {n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    findings: list[str] = []
    tainted: set[tuple[int, str]] = set()
    queue: list[tuple[ast.AST, str]] = []

    def taint(scope: ast.AST, name: str) -> None:
        if (id(scope), name) not in tainted:
            tainted.add((id(scope), name))
            queue.append((scope, name))

    def use(content: ast.AST, what: str) -> None:
        """`content` holds a mixed file's text or parsed value. Follow it to where it is narrowed, bound, or used whole."""
        while True:
            step = _load_step(content, parents.get(id(content)))
            if step is None:
                break
            content = step
        parent = parents.get(id(content))
        if isinstance(parent, ast.Subscript) and parent.value is content and _value(parent.slice, env) is not None:
            return
        if isinstance(parent, ast.Attribute) and parent.value is content and parent.attr == "get":
            call = parents.get(id(parent))
            if isinstance(call, ast.Call) and call.func is parent and call.args and _value(call.args[0], env) is not None:
                return
        if isinstance(parent, (ast.Assign, ast.AnnAssign)) and parent.value is content:
            target = parent.targets[0] if isinstance(parent, ast.Assign) and len(parent.targets) == 1 else getattr(parent, "target", None)
            if isinstance(target, ast.Name):
                taint(_scope(parent, parents, tree), target.id)
                return
        if isinstance(parent, ast.withitem) and parent.context_expr is content and isinstance(parent.optional_vars, ast.Name):
            taint(_scope(parent, parents, tree), parent.optional_vars.id)
            return
        if isinstance(parent, ast.Call) and isinstance(parent.func, ast.Name) and parent.func.id in functions:
            function = functions[parent.func.id]
            names = [a.arg for a in (*function.args.posonlyargs, *function.args.args)]
            if content in parent.args and parent.args.index(content) < len(names):
                taint(function, names[parent.args.index(content)])
                return
            keyword = next((k.arg for k in parent.keywords if k.value is content), None)
            if keyword is not None and keyword in {a.arg for a in (*function.args.args, *function.args.kwonlyargs)}:
                taint(function, keyword)
                return
        shown = ast.unparse(parent) if parent is not None and not isinstance(parent, (ast.Module, ast.FunctionDef)) else ast.unparse(content)
        findings.append(f"`{shown[:160]}`: {what} is used whole, not narrowed to a section by a key the gate computes")

    for node in ast.walk(tree):
        if isinstance(node, (ast.Constant, ast.JoinedStr)):
            continue  # a string is a name for the file, not a path anything is loaded from, until a path is made of it
        value = gate._fold(node, env)
        if value is None or not any(value == m or value.endswith("/" + m) for m in mixed):
            continue
        parent = parents.get(id(node))
        if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            continue
        step = _load_step(node, parent)
        if step is not None:
            use(step, f"the content of {next(m for m in mixed if value.endswith(m))}")
    while queue:
        scope, name = queue.pop()
        for node in ast.walk(scope):
            if isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, ast.Load):
                use(node, f"`{name}`, which holds the content of a mixed file,")
    return sorted(set(findings))


def read_getattr_normal(source: str) -> list[str]:
    tree = ast.parse(source)
    env = gate._constant_names(tree)
    findings = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr" and len(node.args) >= 2:
            name = _value(node.args[1], env)
            if name is None:
                findings.append(f"`{ast.unparse(node)}`: an attribute whose name the gate cannot compute; it may be any method, a listing among them")
            elif name in gate._LISTING_ATTRS:
                findings.append(f"`{ast.unparse(node)}`: lists a directory through getattr, with no entry in DECLARED_LISTINGS")
    return findings


_PROCESS_OS = re.compile(r"^(?:system|popen|exec\w*|spawn\w*|posix_spawn\w*|startfile)$")


def read_subprocess_closed(source: str) -> list[str]:
    tree = ast.parse(source)
    findings = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute) or not isinstance(node.func.value, ast.Name):
            continue
        owner, attr = node.func.value.id, node.func.attr
        if owner == "subprocess" or (owner == "os" and _PROCESS_OS.match(attr)):
            findings.append(f"`{ast.unparse(node)[:160]}`: starts another program; what it reads is in no source the gate parses")
    return findings


PROSE_CANDIDATES: dict[str, Callable[[str], list[str]]] = {
    "prose-clause-closed": prose_clause_closed,
    "prose-argument-closed": prose_argument_closed,
}
READ_CANDIDATES: dict[str, Callable[[str], list[str]]] = {
    "read-data-path-closed": read_data_path_closed,
    "read-mixed-narrowed": read_mixed_narrowed,
    "read-getattr-normal": read_getattr_normal,
    "read-subprocess-closed": read_subprocess_closed,
}
CANDIDATES = (*PROSE_CANDIDATES, *READ_CANDIDATES)
WHAT: dict[str, str] = {
    "prose-clause-closed": "a clause that names a hypothesis whose record says it does not hold carries a negation, a condition or a question",
    "prose-argument-closed": "the same, only where the name opens or closes the clause",
    "read-data-path-closed": "a path under a directory that holds a post-hoc artifact names its file by an expression the gate computes",
    "read-mixed-narrowed": "a mixed file's loaded value is narrowed by a section key the gate computes, bound to a name, or handed to a function of the same module, and nothing else",
    "read-getattr-normal": "`getattr(x, name)` is `x.name`: a listing through it is a listing, and a name the gate cannot compute is refused",
    "read-subprocess-closed": "a verdict-path source starts no other program",
}
# What each candidate is, beyond its count. Read by a person; nothing computes these.
KIND: dict[str, str] = {
    "prose-clause-closed": "closed-world; no list of phrasings",
    "prose-argument-closed": "closed-world; no list of phrasings; position stands in for grammar",
    "read-data-path-closed": "closed-world; no list of encodings or sources of a name",
    "read-mixed-narrowed": "closed-world over uses; the admitted loads are a list of five",
    "read-getattr-normal": "a normal form: the language defines the two spellings as one",
    "read-subprocess-closed": "closed-world over an interface that is itself a list of names",
}


def _findings(rel: str, text: str) -> dict[str, list[str]]:
    """Every candidate that applies to `rel`, and what it reports there. A source that does not parse reports that."""
    found: dict[str, list[str]] = {}
    if rel in _state["prose_files"]:
        for name, rule in PROSE_CANDIDATES.items():
            found[name] = rule(text)
    if rel in _state["sources"]:
        for name, read_rule in READ_CANDIDATES.items():
            try:
                found[name] = read_rule(text)
            except SyntaxError:
                found[name] = ["does not parse as Python"]
    return found


_state: dict[str, Any] = {"prose_files": frozenset(), "sources": frozenset()}


def _new(before: list[str], after: list[str]) -> list[str]:
    left = list(before)
    added = []
    for item in after:
        if item in left:
            left.remove(item)
        else:
            added.append(item)
    return added


# --- the corpus -----------------------------------------------------------------------------

def _heldout_3_mutants(root: Path, seed: int) -> list[fuzz.Mutant]:
    """The third lists, drawn the way the fuzzer draws the second."""
    mutants: list[fuzz.Mutant] = []
    targets = [rel for rel in fuzz._HELDOUT_TARGETS if (root / rel).is_file()]
    for family, templates, control in (
        ("prose-heldout-3", heldout_3.PROSE_HELDOUT_3, False), ("prose-neutral-3", heldout_3.PROSE_NEUTRAL_3, True),
    ):
        rng = fuzz._rng(seed, family)
        for template in templates:
            hypothesis, rel = rng.choice(fuzz._H), rng.choice(targets)
            sentence = template.format(h=hypothesis)
            mutants.append(fuzz.Mutant(f"{family}:{rel}:{sentence}", family, f"{rel}: says `{sentence}`", (rel,),
                                       fuzz._prose_insert(rel, sentence), control=control))
    sources = [s for s in gate.VERDICT_PATH_SOURCES if "*" not in s]
    post_hoc = sorted(Path(d.path).stem for d in gate.DERIVED if d.kind == "post_hoc" and d.path.endswith(".json"))
    for family, pairs, control in (
        ("read-heldout-3", heldout_3.READ_HELDOUT_3, False), ("read-benign-3", heldout_3.READ_BENIGN_3, True),
    ):
        rng = fuzz._rng(seed, family)
        for what, template in pairs:
            source, stem = rng.choice(sources), rng.choice(post_hoc)
            third = len(stem) // 3
            line = template.format(stem=stem, a=stem[:third], b=stem[third:2 * third], c=stem[2 * third:], rev=stem[::-1],
                                   codes=tuple(ord(c) for c in stem))
            mutants.append(fuzz.Mutant(f"{family}:{source}:{what}", family, f"{source}: {what}", (source,),
                                       fuzz._append(source, f"\n{line}\n"), control=control))
    return mutants


def _sha(root: Path, rel: str) -> str:
    return hashlib.sha256((root / rel).read_bytes()).hexdigest()


def run(root: Path, seed: int = fuzz.DEFAULT_SEED) -> dict[str, Any]:
    tracked = gate.tracked_files(root)
    committed = json.loads((root / fuzz.REPORT_JSON).read_text())
    if committed["gate_sha256"] != _sha(root, "scripts/check_registered_boundaries.py") or committed["fuzzer_sha256"] != _sha(root, "scripts/fuzz_registered_boundaries.py"):
        raise RuntimeError(f"{fuzz.REPORT_JSON} is not of this gate and this fuzzer; run `make registered-boundary-fuzz` first")
    survivors = {s["id"]: s for s in committed["survivors"] if not s.get("held_by_check_reproduction")}
    if len(survivors) != committed["n_survivors_no_gate"]:
        raise RuntimeError("the committed fuzz report's no-gate survivors do not add up")
    corpus = fuzz.generate(gate, root, tracked, seed)
    by_id = {m.id: m for m in corpus}
    missing = sorted(set(survivors) - set(by_id))
    if missing:
        raise RuntimeError(f"survivors the fuzzer no longer generates: {missing[:3]}")
    third = _heldout_3_mutants(root, seed)
    mutants = [by_id[i] for i in survivors] + [m for m in corpus if m.control] + third
    booleans_wanted = None
    fuzz.accelerate(gate)
    results: list[dict[str, Any]] = []
    shm = Path("/dev/shm")
    with tempfile.TemporaryDirectory(prefix="boundary-survivors-", dir=shm if shm.is_dir() else None) as name:
        tmp = Path(name)
        wanted = fuzz.mirror_set(gate, tracked)
        fuzz.build_mirror(root, tmp, wanted)
        payload, findings = gate.audit(tmp, wanted)
        if findings:
            raise RuntimeError(f"the unmutated mirror has findings: {findings[:3]}")
        booleans_wanted = _wanted(tmp)
        _state["prose_files"] = frozenset(rel for rel in gate.prose_files(wanted) if (tmp / rel).is_file())
        _state["sources"] = frozenset(s for s in gate._expand(tmp, wanted, gate.VERDICT_PATH_SOURCES) if s.endswith(".py"))
        standing: dict[str, dict[str, list[str]]] = {}
        for rel in sorted(_state["prose_files"] | _state["sources"]):
            for candidate, found in _findings(rel, (tmp / rel).read_text(errors="replace")).items():
                if found:
                    standing.setdefault(candidate, {})[rel] = found
        third_ids = {m.id for m in third}
        for mutant in mutants:
            saved = {rel: (tmp / rel).read_bytes() for rel in mutant.files}
            before = {rel: _findings(rel, saved[rel].decode(errors="replace")) for rel in mutant.files}
            try:
                mutant.apply(tmp)
                refused_by = []
                for rel in mutant.files:
                    after = _findings(rel, (tmp / rel).read_text(errors="replace"))
                    refused_by += [c for c in after if _new(before[rel].get(c, []), after[c]) and c not in refused_by]
                gate_outcome = None
                if mutant.id in third_ids:
                    fuzz._forget(gate, tmp, mutant.files)
                    _, mutated = gate.audit(tmp, wanted)
                    gate_outcome = "refused" if mutated else "passed"
            finally:
                for rel, content in saved.items():
                    (tmp / rel).write_bytes(content)
                fuzz._forget(gate, tmp, mutant.files)
            family = "control" if mutant.family == "control" else mutant.family
            row: dict[str, Any] = {"id": mutant.id, "family": family, "what": mutant.what, "refused_by": [c for c in CANDIDATES if c in refused_by]}
            if gate_outcome is not None:
                row["gate"] = gate_outcome
            results.append(row)
    return summarise(root, results, standing, booleans_wanted, seed)


def _wanted(root: Path) -> list[str]:
    """The hypotheses the prose candidates take as failed; all four records must say so, or the candidates do not apply."""
    findings: list[str] = []
    verdicts = gate.registered_verdicts(root, findings)
    sections = gate.registered_sections(root, findings)
    booleans = gate.registered_booleans(sections, verdicts)
    held = sorted(h for h, (name, field) in gate.PROSE_VERDICTS.items() if booleans.get(name, {}).get(field) is not False)
    if held or findings:
        raise RuntimeError(f"the prose candidates assume every hypothesis of PROSE_VERDICTS failed; not so for {held} ({findings[:2]})")
    return list(_FAILED)


_FAMILIES_LEAK = ("prose-heldout", "prose-heldout-2", "read-heldout", "read-heldout-2", "prose-heldout-3", "read-heldout-3")
_FAMILIES_CONTROL = ("control", "prose-neutral-3", "read-benign-3")
_IN_SAMPLE = ("prose-heldout", "prose-heldout-2", "read-heldout", "read-heldout-2")


def summarise(root: Path, results: list[dict[str, Any]], standing: dict[str, dict[str, list[str]]], failed: list[str], seed: int) -> dict[str, Any]:
    families = [f for f in (*_FAMILIES_LEAK, *_FAMILIES_CONTROL) if any(r["family"] == f for r in results)]
    table: dict[str, dict[str, Any]] = {}
    for family in families:
        rows = [r for r in results if r["family"] == family]
        entry: dict[str, Any] = {"n": len(rows), "refused_by": {c: sum(c in r["refused_by"] for r in rows) for c in CANDIDATES}}
        kind = "prose" if family.startswith("prose") else "read" if family.startswith("read") else "any"
        applicable = [c for c in CANDIDATES if kind == "any" or c.startswith(kind)]
        entry["refused_by_any"] = sum(any(c in applicable for c in r["refused_by"]) for r in rows)
        if any("gate" in r for r in rows):
            entry["refused_by_the_gate"] = sum(r.get("gate") == "refused" for r in rows)
        table[family] = entry
    in_sample = [r for r in results if r["family"] in _IN_SAMPLE]
    surfaces = set(gate.PROSE_SURFACES)
    return {
        "what": "Candidate refusals for the fuzz survivors no gate holds, run beside the gate and not in it. "
                f"Written by {SELF} --write.",
        "decision": DECISION,
        "seed": seed,
        "gate_sha256": _sha(root, "scripts/check_registered_boundaries.py"),
        "fuzzer_sha256": _sha(root, "scripts/fuzz_registered_boundaries.py"),
        "fuzz_report_sha256": _sha(root, fuzz.REPORT_JSON),
        "prototypes_sha256": _sha(root, SELF),
        "heldout_3": {
            "lists": HELDOUT_3, "lists_sha256": _sha(root, HELDOUT_3), "lists_commit": HELDOUT_3_COMMIT, "prototypes_commit": PROTOTYPES_COMMIT,
        },
        "hypotheses_taken_as_failed": failed,
        "candidates": {
            c: {
                "what": WHAT[c], "kind": KIND[c],
                "standing_findings": sum(len(v) for v in standing.get(c, {}).values()),
                "standing_files": len(standing.get(c, {})),
                "standing_in_the_nine_prose_surfaces": sum(len(v) for rel, v in standing.get(c, {}).items() if rel in surfaces) if c.startswith("prose") else None,
                "no_gate_survivors_refused": sum(c in r["refused_by"] for r in in_sample),
            } for c in CANDIDATES
        },
        "n_no_gate_survivors": len(in_sample),
        "n_no_gate_survivors_refused_by_any": sum(bool(r["refused_by"]) for r in in_sample),
        "n_no_gate_survivors_refused_by_a_candidate_with_no_standing_finding": sum(
            any(not standing.get(c) for c in r["refused_by"]) for r in in_sample),
        "families": table,
        "standing": {c: {rel: found for rel, found in sorted(by_file.items())} for c, by_file in sorted(standing.items())},
        "mutants": results,
    }


# --- rendering ------------------------------------------------------------------------------

def render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def render_md(report: dict[str, Any]) -> str:
    cands = report["candidates"]
    lines = [
        "# Registered boundary: candidate refusals for the survivors no gate holds",
        "",
        f"Generated by `{SELF} --write` (seed {report['seed']}). Do not edit. Decision: `docs/DECISIONS.md` {report['decision']}.",
        f"Gate: `scripts/check_registered_boundaries.py`, SHA-256 `{report['gate_sha256']}`, unchanged by this work.",
        f"Fuzz report read: `{fuzz.REPORT_JSON}`, SHA-256 `{report['fuzz_report_sha256']}`.",
        "",
        "None of these candidates is in the gate. Each is closed-world: it says what is admitted and refuses the rest.",
        "`Standing` is what a candidate refuses in the committed tree with nothing changed, which is what adopting it would cost:",
        "every such place reworded, or declared by hand in a list the gate would then carry.",
        f"The {report['n_no_gate_survivors']} survivors were read before the candidates were written; their counts are in-sample.",
        "",
        "| Candidate | Admits | Kind | Standing | in files | Survivors refused |",
        "|---|---|---|---:|---:|---:|",
    ]
    for name in CANDIDATES:
        c = cands[name]
        lines.append(f"| `{name}` | {_cell(c['what'])} | {c['kind']} | {c['standing_findings']} | {c['standing_files']} | {c['no_gate_survivors_refused']} |")
    lines += [
        "",
        f"- Survivors refused by at least one candidate: {report['n_no_gate_survivors_refused_by_any']} of {report['n_no_gate_survivors']}.",
        f"- Survivors refused by a candidate that refuses nothing in the committed tree: {report['n_no_gate_survivors_refused_by_a_candidate_with_no_standing_finding']} of {report['n_no_gate_survivors']}.",
    ]
    for name in PROSE_CANDIDATES:
        lines.append(f"- `{name}`: {cands[name]['standing_in_the_nine_prose_surfaces']} of its {cands[name]['standing_findings']} standing findings are in the nine files of rule 11.")
    lines += ["", "## By family", "",
              "A leak family counts sentences or constructions a candidate should refuse; a control family counts ones it should pass.",
              "", "| Family | Kind | n | " + " | ".join(f"`{c}`" for c in CANDIDATES) + " | Any applicable | The gate |", "|---|---|---:|" + "---:|" * (len(CANDIDATES) + 2)]
    for family in (f for f in (*_FAMILIES_LEAK, *_FAMILIES_CONTROL) if f in report["families"]):
        entry = report["families"][family]
        kind = "control" if family in _FAMILIES_CONTROL else "leak, in-sample" if family in _IN_SAMPLE else "leak, third list"
        counts = " | ".join(str(entry["refused_by"][c]) for c in CANDIDATES)
        lines.append(f"| `{family}` | {kind} | {entry['n']} | {counts} | {entry['refused_by_any']} | {entry.get('refused_by_the_gate', 'not run')} |")
    held = report["heldout_3"]
    lines += [
        "", f"The third lists are `{held['lists']}` (SHA-256 `{held['lists_sha256']}`), added alone by commit `{held['lists_commit']}`,",
        f"after the candidates (commit `{held['prototypes_commit']}`) and before any candidate was run on them. Their author wrote the candidates.",
        "The gate column for them is the gate in the tree on a third list it was not changed for.",
    ]
    lines += ["", "## Survivors, one by one", "", "| Mutant | Refused by |", "|---|---|"]
    for row in report["mutants"]:
        if row["family"] in _IN_SAMPLE:
            lines.append(f"| {_cell(row['what'])} | {', '.join(f'`{c}`' for c in row['refused_by']) or 'none'} |")
    lines += ["", "## Third lists, one by one", "", "| Family | Mutant | Refused by | The gate |", "|---|---|---|---|"]
    for row in report["mutants"]:
        if row["family"].endswith("-3"):
            lines.append(f"| `{row['family']}` | {_cell(row['what'])} | {', '.join(f'`{c}`' for c in row['refused_by']) or 'none'} | {row.get('gate', '')} |")
    lines += ["", "## Controls of the fuzzer a candidate refuses", "", "| Control | Refused by |", "|---|---|"]
    for row in report["mutants"]:
        if row["family"] == "control" and row["refused_by"]:
            lines.append(f"| {_cell(row['what'])} | {', '.join(f'`{c}`' for c in row['refused_by'])} |")
    lines += ["", "## Standing findings of the read candidates", "",
              "Each is a place in a source on a registered verdict's path that the candidate would refuse today.", "",
              "| Candidate | Source | Finding |", "|---|---|---|"]
    for name in READ_CANDIDATES:
        for rel, found in report["standing"].get(name, {}).items():
            for finding in found:
                lines.append(f"| `{name}` | {rel} | {_cell(finding)} |")
    lines += ["", "## Standing findings of the prose candidates, by file", "",
              "The clauses themselves are in the JSON file.", "", "| File | " + " | ".join(f"`{c}`" for c in PROSE_CANDIDATES) + " |", "|---|" + "---:|" * len(PROSE_CANDIDATES)]
    files = sorted({rel for name in PROSE_CANDIDATES for rel in report["standing"].get(name, {})})
    for rel in files:
        lines.append(f"| {rel} | " + " | ".join(str(len(report["standing"].get(name, {}).get(rel, []))) for name in PROSE_CANDIDATES) + " |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--write", action="store_true", help=f"rewrite {REPORT_JSON} and {REPORT_MD}")
    parser.add_argument("--out", type=Path, default=None, help="write the JSON report here instead, and its page beside it")
    parser.add_argument("--seed", type=int, default=fuzz.DEFAULT_SEED)
    args = parser.parse_args(argv)
    report = run(_REPO_ROOT, args.seed)
    text, page = render_json(report), render_md(report)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
        args.out.with_suffix(".md").write_text(page)
        return 0
    if args.write:
        (_REPO_ROOT / REPORT_JSON).parent.mkdir(parents=True, exist_ok=True)
        (_REPO_ROOT / REPORT_JSON).write_text(text)
        (_REPO_ROOT / REPORT_MD).write_text(page)
        print(f"wrote {REPORT_JSON} and {REPORT_MD}")
        return 0
    stale = [rel for rel, fresh in ((REPORT_JSON, text), (REPORT_MD, page)) if not (_REPO_ROOT / rel).is_file() or (_REPO_ROOT / rel).read_text() != fresh]
    for rel in stale:
        print(f"{rel} differs from a fresh run; `make registered-boundary-survivors` rewrites it", file=sys.stderr)
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
