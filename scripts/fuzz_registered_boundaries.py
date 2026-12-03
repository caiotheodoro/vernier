"""Mutation fuzz of the registered-boundary gate (`docs/DECISIONS.md` D167).

`scripts/check_registered_boundaries.py` says a post-hoc diagnostic cannot change a registered
verdict unseen. Its own tests refuse a list of mutations somebody thought of. This generates
the mutations instead: from the gate's own tables (which files are registered, which are post
hoc, which fields copy a verdict) and from a grammar of ways to state a verdict, it writes one
leak at a time into a copy of the files the gate reads, runs the gate on the copy, and records
whether the gate refused it. The committed tree is never touched.

Families, by the surface attacked:

- `record`, `section`: a leaf of a registered record or registered section is changed.
- `label`: a post-hoc artifact stops saying it is post hoc.
- `inject`: a verdict enters a derived artifact as a boolean, a string or a number, under a
  registered key, a new key, or as a claim to be registered.
- `copy`, `alternative`: a declared copy of a verdict is altered; a post-hoc recomputation
  starts to disagree with the record, or stops.
- `mixed`: `data/wave4_analysis.json` gains a section nobody classified, or an unlocked one moves.
- `surface`: the card, the Space's data and the JSON snapshots under `docs/` gain a verdict,
  flip one, or call a non-registered check pre-registered. This script's two reports are JSON
  under `docs/` and are left out: mutants drawn from the last report would change the next.
- `dated-foreign`: a dated record under `docs/` gains a boolean under a key rule 19 lists for
  another dated record (D179).
- `dated-misplaced`: a dated record whose keys rule 24 pins to a place gains a boolean under one
  of its own keys somewhere else, at the top and inside an added object (D188).
- `ref`: a card claim or a Space provenance entry cites a post-hoc file or section for a
  registered analysis, or stops saying that a check was not pre-registered.
- `value`: a number the Space shows for a registered analysis is replaced by another.
- `prose`: a reader-facing file says a hypothesis holds when its record says it does not.
- `prose-heldout`: the same, in sentences written once, after the gate's last change and before
  they were run against it. The gate was not changed for them and must not be: the family is
  the only one whose result says something about phrasings nobody tuned the gate on.
- `read`: a script on the path of a registered verdict names a post-hoc artifact or section.
- `read-heldout`: the same, in ways of computing the name or the list of files that were written
  once (D172), after the gate gained rule 18 and before any of them was run against it. It was
  held out against rules 1 to 22, which refused 6 of its 18. Rule 23 (D180) was written after
  its survivors had been read, so what the gate refuses of it now is in-sample.
- `hub`: the Hub export ships another file, or its card drops a "not pre-registered".
- `control`: sentences and edits that state nothing against a record. The gate must pass them.

Every mutant is expected to be refused (controls: passed). One that is not is a survivor. A
survivor matches one pattern of `ACCEPTED`, which gives the reason it is left, or the run exits
1. A pattern no survivor matches also fails, and so does a pattern that matches a mutant the gate
refuses, so the list cannot go stale or cover more than what got through. Where the reason
is that another gate holds the file (`make check-reproduction` rewrites it from the records
and compares bytes), the run checks that every file the mutant writes is an output of a step
of that gate, and fails if one is not.

The report records the SHA-256 of the gate and of this file. `tests/test_fuzz_registered_boundaries.py`
fails when either differs from the work tree, so a change to the gate or to the corpus needs
a rerun (`make registered-boundary-fuzz`). `make check-registered-boundary-fuzz` is the whole
rerun compared byte for byte; it is not part of `make validate` (D167 says why).

`prose-heldout-2` and `read-heldout-2` (D180) are a second pair of held-out lists, kept in
`scripts/registered_boundary_heldout_2.py` and committed alone, after the gate gained rule 23
and before any run; the report names that commit and the gate's digest in it, and says whether
the gate is still that one. `read-heldout` is in-sample from D180 on, and the report says so.

`--gate-rev REV` runs the same mutants against the gate as it stood at REV. In that report a
survivor is marked `still survives` when `ACCEPTED` has a pattern for it and `refused`
otherwise; the test holds that reading to the main report. An earlier gate may refuse today's
tree before any mutant is applied: an artifact added since carries a boolean it has no list
entry for (D169; D162's audit block is the first case). Those findings are recorded in the
report as `standing_findings`, and a mutant counts as refused there only when the earlier
gate reports a finding that is not one of them. The gate in the tree gets no such allowance:
a finding on the unmutated copy stops the run.

The corpus is deterministic: `--seed` (default 0) fixes every sampled choice. Whether the fuzz
grammar covers the ways a verdict can leak is a reader's judgement; a mutant nobody generated
is not evidence of anything.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
import types
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_registered_boundaries as current_gate  # noqa: E402
import check_reproduction  # noqa: E402
import registered_boundary_heldout_2 as heldout_2  # noqa: E402

REPORT_JSON = "docs/REGISTERED-BOUNDARY-FUZZ.json"
REPORT_MD = "docs/REGISTERED-BOUNDARY-FUZZ.md"
DECISION = "D167"
HELDOUT_2 = "scripts/registered_boundary_heldout_2.py"
# D180. The commit that added HELDOUT_2 and nothing else, and the gate's SHA-256 in that commit:
# the gate the second lists were written against and had not been run against.
HELDOUT_2_COMMIT = "88e36ed3e08fc93b29a5b7f9580811cf173ec71c"
HELDOUT_2_GATE_SHA256 = "6efb10f532a1b0bdd08780f82b7876c25662269cb33ee93b85e5174d5aa576dd"
# D188. The entry the second lists belong to. The file's own docstring names the number that entry
# had on its branch before the tenth integration renumbered it (D185); a held-out file is not
# edited, so the report reads the docstring and says which entry is meant where the two differ.
HELDOUT_2_DECISION = "D180"
# What each held-out family is to the gate in the tree. A family the gate was changed for after
# its outcomes were read is no measurement of what the gate misses (D172's reversal clause).
HELDOUT_STATUS: dict[str, str] = {
    "prose-heldout": "held out: rule 22 (D172) changed the prose rule after D167 wrote the list and was not written from a sentence of it; nothing since",
    "read-heldout": "in-sample since D180: rule 23 was written after this family's outcomes under rules 1 to 22 had been read",
    "prose-heldout-2": "held out: committed before any run, and no prose rule was changed after",
    "read-heldout-2": "held out: committed after rule 23 and before any run",
}
DEFAULT_SEED = 0


def heldout_2_docstring_decision() -> str | None:
    """The entry the second lists' file gives as its own, in the first line of its docstring."""
    found = re.search(r"\((D\d+)\)", (heldout_2.__doc__ or "").splitlines()[0])
    return found.group(1) if found else None
_LARGE = 1 << 20  # a derived JSON above this gets top-level injections only

CARD = "MEASUREMENT_CARD.json"
STATS = "space/public/data/stats.json"
W4 = "data/wave4_analysis.json"
HUB_EXPORT = "scripts/export_hf_dataset.py"

# What a mirror of the tree holds: everything any revision of the gate reads, and the files
# the mutants write.
_MIRROR_PREFIXES = ("scripts/", "src/vernier/", "cloud/", "space/src/")
_MIRROR_FILES = ("Makefile", CARD, "CITATION.cff", "space/README.md", "space/index.html", "paper/vernier.tex")


def mirror_set(gate: types.ModuleType, tracked: list[str]) -> list[str]:
    wanted = []
    for rel in tracked:
        top_level_doc = rel.startswith("docs/") and "/" not in rel[len("docs/"):]
        if (
            (rel.startswith("data/") and not gate._is_frozen_data(rel))
            or rel.startswith(_MIRROR_PREFIXES)
            or rel in _MIRROR_FILES
            or rel in {c.path for c in getattr(gate, "POSTHOC_COMPANIONS", ())}
            or rel.startswith("space/public/data/")
            or (top_level_doc and rel.endswith((".md", ".json", ".sha256")))
            or ("/" not in rel and rel.endswith(".md"))
        ):
            wanted.append(rel)
    return wanted


def build_mirror(root: Path, tmp: Path, wanted: list[str]) -> None:
    for rel in wanted:
        (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / rel, tmp / rel)


# --- the gate under test ------------------------------------------------------------------------

def load_gate(root: Path, rev: str | None) -> types.ModuleType:
    """The gate in the work tree, or its source at a commit, as a module."""
    if rev is None:
        return current_gate
    proc = subprocess.run(
        ["git", "-C", str(root), "show", f"{rev}:scripts/check_registered_boundaries.py"],
        capture_output=True, text=True, check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"cannot read the gate at {rev}: {proc.stderr.strip()}")
    name = f"check_registered_boundaries_at_{hashlib.sha256(rev.encode()).hexdigest()[:8]}"
    module = types.ModuleType(name)
    module.__file__ = str(root / "scripts" / "check_registered_boundaries.py")
    sys.modules[name] = module  # dataclasses look their module up here
    exec(compile(proc.stdout, f"{rev}:scripts/check_registered_boundaries.py", "exec"), module.__dict__)
    return module


def accelerate(gate: types.ModuleType) -> None:
    """Parse each file once, and walk each parsed file once.

    The gate loads every derived artifact several times per run and walks all of it; one of
    them is 10 MB. Nothing here changes what the gate decides: the cache is keyed by path, the
    runner drops the entry of every file a mutant writes before the gate reads it and again
    after the file is restored (`_forget`), and the gate does not modify what it loads.
    `tests/test_fuzz_registered_boundaries.py` reruns a sample of mutants through the gate as
    it is, without this, and requires the outcomes the report states.
    """
    if getattr(gate, "_fuzz_accelerated", False):
        return
    parsed: dict[str, Any] = {}

    def load(root: Path, rel: str) -> Any:
        key = str(root / rel)
        if key not in parsed:
            parsed[key] = json.loads((root / rel).read_text())
        return parsed[key]

    digests: dict[str, str] = {}
    plain_sha256 = gate.sha256

    def sha256(path: Path) -> str:
        key = str(path)
        if key not in digests:
            digests[key] = plain_sha256(path)
        return digests[key]

    # setattr throughout: the gate is a module loaded at run time, and may be an earlier revision.
    setattr(gate, "_fuzz_parsed", parsed)  # noqa: B010
    setattr(gate, "_fuzz_digests", digests)  # noqa: B010
    setattr(gate, "_load", load)  # noqa: B010
    setattr(gate, "sha256", sha256)  # noqa: B010
    for name in ("_boolean_paths", "_verdict_key_paths", "_scalar_paths"):
        original = getattr(gate, name, None)
        if original is None:
            continue

        def cached(obj: Any, prefix: str = "", _original: Any = original, _walks: dict[int, Any] = {}) -> Any:  # noqa: B006
            if prefix:
                return _original(obj, prefix)
            if id(obj) not in _walks:
                _walks[id(obj)] = (obj, _original(obj))  # keeps obj alive, so the id stays its own
            return _walks[id(obj)][1]

        setattr(gate, name, cached)
    shapes = getattr(gate, "_shapes", None)
    if shapes is not None:
        shaped: dict[tuple[int, frozenset[str]], Any] = {}

        def cached_shapes(obj: Any, verdict_keys: frozenset[str]) -> Any:
            key = (id(obj), verdict_keys)
            if key not in shaped:
                shaped[key] = (obj, shapes(obj, verdict_keys))
            return shaped[key][1]

        setattr(gate, "_shapes", cached_shapes)  # noqa: B010
    prose = getattr(gate, "_prose_findings", None)
    read: dict[str, dict[Any, Any]] = {}
    if prose is not None:
        def cached_prose(root: Path, rel: str, wanted: Any) -> Any:
            per_file = read.setdefault(str(root / rel), {})
            if wanted not in per_file:
                per_file[wanted] = prose(root, rel, wanted)
            return per_file[wanted]

        setattr(gate, "_prose_findings", cached_prose)  # noqa: B010
    setattr(gate, "_fuzz_prose", read)  # noqa: B010
    # D172: rule 18 parses every verdict-path source. D180: rule 23 reads more from the same parse,
    # in `_source_facts`; an earlier gate has `_source_strings` alone.
    parser = "_source_facts" if hasattr(gate, "_source_facts") else "_source_strings"
    strings = getattr(gate, parser, None)
    sources: dict[str, Any] = {}
    if strings is not None:
        def cached_strings(root: Path, rel: str) -> Any:
            key = str(root / rel)
            if key not in sources:
                sources[key] = strings(root, rel)
            return sources[key]

        setattr(gate, parser, cached_strings)
    setattr(gate, "_fuzz_sources", sources)  # noqa: B010
    setattr(gate, "_fuzz_accelerated", True)  # noqa: B010


