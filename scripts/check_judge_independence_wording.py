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

Scope: the kinds of file `scripts/check_stale_prose.py` reads (every `.md`, the Space's
sources, `scripts/*.py`, `paper/**/*.tex`, `Makefile`, `llms.txt`, `pyproject.toml`) plus
`.zenodo.json`, `CITATION.cff` and `space/index.html`. Not read: the frozen registrations and
rubric (never edited, and they describe a design), the historical records the stale-prose lint
exempts for the same reason, `docs/PAPER-READ.md` (a dated record whose "was" column quotes the
sentences a read removed), the evidence archive and the CI observations (verbatim copies), and
this file.

Which files of those kinds: the ones git tracks (`git ls-files`, the index), read as they stand
in the work tree. The scan first walked the work tree instead, so its answer and its count
depended on what happened to lie there: a build directory's `.md`, a scratch note, a neighbour's
checkout (the ninth wave's verifier counted 190 files in a fresh clone where the integrator's
tree gave 195). Now two checkouts of one commit read the same files. Consequences, each
deliberate:

- an untracked file is not read and cannot fail the gate; `main` names the untracked, unignored
  files of a scoped kind so a draft is not mistaken for a file that was read, and
  `--include-untracked` reads them too (for use before `git add`; it never reads an ignored file);
- a file added to the index is read before it is committed, and an uncommitted edit to a tracked
  file is read, since the content read is the work tree's;
- a tracked scoped file that is missing from the work tree fails the gate: a surface that
  cannot be read is not a surface that passed;
- where the root is not the top of a git work tree (an unpacked source archive), there is no
  index to ask, the work tree is walked as before, and the output says so.

Exit 0 when nothing is found, 1 otherwise. Reads files and asks git for two listings; writes
nothing.
"""

from __future__ import annotations

import argparse
import re
import subprocess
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
    (
        "docs/PAPER-READ-COVERAGE.md",
        'the writeup, the blog and the Space still said "independent judge" and "a year apart"',
        "a row of D183's ledger that quotes the phrase as the defect an earlier read found in three documents, "
        "and reports whether it is still there; it offers no judge as independent (tenth integration, D185, "
        "where D183's page and the gate's reading of every tracked file first met)",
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


def in_scope(rel: str) -> bool:
    """Whether the repository-relative path `rel` is of a kind the gate reads and not exempt."""
    parts = rel.split("/")
    of_a_scoped_kind = (
        rel.endswith(".md")
        or (rel.startswith("space/src/") and rel.endswith((".tsx", ".ts")))
        or (len(parts) == 2 and parts[0] == "scripts" and rel.endswith(".py"))
        or (rel.startswith("paper/") and rel.endswith(".tex"))
        or rel in _EXTRA_FILES
    )
    if not of_a_scoped_kind:
        return False
    return not (rel in _EXEMPT_FILES or rel.startswith(_EXEMPT_PREFIXES) or _SKIP_PARTS & set(parts))


def _git_listing(repo_root: Path, *args: str) -> list[str] | None:
    """The paths `git ls-files <args>` gives for `repo_root`, or None when `repo_root` is not
    the top of a git work tree (a directory inside some other repository does not count: its
    index is not a list of this root's files)."""
    try:
        top = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False
        )
        if top.returncode != 0 or Path(top.stdout.strip()).resolve() != repo_root.resolve():
            return None
        listed = subprocess.run(
            ["git", "-C", str(repo_root), "ls-files", "-z", *args], capture_output=True, text=True, check=False
        )
    except OSError:
        return None
    if listed.returncode != 0:
        return None
    return sorted(p for p in listed.stdout.split("\0") if p)


def tracked_files(repo_root: Path) -> list[str] | None:
    """Every path in the index of `repo_root`, or None when it is not the top of a work tree."""
    return _git_listing(repo_root, "--cached")


def untracked_in_scope(repo_root: Path) -> list[str]:
    """Scoped-kind files in the work tree that git neither tracks nor ignores. Not read unless
    asked for; listed so that a draft is not taken for a file the gate passed."""
    listed = _git_listing(repo_root, "--others", "--exclude-standard")
    return [rel for rel in listed or [] if in_scope(rel)]


