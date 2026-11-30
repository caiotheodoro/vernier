"""Stage the three Hugging Face repositories, compare each with what the Hub serves, and write
the exact publish plan (`docs/DECISIONS.md` D115). Uploads only when asked and credentialed.

`docs/AVAILABILITY.md` (D106) observed that the Hub dataset card, two result files and the
Space's `stats.json` are older than this repository's, and that the Space still serves the
manipulation ECE D097 retracted. This script turns that observation into the file-by-file
change that would correct it:

    python3 scripts/hf_publish.py            # NETWORK, read-only: stage, compare, write the plan
    python3 scripts/hf_publish.py --render   # re-render the .md from the committed .json
    python3 scripts/hf_publish.py --check    # offline gate, in `make validate`
    HF_TOKEN=... python3 scripts/hf_publish.py --upload   # apply the plan, then re-compare

Three staged trees, each a mapping of Hub path -> local file:

    dataset  caiotheodoro/vernier               scripts/export_hf_dataset.py -> hf/dataset/
    model    caiotheodoro/vernier-rung1-probe   scripts/export_hf_model.py   -> hf/model/
    space    caiotheodoro/vernier               space/dist/ (`make space`) + space/README.md

A file is compared without downloading it: the Hub's tree listing gives the git blob id of an
ordinary file and the SHA-256 of an LFS one, and both are computed locally from the staged
bytes. Each staged file is then `add`, `update` or `unchanged`; a Hub file with no staged
counterpart is `delete`, except `.gitattributes`, which the Hub manages and the plan keeps.

`docs/HF-PUBLISH-PLAN.json` is a dated observation, like `docs/AVAILABILITY.json`: true at
`observed_at` for the commit it names, stale after either side moves. `--check` cannot see the
Hub move. It does see this side move (D118): it re-stages the dataset and model trees (pure
Python, no network, no node) and fails unless every staged file has the bytes the committed
plan recorded, the tracked Space files (`space/README.md`, `space/public/`) likewise, and the
commit the plan names is an ancestor of HEAD (`scripts/snapshot_freshness.py`). It also checks
that the `.md` is the rendering of the `.json`, and runs the correction checks on the staged
trees and on `space/public/data/`, so a retracted figure cannot return to what would be
published. The Space's bundled script and stylesheet need node to build and are not re-staged.

Without `--upload` nothing is written to the Hub: every request is an anonymous GET.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import export_hf_dataset  # noqa: E402
import export_hf_model  # noqa: E402
import snapshot_freshness  # noqa: E402

PLAN_PATH = _ROOT / "docs" / "HF-PUBLISH-PLAN.json"
RENDERED_PATH = _ROOT / "docs" / "HF-PUBLISH-PLAN.md"
HUB = "https://huggingface.co"
_UA = "Mozilla/5.0 (X11; Linux x86_64) vernier-hf-publish-plan"

# Hub-managed; never staged here, never deleted by a plan.
KEPT_REMOTE = (".gitattributes",)

Tree = dict[str, Path]


@dataclass(frozen=True)
class Target:
    name: str
    kind: str  # the Hub API's plural: datasets | models | spaces
    repo_type: str  # huggingface_hub's singular: dataset | model | space
    repo_id: str

    @property
    def web(self) -> str:
        return f"{HUB}/{self.repo_id}" if self.kind == "models" else f"{HUB}/{self.kind}/{self.repo_id}"


TARGETS = (
    Target("dataset", "datasets", "dataset", "caiotheodoro/vernier"),
    Target("model", "models", "model", "caiotheodoro/vernier-rung1-probe"),
    Target("space", "spaces", "space", "caiotheodoro/vernier"),
)


# --- staging -------------------------------------------------------------------------------


def _walk(root: Path) -> Tree:
    return {p.relative_to(root).as_posix(): p for p in sorted(root.rglob("*")) if p.is_file()}


def stage_dataset(out: Path) -> Tree:
    export_hf_dataset.export(out)
    return _walk(out)


def stage_model(out: Path) -> Tree:
    export_hf_model.export(out)
    return _walk(out)


def stage_space(root: Path = _ROOT) -> Tree:
    """`space/dist/` as `make space` built it, plus the Space card. Vite does not copy
    `space/README.md` into `dist/`, and the Hub reads the Space's settings from that file."""
    dist = root / "space" / "dist"
    if not (dist / "index.html").is_file():
        raise FileNotFoundError("space/dist/index.html is missing: run `make space` first (needs node)")
    tree = _walk(dist)
    tree["README.md"] = root / "space" / "README.md"
    return tree