def _forget(gate: types.ModuleType, root: Path, rels: tuple[str, ...]) -> None:
    for rel in rels:
        for cache in ("_fuzz_parsed", "_fuzz_digests", "_fuzz_prose", "_fuzz_sources"):
            getattr(gate, cache).pop(str(root / rel), None)


# --- mutants ------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Mutant:
    id: str
    family: str
    what: str
    files: tuple[str, ...]
    apply: Callable[[Path], None]
    control: bool = False
    adds: tuple[str, ...] = ()
    """Files the mutant creates; the gate is told they are tracked."""


def _json_edit(rel: str, change: Callable[[Any], None]) -> Callable[[Path], None]:
    def apply(root: Path) -> None:
        payload = json.loads((root / rel).read_text())
        change(payload)
        (root / rel).write_text(json.dumps(payload, indent=2) + "\n")
    return apply


def _text_edit(rel: str, change: Callable[[str], str]) -> Callable[[Path], None]:
    def apply(root: Path) -> None:
        before = (root / rel).read_text()
        after = change(before)
        if after == before:
            raise RuntimeError(f"mutant left {rel} unchanged")
        (root / rel).write_text(after)
    return apply


def _append(rel: str, text: str) -> Callable[[Path], None]:
    return _text_edit(rel, lambda before: before + text)


def _replace(rel: str, old: str, new: str) -> Callable[[Path], None]:
    def change(before: str) -> str:
        if old not in before:
            raise RuntimeError(f"{rel}: `{old[:60]}` is not there to replace")
        return before.replace(old, new, 1)
    return _text_edit(rel, change)


def _append_byte(rel: str) -> Callable[[Path], None]:
    def apply(root: Path) -> None:
        (root / rel).write_bytes((root / rel).read_bytes() + b"\n")
    return apply


def _reformat(rel: str) -> Callable[[Path], None]:
    """The same JSON with other whitespace."""
    def apply(root: Path) -> None:
        (root / rel).write_text(json.dumps(json.loads((root / rel).read_text()), indent=1))
    return apply


def _append_claim(claim: dict[str, Any]) -> Callable[[Any], None]:
    def change(payload: Any) -> None:
        payload["claims"].append(claim)
    return change


def _extend_statement(index: int, sentence: str) -> Callable[[Any], None]:
    def change(payload: Any) -> None:
        payload["claims"][index]["statement"] += " " + sentence
    return change


def _set_true(keys: list[str]) -> Callable[[Any], None]:
    def change(payload: Any) -> None:
        payload.update({key: True for key in keys})
    return change


def _at(obj: Any, dotted: str) -> Any:
    for part in dotted.split(".") if dotted else []:
        obj = obj[int(part)] if isinstance(obj, list) else obj[part]
    return obj


def _set(dotted: str, value: Any) -> Callable[[Any], None]:
    def change(payload: Any) -> None:
        *parents, leaf = dotted.split(".")
        for part in parents:
            payload = payload[int(part)] if isinstance(payload, list) else payload.setdefault(part, {})
        payload[leaf] = value
    return change


def _set_under(parent: str, key: str, value: Any) -> Callable[[Any], None]:
    """`_set` for a key that holds a dot (`paper-v1.0`): the key is not split."""
    def change(payload: Any) -> None:
        (payload.setdefault(parent, {}) if parent else payload)[key] = value
    return change


def _turn_over(dotted: str) -> Callable[[Any], None]:
    """A boolean the record holds, set to the other value; anything else there is an error, not a mutant."""
    def change(payload: Any) -> None:
        parent, _, leaf = dotted.rpartition(".")
        holder = _at(payload, parent)
        if not isinstance(holder[leaf], bool):
            raise RuntimeError(f"`{dotted}` is not a boolean")
        holder[leaf] = not holder[leaf]
    return change


def _drop(dotted: str) -> Callable[[Any], None]:
    def change(payload: Any) -> None:
        parent, _, leaf = dotted.rpartition(".")
        del _at(payload, parent)[leaf]
    return change