def _walked(repo_root: Path) -> list[str]:
    """The scoped files found by walking the work tree: the only listing there is without git."""
    paths = (
        sorted(repo_root.rglob("*.md"))
        + sorted((repo_root / "space" / "src").rglob("*.tsx"))
        + sorted((repo_root / "space" / "src").rglob("*.ts"))
        + sorted((repo_root / "scripts").glob("*.py"))
        + sorted((repo_root / "paper").rglob("*.tex"))
        + [repo_root / name for name in _EXTRA_FILES]
    )
    return [p.relative_to(repo_root).as_posix() for p in paths if p.is_file()]


def scoped_listing(repo_root: Path, *, include_untracked: bool = False) -> tuple[list[str], list[str], str]:
    """`(present, missing, source)`: the scoped files to read, the tracked scoped files that are
    not in the work tree, and where the list came from (`"git ls-files"` or `"work tree walk"`)."""
    tracked = tracked_files(repo_root)
    if tracked is None:
        return sorted({rel for rel in _walked(repo_root) if in_scope(rel)}), [], "work tree walk"
    wanted = [rel for rel in tracked if in_scope(rel)]
    if include_untracked:
        wanted = sorted(set(wanted) | set(untracked_in_scope(repo_root)))
    present = [rel for rel in wanted if (repo_root / rel).is_file()]
    missing = [rel for rel in wanted if not (repo_root / rel).is_file()]
    return present, missing, "git ls-files"


def scoped_files(repo_root: Path, *, include_untracked: bool = False) -> list[Path]:
    return [repo_root / rel for rel in scoped_listing(repo_root, include_untracked=include_untracked)[0]]


def stale_list_entries(repo_root: Path) -> list[str]:
    """Entries of `_ALLOWED` and `_REFUSED_ANYWAY` whose sentence is no longer in their file."""
    stale: list[str] = []
    tracked = tracked_files(repo_root)
    for name, entries in (("_ALLOWED", _ALLOWED), ("_REFUSED_ANYWAY", _REFUSED_ANYWAY)):
        for rel, frag, _reason in entries:
            path = repo_root / rel
            if tracked is not None and rel not in tracked:
                # An entry excuses a sentence the gate reads; it does not read an untracked file.
                stale.append(f"{name}: {rel}: the file is not tracked")
            elif not path.is_file() or _collapse(frag) not in _collapse(path.read_text(encoding="utf-8", errors="replace")):
                stale.append(f"{name}: {rel}: {frag!r} is not in the file")
    return stale


def find_findings(repo_root: Path, *, include_untracked: bool = False) -> list[Finding]:
    findings: list[Finding] = []
    for path in scoped_files(repo_root, include_untracked=include_untracked):
        text = path.read_text(encoding="utf-8", errors="replace")
        findings.extend(scan_text(text, path.relative_to(repo_root).as_posix()))
    return findings


def main(argv: list[str] | None = None) -> int:
    """`argv` is the argument list without the program name; None means none."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument(
        "--include-untracked",
        action="store_true",
        help="also read scoped files git neither tracks nor ignores (a draft before `git add`)",
    )
    args = parser.parse_args(argv or [])
    present, missing, source = scoped_listing(_REPO_ROOT, include_untracked=args.include_untracked)
    findings = find_findings(_REPO_ROOT, include_untracked=args.include_untracked)
    stale = stale_list_entries(_REPO_ROOT)
    for finding in findings:
        print(finding.render(), file=sys.stderr)
    for line in stale:
        print(line, file=sys.stderr)
    for rel in missing:
        print(f"{rel}: tracked, in scope, and not in the work tree: not read", file=sys.stderr)
    unread = [] if args.include_untracked or source != "git ls-files" else untracked_in_scope(_REPO_ROOT)
    if unread:
        shown = ", ".join(unread[:10]) + (f", and {len(unread) - 10} more" if len(unread) > 10 else "")
        print(
            f"check-judge-wording: note: {len(unread)} untracked file(s) of a scoped kind not read "
            f"(`--include-untracked` reads them): {shown}",
            file=sys.stderr,
        )
    if findings or stale or missing:
        print(
            f"check-judge-wording: {len(findings)} sentence(s) call a model judge independent without "
            f"qualification, {len(stale)} stale list entr(ies), {len(missing)} tracked file(s) missing "
            f"(docs/DECISIONS.md D174)",
            file=sys.stderr,
        )
        return 1
    if source == "git ls-files":
        what = "tracked files (git ls-files)" + (" and untracked, unignored ones" if args.include_untracked else "")
    else:
        what = "files (not the top of a git work tree: the work tree was walked)"
    print(f"check-judge-wording: no unqualified 'independent judge' sentence in {len(present)} {what}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
