"""Wording gate (`docs/DECISIONS.md` D174): no public sentence offers a model judge as
"independent" without saying, in that sentence, what it is not independent of.

D158 measured that the open judge and the vendor's judge err on overlapping frames of the gold
set (`data/judge_error_dependence_posthoc.json`) and took the word out of three sentences of the
paper; D162 took it out of the paper's recommendation to producers. The same word stayed in
`docs/WRITEUP.md`, `docs/blog-vernier.md`, `space/README.md` and `.zenodo.json`, capped by a
count of one exact phrase, so another phrasing passed. This gate reads sentences instead of
phrases. It was written on an eighth-wave branch that D169 did not merge and is carried here
without a change to its rules.

A sentence is a finding when it does one of three things without qualifying it:

1. puts "independent" in front of a judge ("an independent open-weights judge", "a second,
   independent judge arm", "independent Qwen3-VL run");
2. predicates it of one ("the judges are independent", "the judge errs independently");
3. names a judge and calls a run, reading, check, replication, opinion, sample, confirmation
   or piece of evidence "independent" in the same sentence.

A use with a negation or a conditional shortly before it ("not independent evidence", "if the
judges erred independently") or a verdict straight after it ("independence is rejected") is the
qualified form and passes: that is how the project states the limitation. A negation in
another clause of the sentence does not count. What the gate cannot see is whether a negation
in the same clause governs the word; `_ALLOWED` and `_REFUSED_ANYWAY` are the two places a
reader corrects it, each entry with its reason, and an entry that matches nothing fails, so
neither list can outlive its sentence.

"Independent" said of the second rater, of frames, of redraws, of a re-run of the bootstrap or
of the project's standing towards the vendor is none of the three and is not read.

Scope: the files `scripts/check_stale_prose.py` reads (every `.md`, the Space's
sources, `scripts/*.py`, `paper/**/*.tex`, `Makefile`, `llms.txt`, `pyproject.toml`) plus
`.zenodo.json`, `CITATION.cff` and `space/index.html`. Not read: the frozen registrations and
rubric (never edited, and they describe a design), the historical records the stale-prose lint
exempts for the same reason, `docs/PAPER-READ.md` (a dated record whose "was" column quotes the
sentences a read removed), the evidence archive and the CI observations (verbatim copies), and
this file. Exit 0 when nothing is found, 1 otherwise. Reads files only.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent

_JUDGE = r"(?:judges?|judge[- ]arms?|VLMs?|Qwen[\w.-]*|gemini[\w.-]*|open[- ]weights?\s+models?)"
_IND = r"independent(?:ly)?"
_WORD = r"[\w$\\{}'’/.-]+"

# Words that may stand between "independent" and the judge it describes. A preposition may
# not: "independent validation of a VLM judge" is a validation, and it is of the judge.
_PREP = r"(?:of|by|from|against|on|for|to|with|than|in|at|over|between|and|or|that|which)"
_MID = rf"(?!{_PREP}\b){_WORD}"

# 1. "independent" in front of a judge, at most three words between (commas allowed).
_ATTRIBUTIVE = re.compile(rf"\b{_IND}\b[\s,]+(?:{_MID}[\s,]+){{0,3}}?{_JUDGE}\b", re.IGNORECASE)
# 2. "independent(ly)" predicated of a judge: straight after it ("the judges independent
# within it"), or across a linking or an acting verb ("the judges are independent", "the judge
# errs independently").
_PREDICATIVE = re.compile(
    rf"\b{_JUDGE}\b\s+(?:(?:{_MID}\s+){{0,2}}?(?:is|are|was|were|being|stays?|remains?|errs?|erred|acts?|acted|answers?|answered)\s+"
    rf"(?:{_MID}\s+)?)?{_IND}\b",
    re.IGNORECASE,
)
# 3. An "independent" run or reading, in a sentence that names a judge.
# Not "measurement" or "validation": those are said of the project's standing towards the vendor
# and of human labels ("an independent measurement of that claim").
_NOUN = r"(?:re-?runs?|runs?|readings?|replications?|checks?|opinions?|evidence|samples?|confirmations?|witness(?:es)?)"
_INDEPENDENT_NOUN = re.compile(rf"\b{_IND}\b[\s,]+(?:{_MID}[\s,]+){{0,2}}?{_NOUN}\b", re.IGNORECASE)
_NAMES_A_JUDGE = re.compile(rf"\b{_JUDGE}\b", re.IGNORECASE)
# The Space's headline once read "Independently 91.3%." for the open judge's bare rate.
_BARE_HEADLINE = re.compile(r"[`\"'>]\s*Independently\s+(?:\$\{|\d)")
_INDEPENDEN = re.compile(r"independen", re.IGNORECASE)

# The qualified form: a negation or a conditional shortly before the word, in the same
# sentence ("not independent evidence", "if the judges erred independently"), or a verdict on
# it straight after ("independence is rejected"). A negation elsewhere in the sentence does not
# count: "an independent judge costs $9 and needs no API" is not qualified by its "no".
_BEFORE = re.compile(
    r"\b(?:not|no|never|neither|nor|cannot|without|whether|if|unless|(?:less|fewer)\s+than)\b|n't\b|n’t\b",
    re.IGNORECASE,
)
_AFTER = re.compile(
    r"^\w*[\s,]+(?:(?:is|are|was|were)[\s,]+)?(?:not\b|never\b|rejected|unverified|untested|assumed\s+false)",
    re.IGNORECASE,
)
_BEFORE_CHARS = 70
# The negation has to be in the clause the word is in: "No interval was published, and an
# independent judge agrees" is not qualified by its first word.
_CLAUSE_BREAK = re.compile(r"[;:(\u2014]|,\s|\s--\s")

# Sentences the three rules match and that are right as they stand: (file, fragment, reason).
# The fragment is compared after whitespace is collapsed.
_ALLOWED: tuple[tuple[str, str, str], ...] = (
    (
        "scripts/cluster_posthoc.py",
        "clusters an independent sample of clusters; the judge's answers as given",
        "said of the clusters the jackknife deletes, in D171's list of assumptions; the judge is named beside it "
        "only as the source of the answers (ninth integration, where D171's block and this gate first met)",
    ),
    (
        "docs/COVERAGE.md",
        "**Are the judge arms independent**",
        "a table row's question; the next cell answers it: not tested, and assumed false",
    ),
    (
        "scripts/judge_error_dependence_posthoc.py",
        "margins fixed in each stratum and the judges independent within it",
        "states the null hypothesis of the exact test, which the file then reports against",
    ),
    (
        "scripts/judge_error_dependence_posthoc.py",
        "gold frames an independent sample, as every printed interval assumes",
        "said of the gold frames, in a string of a result file; the judge is named two strings earlier "
        "and the sentence splitter reads source code as one sentence",
    ),
)

# Sentences that carry a negation and still offer a judge as independent: (file, fragment, reason).
_REFUSED_ANYWAY: tuple[tuple[str, str, str], ...] = ()

_EXEMPT_FILES = frozenset(
    {
        "scripts/check_judge_independence_wording.py",
        # Frozen: never edited, and each describes a design, not a result.
        "docs/PRE-REGISTRATION.md",
        "docs/PREREG-V2.md",
        "docs/RUBRIC.md",
        # Historical records, exempt from the stale-prose lint for the same reason.
        "scripts/check_stale_prose.py",
        "docs/DECISIONS.md",
        "docs/UPSTREAM-FINDINGS.md",
        "docs/LINEAGE.md",
        "docs/REVIEW.md",
        "docs/WAVES.md",
        "docs/RED-TEAM.md",
        # A dated record of one read of the paper (D163): its table quotes each sentence as it
        # was before the read corrected it, and names the documents that then still had the phrase.
        "docs/PAPER-READ.md",
    }
)
_EXEMPT_PREFIXES = (
    "docs/private/",
    "docs/upstream/",
    "docs/archive/",
    "docs/observations/",
    ".git/",
)
_SKIP_PARTS = frozenset({".git", "node_modules", ".venv", "venv", "dist", "__pycache__", ".pytest_cache", ".mypy_cache"})
_EXTRA_FILES = ("Makefile", "llms.txt", "pyproject.toml", ".zenodo.json", "CITATION.cff", "space/index.html")

# Where a sentence ends: a full stop, question or exclamation mark followed by space, a blank
# line, a table cell, a JSON string boundary or a list item.
_BOUNDARY = re.compile(r"(?<=[.!?])[\"')\]]*\s+(?=[\"'(\[*`\\]*[A-Z])|\n\s*\n|\s\|\s|\",\s*\n|\n\s*(?:[-*]|\d+\.)\s")


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str
    sentence: str

    def render(self) -> str:
        return f"{self.path}:{self.line}: [{self.rule}] {self.sentence}"


def _collapse(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _sentence_at(text: str, start: int, end: int) -> tuple[int, int]:
    """The span of the sentence that holds `text[start:end]`."""
    left = 0
    for m in _BOUNDARY.finditer(text, 0, start):
        left = m.end()
    right_match = _BOUNDARY.search(text, end)
    right = right_match.start() + 1 if right_match else len(text)
    return left, min(right, len(text))


def _qualified(sentence: str, at: int) -> bool:
    """Whether the "independen..." that starts at `at` is negated or conditional."""
    clause = _CLAUSE_BREAK.split(sentence[max(0, at - _BEFORE_CHARS) : at])[-1]
    return bool(_BEFORE.search(clause) or _AFTER.search(sentence[at:]))


def _hits(sentence: str) -> list[tuple[str, int]]:
    """Each place a rule matches in `sentence`: the rule, and where its "independen..." starts."""
    rules: list[tuple[str, re.Pattern[str]]] = [
        ("independent in front of a judge", _ATTRIBUTIVE),
        ("independent predicated of a judge", _PREDICATIVE),
        ("a bare rate headed 'Independently'", _BARE_HEADLINE),
    ]
    if _NAMES_A_JUDGE.search(sentence):
        rules.append(("an independent run or reading in a sentence that names a judge", _INDEPENDENT_NOUN))
    out: list[tuple[str, int]] = []
    for rule, pattern in rules:
        for m in pattern.finditer(sentence):
            word = _INDEPENDEN.search(sentence, m.start(), m.end())
            if word is not None:
                out.append((rule, word.start()))
    return out


def _matches(sentence: str) -> str | None:
    """The first rule `sentence` matches, qualified or not, or None."""
    hits = _hits(sentence)
    return hits[0][0] if hits else None


def classify(sentence: str) -> str | None:
    """The rule an unqualified use in `sentence` breaks, or None. A use with a negation or a
    conditional shortly before it, or a verdict straight after, is the qualified form."""
    for rule, at in _hits(sentence):
        if not _qualified(sentence, at):
            return rule
    return None


def scan_text(text: str, rel: str) -> list[Finding]:
    """Every finding in `text`, one per sentence, in order."""
    findings: list[Finding] = []
    seen: set[tuple[int, int]] = set()
    refused = [_collapse(frag) for path, frag, _ in _REFUSED_ANYWAY if path == rel]
    allowed = [_collapse(frag) for path, frag, _ in _ALLOWED if path == rel]
    for m in re.finditer(r"independen", text, re.IGNORECASE):
        span = _sentence_at(text, m.start(), m.end())
        if span in seen:
            continue
        seen.add(span)
        sentence = _collapse(text[span[0] : span[1]])
        rule = classify(sentence)
        if rule is None and any(frag in sentence for frag in refused):
            rule = _matches(sentence) or "listed in _REFUSED_ANYWAY"
        if rule is None or any(frag in sentence for frag in allowed):
            continue
        findings.append(Finding(rel, text.count("\n", 0, m.start()) + 1, rule, sentence[:300]))
    return findings


def scoped_files(repo_root: Path) -> list[Path]:
    paths = (
        sorted(repo_root.rglob("*.md"))
        + sorted((repo_root / "space" / "src").rglob("*.tsx"))
        + sorted((repo_root / "space" / "src").rglob("*.ts"))
        + sorted((repo_root / "scripts").glob("*.py"))
        + sorted((repo_root / "paper").rglob("*.tex"))
        + [repo_root / name for name in _EXTRA_FILES]
    )
    out: list[Path] = []
    for path in paths:
        if not path.is_file():
            continue
        rel_path = path.relative_to(repo_root)
        rel = rel_path.as_posix()
        if rel in _EXEMPT_FILES or rel.startswith(_EXEMPT_PREFIXES) or _SKIP_PARTS & set(rel_path.parts):
            continue
        out.append(path)
    return out


def stale_list_entries(repo_root: Path) -> list[str]:
    """Entries of `_ALLOWED` and `_REFUSED_ANYWAY` whose sentence is no longer in their file."""
    stale: list[str] = []
    for name, entries in (("_ALLOWED", _ALLOWED), ("_REFUSED_ANYWAY", _REFUSED_ANYWAY)):
        for rel, frag, _reason in entries:
            path = repo_root / rel
            if not path.is_file() or _collapse(frag) not in _collapse(path.read_text(encoding="utf-8", errors="replace")):
                stale.append(f"{name}: {rel}: {frag!r} is not in the file")
    return stale


def find_findings(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for path in scoped_files(repo_root):
        text = path.read_text(encoding="utf-8", errors="replace")
        findings.extend(scan_text(text, path.relative_to(repo_root).as_posix()))
    return findings


def main() -> int:
    findings = find_findings(_REPO_ROOT)
    stale = stale_list_entries(_REPO_ROOT)
    for finding in findings:
        print(finding.render(), file=sys.stderr)
    for line in stale:
        print(line, file=sys.stderr)
    if findings or stale:
        print(
            f"check-judge-wording: {len(findings)} sentence(s) call a model judge independent without "
            f"qualification, {len(stale)} stale list entr(ies) (docs/DECISIONS.md D174)",
            file=sys.stderr,
        )
        return 1
    print(f"check-judge-wording: no unqualified 'independent judge' sentence in {len(scoped_files(_REPO_ROOT))} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