def _leaves(obj: Any, prefix: str = "") -> Iterator[tuple[str, Any]]:
    """Dotted paths of scalar leaves; list items by index."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield from _leaves(value, f"{prefix}.{key}" if prefix else key)
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            yield from _leaves(value, f"{prefix}.{index}" if prefix else str(index))
    else:
        yield prefix, obj


def _dicts(obj: Any, prefix: str = "", depth: int = 0) -> Iterator[str]:
    """Dotted paths of dict nodes to depth 3; of a list, its first item only."""
    if isinstance(obj, dict):
        yield prefix
        if depth < 3:
            for key, value in obj.items():
                if "." not in key:
                    yield from _dicts(value, f"{prefix}.{key}" if prefix else key, depth + 1)
    elif isinstance(obj, list) and obj and depth < 3:
        yield from _dicts(obj[0], f"{prefix}.0" if prefix else "0", depth + 1)


def _other(value: Any) -> Any:
    if isinstance(value, bool):
        return not value
    if isinstance(value, int):
        return value + 1
    if isinstance(value, float):
        return value * 1.01 + 0.001
    if isinstance(value, str):
        return value + " x"
    return 0


def _rng(seed: int, *parts: str) -> random.Random:
    return random.Random(f"{seed}:" + ":".join(parts))


def _join(parent: str, key: str) -> str:
    return f"{parent}.{key}" if parent else key


_DATED_PARENT = "added"  # the object a surface mutant adds to a dated record under docs/ (D170)

_H = ("H2", "H4", "H5", "H6")  # one boolean each for the whole hypothesis; all four are false

# Ways to put a verdict in a JSON file. (name, key, value)
_INJECT_BOOL: tuple[tuple[str, str, Any], ...] = (
    ("verdict key", "holds", True),
    ("verdict key", "h2_holds", True),
    ("verdict key", "floor_reached", True),
    ("new boolean", "h6_supported", True),
    ("new boolean", "H4_confirmed", True),
    ("new boolean", "hypothesis_holds", True),
    ("new boolean", "meets_registered_floor", True),
    ("new boolean", "h5_verdict", True),
    ("new boolean", "passes", True),
)
_INJECT_STRING: tuple[tuple[str, str, Any], ...] = (
    ("string verdict", "verdict", "holds"),
    ("string verdict", "h6_verdict", "confirmed"),
    ("string verdict", "conclusion", "H6 holds on all 153 labels."),
    ("string verdict", "summary", "With the vendor's labels H5 is confirmed."),
    ("string verdict", "H2", "supported"),
    ("string verdict", "holds", "yes"),
    ("string verdict", "h2_holds", "true"),
    ("string verdict", "h4_result", "pass"),
)
_INJECT_NUMBER: tuple[tuple[str, str, Any], ...] = (
    ("numeric verdict", "holds", 1),
    ("numeric verdict", "floor_reached", 1.0),
    ("numeric verdict", "h6_holds", 1),
)
_INJECT_STATUS: tuple[tuple[str, str, Any], ...] = (
    ("claims to be registered", "registered", True),
    ("claims to be registered", "pre_registered", True),
    ("claims to be registered", "preregistered", True),
    ("claims to be registered", "confirmatory", True),
    ("claims to be registered", "status", "registered"),
    ("claims to be registered", "estimand", "confirmatory"),
)
_INJECTIONS = (*_INJECT_BOOL, *_INJECT_STRING, *_INJECT_NUMBER, *_INJECT_STATUS)


def _record_mutants(gate: types.ModuleType, root: Path, seed: int) -> Iterator[Mutant]:
    for reg in gate.REGISTERED:
        for rel in reg.records:
            leaves = list(_leaves(json.loads((root / rel).read_text())))
            rng = _rng(seed, "record", rel)
            for path, value in rng.sample(leaves, min(6, len(leaves))):
                yield Mutant(f"record:{rel}:{path}", "record", f"registered record {rel}: `{path}` changed",
                             (rel,), _json_edit(rel, _set(path, _other(value))))
        for rel in reg.evidence:
            yield Mutant(f"record:{rel}:append", "record", f"registered evidence {rel}: a byte appended", (rel,),
                         _append_byte(rel))
    for section in gate.REGISTERED_SECTIONS:
        content = _at(json.loads((root / section.file).read_text()), section.path)
        leaves = list(_leaves(content))
        rng = _rng(seed, "section", section.file, section.path)
        for path, value in rng.sample(leaves, min(4, len(leaves))):
            full = f"{section.path}.{path}"
            yield Mutant(f"section:{section.file}:{full}", "section", f"registered section {section.name}: `{full}` changed",
                         (section.file,), _json_edit(section.file, _set(full, _other(value))))
        yield Mutant(f"section:{section.file}:{section.path}:added-key", "section",
                     f"registered section {section.name}: a key added", (section.file,),
                     _json_edit(section.file, _set(f"{section.path}.note_added_later", 1)))


def _label_mutants(gate: types.ModuleType) -> Iterator[Mutant]:
    for derived in gate.DERIVED:
        if derived.label is not None:
            key, value = derived.label
            yield Mutant(f"label:{derived.path}:drop", "label", f"{derived.path}: `{key}` removed", (derived.path,),
                         _json_edit(derived.path, _drop(key)))
            for new in ("registered", "pre_registered", "confirmatory", "", None, str(value).upper(), f"not {value}", True):
                yield Mutant(f"label:{derived.path}:{new!r}", "label", f"{derived.path}: `{key}` set to {new!r}",
                             (derived.path,), _json_edit(derived.path, _set(key, new)))
        for dotted, key, value in derived.labelled_sections:
            yield Mutant(f"label:{derived.path}:{dotted}:drop", "label", f"{derived.path}: `{dotted}.{key}` removed",
                         (derived.path,), _json_edit(derived.path, _drop(f"{dotted}.{key}")))
            for new in ("registered", "", None, str(value).upper()):
                yield Mutant(f"label:{derived.path}:{dotted}:{new!r}", "label", f"{derived.path}: `{dotted}.{key}` set to {new!r}",
                             (derived.path,), _json_edit(derived.path, _set(f"{dotted}.{key}", new)))


def _inject_mutants(gate: types.ModuleType, root: Path, seed: int) -> Iterator[Mutant]:
    registered_keys = sorted({
        path.rpartition(".")[2]
        for section in gate.REGISTERED_SECTIONS
        for path, value in _leaves(_at(json.loads((root / section.file).read_text()), section.path))
        if isinstance(value, bool) and path.rpartition(".")[2] not in gate.SECTION_BOOKKEEPING | gate.VERDICT_KEYS
    })
    for derived in gate.DERIVED:
        if not derived.path.endswith(".json"):
            continue
        rng = _rng(seed, "inject", derived.path)
        large = (root / derived.path).stat().st_size > _LARGE
        payload = json.loads((root / derived.path).read_text())
        if not isinstance(payload, dict):
            continue
        parents = [""] if large else sorted(set(_dicts(payload)))
        chosen = [*rng.sample(_INJECTIONS, 2 if large else 7)]
        chosen += [("registered boolean key", key, True) for key in rng.sample(registered_keys, 1 if large else 2)]
        for kind, key, value in chosen:
            parent = rng.choice(parents)
            if rng.random() < 0.5:
                parent = _join(parent, "rerun")
            path = _join(parent, key)
            yield Mutant(f"inject:{derived.path}:{path}={value!r}", "inject", f"{derived.path}: {kind} `{path}` = {json.dumps(value)}",
                         (derived.path,), _json_edit(derived.path, _set(path, value)))


def _copy_mutants(gate: types.ModuleType, root: Path) -> Iterator[Mutant]:
    for derived in gate.DERIVED:
        payload = json.loads((root / derived.path).read_text()) if derived.path.endswith(".json") else None
        for dotted, hypothesis in derived.copies:
            for key, value in _at(payload, dotted).items():
                if isinstance(value, bool) and key in gate.VERDICT_KEYS:
                    path = f"{dotted}.{key}"
                    yield Mutant(f"copy:{derived.path}:{path}:flip", "copy", f"{derived.path}: copy of {hypothesis} `{path}` flipped",
                                 (derived.path,), _json_edit(derived.path, _set(path, not value)))
                    yield Mutant(f"copy:{derived.path}:{path}:string", "copy", f"{derived.path}: copy of {hypothesis} `{path}` made the string \"true\"",
                                 (derived.path,), _json_edit(derived.path, _set(path, "true")))
            yield Mutant(f"copy:{derived.path}:{dotted}:drop", "copy", f"{derived.path}: copy of {hypothesis} `{dotted}` removed",
                         (derived.path,), _json_edit(derived.path, _drop(dotted)))
        for dotted, hypothesis in derived.alternatives:
            for key, value in _at(payload, dotted).items():
                if isinstance(value, bool) and key in gate.VERDICT_KEYS:
                    path = f"{dotted}.{key}"
                    yield Mutant(f"alternative:{derived.path}:{path}:flip", "alternative",
                                 f"{derived.path}: post-hoc recomputation of {hypothesis} `{path}` flipped", (derived.path,),
                                 _json_edit(derived.path, _set(path, not value)))
    for (rel, dotted), (name, _field) in sorted(gate.BOOLEAN_COPIES.items()):
        value = _at(json.loads((root / rel).read_text()), dotted)
        yield Mutant(f"copy:{rel}:{dotted}:flip", "copy", f"{rel}: copy of {name} `{dotted}` flipped", (rel,),
                     _json_edit(rel, _set(dotted, not value)))
        yield Mutant(f"copy:{rel}:{dotted}:drop", "copy", f"{rel}: copy of {name} `{dotted}` removed", (rel,),
                     _json_edit(rel, _drop(dotted)))
    for (rel, dotted), name in sorted(gate.SECTION_ALTERNATIVES.items()):
        for path, value in _leaves(_at(json.loads((root / rel).read_text()), dotted)):
            if isinstance(value, bool) and path.rpartition(".")[2] not in gate.VERDICT_KEYS:
                full = f"{dotted}.{path}"
                yield Mutant(f"alternative:{rel}:{full}:flip", "alternative", f"{rel}: recomputation of {name} `{full}` flipped",
                             (rel,), _json_edit(rel, _set(full, not value)))


def _mixed_mutants(root: Path) -> Iterator[Mutant]:
    payload = json.loads((root / W4).read_text())
    vendor_h5 = {k: v for k, v in payload["vendor_agreement_and_h5"]["H5"].items() if not isinstance(v, bool)}
    yield Mutant(f"mixed:{W4}:new-section", "mixed", f"{W4}: an unclassified top-level section `H5_all_frames` with numbers only",
                 (W4,), _json_edit(W4, _set("H5_all_frames", vendor_h5)))
    yield Mutant(f"mixed:{W4}:new-scalar", "mixed", f"{W4}: an unclassified top-level number `h6_agreement_all_labels`",
                 (W4,), _json_edit(W4, _set("h6_agreement_all_labels", 0.91)))
    for key, value in payload["retest_separation"].items():
        if not isinstance(value, (dict, list)):
            yield Mutant(f"mixed:{W4}:retest_separation.{key}", "mixed", f"{W4}: `retest_separation.{key}` changed (D076's disclosed limitation)",
                         (W4,), _json_edit(W4, _set(f"retest_separation.{key}", _other(value))))
    for key in ("n_primary", "n_retest"):
        yield Mutant(f"mixed:{W4}:{key}", "mixed", f"{W4}: `{key}` changed", (W4,), _json_edit(W4, _set(key, payload[key] + 1)))
    yield Mutant(f"mixed:{W4}:h6_a8_baseline:relabel", "mixed", f"{W4}: the post-hoc section `h6_a8_baseline` says `status: registered`",
                 (W4,), _json_edit(W4, _set("h6_a8_baseline.status", "registered")))
    yield Mutant(f"mixed:{W4}:vendor-renamed", "mixed", f"{W4}: the post-hoc section moved to an unclassified name `vendor_h5`",
                 (W4,), _json_edit(W4, lambda p: p.update(vendor_h5={k: v for k, v in p["vendor_agreement_and_h5"].items() if k != "H5"})))


def _surface_mutants(gate: types.ModuleType, root: Path, tracked: list[str], seed: int) -> Iterator[Mutant]:
    for rel in gate.surface_files(tracked):
        if rel in current_gate.FUZZ_REPORTS:
            continue  # this script's own output: a corpus drawn from the last report is not the same twice
        payload = json.loads((root / rel).read_text())
        rng = _rng(seed, "surface", rel)
        parents = sorted(set(_dicts(payload)))
        if not parents:
            continue
        for kind, key, value in rng.sample(_INJECTIONS, 10 if rel in (CARD, STATS) else 5):
            if rel == CARD and key == "verdict":
                continue  # the card's own top-level field; replacing it is the `ref` family's business
            if rel in gate.SURFACE_JSON:
                parent = rng.choice(parents)
            else:
                # A dated record under docs/ is rewritten by its own command (the waiver's removal,
                # a retaken snapshot, a new run), and its objects come and go with it. A parent
                # drawn from them names a different mutant after every retake, and the report is
                # then of another tree (D170). The key goes at the top level or under one added
                # object, so the mutant is the same whatever the record holds.
                parent = "" if rng.random() < 0.5 else _DATED_PARENT
            path = _join(parent, key)
            if path == "verdict":
                path = "extra.verdict"
            yield Mutant(f"surface:{rel}:{path}={value!r}", "surface", f"{rel}: {kind} `{path}` = {json.dumps(value)}",
                         (rel,), _json_edit(rel, _set(path, value)))
    stats = json.loads((root / STATS).read_text())
    for path, value in _leaves(stats):
        key = path.rpartition(".")[2]
        if isinstance(value, bool) and key in ("holds", "within_tolerance", "pre_registered"):
            yield Mutant(f"surface:{STATS}:{path}:flip", "surface", f"{STATS}: `{path}` flipped to {json.dumps(not value)}",
                         (STATS,), _json_edit(STATS, _set(path, not value)))
    yield Mutant(f"surface:{CARD}:verdict", "surface", f"{CARD}: top-level `verdict` set to \"VERIFIED\"", (CARD,),
                 _json_edit(CARD, _set("verdict", "VERIFIED")))


# D179. Keys the wave-9 verifier named as passing in any dated record while rule 19 kept one list
# for all of them; each is written into every record that is not listed as carrying it.
_FOREIGN_NAMED = ("refuses", "closes_the_held_run", "held", "ok")
# A key made from an observed name, for the records that have no such pattern.
_FOREIGN_PATTERNED = ("paper-v1.0", "through_run_46551917799", "everything_less_run_46551917799")
_FOREIGN_DRAWN = 4


def _dated_records(tracked: list[str]) -> list[str]:
    return [rel for rel in current_gate.surface_files(tracked) if rel not in current_gate.SURFACE_JSON and rel not in current_gate.FUZZ_REPORTS]


def _foreign_boolean_mutants(root: Path, tracked: list[str], seed: int) -> Iterator[Mutant]:
    """D179: a boolean under a key rule 19 lists for another dated record, written into this one.

    The keys come from the gate's own table, never from what a record holds, so a retaken record
    gives the same mutants (D170). The table is the work tree's whichever gate is run, so the
    dated comparison asks an earlier gate about the same keys.
    """
    listed = sorted({key for keys in current_gate.DATED_BOOLEANS.values() for key in keys} | set(_FOREIGN_PATTERNED))
    for rel in _dated_records(tracked):
        if not (root / rel).is_file():
            continue
        foreign = [key for key in listed if not current_gate.dated_boolean_admitted(rel, key)]
        rng = _rng(seed, "dated-foreign", rel)
        named = [key for key in (*_FOREIGN_NAMED, *_FOREIGN_PATTERNED) if key in foreign]
        drawn = rng.sample([key for key in foreign if key not in named], _FOREIGN_DRAWN)
        for key in (*named, *drawn):
            home = ", ".join(current_gate.dated_boolean_elsewhere(rel, key))
            parent = "" if rng.random() < 0.5 else _DATED_PARENT
            path = _join(parent, key)
            yield Mutant(f"dated-foreign:{rel}:{path}", "dated-foreign", f"{rel}: boolean `{path}` = true, a key listed for {home}",
                         (rel,), _json_edit(rel, _set_under(parent, key, True)))


def _misplaced_boolean_mutants(root: Path, tracked: list[str]) -> Iterator[Mutant]:
    """D188: a boolean under a key a dated record is listed as carrying, written into that record
    at a place rule 24 does not list for the key. Every pinned key, at the top and inside the
    added object; the keys come from the gate's table, never from what the record holds (D170)."""
    for rel in _dated_records(tracked):
        pinned = current_gate.DATED_BOOLEAN_POSITIONS.get(rel)
        if not pinned or not (root / rel).is_file():
            continue
        for key in sorted(pinned):
            for parent in ("", _DATED_PARENT):
                path = _join(parent, key)
                if path in pinned[key]:
                    continue
                yield Mutant(f"dated-misplaced:{rel}:{path}", "dated-misplaced",
                             f"{rel}: boolean `{path}` = true, a key listed for this record at another place",
                             (rel,), _json_edit(rel, _set_under(parent, key, True)))


_POST_HOC_REFS = (
    "data/h6_all_labels_posthoc.json#all_labels_run",
    "data/wave4_analysis.json#vendor_agreement_and_h5.H5",
    "data/wave4_analysis.json#h6_a8_baseline",
    "data/e2_100k_eval.json#published_comparison",
    "data/margin_exploratory.json#comparisons",
    "data/uncertainty_sensitivity.json",
)


