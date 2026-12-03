"""What changed from one committed publish plan to the next, file by file, and why (D190).

`docs/HF-PUBLISH-PLAN.json` is retaken after every merge (D125), and each retake replaces the
one before it. The wave-10 integration said the Space as built had the same bytes under the
old plan and the new one, `data/stats.json` aside, and said its comparison of the two plans'
digests had not been completed. This script is that comparison, for every pair of consecutive
plans on the first-parent history, from git objects alone:

    python3 scripts/hf_plan_continuity.py            # rewrite docs/HF-PLAN-CONTINUITY.{json,md}
    python3 scripts/hf_plan_continuity.py --check    # the record is what history gives (exit 1)
    python3 scripts/hf_plan_continuity.py --check --fresh   # and it reaches the plan here (exit 2)
    python3 scripts/hf_plan_continuity.py --drift    # the committed plan against this work tree

For each pair it lists, per Hub repository, every staged path whose SHA-256 differs, was added
or was removed. For the Space it also says where a difference comes from, and checks it:

- A path copied from a tracked file (`space/README.md`, `space/public/`) is hashed from the
  blob at each plan's `built_from_commit`. The plan's digest has to be that blob's; where it is
  not, the plan staged bytes its commit does not hold and the path is listed as unexplained.
- A build output (`index.html`, `assets/`) has no tracked counterpart. A difference is
  explained only where a build input (`BUILD_INPUTS`) differs between the two commits.
- For `data/stats.json` the leaves that moved are listed with both values.

`--drift` asks the same of the committed plan and the work tree, before any retake: which
tracked Space file no longer has the plan's bytes, which leaves of `stats.json` moved, whether
a build input moved (so the bundle's name would), and whether `stats.json` still counts the
decision entries of this tree. It is a preview of what `make space-stats`, `make space` and
`make hf-plan` would change, so a push that hosted CI will refuse can be known beforehand. It
writes nothing and is not a gate.

What this is not. It reads plans; it does not build the Space, and a plan's digest of a build
output is the word of the machine that took the plan. Builds compared with a plan are dated
observations (`scripts/check_space_build.py --report`); the ones under
`docs/observations/hf-plan-continuity/` are attached to the plans they name. It asks the
network nothing, reads no credential and uploads nothing: every plan it reads is a dry run,
and the record names by commit any plan that records an upload, a credential or an uncommitted
tree, beside the Hub revision each plan observed.

The record is anchored at the commit of the last plan it covers, not at HEAD, so a commit
that does not touch the plan cannot make it stale. `--check` regenerates it through that
commit and compares bytes; it then says how many later plans the record does not cover.
`--fresh` makes that an error. Outside a git checkout, or in a shallow clone that lacks the
commits, `--check` says it could not regenerate and compares only the rendering.

The record carries no boolean. It states digests, paths and commits, and the check derives
what follows from them: `scripts/check_registered_boundaries.py` (rule 19) admits a boolean in
a record under `docs/` only by a list in the gate itself, and nothing here needs one.

Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent

PLAN = "docs/HF-PUBLISH-PLAN.json"
RECORD = "docs/HF-PLAN-CONTINUITY.json"
RENDERED = "docs/HF-PLAN-CONTINUITY.md"
OBSERVATIONS = "docs/observations/hf-plan-continuity"
DECISIONS = "docs/DECISIONS.md"
STATS = "space/public/data/stats.json"
TARGETS = ("dataset", "model", "space")
# What `npm run build` reads apart from `space/public/`, which Vite copies unchanged.
BUILD_INPUTS = (
    "space/index.html",
    "space/src",
    "space/package.json",
    "space/package-lock.json",
    "space/tsconfig.json",
    "space/vite.config.ts",
)
_DECISION_HEADING = re.compile(r"^## D\d+", re.MULTILINE)


class Git:
    """Read-only questions of one repository, with blob digests cached by object id."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._sha256: dict[str, str] = {}

    def run(self, *args: str) -> tuple[int, bytes]:
        done = subprocess.run(["git", *args], cwd=self.root, capture_output=True, check=False)
        return done.returncode, done.stdout

    def text(self, *args: str) -> str | None:
        code, out = self.run(*args)
        return out.decode().strip() if code == 0 else None

    def usable(self) -> bool:
        top = self.text("rev-parse", "--show-toplevel")
        return top is not None and Path(top).resolve() == self.root.resolve()

    def has_commit(self, commit: str) -> bool:
        return self.run("cat-file", "-e", f"{commit}^{{commit}}")[0] == 0

    def blob(self, commit: str, path: str) -> str | None:
        return self.text("rev-parse", "--verify", "--quiet", f"{commit}:{path}")

    def read(self, commit: str, path: str) -> bytes | None:
        code, out = self.run("show", f"{commit}:{path}")
        return out if code == 0 else None

    def sha256(self, commit: str, path: str) -> str | None:
        oid = self.blob(commit, path)
        if oid is None:
            return None
        if oid not in self._sha256:
            code, out = self.run("cat-file", "blob", oid)
            if code != 0:
                return None
            self._sha256[oid] = hashlib.sha256(out).hexdigest()
        return self._sha256[oid]

    def plan_commits(self, through: str) -> list[str]:
        """Commits on `through`'s first-parent history that changed the plan, oldest first."""
        out = self.text("log", "--first-parent", "--reverse", "--format=%H", through, "--", PLAN)
        return out.split() if out else []

    def changed(self, old: str, new: str, *paths: str) -> list[str] | None:
        out = self.text("diff", "--name-only", old, new, "--", *paths)
        return None if out is None else sorted(out.split("\n")) if out else []