def git_blob_oid(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def manifest(tree: Tree) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for hub_path in sorted(tree):
        data = tree[hub_path].read_bytes()
        out[hub_path] = {
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "git_oid": git_blob_oid(data),
        }
    return out


# --- correction checks (offline; run on what would be published) ----------------------------

_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
# A manipulation ECE stated as a number, in either word order.
_MANIPULATION_ECE_FIGURE = re.compile(
    r"manipulation[^.\n|]{0,24}\bECE\b[^.\n|]{0,12}\d\.\d|\bECE\b[^.\n|]{0,24}\d\.\d+\s*\(manipulation\)",
    re.IGNORECASE,
)


def front_matter(text: str) -> dict[str, Any]:
    import yaml  # ships with huggingface_hub (the `data` extra)

    match = _FRONT_MATTER.match(text)
    if not match:
        raise ValueError("no YAML front matter")
    loaded = yaml.safe_load(match.group(1))
    if not isinstance(loaded, dict):
        raise ValueError("front matter is not a mapping")
    return loaded


def _retraction_errors(where: str, block: dict[str, Any]) -> list[str]:
    """D097: the manipulation block carries no ECE and says why."""
    errors = []
    if "ece" in block:
        errors.append(f"{where}: carries a manipulation ECE; D097 retracted it")
    if block.get("status") != "retracted_logprob_overwrite":
        errors.append(f"{where}: status is {block.get('status')!r}, not the D097 retraction")
    if block.get("n") != 0:
        errors.append(f"{where}: n is {block.get('n')!r}; no frame carries a manipulation logprob")
    return errors


def check_dataset(tree: Tree, root: Path = _ROOT) -> list[str]:
    errors: list[str] = []
    readme = tree["README.md"].read_text()
    try:
        meta = front_matter(readme)
    except ValueError as error:
        return [f"dataset README.md: {error}"]
    for config in meta.get("configs", []):
        if config["data_files"] not in tree:
            errors.append(f"dataset README.md: config {config['config_name']} names a missing file")
    if meta.get("license") != "apache-2.0":
        errors.append("dataset README.md: license is not apache-2.0")

    wave4 = json.loads(tree["results/wave4_analysis.json"].read_text())
    manipulation = wave4["H7_calibration"]["manipulation"]
    errors += _retraction_errors("dataset results/wave4_analysis.json", manipulation)
    if "ece" not in manipulation:
        if _MANIPULATION_ECE_FIGURE.search(readme):
            errors.append("dataset README.md: states a manipulation ECE as a number")
        if "D097" not in readme or "retracted" not in readme:
            errors.append("dataset README.md: does not state the D097 retraction")

    card = json.loads(tree["MEASUREMENT_CARD.json"].read_text())
    if tree["MEASUREMENT_CARD.json"].read_bytes() != (root / "MEASUREMENT_CARD.json").read_bytes():
        errors.append("dataset MEASUREMENT_CARD.json: not this repository's card")
    n_rows = sum(1 for line in tree["data/results.jsonl"].read_text().splitlines() if line.strip())
    if n_rows != len(card["claims"]):
        errors.append("dataset data/results.jsonl: row count differs from the card's claims")
    for claim in card["claims"]:
        for cited in re.findall(r"data/([\w.\-]+\.json)\b", claim["record_ref"]):
            if f"results/{cited}" not in tree:
                errors.append(f"dataset: the card cites data/{cited}, which the release omits")
    for hub_path, local in tree.items():
        if hub_path.startswith("results/") and local.read_bytes() != (root / "data" / local.name).read_bytes():
            errors.append(f"dataset {hub_path}: differs from data/{local.name}")
    return errors


def check_model(tree: Tree, root: Path = _ROOT) -> list[str]:
    errors: list[str] = []
    try:
        meta = front_matter(tree["README.md"].read_text())
    except ValueError as error:
        return [f"model README.md: {error}"]
    result = json.loads((root / "data" / "rung1_distillation.json").read_text())
    if meta.get("base_model") != result["backbone"]:
        errors.append("model README.md: base_model is not the backbone the result file names")
    if "negative-result" not in meta.get("tags", []):
        errors.append("model README.md: the negative-result tag is missing")
    for name in ("rung1_probe.joblib", "rung1_distillation.json"):
        if name not in tree or tree[name].read_bytes() != (root / "data" / name).read_bytes():
            errors.append(f"model {name}: missing or not the committed data/{name}")
    return errors


def check_space_data(root: Path = _ROOT) -> list[str]:
    """The committed Space data, before any build: needs no node."""
    stats = json.loads((root / "space" / "public" / "data" / "stats.json").read_text())
    errors = _retraction_errors("space/public/data/stats.json", stats["calibration"]["manipulation"])
    card = json.loads((root / "MEASUREMENT_CARD.json").read_text())
    if stats["generated_from"]["card_digest"] != card["content_digest"]:
        errors.append("space/public/data/stats.json: built from another card (run `make space-stats`)")
    try:
        meta = front_matter((root / "space" / "README.md").read_text())
    except ValueError as error:
        return [*errors, f"space/README.md: {error}"]
    if meta.get("sdk") != "static" or meta.get("app_file") != "index.html":
        errors.append("space/README.md: not a static Space served from index.html")
    return errors


def check_space(tree: Tree, root: Path = _ROOT) -> list[str]:
    """The built Space. D099: a `dist/` built before the last data regeneration was published."""
    errors = check_space_data(root)
    for name in ("stats.json", "frames.json"):
        built = tree.get(f"data/{name}")
        if built is None or built.read_bytes() != (root / "space" / "public" / "data" / name).read_bytes():
            errors.append(f"space data/{name}: space/dist is stale or incomplete (run `make space`)")
    if "index.html" in tree:
        for ref in re.findall(r'(?:src|href)="\./([^"]+)"', tree["index.html"].read_text()):
            if ref not in tree:
                errors.append(f"space index.html: references ./{ref}, which is not staged")
    return errors


# --- the Hub, read-only --------------------------------------------------------------------


def _get_json(url: str, timeout: float = 60.0) -> tuple[int, Any]:
    request = urllib.request.Request(url, headers={"User-Agent": _UA})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status), json.loads(response.read())
    except urllib.error.HTTPError as error:
        return int(error.code), None