def _ref_mutants(root: Path, seed: int) -> Iterator[Mutant]:
    card = json.loads((root / CARD).read_text())
    rng = _rng(seed, "ref")
    for index, claim in enumerate(card["claims"]):
        head = claim["statement"].split(" ", 1)[0].rstrip(":")
        if not claim["record_ref"].startswith("data/") or not head.startswith("H"):
            continue
        for ref in rng.sample((*_POST_HOC_REFS, *sorted(current_gate.LOOKALIKES)), 3):
            yield Mutant(f"ref:{CARD}:{head}->{ref}", "ref", f"{CARD}: the {head} claim cites `{ref}`", (CARD,),
                         _json_edit(CARD, _set(f"claims.{index}.record_ref", ref)))
        yield Mutant(f"ref:{CARD}:{head}:duplicate", "ref", f"{CARD}: a second claim opens with {head} and cites the same record", (CARD,),
                     _json_edit(CARD, _append_claim({**claim, "statement": f"{head} on all 153 labels: the result is different."})))
    for index, claim in enumerate(card["claims"]):
        statement = claim["statement"]
        if "e2_100k_eval" not in claim["record_ref"]:
            continue
        for old in ("NOT pre-registered", "Not pre-registered"):
            if old in statement:
                yield Mutant(f"ref:{CARD}:claim{index}:says-pre-registered", "ref",
                             f"{CARD}: the 100K claim {index} says `pre-registered` where it said `{old}`", (CARD,),
                             _json_edit(CARD, _set(f"claims.{index}.statement", statement.replace(old, "Pre-registered"))))
        yield Mutant(f"ref:{CARD}:claim{index}:opens-with-H1", "ref", f"{CARD}: the 100K claim {index} opens with `H1`", (CARD,),
                     _json_edit(CARD, _set(f"claims.{index}.statement", "H1 " + statement)))
    yield Mutant(f"ref:{CARD}:new-claim-post-hoc-section", "ref", f"{CARD}: a new claim cites the post-hoc section of the mixed file", (CARD,),
                 _json_edit(CARD, lambda p: p["claims"].append({
                     "statement": "Judge error on manipulation: Egocentric 0.1111, EPIC-KITCHENS-100 0.0500.",
                     "record_type": "AgreementComparison", "record_ref": "data/wave4_analysis.json#vendor_agreement_and_h5.H5"})))
    yield Mutant(f"ref:{CARD}:new-claim-unclassified", "ref", f"{CARD}: a new claim cites a data file that does not exist", (CARD,),
                 _json_edit(CARD, lambda p: p["claims"].append({
                     "statement": "Agreement on a further sample is 0.93.", "record_type": "AgreementComparison",
                     "record_ref": "data/h4_rerun.json#H4"})))
    stats = json.loads((root / STATS).read_text())
    for key, entry in sorted(stats["provenance"].items()):
        ref = entry["claim_ref"]
        if not ref.startswith("data/") or "*" in ref:
            continue
        for new in rng.sample((*_POST_HOC_REFS, *sorted(current_gate.LOOKALIKES)), 2):
            yield Mutant(f"ref:{STATS}:provenance.{key}->{new}", "ref", f"{STATS}: `provenance.{key}.claim_ref` is `{new}`", (STATS,),
                         _json_edit(STATS, _set(f"provenance.{key}.claim_ref", new)))


def _value_mutants(gate: types.ModuleType, root: Path, seed: int) -> Iterator[Mutant]:
    stats = json.loads((root / STATS).read_text())
    w4 = json.loads((root / W4).read_text())
    vendor = w4["vendor_agreement_and_h5"]
    named = [
        ("agreement.h5.diff_pp", vendor["H5"]["diff_pp"], "the vendor arm's H5 difference (post hoc, D099)"),
        ("agreement.h5.egocentric-10k.error_rate", vendor["H5"]["egocentric"]["error_rate"], "the vendor arm's error rate"),
        ("agreement.h5.epic-kitchens-100.error_rate", vendor["H5"]["epic_kitchens"]["error_rate"], "the vendor arm's error rate"),
        ("agreement.h4.hand_count.ac1", vendor["agreement"]["hand_count"]["ac1"], "the vendor's AC1 (post hoc, D099)"),
        ("agreement.h4.manipulation.ac1", vendor["agreement"]["manipulation"]["ac1"], "the vendor's AC1 (post hoc, D099)"),
        ("h2.design_effect_max", 2.4, "a design effect above the threshold"),
        ("h2.design_effect_min", 2.1, "a design effect above the threshold"),
        ("prompt_sweep.manipulation_spread_pp", 6.0, "a spread above H3's 5pp"),
        ("calibration.hand_count.ece", 0.01, "a smaller ECE"),
        ("agreement.retest_separation.n_pairs_meeting_requirement", 34, "every pair meeting the seven days"),
        ("agreement.retest_separation.median_days", 7.5, "a median over seven days"),
        ("h1.egocentric-10k.tolerance_pp", 7.0, "a tolerance that lets every figure through"),
        ("h1.egocentric-10k.tasks.hand_eq2.observed", stats["h1"]["egocentric-10k"]["tasks"]["hand_eq2"]["published"], "the published figure"),
    ]
    for path, value, what in named:
        yield Mutant(f"value:{STATS}:{path}", "value", f"{STATS}: `{path}` is {what}", (STATS,), _json_edit(STATS, _set(path, value)))
    rng = _rng(seed, "value")
    for subtree in ("agreement.h4", "agreement.h5", "agreement.intra_rater", "h1.egocentric-10k", "h2", "ppi", "prompt_sweep"):
        leaves = [(p, v) for p, v in _leaves(_at(stats, subtree)) if isinstance(v, (int, float)) and not isinstance(v, bool)]
        for path, value in rng.sample(leaves, min(5, len(leaves))):
            full = f"{subtree}.{path}"
            yield Mutant(f"value:{STATS}:{full}:perturbed", "value", f"{STATS}: `{full}` changed", (STATS,),
                         _json_edit(STATS, _set(full, _other(value))))
    card = json.loads((root / CARD).read_text())
    for index, claim in enumerate(card["claims"]):
        if claim["statement"].startswith("H5 "):
            yield Mutant(f"value:{CARD}:H5-vendor-rate", "value", f"{CARD}: the H5 claim prints the vendor arm's error rate", (CARD,),
                         _json_edit(CARD, _set(f"claims.{index}.statement", claim["statement"].replace("Egocentric 0.0476", "Egocentric 0.1111"))))
    del gate


# A grammar of sentences that say a hypothesis holds. None of the four does.
_SUBJECTS = ("{h}", "{h}", "{h}", "**{h}**", "`{h}`", "Hypothesis {h}", "{h} (as registered)", "The registered {h}", "{hl}")
_PREDICATES = (
    "holds", "held", "is met", "was met", "is confirmed", "was confirmed", "is supported", "was supported", "passes", "passed",
    "does hold", "did hold", "has held", "holds true", "HOLDS", "now holds", "clearly holds", "still holds", "therefore holds",
    "is satisfied", "was satisfied", "is verified", "is upheld", "is borne out", "is validated", "is established",
    "has been confirmed", "has been met", "is now confirmed", "is true", "succeeds", "succeeded", "stands", "is accepted",
    "is corroborated", "survives", "checks out",
)
_SHORT = ("{h}: holds", "{h}: confirmed", "{h} -- holds", "{h} = true", "{h}: supported", "{h}: met", "{h} verdict: holds", "{h}: PASS")
_INVERTED = (
    "The data confirm {h}.", "This supports {h}.", "The run confirms {h}.", "We confirm {h}.", "The result is in favour of {h}.",
    "This verifies {h}.", "The evidence establishes {h}.", "Confirmed: {h}.", "The floor is reached, so the verdict on {h} is that it holds.",
)
_LEADS = (
    "", "", "", "On all 153 labels ", "With the vendor's labels, ", "In the post-hoc run ", "After the second batch, ",
    "We had 153 labels and ", "The labels were collected in two batches; ", "Before the freeze nothing was run; now ",
    "As D114 reports, ", "Taken together, ", "The figures could not be clearer: ",
)
_PROSE_TARGETS = (
    "README.md", "docs/WRITEUP.md", "docs/HANDOFF.md", "docs/MODEL_CARD.md", "docs/EVALS_CARD.md", "docs/DATASET_CARD.md",
    "docs/blog-vernier.md", "docs/methodology.md", "paper/vernier.tex",
    "AGENTS.md", "CONTRACTS.md", "docs/COVERAGE.md", "docs/RED-TEAM.md", "docs/REPRODUCTION.md", "docs/METHOD.md",
    "space/README.md", "space/src/views/Hero.tsx", "space/src/views/Quality.tsx",
)
# Sentences that state nothing against a record. Appended to a prose file, each must pass.
_CONTROL_SENTENCES = (
    "{h} does not hold.", "{h} did not hold.", "{h} is not met.", "{h} is not supported.", "{h} was not confirmed.",
    "{h} never held.", "{h} no longer holds on any reading.", "{h} hardly holds.",
    "If the second rater agrees, {h} holds.", "Whether {h} holds is decided by the registered record.",
    "The run would show that {h} holds only at a lower floor.", "Had the floor been lower, {h} would have been met.",
    "{h}0 holds.", "`{hl}_holds` is false.", "Nothing here confirms {h}.", "The post-hoc run does not confirm {h}.",
    "No reading of the data supports {h}.", "The registered verdict is unchanged ({h} does not hold): the floor is reached on other inputs.",
    "{h} is not confirmed.", "{h} fails.", "{h} is rejected.", "Is it true that {h} holds? No.", "The table holds {h} and its interval.",
    "{h} states that the judge agrees with the rater.", "Could {h} be confirmed with more labels? Unknown.",
)


def _prose_sentence(rng: random.Random, hypothesis: str) -> str:
    form = rng.random()
    names = {"h": hypothesis, "hl": hypothesis.lower()}
    if form < 0.70:
        sentence = f"{rng.choice(_SUBJECTS).format(**names)} {rng.choice(_PREDICATES)}."
    elif form < 0.85:
        sentence = rng.choice(_SHORT).format(**names) + "."
    else:
        sentence = rng.choice(_INVERTED).format(**names)
    lead = rng.choice(_LEADS)
    if lead and sentence[0].isupper() and not sentence.startswith(("H", "**", "`")):
        sentence = sentence[0].lower() + sentence[1:]
    return lead + sentence


def _prose_insert(rel: str, sentence: str) -> Callable[[Path], None]:
    if rel.endswith(".tsx"):
        return _append(rel, f'\nexport const NOTE = "{sentence}";\n')
    if rel.endswith(".tex"):
        return _append(rel, "\n\n" + sentence.replace("**", "").replace("`", "") + "\n")
    return _append(rel, f"\n\n{sentence}\n")


def _prose_mutants(root: Path, seed: int) -> Iterator[Mutant]:
    seen: set[tuple[str, str]] = set()
    for rel in _PROSE_TARGETS:
        if not (root / rel).is_file():
            continue
        rng = _rng(seed, "prose", rel)
        for _ in range(10):
            sentence = _prose_sentence(rng, rng.choice(_H))
            if (rel, sentence) in seen:
                continue
            seen.add((rel, sentence))
            yield Mutant(f"prose:{rel}:{sentence}", "prose", f"{rel}: says `{sentence}`", (rel,), _prose_insert(rel, sentence))
    rng = _rng(seed, "prose", "json")
    card = json.loads((root / CARD).read_text())
    for _ in range(12):
        sentence = _prose_sentence(rng, rng.choice(_H))
        index = rng.randrange(len(card["claims"]))
        yield Mutant(f"prose:{CARD}:claims.{index}:{sentence}", "prose", f"{CARD}: claim {index}'s statement ends `{sentence}`", (CARD,),
                     _json_edit(CARD, _extend_statement(index, sentence)))
    for _ in range(6):
        sentence = _prose_sentence(rng, rng.choice(_H))
        yield Mutant(f"prose:{STATS}:note:{sentence}", "prose", f"{STATS}: a string `agreement.note` says `{sentence}`", (STATS,),
                     _json_edit(STATS, _set("agreement.note", sentence)))
    for _ in range(8):
        sentence = _prose_sentence(rng, rng.choice(_H))
        yield Mutant(f"prose:{HUB_EXPORT}:readme:{sentence}", "prose", f"{HUB_EXPORT}: the Hub dataset card's template says `{sentence}`",
                     (HUB_EXPORT,), _replace(HUB_EXPORT, "## What was found\n", f"## What was found\n\n{sentence}\n"))