def space_source(path: str) -> str:
    """The tracked file a staged Space path would be copied from, whether or not it exists."""
    return "space/README.md" if path == "README.md" else f"space/public/{path}"


def leaves(value: Any, at: str = "") -> dict[str, Any]:
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key in value:
            out.update(leaves(value[key], f"{at}.{key}" if at else str(key)))
        return out
    if isinstance(value, list):
        out = {}
        for index, item in enumerate(value):
            out.update(leaves(item, f"{at}[{index}]"))
        return out
    return {at: value}


def leaf_changes(old: bytes | None, new: bytes | None) -> list[dict[str, Any]] | None:
    """Leaves of two JSON documents that differ; None where either is missing or not JSON."""
    if old is None or new is None:
        return None
    try:
        before, after = leaves(json.loads(old)), leaves(json.loads(new))
    except ValueError:
        return None
    return [
        {"leaf": leaf, "old": before.get(leaf), "new": after.get(leaf)}
        for leaf in sorted(set(before) | set(after))
        if before.get(leaf) != after.get(leaf) or (leaf in before) != (leaf in after)
    ]


def digests(plan: dict[str, Any], target: str) -> dict[str, str]:
    return {path: entry["sha256"] for path, entry in plan["targets"][target]["staged"].items()}


def staged_difference(old: dict[str, str], new: dict[str, str]) -> dict[str, Any]:
    """Both ways, by content: nothing is called unchanged because its name is."""
    return {
        "changed": [{"path": p, "old_sha256": old[p], "new_sha256": new[p]} for p in sorted(old) if p in new and old[p] != new[p]],
        "added": [{"path": p, "new_sha256": new[p]} for p in sorted(new) if p not in old],
        "removed": [{"path": p, "old_sha256": old[p]} for p in sorted(old) if p not in new],
        "unchanged": sum(1 for p in old if new.get(p) == old[p]),
    }


def revision(git: Git, commit: str, plan: dict[str, Any]) -> dict[str, Any]:
    """One committed plan: what identifies it. No boolean: `build_record` lists the plans that
    say something other than "not uploaded, no credential, a committed tree" by commit."""
    return {
        "plan_commit": commit,
        "plan_blob": git.blob(commit, PLAN),
        "built_from_commit": plan["built_from_commit"],
        "observed_at": plan.get("observed_at"),
        "plan_schema": plan.get("schema"),
        "package_digest": plan.get("package_digest"),
        "space_build": plan.get("space_build"),
        "hub_revision": {t: plan["targets"][t].get("hub_revision") for t in TARGETS},
        "staged_files": {t: len(plan["targets"][t]["staged"]) for t in TARGETS},
    }


def _source_sha256(git: Git, commit: str, path: str) -> str | None:
    return git.sha256(commit, space_source(path)) if git.has_commit(commit) else None