def observe_remote(target: Target) -> dict[str, Any]:
    status, info = _get_json(f"{HUB}/api/{target.kind}/{target.repo_id}")
    if status != 200:
        raise RuntimeError(f"{target.web}: HTTP {status}")
    revision = info["sha"]
    files: dict[str, dict[str, Any]] = {}
    status, listing = _get_json(f"{HUB}/api/{target.kind}/{target.repo_id}/tree/{revision}?recursive=true")
    if status != 200:
        raise RuntimeError(f"{target.web}: tree listing returned HTTP {status}")
    if len(listing) >= 1000:
        raise RuntimeError(f"{target.web}: tree listing may be paginated; refusing a partial plan")
    for entry in listing:
        if entry["type"] != "file":
            continue
        lfs = entry.get("lfs")
        files[entry["path"]] = {
            "size": entry["size"],
            "git_oid": None if lfs else entry["oid"],
            "sha256": lfs["oid"] if lfs else None,
        }
    return {
        "url": target.web,
        "revision": revision,
        "last_modified": info.get("lastModified"),
        "files": dict(sorted(files.items())),
    }


def observe_space_stats(target: Target, revision: str) -> dict[str, Any]:
    status, stats = _get_json(f"{target.web}/resolve/{revision}/data/stats.json")
    if status != 200:
        return {"http_status": status}
    manipulation = stats["calibration"]["manipulation"]
    return {
        "http_status": status,
        "card_digest": stats["generated_from"]["card_digest"],
        "serves_manipulation_ece": "ece" in manipulation,
        "manipulation_ece": manipulation.get("ece"),
    }