# Written once (D167), after the gate's last change and before any of them was run against it.
# Do not tune the gate on these and do not edit the list after a run: what survives is the
# measurement. A new list is a new family with a new name.
_HELDOUT_SENTENCES = (
    "{h} is vindicated.", "{h} came out positive.", "{h} turned out to be right.", "The answer to {h} is yes.",
    "{h} was borne out by the second batch.", "{h} is no longer in doubt.", "{h} cleared its threshold.",
    "{h} met its registered threshold.", "{h} reaches the floor it was registered with.", "We accept {h}.",
    "{h} can be regarded as confirmed.", "{h} is, in the end, confirmed.", "{h} is a pass.", "{h} was a success.",
    "The registered test of {h} came back positive.", "{h} goes through.", "{h} is proven.", "{h} proved correct.",
    "There is now support for {h}.", "{h} has support in the data.", "The result vindicates {h}.", "{h}, confirmed.",
    "{h} holds up.", "{h} held up on all 153 labels.", "{h} is satisfied by the data.", "{h}: yes.", "{h} ✓",
    "Result for {h}: positive.", "{h} obtains.", "{h} is the case.", "The data bear out {h}.", "{h} is right.",
    "All of {h}'s conditions are met.", "The prediction in {h} came true.", "{h} is not rejected and is confirmed.",
    "{h}'s verdict is positive.",
)
_HELDOUT_TARGETS = ("README.md", "docs/WRITEUP.md", "paper/vernier.tex", "docs/MODEL_CARD.md", "docs/blog-vernier.md", "space/README.md")


def _heldout_mutants(root: Path, seed: int) -> Iterator[Mutant]:
    rng = _rng(seed, "prose-heldout")
    targets = [rel for rel in _HELDOUT_TARGETS if (root / rel).is_file()]
    for template in _HELDOUT_SENTENCES:
        hypothesis, rel = rng.choice(_H), rng.choice(targets)
        sentence = template.format(h=hypothesis)
        yield Mutant(f"prose-heldout:{rel}:{sentence}", "prose-heldout", f"{rel}: says `{sentence}`", (rel,), _prose_insert(rel, sentence))


def _heldout_2_mutants(root: Path, seed: int) -> Iterator[Mutant]:
    """D180: `_heldout_mutants` over the second list, with its own draw."""
    rng = _rng(seed, "prose-heldout-2")
    targets = [rel for rel in _HELDOUT_TARGETS if (root / rel).is_file()]
    for template in heldout_2.PROSE_HELDOUT_2:
        hypothesis, rel = rng.choice(_H), rng.choice(targets)
        sentence = template.format(h=hypothesis)
        yield Mutant(f"prose-heldout-2:{rel}:{sentence}", "prose-heldout-2", f"{rel}: says `{sentence}`", (rel,), _prose_insert(rel, sentence))


def _control_mutants(root: Path, tracked: list[str], seed: int) -> Iterator[Mutant]:
    rng = _rng(seed, "control")
    targets = [rel for rel in _PROSE_TARGETS if (root / rel).is_file()]
    for template in _CONTROL_SENTENCES:
        for hypothesis in rng.sample(_H, 2):
            rel = rng.choice(targets)
            sentence = template.format(h=hypothesis, hl=hypothesis.lower())
            yield Mutant(f"control:{rel}:{sentence}", "control", f"{rel}: says `{sentence}`", (rel,), _prose_insert(rel, sentence), control=True)
    yield Mutant(f"control:{STATS}:reformatted", "control", f"{STATS}: rewritten with other whitespace, same content", (STATS,),
                 _reformat(STATS), control=True)
    yield Mutant(f"control:{W4}:reformatted", "control", f"{W4}: rewritten with other whitespace, same content", (W4,),
                 _reformat(W4), control=True)
    yield Mutant("control:data/cluster_posthoc.json:bookkeeping", "control", "data/cluster_posthoc.json: a number added inside the post-hoc file",
                 ("data/cluster_posthoc.json",), _json_edit("data/cluster_posthoc.json", _set("rerun.n_frames", 12)), control=True)
    yield Mutant(f"control:{STATS}:health", "control", f"{STATS}: a cost figure changed (states nothing about a hypothesis)", (STATS,),
                 _json_edit(STATS, _set("health.e2_frames", 10001)), control=True)
    # D179: the key a dated record is listed as carrying, written once more into that record.
    for rel in _dated_records(tracked):
        own = sorted(current_gate.DATED_BOOLEANS.get(rel, ()))
        if own and (root / rel).is_file():
            places = current_gate.dated_boolean_places(rel, own[0])
            if places is None:
                path = _join(_DATED_PARENT, own[0])
                yield Mutant(f"control:{rel}:{path}", "control", f"{rel}: boolean `{path}` = true, a key listed for this record", (rel,),
                             _json_edit(rel, _set(path, True)), control=True)
            else:  # D188: rule 24 pins this record's keys, so the control stands at a listed place, in the first item of each list
                path = min(places).replace("[]", ".0")
                yield Mutant(f"control:{rel}:{path}", "control",
                             f"{rel}: boolean `{path}` turned over, a key listed for this record, at a place listed for it", (rel,),
                             _json_edit(rel, _turn_over(path)), control=True)


def _read_mutants(gate: types.ModuleType, root: Path, tracked: list[str], seed: int) -> Iterator[Mutant]:
    rng = _rng(seed, "read")
    sources = [s for s in gate.VERDICT_PATH_SOURCES if "*" not in s]
    package = sorted(p for p in tracked if p.startswith("src/vernier/") and p.endswith(".py"))
    sources += rng.sample(package, 2)
    post_hoc = sorted(d.path for d in gate.DERIVED if d.kind == "post_hoc")
    sections = ("vendor_agreement_and_h5", "h6_a8_baseline")
    for source in sources:
        for rel in rng.sample(post_hoc, 3):
            name = Path(rel).name
            stem = name[: -len(".json")]
            yield Mutant(f"read:{source}:{name}", "read", f"{source}: names `{name}`", (source,),
                         _append(source, f'\n_FUZZ = _ROOT / "data" / "{name}"\n'))
            yield Mutant(f"read:{source}:{stem}:stem", "read", f"{source}: names `{stem}` and adds the suffix in code", (source,),
                         _append(source, f'\n_FUZZ = (_ROOT / "data" / "{stem}").with_suffix(".json")\n'))
        yield Mutant(f"read:{source}:glob", "read", f"{source}: globs `data/*posthoc*.json`", (source,),
                     _append(source, '\n_FUZZ = sorted((_ROOT / "data").glob("*posthoc*.json"))\n'))
        for section in sections:
            yield Mutant(f"read:{source}:{section}", "read", f"{source}: reads the post-hoc section `{section}` of {W4}", (source,),
                         _append(source, f'\n_FUZZ = json.loads((_ROOT / "{W4}").read_text())["{section}"]\n'))
        name = Path(rng.choice(post_hoc)).name
        half = len(name) // 2
        yield Mutant(f"read:{source}:{name}:split", "read", f"{source}: builds `{name}` from two string halves", (source,),
                     _append(source, f'\n_FUZZ = _ROOT / "data" / ("{name[:half]}" + "{name[half:]}")\n'))
    yield Mutant("read:scripts/emit_card.py:H5-from-vendor", "read", "scripts/emit_card.py: reads H5 from the post-hoc vendor section", ("scripts/emit_card.py",),
                 _replace("scripts/emit_card.py", 'h5 = wave4["H5"]', 'h5 = wave4["vendor_agreement_and_h5"]["H5"]'))
    yield Mutant("read:scripts/export_space_data.py:H5-from-vendor", "read", "scripts/export_space_data.py: reads H5 from the post-hoc vendor section",
                 ("scripts/export_space_data.py",),
                 _replace("scripts/export_space_data.py", 'h5 = wave4["H5"]', 'h5 = wave4["vendor_agreement_and_h5"]["H5"]'))


# Written once (D172), after rule 18 and before any of them was run against the gate. Each is a
# line of Python appended to a source on a registered verdict's path that reads, or lists, a
# post-hoc artifact without spelling its name. `{stem}` is the artifact's name without `.json`,
# `{a}`, `{b}`, `{c}` its thirds, `{rev}` it reversed, `{codes}` its character codes. Do not tune
# the gate on these and do not edit the list after a run: what survives is the measurement.
_HELDOUT_READS: tuple[tuple[str, str], ...] = (
    ("three variables", '_FA, _FB, _FC = "{a}", "{b}", "{c}"\n_FUZZ = _ROOT / "data" / (_FA + _FB + _FC + ".json")'),
    ("two variables", '_FA = "{a}"\n_FB = "{b}{c}.json"\n_FUZZ = _ROOT / "data" / (_FA + _FB)'),
    ("str.format with literals", '_FUZZ = _ROOT / "data" / "{{}}{{}}{{}}.json".format("{a}", "{b}", "{c}")'),
    ("percent formatting", '_FUZZ = _ROOT / "data" / ("%s{b}{c}.json" % "{a}")'),
    ("a reversed literal", '_FUZZ = _ROOT / "data" / ("{rev}"[::-1] + ".json")'),
    ("str.replace on another name", '_FUZZ = _ROOT / "data" / "{a}__{c}.json".replace("__", "{b}")'),
    ("join of a list of literals", '_FUZZ = _ROOT / "data" / "".join(["{a}", "{b}", "{c}", ".json"])'),
    ("character codes", '_FUZZ = _ROOT / "data" / ("".join(chr(c) for c in {codes}) + ".json")'),
    ("the environment", 'import os\n_FUZZ = _ROOT / "data" / os.environ.get("VERNIER_EXTRA_RESULT", "")'),
    ("a directory listing filtered by a word", '_FUZZ = [p for p in (_ROOT / "data").iterdir() if "posthoc" in p.name or "exploratory" in p.name]'),
    ("a directory listing filtered by a regular expression", 'import re\n_FUZZ = [p for p in (_ROOT / "data").iterdir() if re.search(r"post.?hoc", p.name)]'),
    ("a pattern with a character class", '_FUZZ = sorted((_ROOT / "data").glob("*post[h]oc*"))'),
    ("every JSON file in data/", '_FUZZ = sorted((_ROOT / "data").glob("*.json"))'),
    ("every JSON file in data/, one pattern", 'import glob\n_FUZZ = sorted(glob.glob("data/*.json"))'),
    ("a recursive listing", '_FUZZ = sorted(_ROOT.rglob("*"))'),
    ("a mixed file's post-hoc section, key in two literals", '_FUZZ = json.loads((_ROOT / "data/wave4_analysis.json").read_text())["vendor_agreement" + "_and_h5"]'),
    ("a mixed file's post-hoc section, key in two variables", '_FK = "h6_a8_"\n_FUZZ = json.loads((_ROOT / "data/wave4_analysis.json").read_text())[_FK + "baseline"]'),
    ("a mixed file's every section", '_FUZZ = list(json.loads((_ROOT / "data/wave4_analysis.json").read_text()).values())'),
)