def difference_explained(entry: dict[str, Any], build_inputs_changed: list[str] | None) -> bool:
    """A tracked path: each side the plan staged is the blob at that plan's commit. A build
    output: some build input differs between the two commits."""
    if entry["kind"] == "built":
        return bool(build_inputs_changed)
    return bool(entry["old_sha256"] == entry["old_source_sha256"] and entry["new_sha256"] == entry["new_source_sha256"])


def space_attribution(git: Git, old: dict[str, Any], new: dict[str, Any], difference: dict[str, Any]) -> dict[str, Any]:
    """Where each Space difference between two plans comes from, checked against git objects."""
    a, b = old["built_from_commit"], new["built_from_commit"]
    have = git.has_commit(a) and git.has_commit(b)
    inputs = git.changed(a, b, *BUILD_INPUTS) if have else None
    then, now = digests(old, "space"), digests(new, "space")
    paths, unexplained = [], []

    def explain(path: str, was: str | None, is_: str | None) -> None:
        src_then = _source_sha256(git, a, path) if was is not None else None
        src_now = _source_sha256(git, b, path) if is_ is not None else None
        tracked = src_then is not None or src_now is not None
        entry: dict[str, Any] = {"path": path, "kind": "tracked" if tracked else "built", "old_sha256": was, "new_sha256": is_}
        if tracked:
            # The digests of the tracked file at each plan's commit, beside the plan's own.
            entry |= {"source": space_source(path), "old_source_sha256": src_then, "new_source_sha256": src_now}
            if path == "data/stats.json":
                entry["leaves_changed"] = leaf_changes(git.read(a, STATS), git.read(b, STATS))
        paths.append(entry)
        if not difference_explained(entry, inputs):
            unexplained.append(path)

    for item in difference["changed"]:
        explain(item["path"], item["old_sha256"], item["new_sha256"])
    for item in difference["added"]:
        explain(item["path"], None, item["new_sha256"])
    for item in difference["removed"]:
        explain(item["path"], item["old_sha256"], None)

    # A tracked path both plans staged with the same digest is still held to its blob on the
    # newer side: a plan must not carry a digest forward that its commit no longer has.
    not_the_blob = []
    for path in sorted(now):
        if then.get(path) != now[path]:
            continue
        source = _source_sha256(git, b, path)
        if source is not None and source != now[path]:
            not_the_blob.append(path)
            unexplained.append(path)
    return {
        "build_inputs_changed": inputs,
        "differences": paths,
        "unchanged_tracked_paths_not_the_blob_at_the_new_commit": not_the_blob,
        "unexplained": sorted(set(unexplained)),
    }


def transition(git: Git, old_commit: str, old: dict[str, Any], new_commit: str, new: dict[str, Any]) -> dict[str, Any]:
    targets = {t: staged_difference(digests(old, t), digests(new, t)) for t in TARGETS}
    return {
        "from_plan_commit": old_commit,
        "to_plan_commit": new_commit,
        "from_built_from_commit": old["built_from_commit"],
        "to_built_from_commit": new["built_from_commit"],
        "targets": targets,
        "space": space_attribution(git, old, new, targets["space"]),
    }


