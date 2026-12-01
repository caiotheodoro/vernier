"""Hold the two dated snapshots to the tree that cites them (`docs/DECISIONS.md` D125).

`docs/AVAILABILITY.json` (`make availability`) and `docs/HF-PUBLISH-PLAN.json` (`make hf-plan`)
each compare files of this repository with what a host serves, and each names the commit it was
taken at. Until D125 nothing compared that commit's files with the files beside the snapshot:
D117 said both had been retaken on the merged tree when both still named a commit of the branch
they came from, and `space/public/data/stats.json` had changed since. The offline gates could
not see it, because they checked only that each `.md` was the rendering of its `.json`.

A snapshot is one commit behind the commit that records it at the least, so "taken at HEAD" is
not a condition that can hold. What can be held, offline and exactly, is this:

1. The commit the snapshot names is in this history and HEAD descends from it.
2. Every repository file the snapshot hashed has the same bytes now. For the availability
   snapshot these are the files it compared with the Hub and the measurement card digest; for
   the publish plan, every file the dataset and model exports stage and the Space files that
   are tracked (`space/README.md`, `space/public/`).
3. For the availability snapshot, the files under `paper/` and the release metadata that
   differ from the version tag are the ones it listed.
4. The publish plan was not built from a tree with uncommitted changes (the four files the
   two probes write aside; `make availability` refuses such a tree before probing).
5. The current-state documents do not type what the snapshots date: no commit count, and
   beside a snapshot's name no timestamp or commit id the snapshot does not hold. D136 widened
   this to a commit id typed without backticks and to a date said to be when it was observed,
   and added `scripts/snapshot_claims.py`, which holds the sentences that state in words what
   a snapshot observed.

What this does not hold: whether the hosts still serve what was observed. That needs the
network; a snapshot is a dated observation of the far side. It also does not hold the commit
counts the availability snapshot prints. They are counts at the commit it names, the report
says so, and rule 5 keeps them out of prose.

Called from `scripts/check_release_metadata.py` and `scripts/hf_publish.py --check`, both in
`make validate`. `python3 scripts/snapshot_freshness.py` prints where each snapshot stands.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent

AVAILABILITY = "docs/AVAILABILITY.json"
PLAN = "docs/HF-PUBLISH-PLAN.json"
# What the two probes write. A run of one must not make the other see an uncommitted tree:
# the documented order is `make hf-plan`, then `make availability`, then one commit of these.
SNAPSHOT_FILES = (AVAILABILITY, "docs/AVAILABILITY.md", PLAN, "docs/HF-PUBLISH-PLAN.md")
REFRESH_AVAILABILITY = "run `make availability` on the committed tree and commit the snapshot"
REFRESH_PLAN = "run `make space` and `make hf-plan` on the committed tree and commit the plan"

# Documents that say what is true now. `docs/HANDOFF.md` is held down to its first dated
# section; below that it is a record of earlier sessions, like `docs/DECISIONS.md`.
PROSE_DOCS = (
    "README.md", "llms.txt", "AGENTS.md", "docs/REPRODUCTION.md", "docs/RELEASE.md", "docs/HANDOFF.md",
    # Added by D136: the other tracked documents that cite a snapshot in prose.
    "CITATION.cff", "docs/DATASET_CARD.md", "docs/UPSTREAM-FINDINGS.md",
)  # fmt: skip
_HISTORICAL_FROM = {"docs/HANDOFF.md": "\n## "}

_COMMIT_COUNT = re.compile(
    r"\b\d+\s+commits?\s+(?:ahead|behind|past|after|since|beyond|later|newer|on\s+top)\b"
    r"|\b(?:ahead|behind)\s+(?:of\s+[^.;,]{1,40}?\s+)?by\s+\d+(?:\s+commits?)?\b",
    re.IGNORECASE,
)
_TIMESTAMP = re.compile(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?Z\b")
_HEX_ID = re.compile(r"`([0-9a-f]{7,40})`")
# D136. A commit id typed without backticks: 7 to 40 hex characters holding a digit and a
# letter, so neither a word nor a number. And a date said to be when something was observed,
# which rule 5 as first written missed because it is not a full timestamp.
_BARE_HEX_ID = re.compile(r"(?<![0-9A-Za-z_/.:`-])(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])([0-9a-f]{7,40})(?![0-9A-Za-z_/`-])")
_OBSERVED_ON = re.compile(r"\b(?:observed|taken|retaken|probed|built|regenerated)\s+(?:on\s+|at\s+)?(\d{4}-\d{2}-\d{2})(?!T)\b", re.IGNORECASE)
_SNAPSHOT_NAMES = {AVAILABILITY: "AVAILABILITY", PLAN: "HF-PUBLISH-PLAN"}


def sha256_file(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def git(root: Path, *args: str) -> tuple[int, str]:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    return done.returncode, done.stdout.strip()


def is_git_checkout(root: Path) -> bool:
    """True only where `root` is the top of a work tree, so a scratch copy asks git nothing."""
    code, top = git(root, "rev-parse", "--show-toplevel")
    return code == 0 and Path(top).resolve() == root.resolve()


def _is_shallow(root: Path) -> bool:
    return git(root, "rev-parse", "--is-shallow-repository")[1] == "true"


def uncommitted_changes(root: Path = _ROOT) -> list[str]:
    """Tracked files that differ from HEAD, the snapshots' own files aside.

    A probe names HEAD and hashes files of the work tree. Where this is not empty those are two
    different trees, and no commit holds what the snapshot compared.
    """
    code, out = git(root, "diff", "--name-only", "HEAD")
    return sorted(path for path in out.splitlines() if path not in SNAPSHOT_FILES) if code == 0 else []


def commit_errors(root: Path, what: str, commit: str, refresh: str) -> list[str]:
    """Rule 1. Nothing is said outside a git checkout, or where a shallow clone lacks the commit."""
    if not is_git_checkout(root):
        return []
    if git(root, "cat-file", "-e", f"{commit}^{{commit}}")[0] != 0:
        if _is_shallow(root):
            return []
        return [f"{what} names commit {commit[:12]}, which is not in this history: {refresh}"]
    if git(root, "merge-base", "--is-ancestor", commit, "HEAD")[0] != 0:
        return [f"{what} was taken at commit {commit[:12]}, which HEAD does not descend from: {refresh}"]
    return []


def commits_behind(root: Path, commit: str) -> int | None:
    if not is_git_checkout(root) or _is_shallow(root):
        return None
    code, out = git(root, "rev-list", "--count", f"{commit}..HEAD")
    return int(out) if code == 0 else None


def _changed_since(root: Path, base: str, *paths: str) -> list[str] | None:
    if not is_git_checkout(root) or git(root, "cat-file", "-e", f"{base}^{{commit}}")[0] != 0:
        return None
    code, out = git(root, "diff", "--name-only", base, "--", *paths)
    return sorted(out.splitlines()) if code == 0 else None


def availability_errors(root: Path = _ROOT, snapshot: dict[str, Any] | None = None) -> list[str]:
    snap = snapshot if snapshot is not None else json.loads((root / AVAILABILITY).read_text())
    errors = commit_errors(root, AVAILABILITY, snap["compared_against_commit"], REFRESH_AVAILABILITY)
    at = snap["compared_against_commit"][:12]
    for repo in ("dataset", "model", "space"):
        for hub_path, entry in snap["hub"][repo].get("files", {}).items():
            if sha256_file(root / entry["repo_path"]) != entry["repo_sha256"]:
                errors.append(
                    f"{AVAILABILITY} compared `{entry['repo_path']}` (Hub {repo} `{hub_path}`) as it was at {at}; "
                    f"the file has changed since: {REFRESH_AVAILABILITY}"
                )
    card = root / "MEASUREMENT_CARD.json"
    if card.is_file() and json.loads(card.read_text())["content_digest"] != snap["hub"]["repo_card_digest"]:
        errors.append(
            f"{AVAILABILITY} compared the measurement card as it was at {at}; "
            f"its content digest has changed since: {REFRESH_AVAILABILITY}"
        )
    tag_commit = snap["release"].get("version_tag_commit")
    checkout = snap.get("checkout", {})
    if tag_commit:
        for key, paths, label in (
            ("paper_files_changed_since_version_tag", ("paper",), "files under paper/"),
            ("metadata_files_changed_since_version_tag", ("CITATION.cff", ".zenodo.json"), "release metadata files"),
        ):
            recorded, now = checkout.get(key), _changed_since(root, tag_commit, *paths)
            if recorded is not None and now is not None and sorted(recorded) != now:
                moved = sorted(set(recorded) ^ set(now))
                errors.append(
                    f"{AVAILABILITY} lists the {label} that differ from the {snap['release']['citation_version']} "
                    f"tag as they were at {at}; the list is now different ({', '.join(moved)}): {REFRESH_AVAILABILITY}"
                )
    return errors


def _space_source(root: Path, hub_path: str) -> Path | None:
    """The tracked file a staged Space path is copied from, where there is one.

    Vite copies `space/public/` into `space/dist/` unchanged, and the plan stages the Space card
    from `space/README.md`. The bundled script and stylesheet are build outputs with no tracked
    counterpart and are not held here.
    """
    if hub_path == "README.md":
        return root / "space" / "README.md"
    source = root / "space" / "public" / hub_path
    return source if source.is_file() else None


def plan_errors(
    root: Path = _ROOT,
    plan: dict[str, Any] | None = None,
    staged: dict[str, dict[str, str]] | None = None,
) -> list[str]:
    """`staged` maps "dataset" and "model" to {Hub path: sha256} of a fresh export from `root`."""
    plan = plan if plan is not None else json.loads((root / PLAN).read_text())
    errors = commit_errors(root, PLAN, plan["built_from_commit"], REFRESH_PLAN)
    at = plan["built_from_commit"][:12]
    if plan.get("tracked_files_differ_from_commit"):
        errors.append(f"{PLAN} was built from {at} with uncommitted changes, so no commit holds what it staged: {REFRESH_PLAN}")
    card = root / "MEASUREMENT_CARD.json"
    if card.is_file() and json.loads(card.read_text())["content_digest"] != plan["repo_card_digest"]:
        errors.append(f"{PLAN} was built from the measurement card as it was at {at}; its digest has changed since: {REFRESH_PLAN}")
    for name, now in (staged or {}).items():
        then = {path: entry["sha256"] for path, entry in plan["targets"][name]["staged"].items()}
        for path in sorted(set(then) | set(now)):
            if then.get(path) != now.get(path):
                state = "is no longer staged" if path not in now else "was not staged then" if path not in then else "has changed since"
                errors.append(f"{PLAN} staged {name} `{path}` at {at}; it {state}: {REFRESH_PLAN}")
    for path, entry in plan["targets"]["space"]["staged"].items():
        source = _space_source(root, path)
        if source is not None and sha256_file(source) != entry["sha256"]:
            errors.append(
                f"{PLAN} staged Space `{path}` at {at}; `{source.relative_to(root).as_posix()}` has changed since: {REFRESH_PLAN}"
            )
    return errors


def current_text(root: Path, rel: str) -> str:
    text = (root / rel).read_text()
    marker = _HISTORICAL_FROM.get(rel)
    return text.split(marker, 1)[0] if marker else text


def prose_errors(root: Path = _ROOT) -> list[str]:
    """Rule 5. A paragraph is the unit: a blank line ends what a sentence can be said to cite."""
    snapshots = {rel: (root / rel).read_text() for rel in _SNAPSHOT_NAMES if (root / rel).is_file()}
    errors: list[str] = []
    for rel in PROSE_DOCS:
        if not (root / rel).is_file():
            continue
        for paragraph in re.split(r"\n\s*\n", current_text(root, rel)):
            flat = " ".join(paragraph.split())
            for match in _COMMIT_COUNT.finditer(flat):
                errors.append(
                    f"{rel} types a commit count (`{match.group(0)}`): it is stale one commit later; "
                    f"point at docs/AVAILABILITY.md, which dates it"
                )
            cited = [body for name, body in ((_SNAPSHOT_NAMES[r], b) for r, b in snapshots.items()) if name in flat]
            if not cited:
                continue
            copied = set(_TIMESTAMP.findall(flat)) | set(_HEX_ID.findall(flat)) | set(_BARE_HEX_ID.findall(flat))
            for value in sorted(copied | set(_OBSERVED_ON.findall(flat))):
                if not any(value in body for body in cited):
                    errors.append(
                        f"{rel} writes `{value}` beside a snapshot it names, and the committed snapshot does not hold "
                        f"that value: cite the file, not a copy of what it said"
                    )
    return errors


def main() -> int:
    for rel, key in ((AVAILABILITY, "compared_against_commit"), (PLAN, "built_from_commit")):
        snap = json.loads((_ROOT / rel).read_text())
        behind = commits_behind(_ROOT, snap[key])
        print(
            f"{rel}: observed {snap['observed_at']} at commit {snap[key][:12]}"
            + ("" if behind is None else f"; HEAD is {behind} commit(s) past it")
        )
    print("the publish plan's staged files are checked by `make check-hf-publish`; here only its commit and tracked Space files")
    import snapshot_claims  # here, not at the top: that module imports this one

    print("what the current-state documents say the snapshots observed (scripts/snapshot_claims.py):")
    print("\n".join(snapshot_claims.status()))
    errors = availability_errors() + plan_errors() + prose_errors()
    errors += snapshot_claims.claim_errors() + snapshot_claims.classification_errors()
    for error in errors:
        print(f"  {error}", file=sys.stderr)
    print(f"snapshot freshness: {'STALE' if errors else 'every hashed repository file is unchanged since each snapshot'}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