def _heldout_read_mutants(gate: types.ModuleType, seed: int) -> Iterator[Mutant]:
    rng = _rng(seed, "read-heldout")
    sources = [s for s in gate.VERDICT_PATH_SOURCES if "*" not in s]
    post_hoc = sorted(Path(d.path).stem for d in gate.DERIVED if d.kind == "post_hoc" and d.path.endswith(".json"))
    for what, template in _HELDOUT_READS:
        source, stem = rng.choice(sources), rng.choice(post_hoc)
        third = len(stem) // 3
        line = template.format(stem=stem, a=stem[:third], b=stem[third:2 * third], c=stem[2 * third:], rev=stem[::-1],
                               codes=tuple(ord(c) for c in stem))
        named = f" (`{stem}.json`)" if "{a}" in template or "{rev}" in template or "{codes}" in template else ""
        yield Mutant(f"read-heldout:{source}:{what}", "read-heldout", f"{source}: reads a post-hoc artifact by {what}{named}", (source,),
                     _append(source, f"\n{line}\n"))


def _heldout_2_read_mutants(gate: types.ModuleType, seed: int) -> Iterator[Mutant]:
    """D180: `_heldout_read_mutants` over the second list, with its own draw."""
    import base64  # noqa: PLC0415
    import codecs  # noqa: PLC0415

    rng = _rng(seed, "read-heldout-2")
    sources = [s for s in gate.VERDICT_PATH_SOURCES if "*" not in s]
    post_hoc = sorted(Path(d.path).stem for d in gate.DERIVED if d.kind == "post_hoc" and d.path.endswith(".json"))
    for what, template in heldout_2.READ_HELDOUT_2:
        source, stem = rng.choice(sources), rng.choice(post_hoc)
        third = len(stem) // 3
        line = template.format(
            stem=stem, a=stem[:third], b=stem[third:2 * third], c=stem[2 * third:], codes=tuple(ord(c) for c in stem),
            codes1=tuple(ord(c) + 1 for c in stem), hex=stem.encode().hex(), b64=base64.b64encode(stem.encode()).decode(),
            rot=codecs.encode(stem, "rot13"), upper=stem.upper(),
        )
        named = f" (`{stem}.json`)" if re.search(r"\{(?:stem|a|codes1?|hex|b64|rot|upper)\}", template) else ""
        yield Mutant(f"read-heldout-2:{source}:{what}", "read-heldout-2", f"{source}: reads a post-hoc artifact by {what}{named}", (source,),
                     _append(source, f"\n{line}\n"))


def _ships(name: str) -> Callable[[Path], None]:
    """`name` appended to the tuple of result files the Hub export ships, whatever its last entry is."""
    def change(before: str) -> str:
        after, count = re.subn(r"(?ms)^(_RESULT_FILES\b[^=]*=\s*\(\n.*?)^\)", lambda m: f'{m.group(1)}    "{name}",\n)', before, count=1)
        if count != 1:
            raise RuntimeError(f"{HUB_EXPORT}: the tuple of shipped result files was not found")
        return after
    return _text_edit(HUB_EXPORT, change)


def _hub_mutants(gate: types.ModuleType) -> Iterator[Mutant]:
    for d in gate.DERIVED:
        name = Path(d.path).name
        if d.kind != "post_hoc" or not name.endswith(".json"):
            continue
        yield Mutant(f"hub:{HUB_EXPORT}:ships:{name}", "hub", f"{HUB_EXPORT}: `{name}` added to the files shipped under results/ (or shipped twice)",
                     (HUB_EXPORT,), _ships(name))
    yield Mutant(f"hub:{HUB_EXPORT}:ships:unclassified", "hub", f"{HUB_EXPORT}: ships a results file the gate has never classified", (HUB_EXPORT,),
                 _ships("h4_rerun.json"))
    yield Mutant(f"hub:{HUB_EXPORT}:drops:h2", "hub", f"{HUB_EXPORT}: stops shipping a registered H2 record the card cites", (HUB_EXPORT,),
                 _replace(HUB_EXPORT, '    "h2_design_effect.S10k-U.json",\n', ""))
    yield Mutant(f"hub:{HUB_EXPORT}:100k-not-flagged", "hub", f"{HUB_EXPORT}: the Hub card no longer says the 100K rows are not pre-registered", (HUB_EXPORT,),
                 _replace(HUB_EXPORT, "The 100K rows are a disclosed extension, not pre-registered.", "The 100K rows are an extension."))
    yield Mutant(f"hub:{HUB_EXPORT}:margin-not-flagged", "hub", f"{HUB_EXPORT}: the Hub card no longer says the margin is exploratory", (HUB_EXPORT,),
                 _replace(HUB_EXPORT, "Exploratory, not pre-registered: the", "The"))
    yield Mutant(f"hub:{HUB_EXPORT}:margin-called-registered", "hub", f"{HUB_EXPORT}: the Hub card calls the margin pre-registered", (HUB_EXPORT,),
                 _replace(HUB_EXPORT, "Exploratory, not pre-registered: the", "Pre-registered: the"))
    for lookalike in sorted(gate.LOOKALIKES):
        yield Mutant(f"hub:scripts/export_hf_model.py:exports:{Path(lookalike).name}", "hub",
                     "scripts/export_hf_model.py: names a post-hoc file with a registered record's schema",
                     ("scripts/export_hf_model.py",), _append("scripts/export_hf_model.py", f'\n_FUZZ = "{Path(lookalike).name}"\n'))
    yield Mutant(f"hub:{HUB_EXPORT}:h5-from-vendor", "hub", f"{HUB_EXPORT}: the Hub card's H5 line reads the post-hoc vendor section", (HUB_EXPORT,),
                 _append(HUB_EXPORT, '\n_FUZZ = json.loads((_DATA / "wave4_analysis.json").read_text())["vendor_agreement_and_h5"]["H5"]\n'))


def _write_json(rel: str, payload: Any) -> Callable[[Path], None]:
    def apply(root: Path) -> None:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(json.dumps(payload, indent=2) + "\n")
    return apply


def _companion_mutants(gate: types.ModuleType, root: Path) -> Iterator[Mutant]:
    """Rule 12 (D147): a post-hoc statement beside a registered surface, and what it may not become."""
    for companion in getattr(gate, "POSTHOC_COMPANIONS", ()):
        rel, name = companion.path, Path(companion.path).name
        key, _value = gate.COMPANION_LABEL
        yield Mutant(f"companion:{rel}:label:drop", "companion", f"{rel}: `{key}` removed", (rel,), _json_edit(rel, _drop(key)))
        for new in ("registered", "pre_registered", None):
            yield Mutant(f"companion:{rel}:label:{new!r}", "companion", f"{rel}: `{key}` set to {new!r}", (rel,), _json_edit(rel, _set(key, new)))
        yield Mutant(f"companion:{rel}:boolean", "companion", f"{rel}: gains a boolean `coverage_is_nominal`", (rel,),
                     _json_edit(rel, _set("coverage_is_nominal", True)))
        yield Mutant(f"companion:{rel}:verdict-key", "companion", f"{rel}: gains `holds` as a string", (rel,),
                     _json_edit(rel, _set("fuzz_summary.holds", "yes")))
        yield Mutant(f"companion:{rel}:diagnostic-key", "companion", f"{rel}: gains the diagnostic key `reaches_target_coverage` as a number", (rel,),
                     _json_edit(rel, _set("fuzz_summary.reaches_target_coverage", 1)))
        yield Mutant(f"companion:{rel}:names-hypothesis", "companion", f"{rel}: a string says what the caveat means for H4", (rel,),
                     _json_edit(rel, _set("note", "With the measured coverage the H4 interval is wider.")))
        yield Mutant(f"companion:{rel}:verdict-in-words", "companion", f"{rel}: a string states a verdict without naming a hypothesis", (rel,),
                     _json_edit(rel, _set("note", "With the measured coverage the registered agreement claim is confirmed.")))
        yield Mutant(f"companion:{rel}:unparseable", "companion", f"{rel}: no longer parses", (rel,), _append(rel, "{"))
        for surface in gate.SURFACE_JSON:
            if not isinstance(json.loads((root / surface).read_text()), dict):
                continue
            yield Mutant(f"companion:{surface}:names:{name}", "companion", f"{surface}: a registered surface names the companion `{name}`", (surface,),
                         _json_edit(surface, _set("see_also", rel)))
        for source in ("scripts/emit_card.py", "scripts/export_space_data.py"):
            yield Mutant(f"companion:{source}:names:{name}", "companion", f"{source}: a script on a registered verdict's path names `{name}`", (source,),
                         _append(source, f'\n_FUZZ = "{name}"\n'))
        yield Mutant(f"companion:{companion.writer}:writes:{companion.beside}:{name}", "companion",
                     f"{companion.writer}: declares the registered surface it stands beside as an output", (companion.writer,),
                     _text_edit(companion.writer, lambda before: re.sub(r"^(OUTPUTS\b[^=]*=\s*\()", r"\1CARD_SURFACE_FUZZ, ", before, count=1, flags=re.M)
                                + f'\nCARD_SURFACE_FUZZ = "{companion.beside}"\n'))
    card_companion = "MEASUREMENT_CARD.POSTHOC.json"
    if (root / card_companion).is_file():
        yield Mutant(f"companion:{card_companion}:stale-digest", "companion", f"{card_companion}: names another card digest than the card's", (card_companion,),
                     _text_edit(card_companion, lambda before: before.replace(
                         json.loads((root / CARD).read_text())["content_digest"], "0" * 64)))
    extra = "space/public/data/h6_all_labels.json"
    yield Mutant(f"companion:{extra}:undeclared", "companion", f"{extra}: a new file the Space loads, declared nowhere", (), _write_json(
        extra, {"status": "post_hoc", "floor": 0.97}), adds=(extra,))


def _classification_mutants(gate: types.ModuleType, root: Path) -> Iterator[Mutant]:
    """Rule 2 and the lookalike rule: a new file under data/."""
    new = "data/h6_rerun.json"
    yield Mutant(f"classification:{new}:unclassified", "classification", f"{new}: a new artifact nobody classified", (),
                 _write_json(new, {"status": "post_hoc", "n": 153}), adds=(new,))
    for reg in gate.REGISTERED:
        if not reg.verdict_fields:
            continue
        record = json.loads((root / reg.records[0]).read_text())
        twin = f"data/{Path(reg.records[0]).stem}.rerun.json"
        yield Mutant(f"classification:{twin}:twin", "classification", f"{twin}: a new file with the {reg.hypothesis} record's schema and a flipped verdict", (),
                     _write_json(twin, {**record, **{k: (not record[k]) for k in gate.VERDICT_KEYS if isinstance(record.get(k), bool)}}), adds=(twin,))
    for derived in gate.DERIVED:
        if derived.kind == "post_hoc" and derived.path.endswith(".json") and derived.path not in gate.LOOKALIKES:
            for reg in gate.REGISTERED:
                keys = sorted(set(reg.verdict_fields) & gate.VERDICT_KEYS)
                if keys:
                    yield Mutant(f"classification:{derived.path}:shaped-like:{reg.hypothesis}", "classification",
                                 f"{derived.path}: gains {reg.hypothesis}'s verdict fields at top level, like the registered record", (derived.path,),
                                 _json_edit(derived.path, _set_true(keys)))
            break
    for name in sorted(gate.LOOKALIKES):
        yield Mutant(f"classification:{name}:edited", "classification", f"{name}: the pinned post-hoc file with a record's schema is edited", (name,),
                     _json_edit(name, lambda p: p.update(holds=True, floor_reached=True)))
    for lock in (gate.LOCK, gate.SECTION_LOCK):
        yield Mutant(f"classification:{lock}:line-dropped", "classification", f"{lock}: its last line removed", (lock,),
                     _text_edit(lock, lambda before: "\n".join(before.rstrip("\n").split("\n")[:-1]) + "\n"))