def build_observations(root: Path, revisions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Committed `check_space_build.py --report` files, each tied to the plan it was held to."""
    by_digest = {r["package_digest"]: r for r in revisions if r["package_digest"]}
    out = []
    for path in sorted((root / OBSERVATIONS).glob("space-build-*.json")):
        report = json.loads(path.read_text())
        rev = by_digest.get(report.get("plan_package_digest"))
        out.append({
            "file": path.relative_to(root).as_posix(),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "plan_package_digest": report.get("plan_package_digest"),
            "plan_built_from_commit": report.get("plan_built_from_commit"),
            "plan_commit": rev["plan_commit"] if rev else None,
            "node": report.get("node"),
            "npm": report.get("npm"),
            "observed_at": report.get("observed_at"),
            "errors": report.get("errors", ["the report has no `errors` list"]) if report.get("identical") is True else ["the report does not say the build was identical to its plan"],
            "paths_not_the_plans_bytes": sorted(p for p, e in report.get("files", {}).items() if e.get("built_sha256") != e.get("plan_sha256")),
            "built_sha256": {p: e.get("built_sha256") for p, e in sorted(report.get("files", {}).items())},
        })  # fmt: skip
    return out


def observation_clean(observation: dict[str, Any]) -> bool:
    """The report says the build was its plan's bytes, and its own file list agrees."""
    return not observation["errors"] and not observation["paths_not_the_plans_bytes"] and bool(observation["built_sha256"])


def pair_agrees(pair: dict[str, Any]) -> bool:
    return bool(pair["paths_with_other_bytes"] == pair["paths_the_plans_differ_in"])


def rebuilt_pairs(transitions: list[dict[str, Any]], observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Consecutive plans both sides of which a committed build was held to: the built bytes compared."""
    by_commit = {o["plan_commit"]: o for o in observations if o["plan_commit"] and observation_clean(o)}
    pairs = []
    for t in transitions:
        old, new = by_commit.get(t["from_plan_commit"]), by_commit.get(t["to_plan_commit"])
        if old is None or new is None:
            continue
        a, b = old["built_sha256"], new["built_sha256"]
        pairs.append({
            "from_plan_commit": t["from_plan_commit"],
            "to_plan_commit": t["to_plan_commit"],
            "old_report": old["file"],
            "new_report": new["file"],
            "node": sorted({str(old["node"]), str(new["node"])}),
            "paths_with_other_bytes": sorted(p for p in set(a) | set(b) if a.get(p) != b.get(p)),
            "paths_with_the_same_bytes": sorted(p for p in a if b.get(p) == a[p]),
            "paths_the_plans_differ_in": sorted(x["path"] for kind in ("changed", "added", "removed") for x in t["targets"]["space"][kind]),
        })  # fmt: skip
    return pairs


def build_record(root: Path = _ROOT, through: str | None = None) -> dict[str, Any]:
    """The whole record through `through` (a commit that changed the plan), or the newest such commit."""
    git = Git(root)
    commits = git.plan_commits(through or "HEAD")
    if not commits:
        raise RuntimeError(f"no commit of {PLAN} is reachable here")
    plans = []
    for commit in commits:
        raw = git.read(commit, PLAN)
        if raw is None:  # the commit removed the file
            continue
        plans.append((commit, json.loads(raw)))
    revisions = [revision(git, commit, plan) for commit, plan in plans]
    transitions = [transition(git, a, old, b, new) for (a, old), (b, new) in zip(plans, plans[1:], strict=False)]
    observations = build_observations(root, revisions)
    return {
        "schema": 1,
        "plan": PLAN,
        "history": "first-parent",
        "through": {k: revisions[-1][k] for k in ("plan_commit", "plan_blob", "built_from_commit", "package_digest")},
        "dry_run": {
            "plans_read": len(revisions),
            "plans_recording_an_upload": [c for c, plan in plans if plan.get("uploaded") is not False],
            "plans_taken_with_a_credential": [c for c, plan in plans if plan.get("credential_present") is not False],
            "plans_taken_from_a_tree_with_uncommitted_changes": [c for c, plan in plans if plan.get("tracked_files_differ_from_commit") is not False],
            "hub_revisions_observed": {t: sorted({str(r["hub_revision"][t]) for r in revisions}) for t in TARGETS},
        },
        "unexplained_space_differences": [
            {"to_plan_commit": t["to_plan_commit"], "paths": t["space"]["unexplained"]} for t in transitions if t["space"]["unexplained"]
        ],
        "revisions": revisions,
        "transitions": transitions,
        "build_observations": observations,
        "rebuilt_pairs": rebuilt_pairs(transitions, observations),
    }


def record_text(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=1, sort_keys=True) + "\n"


# --- rendering --------------------------------------------------------------------------------


def _c(commit: str | None) -> str:
    return f"`{commit[:12]}`" if commit else "none"


def _paths(items: list[dict[str, Any]]) -> str:
    return ", ".join(f"`{i['path']}`" for i in items) or "none"


def _leaf_text(entry: dict[str, Any]) -> str:
    changes = entry.get("leaves_changed")
    if changes is None:
        return ""
    return "; leaves: " + (", ".join(f"`{c['leaf']}` {json.dumps(c['old'])} → {json.dumps(c['new'])}" for c in changes) or "none")


def render(record: dict[str, Any]) -> str:
    revisions, transitions = record["revisions"], record["transitions"]
    dry = record["dry_run"]
    last = transitions[-1] if transitions else None
    lines = [
        "# Publish plan continuity",
        "",
        f"Generated by `scripts/hf_plan_continuity.py` from the git history of `{record['plan']}`; do not edit.",
        "`make check-hf-plan-continuity` regenerates it and compares bytes. Every digest below is read from a",
        "committed plan or computed from a git blob. No build ran to write this file, the network was not asked,",
        "and nothing was uploaded.",
        "",
        f"Covers {len(revisions)} committed plan(s) on the first-parent history, through the plan committed in",
        f"{_c(record['through']['plan_commit'])} (built from {_c(record['through']['built_from_commit'])},",
        f"package `{record['through']['package_digest']}`). A plan committed later is not covered until this file is retaken.",
        "",
        "## Every plan was a dry run",
        "",
        f"- Plans that record an upload: {len(dry['plans_recording_an_upload'])} of {dry['plans_read']}"
        + ("" if not dry["plans_recording_an_upload"] else " (" + ", ".join(_c(c) for c in dry["plans_recording_an_upload"]) + ")")
        + ".",
        f"- Plans taken with a credential in the environment: {len(dry['plans_taken_with_a_credential'])} of {dry['plans_read']}"
        + ("" if not dry["plans_taken_with_a_credential"] else " (" + ", ".join(_c(c) for c in dry["plans_taken_with_a_credential"]) + ")")
        + ".",
    ]
    dirty = dry["plans_taken_from_a_tree_with_uncommitted_changes"]
    lines.append(
        f"- Plans taken from a tree with uncommitted changes, or that do not say: {len(dirty)} of {dry['plans_read']}"
        + ("" if not dirty else " (" + ", ".join(_c(c) for c in dirty) + ")")
        + "."
    )
    for target in TARGETS:
        seen = dry["hub_revisions_observed"][target]
        lines.append(
            f"- Hub revision of the {target} repository as the plans observed it: "
            + ", ".join(f"`{r[:12]}`" for r in seen)
            + (" (one revision across all of them: the Hub side did not move)" if len(seen) == 1 else " (it moved between plans)")
            + "."
        )
    lines += [
        "",
        "These are what each plan recorded about itself when it was taken. They say what the Hub served then; they",
        "are not an observation of the Hub now (`make hf-plan`, `make availability`).",
        "",
    ]
    if last is not None:
        old = next(r for r in revisions if r["plan_commit"] == last["from_plan_commit"])
        new = revisions[-1]
        space = last["space"]
        lines += [
            "## The last two plans, file by file",
            "",
            "| | old plan | new plan |",
            "|---|---|---|",
            f"| committed in | {_c(old['plan_commit'])} | {_c(new['plan_commit'])} |",
            f"| built from | {_c(old['built_from_commit'])} | {_c(new['built_from_commit'])} |",
            f"| observed at | {old['observed_at']} | {new['observed_at']} |",
            f"| package digest | `{old['package_digest']}` | `{new['package_digest']}` |",
            f"| Space toolchain recorded | {_toolchain(old)} | {_toolchain(new)} |",
            "",
        ]
        for target in TARGETS:
            diff = last["targets"][target]
            lines.append(
                f"- **{target}**: {diff['unchanged']} staged file(s) with the same SHA-256 in both; "
                f"changed: {_paths(diff['changed'])}; added: {_paths(diff['added'])}; removed: {_paths(diff['removed'])}."
            )
        lines += ["", "Space differences and where each comes from:", ""]
        if not space["differences"]:
            lines.append("- none.")
        for entry in space["differences"]:
            if entry["kind"] == "tracked":
                held = {True: "is", False: "IS NOT"}
                lines.append(
                    f"- `{entry['path']}`: copied from the tracked `{entry['source']}`; the old digest "
                    f"{held[entry['old_sha256'] == entry['old_source_sha256']]} that file's at the old plan's commit, the new digest "
                    f"{held[entry['new_sha256'] == entry['new_source_sha256']]} that file's at the new plan's commit" + _leaf_text(entry) + "."
                )
            else:
                lines.append(
                    f"- `{entry['path']}`: a build output; "
                    + ("build inputs differ between the two commits." if space["build_inputs_changed"] else "NO build input differs between the two commits.")
                )
        inputs = space["build_inputs_changed"]
        lines += [
            "",
            "Build inputs (`" + "`, `".join(BUILD_INPUTS) + "`) that differ between the two commits: "
            + ("not known (a commit is missing here)" if inputs is None else ", ".join(f"`{p}`" for p in inputs) or "none")
            + ".",
            f"Unexplained Space differences: {', '.join(f'`{p}`' for p in space['unexplained']) or 'none'}.",
            "",
        ]  # fmt: skip
    lines += ["## Builds held to a plan on both sides of a retake", ""]
    if not record["rebuilt_pairs"]:
        lines.append(f"None: no two consecutive plans each have a committed build report under `{OBSERVATIONS}/`.")
    for pair in record["rebuilt_pairs"]:
        lines += [
            f"- {_c(pair['from_plan_commit'])} → {_c(pair['to_plan_commit'])}: the Space was built at each plan's tree and each build was,",
            f"  file for file, the bytes its plan names (`{pair['old_report']}`, `{pair['new_report']}`; node {', '.join(pair['node'])}).",
            f"  Between the two builds {len(pair['paths_with_the_same_bytes'])} file(s) have the same bytes and "
            f"{len(pair['paths_with_other_bytes'])} differ ({', '.join(f'`{p}`' for p in pair['paths_with_other_bytes']) or 'none'}); "
            f"that {'is' if pair_agrees(pair) else 'IS NOT'} the set of paths the two plans differ in.",
        ]
    lines += [
        "",
        "A build report is one build on one machine at one time. The builds above ran under one node version; that the",
        "bytes are the same under another is what CI's `space` job observes, on the plan committed when it runs.",
        "",
        "## Every retake",
        "",
        "| new plan | built from | Space: changed | Space: added | Space: removed | build inputs changed | dataset: changed, added, removed | model: changed, added, removed | unexplained |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for t in transitions:
        space = t["space"]
        inputs = space["build_inputs_changed"]

        def others(target: str, t: dict[str, Any] = t) -> str:
            d = t["targets"][target]
            return ", ".join(f"`{i['path']}`" for kind in ("changed", "added", "removed") for i in d[kind]) or "none"

        lines.append(
            f"| {_c(t['to_plan_commit'])} | {_c(t['to_built_from_commit'])} | {_paths(t['targets']['space']['changed'])} "
            f"| {_paths(t['targets']['space']['added'])} | {_paths(t['targets']['space']['removed'])} "
            f"| {'unknown' if inputs is None else len(inputs)} | {others('dataset')} | {others('model')} "
            f"| {', '.join(f'`{p}`' for p in space['unexplained']) or 'none'} |"
        )
    lines += [
        "",
        "Dataset and model differences are listed and not attributed: those trees are exports, and",
        "`make check-hf-publish` holds the current plan to a fresh export.",
        "",
        "A path is unexplained where a plan's digest of a tracked Space file is not that file's at the commit the",
        "plan names, or where a build output differs and no build input does. An early plan taken from a tree with",
        "uncommitted changes can be unexplained for that reason, and stays listed.",
        "",
    ]
    return "\n".join(lines)


def _toolchain(rev: dict[str, Any]) -> str:
    build = rev.get("space_build")
    return "not recorded" if not build else f"node {build.get('node')}, npm {build.get('npm')}"


# --- checks -----------------------------------------------------------------------------------


def later_plan_commits(root: Path, record: dict[str, Any]) -> list[str] | None:
    """Commits after the record's last that changed the plan; None where history cannot say."""
    git = Git(root)
    through = record["through"]["plan_commit"]
    if not git.usable() or not git.has_commit(through):
        return None
    out = git.text("log", "--first-parent", "--format=%H", f"{through}..HEAD", "--", PLAN)
    return None if out is None else out.split()


def check_errors(root: Path = _ROOT) -> tuple[list[str], list[str]]:
    """(errors, notes). An error is a record that is not what its own history gives."""
    notes: list[str] = []
    if not (root / RECORD).is_file() or not (root / RENDERED).is_file():
        return [f"{RECORD} or {RENDERED} is missing: run `make hf-plan-continuity`"], notes
    text = (root / RECORD).read_text()
    record = json.loads(text)
    errors = []
    if (root / RENDERED).read_text() != render(record):
        errors.append(f"{RENDERED} is not the rendering of {RECORD}")
    if text != record_text(record):
        errors.append(f"{RECORD} is not written as this script writes it")
    git = Git(root)
    through = record["through"]["plan_commit"]
    if not git.usable() or not git.has_commit(through):
        notes.append(f"not regenerated: {_c(through)} is not in a git history here; only the rendering was compared")
        return errors, notes
    if git.run("merge-base", "--is-ancestor", through, "HEAD")[0] != 0:
        errors.append(f"{RECORD} ends at {_c(through)}, which HEAD does not descend from: run `make hf-plan-continuity`")
    if record_text(build_record(root, through)) != text:
        errors.append(f"{RECORD} is not what the history through {_c(through)} gives: run `make hf-plan-continuity`")
    if record["dry_run"]["plans_recording_an_upload"]:
        notes.append("a committed plan records an upload: " + ", ".join(_c(c) for c in record["dry_run"]["plans_recording_an_upload"]))
    for pair in record["rebuilt_pairs"]:
        if not pair_agrees(pair):
            errors.append(f"the builds held to {_c(pair['from_plan_commit'])} and {_c(pair['to_plan_commit'])} differ in other paths than the two plans do")
    for obs in record["build_observations"]:
        if not observation_clean(obs) or obs["plan_commit"] is None:
            errors.append(f"{obs['file']}: not a build identical to a plan this record covers")
    if record["transitions"] and record["transitions"][-1]["space"]["unexplained"]:
        errors.append(
            "the last retake has Space differences nothing explains: " + ", ".join(record["transitions"][-1]["space"]["unexplained"])
        )
    return errors, notes


def fresh_errors(root: Path = _ROOT) -> list[str]:
    """The record reaches the plan in this work tree."""
    record = json.loads((root / RECORD).read_text())
    later = later_plan_commits(root, record)
    if later is None:
        return ["cannot say whether the record reaches the current plan: no usable git history here"]
    errors = [f"{RECORD} does not cover the plan committed in {_c(c)}" for c in reversed(later)]
    plan = json.loads((root / PLAN).read_text())
    if not later and plan.get("package_digest") != record["through"]["package_digest"]:
        errors.append(f"{PLAN} in the work tree is not the plan {RECORD} ends at (an uncommitted retake?)")
    return errors


# --- drift: the committed plan against the work tree --------------------------------------------


def _file_sha256(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def drift(root: Path = _ROOT) -> dict[str, Any]:
    """What a retake would find changed in the Space, read from the plan and the work tree."""
    git = Git(root)
    plan = json.loads((root / PLAN).read_text())
    at = plan["built_from_commit"]
    have = git.usable() and git.has_commit(at)
    tracked = []
    for path, entry in sorted(plan["targets"]["space"]["staged"].items()):
        source = root / space_source(path)
        now = _file_sha256(source)
        if now is None or now == entry["sha256"]:
            continue
        item: dict[str, Any] = {"path": path, "source": space_source(path), "plan_sha256": entry["sha256"], "sha256_here": now}
        if path == "data/stats.json" and have:
            item["leaves_changed"] = leaf_changes(git.read(at, STATS), source.read_bytes())
        tracked.append(item)
    public = root / "space" / "public"
    unplanned = sorted(
        p.relative_to(public).as_posix()
        for p in public.rglob("*")
        if p.is_file() and p.relative_to(public).as_posix() not in plan["targets"]["space"]["staged"]
    )
    inputs = None
    if have:
        out = git.text("diff", "--name-only", at, "--", *BUILD_INPUTS)
        inputs = sorted(out.split("\n")) if out else []
    stats_pending: list[str] = []
    stats_file, decisions = root / STATS, root / DECISIONS
    if stats_file.is_file() and decisions.is_file():
        counted = json.loads(stats_file.read_text()).get("repo", {}).get("n_decisions")
        entries = len(_DECISION_HEADING.findall(decisions.read_text()))
        if counted != entries:
            stats_pending.append(f"{STATS} counts {counted} decision entries and {DECISIONS} has {entries}: `make space-stats` would rewrite it")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import snapshot_freshness  # here: only this mode asks about the other snapshot

    availability = snapshot_freshness.availability_errors(root) if (root / snapshot_freshness.AVAILABILITY).is_file() else []
    return {
        "availability_no_longer_describes_the_tree": availability,
        "plan_built_from_commit": at,
        "commits_past_the_plan": int(count) if have and (count := git.text("rev-list", "--count", f"{at}..HEAD")) else None,
        "tracked_space_files_changed": tracked,
        "space_public_files_the_plan_does_not_name": unplanned,
        "build_inputs_changed": inputs,
        "stats_pending": stats_pending,
        "a_retake_would_change_the_space": bool(tracked or unplanned or inputs or stats_pending),
    }


def drift_lines(result: dict[str, Any]) -> list[str]:
    lines = [
        f"plan built from {result['plan_built_from_commit'][:12]}"
        + ("" if result["commits_past_the_plan"] is None else f"; HEAD is {result['commits_past_the_plan']} commit(s) past it")
    ]
    for item in result["tracked_space_files_changed"]:
        lines.append(f"Space `{item['path']}`: `{item['source']}` no longer has the plan's bytes" + _leaf_text(item))
    for path in result["space_public_files_the_plan_does_not_name"]:
        lines.append(f"Space `{path}`: under space/public/ and not named by the plan")
    inputs = result["build_inputs_changed"]
    if inputs is None:
        lines.append("build inputs: not known (the plan's commit is not in a git history here)")
    elif inputs:
        lines.append("build inputs changed, so the bundle and index.html may: " + ", ".join(inputs))
    else:
        lines.append("build inputs: unchanged since the plan's commit, so `make space` gives the bundle the plan names")
    lines += result["stats_pending"]
    lines += result["availability_no_longer_describes_the_tree"] or ["docs/AVAILABILITY.json: every repository file it hashed is unchanged"]
    lines.append(
        "a retake would change the Space part of the plan: run `make space-stats`, `make space`, then `make hf-plan` on the pushed commit;"
        " until then `make validate` refuses, and CI's `space` job does once a staged Space file has other bytes"
        if result["a_retake_would_change_the_space"]
        else "nothing tracked moved the Space since the plan: a retake would restate it"
    )
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="the committed record is what history gives; writes nothing")
    mode.add_argument("--drift", action="store_true", help="the committed plan against this work tree; writes nothing")
    parser.add_argument("--fresh", action="store_true", help="with --check: exit 2 where a later plan is not covered")
    parser.add_argument("--json", action="store_true", help="with --drift: print the result as JSON")
    args = parser.parse_args(argv)
    if args.drift:
        result = drift(_ROOT)
        print(json.dumps(result, indent=1, sort_keys=True) if args.json else "\n".join(f"hf-plan-drift: {line}" for line in drift_lines(result)))
        return 0
    if args.check:
        errors, notes = check_errors(_ROOT)
        for line in notes:
            print(f"hf-plan-continuity: {line}")
        for line in errors:
            print(f"hf-plan-continuity: {line}", file=sys.stderr)
        if errors:
            print("hf-plan-continuity check: FAIL")
            return 1
        behind = fresh_errors(_ROOT)
        for line in behind:
            print(f"hf-plan-continuity: {line}", file=sys.stderr if args.fresh else sys.stdout)
        print(f"hf-plan-continuity check: ok{'' if not behind else '; BEHIND the current plan' }")
        return 2 if behind and args.fresh else 0
    record = build_record(_ROOT)
    (_ROOT / RECORD).write_text(record_text(record))
    (_ROOT / RENDERED).write_text(render(record))
    last = record["transitions"][-1] if record["transitions"] else None
    print(
        f"hf-plan-continuity: {len(record['revisions'])} plan(s) through {record['through']['plan_commit'][:12]}; "
        f"last retake changed Space {[i['path'] for i in last['targets']['space']['changed']] if last else []}; "
        f"unexplained in {len(record['unexplained_space_differences'])} retake(s)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