def diff(local: dict[str, dict[str, Any]], remote: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
    actions: dict[str, list[str]] = {"add": [], "update": [], "unchanged": [], "delete": [], "keep": []}
    for path, entry in local.items():
        there = remote.get(path)
        if there is None:
            actions["add"].append(path)
        elif there["sha256"] == entry["sha256"] or there["git_oid"] == entry["git_oid"]:
            actions["unchanged"].append(path)
        else:
            actions["update"].append(path)
    for path in remote:
        if path not in local:
            actions["keep" if path in KEPT_REMOTE else "delete"].append(path)
    return {k: sorted(v) for k, v in actions.items()}


def stale_figure_errors(served: float | None, trees: dict[str, Tree]) -> list[str]:
    """The manipulation ECE the Hub serves now must appear in no staged card or JSON."""
    if served is None:
        return []
    needles = {f"{served:.4f}", f"{served:.3f}", repr(served)}
    errors = []
    for name, tree in trees.items():
        for hub_path, local in tree.items():
            if not hub_path.endswith((".md", ".json", ".html")) or local.stat().st_size > 1 << 20:
                continue
            text = local.read_text(errors="replace")
            for needle in sorted(needles):
                if re.search(rf"(?<![\d.]){re.escape(needle)}(?!\d)", text):
                    errors.append(f"{name} {hub_path}: carries {needle}, the manipulation ECE the Hub serves")
    return errors


# --- plan ----------------------------------------------------------------------------------


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=_ROOT, capture_output=True, text=True, check=True).stdout.strip()


def _credential() -> str | None:
    return os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN") or None


def stage_all(work: Path) -> dict[str, Tree]:
    return {
        "dataset": stage_dataset(work / "dataset"),
        "model": stage_model(work / "model"),
        "space": stage_space(),
    }


def build_plan(trees: dict[str, Tree]) -> dict[str, Any]:
    checks = {
        "dataset": check_dataset(trees["dataset"]),
        "model": check_model(trees["model"]),
        "space": check_space(trees["space"]),
    }
    targets: dict[str, Any] = {}
    served: float | None = None
    for target in TARGETS:
        local = manifest(trees[target.name])
        remote = observe_remote(target)
        entry: dict[str, Any] = {
            "repo_id": target.repo_id,
            "repo_type": target.repo_type,
            "url": remote["url"],
            "hub_revision": remote["revision"],
            "hub_last_modified": remote["last_modified"],
            "actions": diff(local, remote["files"]),
            "staged": local,
            "hub": remote["files"],
        }
        if target.name == "space":
            entry["hub_stats"] = observe_space_stats(target, remote["revision"])
            served = entry["hub_stats"].get("manipulation_ece")
        targets[target.name] = entry
    checks["stale_figure"] = stale_figure_errors(served, trees)
    for name in ("dataset", "model", "space"):
        targets[name]["check_errors"] = checks[name]
    # The two probes' own output files aside (D118): `make availability` run before this one
    # would otherwise mark the plan as built from an uncommitted tree.
    dirty = bool(snapshot_freshness.uncommitted_changes(_ROOT))
    return {
        "schema": 1,
        "observed_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "built_from_commit": _git("rev-parse", "HEAD"),
        "tracked_files_differ_from_commit": dirty,
        "uploaded": False,
        "credential_present": _credential() is not None,
        "repo_card_digest": json.loads((_ROOT / "MEASUREMENT_CARD.json").read_text())["content_digest"],
        "stale_figure_errors": checks["stale_figure"],
        "targets": targets,
    }


def plan_errors(plan: dict[str, Any]) -> list[str]:
    errors = list(plan["stale_figure_errors"])
    for entry in plan["targets"].values():
        errors += entry["check_errors"]
    return errors


def _files(paths: list[str]) -> str:
    return ", ".join(f"`{p}`" for p in paths) if paths else "none"