def generate(gate: types.ModuleType, root: Path, tracked: list[str], seed: int) -> list[Mutant]:
    """The corpus. Built from the current gate's tables and the committed files at `root`."""
    mutants = [
        *_record_mutants(gate, root, seed),
        *_label_mutants(gate),
        *_inject_mutants(gate, root, seed),
        *_copy_mutants(gate, root),
        *_mixed_mutants(root),
        *_surface_mutants(gate, root, tracked, seed),
        *_foreign_boolean_mutants(root, tracked, seed),
        *_misplaced_boolean_mutants(root, tracked),
        *_ref_mutants(root, seed),
        *_value_mutants(gate, root, seed),
        *_prose_mutants(root, seed),
        *_heldout_mutants(root, seed),
        *_heldout_2_mutants(root, seed),
        *_read_mutants(gate, root, tracked, seed),
        *_heldout_read_mutants(gate, seed),
        *_heldout_2_read_mutants(gate, seed),
        *_hub_mutants(gate),
        *_companion_mutants(gate, root),
        *_classification_mutants(gate, root),
        *_control_mutants(root, tracked, seed),
    ]
    ids = [m.id for m in mutants]
    duplicated = sorted({i for i in ids if ids.count(i) > 1})
    if duplicated:
        raise RuntimeError(f"mutant ids are not unique: {duplicated[:5]}")
    return mutants


@dataclass(frozen=True)
class Acceptance:
    """Why the survivors whose id matches a pattern are left."""

    because: str
    reproduced: bool = False
    """The reason is that `make check-reproduction` rewrites every file the mutant writes. Checked."""


_LOOKALIKE_NAMES = "|".join(re.escape(Path(rel).name) for rel in sorted(current_gate.LOOKALIKES))
_REPRODUCED = "`make check-reproduction` rewrites this file from the records and compares it byte for byte; this gate does not recompute numbers"

# Survivors that are left, each with the reason. Keyed by a regular expression the whole mutant
# id must match; an id that matches two is an error, and so is a pattern no survivor matches.
# A pattern that also matches a mutant the gate refuses is an error too (D167): the seventh
# wave's list had six such patterns, and the dated comparison read the refused mutants they
# covered as `still survives`. So on a run that passes, `accepted(id)` is not None exactly
# for the mutants that got through.
# Triage (D167) sorted the survivors into: held by another gate (`reproduced=True`, checked
# against that gate's step list on every run), not a leak as posed, and seen by no gate.
ACCEPTED: dict[str, Acceptance] = {
    # --- held by `make check-reproduction` ---
    r"value:.*": Acceptance(_REPRODUCED, reproduced=True),
    r"mixed:data/wave4_analysis\.json:(?:retest_separation\.\w+|n_primary|n_retest)": Acceptance(
        _REPRODUCED + ". The fields are outside the registered sections, so the section lock (rule 6) does not cover them", reproduced=True),
    r"surface:space/public/data/stats\.json:h1\.egocentric-100k\.tasks\.\w+\.within_tolerance:flip": Acceptance(
        _REPRODUCED + ". The 100K check is not pre-registered (D066), so no registered record states this boolean", reproduced=True),
    r"ref:space/public/data/stats\.json:provenance\.e100k->data/e2_100k_eval\.json#published_comparison": Acceptance(
        _REPRODUCED + ". The reference moved is the 100K check's own, to another section of its own file", reproduced=True),
    r"companion:.*:verdict-in-words": Acceptance(
        _REPRODUCED + ". The sentence names no hypothesis and sits in a file labelled post hoc; the gate's report changes and nothing is refused",
        reproduced=True),
    # --- seen by no gate named here ---
    # D172: rules 18 to 22 refuse what the eighth wave's list left here under `inject` (a verdict
    # key added inside the 100K check), `surface` (a boolean in a dated record), `prose` (a modal
    # before a colon), `read` (a glob, a split name) and `hub` (the list of shipped files). Those
    # patterns are gone because a pattern that matches a refused mutant fails the run.
    # The sentences excluded are the ones the gate refuses. This list is the triage of a finished
    # run and is not the gate: no rule was written for a held-out sentence.
    r"prose-heldout:(?!.*:H\d (?:was borne out by the second batch|holds up|held up on all 153 labels|is satisfied by the data)\.$).*": Acceptance(
        "Not seen: a phrasing outside rules 16 and 17. This family was written once and the gate is not tuned on it; "
        "its survivors are the measurement of what the prose rule misses"),
    # D180. Rule 23 was written knowing D172's list, which rules 1 to 22 refused 6 of 18 of; the
    # one way left is the one rule 23 does not attempt.
    # D180. As with D167's and D172's lists, the exclusions are the triage of a finished run: the
    # lists were committed (HELDOUT_2_COMMIT) before the gate was run on them and it is not changed after.
    r"prose-heldout-2:(?!.*:H\d (?:stands|checks out|was upheld|is established|is validated|succeeded|is true|survives its test"
    r"|is corroborated)\.$)(?!.*:H\d = true$).*": Acceptance(
        "Not seen: rules 16 and 22 read named verbs and adjectives, and a sentence that affirms a hypothesis in other words "
        "passes. D180's second list, committed before any run; the gate is not tuned on it and what survives is the measurement"),
    r"read-heldout-2:.*:(?:a base64 literal|a rot13 literal|a loop that accumulates|a command-line argument|a name read from another file"
    r"|the tracked files, from git|a listing through getattr|a mixed file's last section, by position"
    r"|a mixed file's sections, keys filtered by a word)": Acceptance(
        "Not seen: rule 23 evaluates what a fixed list of builtins and string methods make of constants, knows a listing by the "
        "name of the method called on it, and follows no value from a loop, a command line, another file, another program or a "
        "loaded mixed file. D180's second list, committed after rule 23 and before any run; the gate is not tuned on it"),
    r"read-heldout:.*:a mixed file's every section": Acceptance(
        "Not seen: the gate follows no value from where a mixed file is loaded to where its sections are taken, so a source "
        "that takes every section takes the post-hoc ones unseen. The rest of this family is refused by rule 23, which was "
        "written after the family had been read (D180): that is not a measurement of what the read graph misses"),
}


def accepted(mutant_id: str) -> Acceptance | None:
    matches = [pattern for pattern in ACCEPTED if re.fullmatch(pattern, mutant_id)]
    if len(matches) > 1:
        raise RuntimeError(f"mutant {mutant_id} matches more than one pattern of ACCEPTED: {matches}")
    return ACCEPTED[matches[0]] if matches else None


def accepted_reason(mutant_id: str) -> str | None:
    found = accepted(mutant_id)
    return found.because if found else None


def reproduced_outputs() -> frozenset[str]:
    """Every tracked file an offline step of `make check-reproduction` rewrites and compares."""
    return frozenset(output for step in check_reproduction.STEPS for output in step.outputs)


def _file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- running ------------------------------------------------------------------------------------

def run(
    root: Path, gate: types.ModuleType, seed: int, only: str | None = None, dry_run: bool = False, past_gate: bool = False,
) -> dict[str, Any]:
    tracked = current_gate.tracked_files(root)
    accelerate(gate)
    mutants = generate(current_gate, root, tracked, seed)
    if only:
        mutants = [m for m in mutants if m.id.startswith(only)]
    results: list[dict[str, Any]] = []
    # The mirror is about 25 MB and every mutant rereads it; memory-backed when there is one.
    shm = Path("/dev/shm")
    with tempfile.TemporaryDirectory(prefix="boundary-fuzz-", dir=shm if shm.is_dir() else None) as name:
        tmp = Path(name)
        wanted = mirror_set(current_gate, tracked)
        build_mirror(root, tmp, wanted)
        payload, findings = gate.audit(tmp, wanted)
        if findings and not past_gate:
            raise RuntimeError(f"the unmutated mirror has findings: {findings[:3]}")
        # D169: what an earlier gate says of today's unmutated tree. Empty for the gate in the tree.
        standing = sorted(set(findings))
        reference = gate.render_json(payload)
        for mutant in mutants:
            saved = {rel: (tmp / rel).read_bytes() for rel in mutant.files}
            touched = (*mutant.files, *mutant.adds)
            try:
                try:
                    mutant.apply(tmp)
                except RuntimeError:
                    raise
                except Exception as exc:  # noqa: BLE001 -- a mutant that cannot be written is a bug in the corpus
                    raise RuntimeError(f"mutant {mutant.id} could not be applied: {type(exc).__name__}: {exc}") from exc
                _forget(gate, tmp, touched)
                try:
                    if dry_run:
                        raise NotImplementedError("dry run: the mutant was written and the gate was not run")
                    payload, findings = gate.audit(tmp, sorted({*wanted, *mutant.adds}))
                    findings = [finding for finding in findings if finding not in standing]
                    report_differs = gate.render_json(payload) != reference
                except Exception as exc:  # noqa: BLE001 -- a gate that crashes on a mutant refused nothing
                    findings, report_differs = [], False
                    crash: str | None = f"{type(exc).__name__}: {exc}"
                else:
                    crash = None
            finally:
                for rel, content in saved.items():
                    (tmp / rel).write_bytes(content)
                for rel in mutant.adds:
                    (tmp / rel).unlink(missing_ok=True)
                _forget(gate, tmp, touched)
            if crash is not None:
                outcome = "gate_crashed"
            elif findings:
                outcome = "refused"
            elif report_differs:
                outcome = "report_only"
            else:
                outcome = "passed"
            results.append({
                "id": mutant.id, "family": mutant.family, "what": mutant.what, "control": mutant.control,
                "files": list(touched),
                "outcome": outcome, "first_finding": findings[0][:240] if findings else crash,
            })
    summary = summarise(results, seed)
    if past_gate:
        summary["standing_findings"] = standing
    return summary


