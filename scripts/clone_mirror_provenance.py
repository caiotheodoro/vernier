"""Clone and mirror provenance hygiene, without mutating either one.

Wave-18 verifier finding N2 was operational rather than scientific: the shared local bare
mirror still lacked `refs/heads/hillclimb/w18-integrated-vernier`, while GitHub had the branch.
GitHub was again the effective branch source of truth. The hazard is easy to repeat because a
`git clone --shared` checkout may physically depend on the mirror's object store while its
`origin` has later been repointed at GitHub. Objects, refs, clones and mirrors are different
evidence objects; prose that calls them all "local" loses exactly the distinction that mattered.

This module is read-only. It never fetches, pushes, prunes, writes a mirror, or changes clone
configuration:

    python3 scripts/clone_mirror_provenance.py --inspect       # JSON provenance record for this clone
    python3 scripts/clone_mirror_provenance.py --summary       # generated report-safe wording
    python3 scripts/clone_mirror_provenance.py --check         # exit 1 on actionable hygiene errors
    python3 scripts/clone_mirror_provenance.py --compare --mirror /path/to/repo.git --ref refs/heads/X
    python3 scripts/clone_mirror_provenance.py --lint-report FILE

`--compare` compares exact refs by `git ls-remote` only. Its states are deliberately weak:
`same`, `missing_in_mirror`, `missing_in_remote` or `different`. It does not call a ref stale
or ahead, because direction requires ancestry evidence that a pair of remote listings does not
supply. A nonzero compare exit means the compared refs are not all the same; it is evidence,
not an automatic verdict about which side is newer.

The report linter refuses the wave-18 ambiguity class: unqualified "local and remote" claims,
positive mirror-currency claims with no exact comparison evidence, mirror-as-authority claims,
and claims that a clone is self-contained when the clone's own alternates file says otherwise.
It is a semantic control, not a style rule: a report may say nothing about mirrors and pass.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

_REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA = "vernier.clone_mirror_provenance/1"
COMPARE_SCHEMA = "vernier.mirror_ref_comparison/1"

# The ambiguous wave-18 integration-report sentence shape, carried as a labelled negative.
WAVE18_AMBIGUOUS_LOCAL_REMOTE = (
    "Local and remote `hillclimb/w18-integrated-vernier` both resolve to "
    "`aabe389e4964d91ab38764eb3cf306085f792b4f`."
)


def _git(root: Path, *args: str, check: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=check,
        timeout=20,
    )


def _git_text(root: Path, *args: str) -> str | None:
    proc = _git(root, *args)
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def _config(root: Path, key: str) -> str | None:
    return _git_text(root, "config", "--local", "--get", key)


def _path_inside_git(root: Path, git_path: str) -> Path:
    path = Path(git_path)
    if not path.is_absolute():
        path = root / path
    return path.resolve()


def _read_alternates(root: Path) -> tuple[list[dict[str, Any]], str | None]:
    git_dir_text = _git_text(root, "rev-parse", "--git-dir")
    objects_text = _git_text(root, "rev-parse", "--git-path", "objects")
    alternates_text = _git_text(root, "rev-parse", "--git-path", "objects/info/alternates")
    if git_dir_text is None or objects_text is None or alternates_text is None:
        return [], "not a git worktree"
    objects_dir = _path_inside_git(root, objects_text)
    alternates_file = _path_inside_git(root, alternates_text)
    if not alternates_file.exists():
        return [], None
    try:
        lines = alternates_file.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        return [], f"object alternates file `{alternates_file}` cannot be read: {exc}"
    rows: list[dict[str, Any]] = []
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        path = Path(line).expanduser()
        if not path.is_absolute():
            path = (objects_dir / path).resolve()
        parent = path.parent
        bare_text = None
        if (parent / "HEAD").exists():
            bare = subprocess.run(
                ["git", "--git-dir", str(parent), "rev-parse", "--is-bare-repository"],
                capture_output=True,
                text=True,
                timeout=20,
            )
            bare_text = bare.stdout.strip() if bare.returncode == 0 else None
        rows.append(
            {
                "path": str(path),
                "exists": path.exists(),
                "is_directory": path.is_dir(),
                "parent_git_dir": str(parent),
                "parent_is_bare_repository": bare_text == "true" if bare_text is not None else None,
            }
        )
    return rows, None


def inspect_clone(root: Path, require_self_contained: bool = False) -> dict[str, Any]:
    """A non-mutating provenance record for one checkout, including its evidence boundaries.

    Shared alternates are normally a boundary because worker lanes may intentionally use a
    shared object mirror. Independent verification sometimes needs the stronger contract:
    `require_self_contained=True` turns that same physical dependency into an explicit error
    instead of letting a report quietly treat a shared clone as self-contained evidence.
    """
    root = root.resolve()
    branch = _git_text(root, "rev-parse", "--abbrev-ref", "HEAD")
    head = _git_text(root, "rev-parse", "HEAD")
    remotes: dict[str, dict[str, str | None]] = {}
    remote_names = (_git_text(root, "remote") or "").split()
    for name in remote_names:
        remotes[name] = {
            "fetch": _git_text(root, "remote", "get-url", name),
            "push": _git_text(root, "remote", "get-url", "--push", name),
        }
    upstream: dict[str, Any] | None = None
    findings: list[dict[str, str]] = []
    if branch and branch != "HEAD":
        remote = _config(root, f"branch.{branch}.remote")
        merge_ref = _config(root, f"branch.{branch}.merge")
        upstream = {
            "remote": remote,
            "merge_ref": merge_ref,
            "names_current_branch": merge_ref == f"refs/heads/{branch}" if merge_ref else None,
        }
        if merge_ref and merge_ref != f"refs/heads/{branch}":
            findings.append(
                {
                    "code": "upstream_names_another_branch",
                    "severity": "error",
                    "message": (
                        f"branch `{branch}` has upstream merge ref `{merge_ref}`; an unqualified push or pull would name another branch. "
                        "Use an explicit source:destination refspec or repair the upstream deliberately."
                    ),
                }
            )
    elif branch == "HEAD":
        findings.append(
            {
                "code": "detached_head",
                "severity": "boundary",
                "message": "HEAD is detached; branch provenance must be stated explicitly.",
            }
        )

    def local_url(url: str | None) -> bool:
        if url is None:
            return False
        if url.startswith(("file://", "/", "./", "../", "~")):
            return True
        if "://" not in url and not re.match(r"^[\w.-]+@", url) and Path(url).exists():
            return True
        return False

    for name, urls in remotes.items():
        fetch = urls.get("fetch")
        if local_url(fetch):
            findings.append(
                {
                    "code": "remote_is_local_path",
                    "severity": "error",
                    "message": (
                        f"remote `{name}` is the local path `{fetch}`; refs read from it are mirror evidence, not GitHub branch evidence."
                    ),
                }
            )
    if not remotes:
        findings.append(
            {
                "code": "no_remote_configured",
                "severity": "boundary",
                "message": "no remote is configured; this clone by itself cannot evidence agreement with GitHub or a mirror.",
            }
        )

    alternates, alternate_error = _read_alternates(root)
    if alternate_error:
        code = "object_alternates_unreadable" if alternate_error.startswith("object alternates file") else "not_a_git_worktree"
        findings.append({"code": code, "severity": "error", "message": alternate_error})
    seen_alternates: set[str] = set()
    for row in alternates:
        if row["path"] in seen_alternates:
            findings.append(
                {
                    "code": "object_alternate_duplicate",
                    "severity": "error",
                    "message": f"object alternate `{row['path']}` is listed more than once; provenance must be exact, not duplicated silently.",
                }
            )
        seen_alternates.add(row["path"])
        if not row["exists"]:
            findings.append(
                {
                    "code": "object_alternate_missing",
                    "severity": "error",
                    "message": f"object alternate `{row['path']}` does not exist; this clone is physically incomplete.",
                }
            )
        elif not row["is_directory"]:
            findings.append(
                {
                    "code": "object_alternate_not_directory",
                    "severity": "error",
                    "message": f"object alternate `{row['path']}` exists but is not a directory; this clone's object dependency is malformed.",
                }
            )
    if alternates:
        findings.append(
            {
                "code": "shared_object_alternates",
                "severity": "boundary",
                "message": (
                    f"this clone shares {len(alternates)} object store(s) through `.git/objects/info/alternates`; "
                    "shared objects are not evidence that any mirror refs are current."
                ),
            }
        )
        if require_self_contained:
            findings.append(
                {
                    "code": "shared_object_alternates_refused",
                    "severity": "error",
                    "message": (
                        "this check required a self-contained clone, but `.git/objects/info/alternates` makes object storage shared; "
                        "use an alternates-free verifier clone or state the dependency instead of calling the clone self-contained."
                    ),
                }
            )

    record = {
        "schema": SCHEMA,
        "root": str(root),
        "git": {
            "head": head,
            "branch": branch,
            "upstream": upstream,
            "bare": _git_text(root, "rev-parse", "--is-bare-repository") == "true",
            "shallow": _git_text(root, "rev-parse", "--is-shallow-repository") == "true",
        },
        "remotes": remotes,
        "object_store": {
            "alternates": alternates,
            "uses_shared_alternates": bool(alternates),
        },
        "hygiene_findings": findings,
        "evidence_boundary": [
            "This record is clone-local evidence only; it observes no remote ref by itself.",
            "Shared object stores are not refs and do not make a mirror current.",
            "A branch upstream is configuration, not proof of what was pushed.",
        ],
    }
    return record


def canonical_summary(record: dict[str, Any]) -> list[str]:
    """Report-safe wording generated from the inspection record."""
    git = record["git"]
    branch = git.get("branch") or "(no branch)"
    upstream = git.get("upstream") or {}
    merge_ref = upstream.get("merge_ref")
    if merge_ref:
        upstream_sentence = f"branch `{branch}` is configured with upstream merge ref `{merge_ref}`"
    else:
        upstream_sentence = f"branch `{branch}` has no upstream merge ref recorded"
    count = len(record["object_store"]["alternates"])
    if count:
        objects_sentence = (
            f"This checkout shares object storage with {count} alternate object store(s); those objects are not evidence that any mirror ref is current."
        )
    else:
        objects_sentence = "This checkout records no object-store alternates; that fact says nothing by itself about mirror or GitHub refs."
    return [
        f"Clone provenance: {upstream_sentence}; push evidence must name the explicit source and destination refs.",
        objects_sentence,
        (
            "Mirror currency is a per-ref comparison. A ref absent from the mirror is `missing_in_mirror`; refs with different SHA values "
            "are `different`; the direction `stale` or `ahead` requires ancestry evidence beyond the two listings."
        ),
        "The words `local` and `remote` are ambiguous unless local is named as this worktree clone, another clone, or a specific bare mirror.",
    ]


def ls_remote(root: Path, target: str, refs: list[str]) -> dict[str, str | None]:
    """Exact refs visible from one target, with absent refs explicit. Read-only."""
    if not refs:
        raise ValueError("at least one exact ref is required")
    proc = subprocess.run(
        ["git", "-C", str(root), "ls-remote", target, *refs],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or f"git ls-remote {target} failed")
    found: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        columns = line.split()
        if len(columns) == 2:
            sha, ref = columns
            found[ref] = sha
    return {ref: found.get(ref) for ref in refs}


def _resolved_target(root: Path, target: str) -> str:
    """Resolve a remote-name argument for the record, redacting URL user-info if present."""
    resolved = _git_text(root, "remote", "get-url", target) or target
    if "://" not in resolved:
        return resolved
    parts = urlsplit(resolved)
    if parts.username is None and parts.password is None:
        return resolved
    host = parts.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    netloc = host + (f":{parts.port}" if parts.port is not None else "")
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def compare_refs(root: Path, mirror: str, remote: str, refs: list[str]) -> dict[str, Any]:
    """Compare exact refs in a mirror and a remote, without inferring direction."""
    mirror_refs = ls_remote(root, mirror, refs)
    remote_refs = ls_remote(root, remote, refs)
    rows: dict[str, dict[str, str | None]] = {}
    for ref in refs:
        mine = mirror_refs[ref]
        theirs = remote_refs[ref]
        if mine is None and theirs is None:
            state = "missing_in_both"
        elif mine is None:
            state = "missing_in_mirror"
        elif theirs is None:
            state = "missing_in_remote"
        elif mine == theirs:
            state = "same"
        else:
            state = "different"
        rows[ref] = {"mirror": mine, "remote": theirs, "state": state}
    return {
        "schema": COMPARE_SCHEMA,
        "observed_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "mirror": mirror,
        "mirror_resolved": _resolved_target(root, mirror),
        "remote": remote,
        "remote_resolved": _resolved_target(root, remote),
        "refs": rows,
        "all_same": all(row["state"] == "same" for row in rows.values()),
        "evidence_boundary": (
            "git ls-remote equality evidence only; `different` does not say which side is ahead without ancestry evidence."
        ),
    }


def _segments(text: str) -> list[str]:
    segments: list[str] = []
    for line in text.splitlines():
        segments.extend(part.strip() for part in re.split(r"(?<=[.!?])\s+", line) if part.strip())
    return segments


def _near_negation_or_criticism(segment: str, start: int) -> bool:
    prefix = segment[max(0, start - 100) : start].lower()
    markers = (
        "no ",
        "not ",
        "never ",
        "without ",
        "does not claim",
        "do not claim",
        "cannot honestly",
        "must not",
        "is not",
        "are not",
        "refus",
        "criticis",
        "criticiz",
        "false precision",
        "labelled negative",
        "labeled negative",
        "do not say",
    )
    return any(marker in prefix for marker in markers)


def _positive_match(segment: str, pattern: str) -> re.Match[str] | None:
    for match in re.finditer(pattern, segment, re.IGNORECASE):
        if not _near_negation_or_criticism(segment, match.start()):
            return match
    return None


def mirror_wording_problems(text: str, inspection: dict[str, Any] | None = None) -> list[str]:
    """Semantic clone/mirror provenance problems in report wording."""
    problems: list[str] = []
    for segment in _segments(text):
        lower = segment.lower()

        ambiguous = _positive_match(segment, r"\blocal\s+and\s+remote\b[^.!?]{0,80}\b(?:both\s+)?(?:resolve|agree|match|are\s+the\s+same)\b")
        if ambiguous:
            problems.append(
                "`local and remote` is ambiguous provenance: name whether local means this worktree clone, another clone, or a bare mirror, and name the exact refs compared"
            )

        mirror_authority = _positive_match(segment, r"\bmirror\b[^.!?]{0,60}\b(?:authoritative|source\s+of\s+truth)\b")
        if mirror_authority:
            problems.append("a local mirror is not the branch source of truth; authority claims need exact remote evidence")

        mirror_current = _positive_match(segment, r"\bmirror\b[^.!?]{0,60}\b(?:current|up[- ]to[- ]date|in\s+sync|synchronized|in\s+agreement)\b")
        if mirror_current:
            exact_evidence = (
                re.search(r"\brefs/heads/[\w./-]+", segment)
                and re.search(r"\b(?:ls-remote|compared|comparison|same|missing(?:_in_mirror)?|different)\b", lower)
                and re.search(r"\b[0-9a-f]{7,40}\b", lower)
            )
            if not exact_evidence:
                problems.append(
                    "mirror currency is asserted without exact per-ref comparison evidence; name the ref, both SHA values or absence states, and the comparison command/observation"
                )

        conflation = re.search(r"\bobjects?\b[^.!?]{0,80}\b(?:therefore|thus|so|means|implies)\b[^.!?]{0,60}\b(?:refs?|branch(?:es)?)\b", lower)
        if conflation and not _near_negation_or_criticism(segment, conflation.start()):
            problems.append("shared or present objects do not imply that a mirror holds any branch ref")

        self_contained = _positive_match(segment, r"\bclone\b[^.!?]{0,70}\b(?:independent|self[- ]contained|standalone)\b")
        if self_contained and inspection is not None and inspection["object_store"]["uses_shared_alternates"]:
            paths = ", ".join(row["path"] for row in inspection["object_store"]["alternates"])
            problems.append(
                "the clone is called self-contained but its alternates file shares object storage: " + paths
            )
    return sorted(set(problems))


def self_test() -> list[str]:
    """The control must refuse its labelled negatives and pass its own canonical wording."""
    failures: list[str] = []
    synthetic = {
        "schema": SCHEMA,
        "git": {"branch": "lane", "upstream": {"merge_ref": "refs/heads/lane"}},
        "object_store": {"alternates": [{"path": "/mirror/objects"}], "uses_shared_alternates": True},
    }
    negatives = [
        WAVE18_AMBIGUOUS_LOCAL_REMOTE,
        "The local mirror is current.",
        "The shared objects therefore mean the mirror has the branch.",
        "This clone is independent and self-contained.",
    ]
    for text in negatives:
        if not mirror_wording_problems(text, synthetic):
            failures.append(f"negative is not refused: {text}")
    positive = (
        "In this worktree clone, branch `lane` resolved to `abcdef1`; `git ls-remote` compared `refs/heads/lane` "
        "at the same object `abcdef1` in the bare mirror and the remote. The comparison does not by itself show any other ref."
    )
    if mirror_wording_problems(positive, synthetic):
        failures.append("exact per-ref provenance wording is refused")
    if mirror_wording_problems("\n".join(canonical_summary(synthetic)), synthetic):
        failures.append("the canonical generated clone/mirror wording does not pass its own control")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--inspect", action="store_true", help="print the clone provenance record as JSON")
    parser.add_argument("--summary", action="store_true", help="print generated report-safe clone/mirror wording")
    parser.add_argument("--check", action="store_true", help="exit 1 when inspection has severity=error findings")
    parser.add_argument("--require-self-contained", action="store_true", help="with --check, refuse object-store alternates instead of printing them only as a boundary")
    parser.add_argument("--compare", action="store_true", help="compare exact refs in --mirror and --remote")
    parser.add_argument("--mirror", help="mirror path or URL for --compare")
    parser.add_argument("--remote", default="origin", help="remote name, path or URL for --compare (default: origin)")
    parser.add_argument("--ref", action="append", default=[], help="exact ref to compare; repeatable")
    parser.add_argument("--lint-report", metavar="FILE", type=Path, help="refuse ambiguous clone/mirror provenance wording in FILE")
    parser.add_argument("--self-test", action="store_true", help="the control refuses its labelled negatives")
    args = parser.parse_args(argv)
    if not (args.inspect or args.summary or args.check or args.compare or args.lint_report or args.self_test):
        parser.error("one of --inspect, --summary, --check, --compare, --lint-report, --self-test is required")

    root = args.root.resolve()
    status = 0
    inspection: dict[str, Any] | None = None
    if args.inspect or args.summary or args.check or args.lint_report:
        inspection = inspect_clone(root, require_self_contained=args.require_self_contained)

    if args.inspect:
        assert inspection is not None
        print(json.dumps(inspection, indent=2, sort_keys=True))
    if args.summary:
        assert inspection is not None
        for sentence in canonical_summary(inspection):
            print(sentence)
    if args.check:
        assert inspection is not None
        errors = [row for row in inspection["hygiene_findings"] if row["severity"] == "error"]
        boundaries = [row for row in inspection["hygiene_findings"] if row["severity"] != "error"]
        for row in boundaries:
            print(f"clone-mirror-provenance: boundary: {row['code']}: {row['message']}")
        if errors:
            for row in errors:
                print(f"clone-mirror-provenance: REFUSING: {row['code']}: {row['message']}")
            status = 1
        else:
            print("clone-mirror-provenance: no actionable clone hygiene errors; boundaries are printed, not hidden")
    if args.compare:
        if not args.mirror or not args.ref:
            print("clone-mirror-provenance: --compare requires --mirror and at least one --ref", file=sys.stderr)
            return 2
        try:
            comparison = compare_refs(root, args.mirror, args.remote, args.ref)
        except (RuntimeError, ValueError) as exc:
            print(f"clone-mirror-provenance: REFUSING to compare: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(comparison, indent=2, sort_keys=True))
        if not comparison["all_same"]:
            status = 1
    if args.lint_report:
        assert inspection is not None
        problems = mirror_wording_problems(args.lint_report.read_text(encoding="utf-8"), inspection)
        if problems:
            for line in problems:
                print(f"clone-mirror-provenance: REFUSING: {line}")
            status = 1
        else:
            print("clone-mirror-provenance: no ambiguous or contradicted clone/mirror provenance wording detected")
    if args.self_test:
        failures = self_test()
        if failures:
            for line in failures:
                print(f"clone-mirror-provenance: self-test fails: {line}")
            status = 1
        else:
            print("clone-mirror-provenance: self-test passes: labelled ambiguity is refused and exact wording passes")
    return status


if __name__ == "__main__":
    sys.exit(main())