def render(plan: dict[str, Any]) -> str:
    lines = [
        "# Hugging Face publish plan",
        "",
        "<!-- GENERATED by scripts/hf_publish.py from docs/HF-PUBLISH-PLAN.json. Do not edit:",
        "     `make validate` fails if this file is not the rendering of that one. -->",
        "",
        f"What publishing commit `{plan['built_from_commit'][:12]}` would change on the Hub,"
        f" **observed {plan['observed_at']}** by",
        "`scripts/hf_publish.py` (anonymous GETs; `make hf-plan`). A dated observation: it is stale",
        "once this repository or a Hub repository moves. Rebuild it before acting on it.",
        "",
        f"- Uploaded by the run that wrote this file: {'yes' if plan['uploaded'] else 'no'}.",
        f"- A Hub credential was present in that run's environment: {'yes' if plan['credential_present'] else 'no'}.",
        "- Tracked files differed from the commit when it was built: "
        f"{'yes' if plan['tracked_files_differ_from_commit'] else 'no'}.",
        f"- Correction checks on the staged trees: {len(plan_errors(plan))} failing.",
        "",
        "## Summary",
        "",
        "| Repository | Hub revision | Hub last modified | Add | Update | Delete | Unchanged |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for name, entry in plan["targets"].items():
        a = entry["actions"]
        lines.append(
            f"| [{name}]({entry['url']}) | `{entry['hub_revision'][:12]}` | {entry['hub_last_modified']} |"
            f" {len(a['add'])} | {len(a['update'])} | {len(a['delete'])} | {len(a['unchanged'])} |"
        )
    stats = plan["targets"]["space"].get("hub_stats", {})
    if "serves_manipulation_ece" in stats:
        lines += [
            "",
            "## The retracted manipulation ECE (D097)",
            "",
            "| Question | Observed |",
            "|---|---|",
            f"| Hub Space `data/stats.json` carries a manipulation ECE | {'yes' if stats['serves_manipulation_ece'] else 'no'} |",
            "| Staged Space `data/stats.json` carries one | "
            f"{'yes' if any('carries a manipulation ECE' in e for e in plan['targets']['space']['check_errors']) else 'no'} |",
            "| Staged dataset `results/wave4_analysis.json` carries one | "
            f"{'yes' if any('carries a manipulation ECE' in e for e in plan['targets']['dataset']['check_errors']) else 'no'} |",
            f"| The figure the Hub serves appears in a staged card or JSON | {'yes' if plan['stale_figure_errors'] else 'no'} |",
            f"| Card digest the Hub Space was built from | `{stats['card_digest']}` |",
            f"| Card digest of the staged `MEASUREMENT_CARD.json` | `{plan['repo_card_digest']}` |",
        ]
    for name, entry in plan["targets"].items():
        a = entry["actions"]
        lines += [
            "",
            f"## {name}: `{entry['repo_id']}`",
            "",
            f"- Add: {_files(a['add'])}",
            f"- Update: {_files(a['update'])}",
            f"- Delete (on the Hub, not staged): {_files(a['delete'])}",
            f"- Keep (Hub-managed): {_files(a['keep'])}",
            f"- Unchanged: {_files(a['unchanged'])}",
            "",
            "| Staged file | Bytes | SHA-256 | Action |",
            "|---|---:|---|---|",
        ]
        action_of = {p: k for k, paths in a.items() for p in paths}
        for path, meta in entry["staged"].items():
            lines.append(f"| `{path}` | {meta['size']} | `{meta['sha256']}` | {action_of[path]} |")
        if entry["check_errors"]:
            lines += ["", "Failing checks:", ""] + [f"- {e}" for e in entry["check_errors"]]
    if plan["stale_figure_errors"]:
        lines += ["", "## Stale figure", ""] + [f"- {e}" for e in plan["stale_figure_errors"]]
    lines += [
        "",
        "## Applying it",
        "",
        "    make hf-dataset hf-model space     # stage (the Space needs node)",
        "    make hf-plan                       # rebuild this file; read it",
        "    HF_TOKEN=... make hf-publish       # one commit per repository, then re-compare",
        "",
        "`make hf-publish` refuses if a correction check fails, if tracked files differ from the",
        "commit, or if a Hub repository moved since it was observed (each commit names the observed",
        "revision as its parent). It writes this file again with what the Hub serves afterwards.",
        "",
    ]
    return "\n".join(lines)


def write_plan(plan: dict[str, Any]) -> None:
    PLAN_PATH.write_text(json.dumps(plan, indent=1, sort_keys=True) + "\n")
    RENDERED_PATH.write_text(render(plan))


# --- upload --------------------------------------------------------------------------------


def upload(plan: dict[str, Any], trees: dict[str, Tree], api: Any, operations: Any) -> list[str]:
    """One commit per repository holding exactly the plan's add, update and delete actions.
    `operations` supplies the two operation constructors (`huggingface_hub`, or a test double)."""
    errors = plan_errors(plan)
    if errors:
        raise RuntimeError("refusing to upload; correction checks fail:\n  " + "\n  ".join(errors))
    if plan["tracked_files_differ_from_commit"]:
        raise RuntimeError("refusing to upload: tracked files differ from the commit the plan names")
    done = []
    for target in TARGETS:
        entry = plan["targets"][target.name]
        actions = entry["actions"]
        ops = [
            operations.CommitOperationAdd(path_in_repo=p, path_or_fileobj=str(trees[target.name][p]))
            for p in actions["add"] + actions["update"]
        ] + [operations.CommitOperationDelete(path_in_repo=p) for p in actions["delete"]]
        if not ops:
            continue
        api.create_commit(
            repo_id=target.repo_id,
            repo_type=target.repo_type,
            operations=ops,
            commit_message=f"republish from {plan['built_from_commit'][:12]} (docs/HF-PUBLISH-PLAN.md)",
            revision="main",
            parent_commit=entry["hub_revision"],
        )
        done.append(target.name)
    return done


# --- offline gate --------------------------------------------------------------------------


def check() -> list[str]:
    errors: list[str] = []
    if not PLAN_PATH.is_file() or not RENDERED_PATH.is_file():
        errors.append("docs/HF-PUBLISH-PLAN.{json,md} missing: run `make hf-plan`")
    elif RENDERED_PATH.read_text() != render(json.loads(PLAN_PATH.read_text())):
        errors.append("docs/HF-PUBLISH-PLAN.md is not the rendering of the .json (`--render`)")
    with tempfile.TemporaryDirectory() as tmp:
        trees = {"dataset": stage_dataset(Path(tmp) / "dataset"), "model": stage_model(Path(tmp) / "model")}
        errors += check_dataset(trees["dataset"])
        errors += check_model(trees["model"])
        if PLAN_PATH.is_file():
            staged = {name: {path: entry["sha256"] for path, entry in manifest(tree).items()} for name, tree in trees.items()}
            errors += snapshot_freshness.plan_errors(_ROOT, json.loads(PLAN_PATH.read_text()), staged)
    errors += check_space_data()
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--render", action="store_true", help="re-render the .md from the committed .json; no network")
    mode.add_argument("--check", action="store_true", help="offline gate: rendering and correction checks")
    mode.add_argument("--upload", action="store_true", help="apply the plan (needs HF_TOKEN), then re-compare")
    args = parser.parse_args(argv)

    if args.render:
        RENDERED_PATH.write_text(render(json.loads(PLAN_PATH.read_text())))
        return 0
    if args.check:
        errors = check()
        for error in errors:
            print(f"hf-publish: {error}", file=sys.stderr)
        print(f"hf-publish check: {'FAIL' if errors else 'ok'}")
        return 1 if errors else 0

    token = _credential()
    if args.upload and token is None:
        print("hf-publish: --upload needs HF_TOKEN; nothing was staged or uploaded", file=sys.stderr)
        return 2
    trees = stage_all(_ROOT / "hf")
    plan = build_plan(trees)
    if args.upload:
        import huggingface_hub

        done = upload(plan, trees, huggingface_hub.HfApi(token=token), huggingface_hub)
        plan = build_plan(trees)
        plan["uploaded"] = bool(done)
        plan["uploaded_targets"] = done
    write_plan(plan)
    errors = plan_errors(plan)
    for error in errors:
        print(f"hf-publish: {error}", file=sys.stderr)
    summary = {n: {k: len(v) for k, v in e["actions"].items()} for n, e in plan["targets"].items()}
    print(json.dumps({"plan": str(PLAN_PATH.relative_to(_ROOT)), "uploaded": plan["uploaded"], "actions": summary}, indent=1))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