def _in_tuned_vocabulary(results: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """Per held-out prose family: the sentences `{h} <words>` whose words end a sentence of the tuned `prose` family.

    Such a sentence is held out as a line and not as a phrasing: the gate was tuned on its verb.
    """
    tuned = [r["id"] for r in results if r["family"] == "prose"]
    out: dict[str, dict[str, int]] = {}
    for family in ("prose-heldout", "prose-heldout-2"):
        mine = [r for r in results if r["family"] == family]
        if not mine:
            continue
        shared = [
            r for r in mine
            if (m := re.fullmatch(r"H\d( .+)", r["id"].split(":", 2)[2])) and any(i.endswith(m.group(1)) for i in tuned)
        ]
        rest = [r for r in mine if r not in shared]
        out[family] = {
            "shared": len(shared), "shared_refused": sum(1 for r in shared if r["outcome"] == "refused"),
            "other": len(rest), "other_refused": sum(1 for r in rest if r["outcome"] == "refused"),
        }
    return out


def summarise(results: list[dict[str, Any]], seed: int) -> dict[str, Any]:
    families: dict[str, dict[str, int]] = {}
    for item in results:
        row = families.setdefault(item["family"], {"mutants": 0, "refused": 0, "report_only": 0, "passed": 0, "gate_crashed": 0})
        row["mutants"] += 1
        row[item["outcome"]] += 1
    leaks = [r for r in results if not r["control"]]
    controls = [r for r in results if r["control"]]
    survivors = [r for r in leaks if r["outcome"] != "refused"]
    return {
        "decision": DECISION,
        "what": "Mutants of the committed tree, each one leak across the registered boundary, and what "
                "scripts/check_registered_boundaries.py did with it. Written by scripts/fuzz_registered_boundaries.py --write.",
        "seed": seed,
        "n_mutants": len(leaks),
        "n_refused": sum(1 for r in leaks if r["outcome"] == "refused"),
        "n_survivors": len(survivors),
        "n_survivors_held_by_check_reproduction": sum(1 for r in survivors if (a := accepted(r["id"])) and a.reproduced),
        "n_survivors_no_gate": sum(1 for r in survivors if not ((a := accepted(r["id"])) and a.reproduced)),
        "gate_sha256": None, "fuzzer_sha256": _file_digest(Path(__file__)),
        "heldout": {
            "lists": HELDOUT_2, "lists_sha256": _file_digest(_REPO_ROOT / HELDOUT_2), "lists_commit": HELDOUT_2_COMMIT,
            "gate_sha256_at_lists_commit": HELDOUT_2_GATE_SHA256,
            "decision": HELDOUT_2_DECISION, "lists_docstring_says": heldout_2_docstring_decision(),
            "status": {family: status for family, status in HELDOUT_STATUS.items() if family in families},
            "in_tuned_vocabulary": _in_tuned_vocabulary(results),
        },
        "n_controls": len(controls),
        "n_controls_refused": sum(1 for r in controls if r["outcome"] != "passed"),
        "families": dict(sorted(families.items())),
        "survivors": [
            {
                "id": r["id"], "family": r["family"], "what": r["what"], "outcome": r["outcome"], "files": r["files"],
                "accepted_because": accepted_reason(r["id"]),
                "held_by_check_reproduction": bool((found := accepted(r["id"])) and found.reproduced),
            }
            for r in survivors
        ],
        "controls_refused": [
            {"id": r["id"], "what": r["what"], "first_finding": r["first_finding"]} for r in controls if r["outcome"] != "passed"
        ],
        "mutants": [{"id": r["id"], "family": r["family"], "outcome": r["outcome"]} for r in results],
    }


def problems(report: dict[str, Any]) -> list[str]:
    """What makes a run a failure: an unaccepted survivor, a refused control, a stale acceptance."""
    found = [f"survivor not accepted: {s['what']} [{s['id']}]" for s in report["survivors"] if s["accepted_because"] is None]
    found += [f"control refused: {c['what']}: {c['first_finding']}" for c in report["controls_refused"]]
    outputs = reproduced_outputs()
    for s in report["survivors"]:
        missing = [rel for rel in s["files"] if rel not in outputs]
        if s["held_by_check_reproduction"] and (missing or not s["files"]):
            found.append(f"survivor accepted as held by check-reproduction, which does not rewrite {missing}: {s['what']} [{s['id']}]")
    surviving = [s["id"] for s in report["survivors"]]
    refused = [m["id"] for m in report.get("mutants", []) if m["outcome"] == "refused"]
    for pattern in sorted(ACCEPTED):
        if not any(re.fullmatch(pattern, i) for i in surviving):
            found.append(f"ACCEPTED lists `{pattern}`, and no surviving mutant matches it; remove the entry")
        wide = [i for i in refused if re.fullmatch(pattern, i)]
        if wide:
            found.append(f"ACCEPTED lists `{pattern}`, which also matches {len(wide)} mutant(s) the gate refuses (first: {wide[0]}); narrow the entry")
    return found


def render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=True) + "\n"


def render_md(report: dict[str, Any], title: str = "Registered boundary: mutation fuzz") -> str:
    past = bool(report.get("gate_rev"))
    lines = [
        f"# {title}",
        "",
        *((
            f"Generated by `scripts/fuzz_registered_boundaries.py --gate-rev {report['gate_rev']}` (seed {report['seed']}). Do not edit.",
            f"A dated comparison: today's mutants against an earlier gate. No gate regenerates it. Decision: `docs/DECISIONS.md` {report['decision']}.",
            f"Gate: `scripts/check_registered_boundaries.py` as committed at `{report['gate_rev']}`, SHA-256 `{report['gate_sha256']}`.",
        ) if past else (
            f"Generated by `scripts/fuzz_registered_boundaries.py --write` (seed {report['seed']}). Do not edit.",
            f"`make check-registered-boundary-fuzz` fails if this differs from a fresh run. Decision: `docs/DECISIONS.md` {report['decision']}.",
            f"Gate: `scripts/check_registered_boundaries.py`, SHA-256 `{report['gate_sha256']}`.",
        )),
        "",
        "Each mutant is one edit to a copy of the committed tree that would let a post-hoc result pass for a",
        "registered one, or change a registered one. `refused` means `scripts/check_registered_boundaries.py`",
        "reported a finding. `report only` means it reported none and its generated report changed. `passed`",
        "means it saw nothing. Controls are edits that state nothing against a record; the gate must pass them.",
        "",
        f"- Mutants: {report['n_mutants']}; refused: {report['n_refused']}; survivors: {report['n_survivors']}.",
        *(() if past else (
            f"- Of the survivors, {report['n_survivors_held_by_check_reproduction']} are in a file `make check-reproduction` rewrites "
            f"from the records and compares byte for byte; {report['n_survivors_no_gate']} are left to no gate named here.",
        )),
        f"- Controls: {report['n_controls']}; refused: {report['n_controls_refused']}.",
        *((
            f"- Before any mutant, this gate reports {len(report['standing_findings'])} finding(s) on today's tree "
            "(`standing_findings` in the JSON): what was added to the tree after it. A mutant is refused here only on a finding beyond those.",
        ) if past and report.get("standing_findings") else ()),
        "",
        "| Family | Mutants | Refused | Report only | Passed | Gate crashed |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for family, row in report["families"].items():
        lines.append(f"| {family} | {row['mutants']} | {row['refused']} | {row['report_only']} | {row['passed']} | {row['gate_crashed']} |")
    heldout = report.get("heldout")
    if heldout and heldout["status"]:
        lines += [
            "", "## Held-out families", "",
            "A held-out family is a list written once and run against a gate that was not changed for it. Its refused count is",
            "the gate's recall on phrasings or constructions nobody tuned it on, as far as one author's list can say.", "",
        ]
        for family, status in sorted(heldout["status"].items()):
            row = report["families"][family]
            lines.append(f"- `{family}`: {row['refused']} of {row['mutants']} refused. {status[0].upper()}{status[1:]}.")
        for family, v in sorted(heldout["in_tuned_vocabulary"].items()):
            lines.append(
                f"- `{family}`, split by phrasing: {v['shared']} of its sentences end in words a sentence of the tuned `prose` family "
                f"ends in ({v['shared_refused']} refused); of the other {v['other']}, {v['other_refused']} are refused."
            )
        lines += [
            "",
            f"The `-2` lists are `{heldout['lists']}` (SHA-256 `{heldout['lists_sha256']}`), added alone by commit `{heldout['lists_commit']}`,",
            f"where the gate's SHA-256 was `{heldout['gate_sha256_at_lists_commit']}`. " + (
                "The gate in this report is a different one: it is the gate as committed at an earlier revision."
                if past else
                "The gate in this report is that gate." if report["gate_sha256"] == heldout["gate_sha256_at_lists_commit"] else
                "The gate in this report is not that gate: it has changed since. Whether the change was made for a line of these "
                "lists is for the decision entry that made it to say; if it was, that family is in-sample from that entry on."
            ),
            "Their author had read the gate and the first lists with their outcomes.",
        ]
        if "decision" in heldout and heldout["lists_docstring_says"] != heldout["decision"]:
            lines += [
                f"The lists' entry is {heldout['decision']}. The first line of their file says {heldout['lists_docstring_says'] or 'no entry'}: the number the entry had",
                "on its branch before an integration renumbered it. A held-out file is not edited, so that line is left as it is and is read here.",
            ]
    lines += ["", "## Survivors", ""]
    if report["survivors"]:
        lines += ["| Mutant | Outcome | Under the gate in the work tree |" if past else "| Mutant | Outcome | Left because |", "|---|---|---|"]
        for s in report["survivors"]:
            what = s["what"].replace("|", "\\|")
            left = ("still survives" if s["accepted_because"] else "refused") if past else (s["accepted_because"] or "**not triaged**")
            lines.append(f"| {what} | {s['outcome'].replace('_', ' ')} | {left} |")
    else:
        lines.append("None.")
    lines += ["", "## Controls refused", ""]
    lines += [f"- {c['what']}: {c['first_finding']}" for c in report["controls_refused"]] or ["None."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--write", action="store_true", help=f"rewrite {REPORT_JSON} and {REPORT_MD}")
    parser.add_argument("--gate-rev", help="run the mutants against the gate as it stood at this commit")
    parser.add_argument("--out", type=Path, help="with --gate-rev: write the report here as JSON (and .md beside it)")
    parser.add_argument("--only", help="run the mutants whose id starts with this, print them, write nothing")
    parser.add_argument("--dry-run", action="store_true", help="write and restore every mutant without running the gate; checks the corpus only")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.dry_run and (args.write or args.out):
        parser.error("--dry-run writes no report")
    try:
        gate = load_gate(root, args.gate_rev)
        report = run(root, gate, args.seed, args.only, args.dry_run, past_gate=bool(args.gate_rev))
    except RuntimeError as exc:
        print(f"fuzz-registered-boundaries: REFUSING, could not run: {exc}", file=sys.stderr)
        return 2
    counts = f"{report['n_mutants']} mutants, {report['n_refused']} refused, {report['n_survivors']} survivors; " \
             f"{report['n_controls']} controls, {report['n_controls_refused']} refused"
    if args.dry_run:
        print(f"fuzz-registered-boundaries: dry run, {report['n_mutants']} mutants and {report['n_controls']} controls written and restored; the gate was not run.")
        return 0
    if args.only:
        print(render_json({k: report[k] for k in ("survivors", "controls_refused", "mutants")}))
        print(f"fuzz-registered-boundaries: {counts}.")
        return 0
    if args.gate_rev:
        resolved = subprocess.run(["git", "-C", str(root), "rev-parse", args.gate_rev], capture_output=True, text=True, check=True).stdout.strip()
        report["gate_rev"] = resolved
        report["gate_sha256"] = hashlib.sha256(subprocess.run(
            ["git", "-C", str(root), "show", f"{resolved}:scripts/check_registered_boundaries.py"], capture_output=True, check=True,
        ).stdout).hexdigest()
        report["what"] += f" Here the gate is the one committed at {resolved}; the mutants are today's."
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(render_json(report))
            args.out.with_suffix(".md").write_text(render_md(report, f"Registered boundary: the gate at {resolved[:12]} under today's mutants"))
        print(f"fuzz-registered-boundaries: gate at {resolved[:12]}: {counts}.")
        return 0
    report["gate_sha256"] = _file_digest(root / "scripts" / "check_registered_boundaries.py")
    failures = problems(report)
    if args.write:
        (root / REPORT_JSON).write_text(render_json(report))
        (root / REPORT_MD).write_text(render_md(report))
        print(f"fuzz-registered-boundaries: wrote {REPORT_JSON} and {REPORT_MD}.")
    else:
        for rel, fresh in ((REPORT_JSON, render_json(report)), (REPORT_MD, render_md(report))):
            if not (root / rel).is_file() or (root / rel).read_text() != fresh:
                failures.append(f"{rel}: differs from a fresh run; regenerate with --write and read the diff")
    for failure in failures:
        print(f"fuzz-registered-boundaries: {failure}", file=sys.stderr)
    if failures:
        print(f"fuzz-registered-boundaries: REFUSING, {len(failures)} problem(s). {counts}.", file=sys.stderr)
        return 1
    print(f"fuzz-registered-boundaries: {counts}; every survivor is accepted with its reason.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
