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
    python3 scripts/hf_publish.py --package DIR           # the plan, plus the exact bytes, in DIR
    python3 scripts/hf_publish.py --verify-package DIR    # offline: re-hash and re-check DIR
    python3 scripts/hf_publish.py --load-check            # needs `datasets`: load every config
    python3 scripts/hf_publish.py --rebuild-package DIR   # offline: the committed plan's bytes, rebuilt
    python3 scripts/hf_publish.py --dry-run-upload DIR    # offline: the commits DIR would send, sent nowhere
    python3 scripts/hf_publish.py --load-check --verify   # needs `datasets`: reload, compare, write nothing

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
Hub move. It does see this side move (D125): it re-stages the dataset and model trees (pure
Python, no network, no node) and fails unless every staged file has the bytes the committed
plan recorded, the tracked Space files (`space/README.md`, `space/public/`) likewise, and the
commit the plan names is an ancestor of HEAD (`scripts/snapshot_freshness.py`). It also checks
that the `.md` is the rendering of the `.json`, and runs the correction checks on the staged
trees and on `space/public/data/`, so a retracted figure cannot return to what would be
published. The Space's bundled script and stylesheet need node to build and are not re-staged.

D124 added what a dry run needs to be exact. The plan now holds the commit requests an upload
would issue (`commits`), one digest over every staged file (`package_digest`), the node and npm
that built the Space, and what the Hub's dataset viewer reports per config. `--package` writes
the staged bytes beside the plan so they can be inspected, re-hashed and uploaded as they are
(`--upload --from-package DIR`). The dataset checks also refuse a config the Hub could not
load, a `size_categories` the row counts contradict, and a release that omits a committed
result file the paper, the writeup or the README cites. `--load-check` loads every staged
config with `datasets` and writes `docs/HF-DATASET-LOAD.json`; `--check` holds that record to
the staged files it names.

D137 closed two things D125 left open. The Space's built files are compared with the plan's
hashes by `scripts/check_space_build.py`, which the CI job that builds the Space runs. And the
package no longer needs the network or the machine that planned it: `--rebuild-package DIR`
stages all three trees from this checkout, refuses unless every file has the bytes the
committed plan names, and writes those bytes beside that plan. It observes nothing, so the
plan it carries is the committed one, as old as that is. `--upload --from-package` accepts
such a package where the checkout still stages what it holds.

D145 separates what a plan observes from what it derives. `local_part` is the half that is a
function of the checkout (staged bytes, configs, check results, the digests); the rest is what
one run saw of the Hub, the clock and its environment. `--check` and `--rebuild-package` hold
the first half to a fresh staging, so a committed plan cannot carry a derived value this tree
does not produce. `render` and `plan_text` are functions of the plan's content and not of the
order a run built it in. `--dry-run-upload DIR` runs the upload path on a package offline with
`huggingface_hub`'s own operations and a recording stand-in for the API.

Without `--upload` nothing is written to the Hub: every request is an anonymous GET, and
`--render`, `--check`, `--verify-package`, `--rebuild-package`, `--dry-run-upload` and
`--load-check` make none.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import re
import shutil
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

import check_space_build  # noqa: E402
import export_hf_dataset  # noqa: E402
import export_hf_model  # noqa: E402
import no_network  # noqa: E402
import snapshot_freshness  # noqa: E402

PLAN_PATH = _ROOT / "docs" / "HF-PUBLISH-PLAN.json"
RENDERED_PATH = _ROOT / "docs" / "HF-PUBLISH-PLAN.md"
LOAD_PATH = _ROOT / "docs" / "HF-DATASET-LOAD.json"
HUB = "https://huggingface.co"
VIEWER = "https://datasets-server.huggingface.co"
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


# --- the dataset as the Hub would load it (D124) ---

# `datasets` dtype -> the JSON value kinds a column declared with it may hold.
_DTYPE_ACCEPTS = {"string": {"string"}, "int64": {"int"}, "float64": {"int", "float"}, "bool": {"bool"}}
# Files that cite result files by path; a cited, committed `data/<name>.json` must be shipped.
_CITING = ("README.md", "docs/WRITEUP.md", "paper/vernier.tex", "paper/generated/*.tex")
# A cited file that is published as a config rather than copied under `results/`.
_CONFIG_SOURCES = {"rung1_stored_labels.json": "data/stored_labels.jsonl"}
_CITED_DATA = re.compile(r"data/([\w.\-]+?\.json)\b")


def _leaves(value: Any, path: str) -> list[tuple[str, str | None]]:
    """(dotted path, JSON kind) for every scalar under `value`; None is the kind of a null."""
    if isinstance(value, dict):
        return [leaf for k, v in value.items() for leaf in _leaves(v, f"{path}.{k}")]
    if value is None:
        return [(path, None)]
    for kind, types in (("bool", bool), ("int", int), ("float", float), ("string", str), ("list", list)):
        if isinstance(value, types):
            return [(path, kind)]
    raise TypeError(f"{path}: {type(value).__name__} is not a JSON value")


def config_rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def config_schema_errors(
    name: str, rows: list[dict[str, Any]], declared: list[dict[str, Any]] | None
) -> list[str]:
    """Would the Hub load this config? Checked without `datasets`.

    The Hub infers a JSON-lines column's type from the first rows it reads. A column that is
    null there and filled further down is inferred as the null type and the later values
    cannot be cast to it, so the config fails to load. Every such column must be declared
    under `dataset_info` in the card, and a declaration must match the rows."""
    where = f"dataset config {name}"
    if not rows:
        return [f"{where}: no rows"]
    errors: list[str] = []
    columns = list(rows[0])
    if any(list(row) != columns for row in rows):
        errors.append(f"{where}: rows do not all carry the same columns in the same order")
    first: dict[str, str | None] = {}
    kinds: dict[str, set[str]] = {}
    for row in rows:
        for column in columns:
            for path, kind in _leaves(row.get(column), column):
                first.setdefault(path, kind)
                if kind is not None:
                    kinds.setdefault(path, set()).add(kind)
    for path, seen in sorted(kinds.items()):
        if len(seen) > 1 and seen != {"int", "float"}:
            errors.append(f"{where}: {path} mixes {sorted(seen)}")
    declared_dtype = {f["name"]: f.get("dtype") for f in declared or []}
    for path, seen in sorted(kinds.items()):
        if first[path] is None and path not in declared_dtype:
            errors.append(
                f"{where}: {path} is null in the first row and filled later; undeclared, the Hub"
                " infers the null type and the config does not load (declare it under dataset_info)"
            )
    if declared is not None:
        if list(declared_dtype) != columns:
            errors.append(f"{where}: dataset_info declares {list(declared_dtype)}, the rows carry {columns}")
        for column, dtype in declared_dtype.items():
            accepts = _DTYPE_ACCEPTS.get(str(dtype))
            if accepts is None:
                errors.append(f"{where}: {column} is declared {dtype!r}, which this check cannot verify")
            elif not kinds.get(column, set()) <= accepts:
                errors.append(f"{where}: {column} is declared {dtype} and holds {sorted(kinds[column])}")
    return errors


def staged_configs(tree: Tree, meta: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Per config in the card: its file, its row count and whether its columns are declared."""
    declared = {info["config_name"] for info in meta.get("dataset_info", [])}
    out: dict[str, dict[str, Any]] = {}
    for config in meta.get("configs", []):
        data_files = config["data_files"]
        rows = len(config_rows(tree[data_files])) if data_files in tree else None
        out[config["config_name"]] = {
            "data_files": data_files,
            "rows": rows,
            "declares_features": config["config_name"] in declared,
        }
    return out


def cited_result_errors(tree: Tree, root: Path = _ROOT) -> list[str]:
    """A committed `data/<name>.json` that the paper, the writeup or the README cites by path
    is shipped: under `results/`, or as the config built from it."""
    errors = []
    cited: dict[str, str] = {}
    for pattern in _CITING:
        for citing in sorted(root.glob(pattern)):
            for name in _CITED_DATA.findall(citing.read_text().replace("\\", "")):
                cited.setdefault(name, citing.relative_to(root).as_posix())
    for name, source in sorted(cited.items()):
        if not (root / "data" / name).is_file():
            continue  # not a file of this repository's data/ (e.g. the Space's data/frames.json)
        shipped_as = _CONFIG_SOURCES.get(name, f"results/{name}")
        if shipped_as not in tree:
            errors.append(f"dataset: {source} cites data/{name}, which the release omits")
    return errors


def check_dataset(tree: Tree, root: Path = _ROOT) -> list[str]:
    errors: list[str] = []
    readme = tree["README.md"].read_text()
    try:
        meta = front_matter(readme)
    except ValueError as error:
        return [f"dataset README.md: {error}"]
    declared = {info["config_name"]: info.get("features") for info in meta.get("dataset_info", [])}
    n_rows = 0
    for config in meta.get("configs", []):
        if config["data_files"] not in tree:
            errors.append(f"dataset README.md: config {config['config_name']} names a missing file")
            continue
        rows = config_rows(tree[config["data_files"]])
        n_rows += len(rows)
        errors += config_schema_errors(config["config_name"], rows, declared.get(config["config_name"]))
    for name in sorted(set(declared) - {c["config_name"] for c in meta.get("configs", [])}):
        errors.append(f"dataset README.md: dataset_info names {name}, which is not a config")
    if meta.get("size_categories") != [export_hf_dataset.size_category(n_rows)]:
        errors.append(
            f"dataset README.md: size_categories is {meta.get('size_categories')}, the configs hold {n_rows} rows"
        )
    errors += cited_result_errors(tree, root)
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


def observe_dataset_viewer(target: Target) -> dict[str, Any]:
    """What the Hub's dataset viewer reports: rows per config it converted, and what failed."""
    status, body = _get_json(f"{VIEWER}/size?dataset={target.repo_id}")
    if status != 200:
        return {"http_status": status}
    return {
        "http_status": status,
        "rows": {c["config"]: c["num_rows"] for c in sorted(body["size"]["configs"], key=lambda c: c["config"])},
        "failed": sorted(
            ({"kind": f["kind"], "config": f.get("config")} for f in body.get("failed", [])),
            key=lambda f: (str(f["config"]), f["kind"]),
        ),
        "partial": body.get("partial"),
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


def commit_requests(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """The commits an upload issues, in order: one per repository with something to change."""
    requests = []
    for target in TARGETS:
        entry = plan["targets"][target.name]
        actions = entry["actions"]
        if not (actions["add"] or actions["update"] or actions["delete"]):
            continue
        requests.append(
            {
                "target": target.name,
                "repo_id": target.repo_id,
                "repo_type": target.repo_type,
                "revision": "main",
                "parent_commit": entry["hub_revision"],
                "commit_message": f"republish from {plan['built_from_commit'][:12]} (docs/HF-PUBLISH-PLAN.md)",
                "add": actions["add"] + actions["update"],
                "delete": list(actions["delete"]),
            }
        )
    return requests


def checksum_lines(plan: dict[str, Any]) -> str:
    """`sha256sum` lines for every staged file, as `<target>/<hub path>`, sorted."""
    return "".join(
        f"{meta['sha256']}  {name}/{path}\n"
        for name in sorted(plan["targets"])
        for path, meta in sorted(plan["targets"][name]["staged"].items())
    )


def package_digest(plan: dict[str, Any]) -> str:
    return "sha256:" + hashlib.sha256(checksum_lines(plan).encode()).hexdigest()


def _tool_version(tool: str) -> str | None:
    try:
        return subprocess.run([tool, "--version"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def space_toolchain(root: Path = _ROOT) -> dict[str, Any]:
    """What is on PATH now and the lock the Space was installed from. The bundle's file name
    is a content hash that follows these; they are recorded, not enforced."""
    return {
        "node": _tool_version("node"),
        "npm": _tool_version("npm"),
        "package_lock_sha256": hashlib.sha256((root / "space" / "package-lock.json").read_bytes()).hexdigest(),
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
        if target.name == "dataset":
            entry["hub_viewer"] = observe_dataset_viewer(target)
            entry["staged_configs"] = staged_configs(
                trees["dataset"], front_matter(trees["dataset"]["README.md"].read_text())
            )
        if target.name == "space":
            entry["hub_stats"] = observe_space_stats(target, remote["revision"])
            served = entry["hub_stats"].get("manipulation_ece")
        targets[target.name] = entry
    checks["stale_figure"] = stale_figure_errors(served, trees)
    for name in ("dataset", "model", "space"):
        targets[name]["check_errors"] = checks[name]
    # The two probes' own output files aside (D125): `make availability` run before this one
    # would otherwise mark the plan as built from an uncommitted tree.
    dirty = bool(snapshot_freshness.uncommitted_changes(_ROOT))
    plan: dict[str, Any] = {
        "schema": 2,
        "observed_at": _now(),
        "built_from_commit": _git("rev-parse", "HEAD"),
        "tracked_files_differ_from_commit": dirty,
        "uploaded": False,
        "credential_present": _credential() is not None,
        "repo_card_digest": json.loads((_ROOT / "MEASUREMENT_CARD.json").read_text())["content_digest"],
        "stale_figure_errors": checks["stale_figure"],
        "space_build": space_toolchain(),
        "targets": targets,
    }
    plan["commits"] = commit_requests(plan)
    plan["package_digest"] = package_digest(plan)
    return plan


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def plan_text(plan: dict[str, Any]) -> str:
    """The one serialisation of a plan: sorted keys, one-space indent, a final newline."""
    return json.dumps(plan, indent=1, sort_keys=True) + "\n"


def canonical(plan: dict[str, Any]) -> dict[str, Any]:
    """The plan as its file reads back: every mapping in key order (D145)."""
    loaded: dict[str, Any] = json.loads(json.dumps(plan, sort_keys=True))
    return loaded


def local_part(plan: dict[str, Any]) -> dict[str, Any]:
    """The half of a plan that is a function of the checkout alone (D145).

    Everything else in a plan is an observation: of the Hub (`hub*`, `actions`, `commits`), of
    the clock, of the commit and of the environment the run had (`credential_present`, the node
    and npm on its path). Two runs on one tree may differ in those and in nothing here."""
    targets: dict[str, Any] = {}
    for name, entry in plan["targets"].items():
        targets[name] = {"staged": entry["staged"], "check_errors": entry["check_errors"]}
        if "staged_configs" in entry:
            targets[name]["staged_configs"] = entry["staged_configs"]
    return canonical(
        {
            "repo_card_digest": plan["repo_card_digest"],
            "package_lock_sha256": plan["space_build"]["package_lock_sha256"],
            "package_digest": plan.get("package_digest"),
            "targets": targets,
        }
    )


def local_plan(trees: dict[str, Tree], root: Path = _ROOT) -> dict[str, Any]:
    """`local_part` of the plan a run would write for `trees`, computed without a request.
    `trees` may omit the Space (no node): the result then has no `package_digest`."""
    checks = {"dataset": check_dataset, "model": check_model, "space": check_space}
    targets: dict[str, Any] = {}
    for target in TARGETS:
        if target.name not in trees:
            continue
        tree = trees[target.name]
        targets[target.name] = {"staged": manifest(tree), "check_errors": checks[target.name](tree, root)}
        if target.name == "dataset":
            targets["dataset"]["staged_configs"] = staged_configs(tree, front_matter(tree["README.md"].read_text()))
    whole = all(target.name in targets for target in TARGETS)
    return canonical(
        {
            "repo_card_digest": json.loads((root / "MEASUREMENT_CARD.json").read_text())["content_digest"],
            "package_lock_sha256": space_toolchain(root)["package_lock_sha256"],
            "package_digest": package_digest({"targets": targets}) if whole else None,
            "targets": targets,
        }
    )


def local_part_errors(plan: dict[str, Any], now: dict[str, Any]) -> list[str]:
    """Where the derived half of `plan` is not what this checkout derives (`now`, from
    `local_plan`). Only the targets `now` staged are compared; file bytes are reported per
    file by `snapshot_freshness.plan_errors` and `rebuild_errors`, so `staged` is not repeated."""
    then = local_part(plan)
    errors = []
    for key in ("repo_card_digest", "package_lock_sha256"):
        if then[key] != now[key]:
            errors.append(f"plan `{key}` is {then[key]}; this checkout gives {now[key]}")
    if now["package_digest"] is not None and then["package_digest"] != now["package_digest"]:
        errors.append(f"plan `package_digest` is {then['package_digest']}; this checkout gives {now['package_digest']}")
    for name, entry in now["targets"].items():
        for key in sorted(set(entry) - {"staged"}):
            if then["targets"][name].get(key) != entry[key]:
                errors.append(f"plan `targets.{name}.{key}` is not what this checkout derives")
    return errors


def observed_changes(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """Dotted paths where two plans differ, one level into each target, `observed_at` aside.
    Empty means a retake saw the same tree and the same Hub and moved only the date."""
    a, b = canonical(before), canonical(after)
    paths = []
    for key in sorted(set(a) | set(b)):
        if key == "observed_at" or a.get(key) == b.get(key):
            continue
        if key == "targets":
            for name in sorted(set(a[key]) | set(b[key])):
                one, two = a[key].get(name, {}), b[key].get(name, {})
                paths += [f"targets.{name}.{k}" for k in sorted(set(one) | set(two)) if one.get(k) != two.get(k)]
        else:
            paths.append(key)
    return paths


def plan_errors(plan: dict[str, Any]) -> list[str]:
    errors = list(plan["stale_figure_errors"])
    for entry in plan["targets"].values():
        errors += entry["check_errors"]
    return errors


def _files(paths: list[str]) -> str:
    return ", ".join(f"`{p}`" for p in paths) if paths else "none"


def render(plan: dict[str, Any]) -> str:
    """The page for a plan. A function of the plan's content: the mappings are put in key
    order first, so a plan in memory and the same plan read back from its file render alike
    (D145; the sort below and `write_plan`'s re-read were the two earlier repairs, D134)."""
    plan = canonical(plan)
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
    dataset = plan["targets"]["dataset"]
    if "staged_configs" in dataset:
        viewer = dataset.get("hub_viewer", {})
        failed = viewer.get("failed", [])
        lines += [
            "",
            "## The dataset as the Hub loads it (D124)",
            "",
            "The Hub's dataset viewer (`datasets-server.huggingface.co/size`) reported, for the revision above:"
            if viewer.get("http_status") == 200
            else f"The Hub's dataset viewer did not answer (HTTP {viewer.get('http_status')}).",
            "",
            "| Config | Rows the viewer converted | Rows staged | Staged card declares its columns |",
            "|---|---:|---:|---|",
        ]
        # Sorted, as the .json is written: a run holds this dict in staging order, and its .md
        # then differed from what `--render` and the gate make of the committed .json (D136).
        for config, staged in sorted(dataset["staged_configs"].items()):
            served = viewer.get("rows", {}).get(config)
            lines.append(
                f"| `{config}` | {'failed' if any(f['config'] == config for f in failed) else served if served is not None else 'not reported'}"
                f" | {staged['rows']} | {'yes' if staged['declares_features'] else 'no'} |"
            )
        if failed:
            lines += ["", "Viewer failures: " + ", ".join(f"`{f['kind']}` on `{f['config']}`" for f in failed) + "."]
    if "commits" in plan:
        build = plan["space_build"]
        lines += [
            "",
            "## The commits a publish would create (dry run, D124)",
            "",
            "Nothing below was sent. These are the requests `make hf-publish` issues, in this order.",
            "",
        ]
        if not plan["commits"]:
            lines.append("None: every staged file is already what the Hub serves.")
        for commit in plan["commits"]:
            lines += [
                f"- **{commit['target']}** `{commit['repo_id']}` (`repo_type={commit['repo_type']}`),"
                f" branch `{commit['revision']}`, parent `{commit['parent_commit']}`,"
                f" message \"{commit['commit_message']}\":"
                f" {len(commit['add'])} file(s) written, {len(commit['delete'])} deleted.",
            ]
        lines += [
            "",
            f"- Package digest (SHA-256 over the `sha256sum` lines of every staged file): `{plan['package_digest']}`",
            f"- Space built with node `{build['node']}`, npm `{build['npm']}`,"
            f" `space/package-lock.json` `{build['package_lock_sha256']}`",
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
        "commit, if a staged file changed after it was hashed, or if a Hub repository moved since it",
        "was observed (each commit names the observed revision as its parent). It writes this file",
        "again with what the Hub serves afterwards and fails if anything is still left to change.",
        "",
        "To hold the exact bytes first: `make hf-package` writes them with this plan to `hf/package/`,",
        "`make hf-package-verify` re-hashes and re-checks that directory offline, and",
        "`HF_TOKEN=... python3 scripts/hf_publish.py --upload --from-package hf/package` uploads",
        "those bytes and no others.",
        "",
        "From a clone with no network: `make space hf-package-offline` stages the three trees,",
        "refuses unless every file has the SHA-256 this file lists, and writes the same package",
        "with this plan unchanged (D137). It observes nothing: what the Hub serves is as dated above.",
        "",
        "In one command, with no credential and nothing sent (D145): `make hf-ready` builds the",
        "Space, holds it to the hashes above, rebuilds and verifies `hf/package/`, and runs the upload",
        "path on it against a recording stand-in for the Hub. `HF_TOKEN=... make hf-publish-package`",
        "does the same and then uploads that package.",
        "",
    ]
    return "\n".join(lines)


def write_plan(plan: dict[str, Any]) -> None:
    PLAN_PATH.write_text(plan_text(plan))
    # Render what was written, not what is in memory: the file sorts its keys, and the viewer
    # table follows key order, so the in-memory rendering is one `--check` refuses (D138).
    RENDERED_PATH.write_text(render(json.loads(PLAN_PATH.read_text())))


# --- upload --------------------------------------------------------------------------------


def upload(plan: dict[str, Any], trees: dict[str, Tree], api: Any, operations: Any) -> list[str]:
    """One commit per repository holding exactly the plan's add, update and delete actions.
    `operations` supplies the two operation constructors (`huggingface_hub`, or a test double)."""
    errors = plan_errors(plan)
    if errors:
        raise RuntimeError("refusing to upload; correction checks fail:\n  " + "\n  ".join(errors))
    if plan["tracked_files_differ_from_commit"]:
        raise RuntimeError("refusing to upload: tracked files differ from the commit the plan names")
    requests = commit_requests(plan)
    # Every byte about to be sent is the byte the plan hashed, checked before the first commit
    # so a file that changed in between cannot leave one repository published and another not.
    for request in requests:
        staged = plan["targets"][request["target"]]["staged"]
        for path in request["add"]:
            local = trees[request["target"]].get(path)
            if local is None or not local.is_file():
                raise RuntimeError(f"refusing to upload: {request['target']} {path} is not staged on disk")
            if hashlib.sha256(local.read_bytes()).hexdigest() != staged[path]["sha256"]:
                raise RuntimeError(f"refusing to upload: {request['target']} {path} changed after the plan hashed it")
    done = []
    for request in requests:
        tree = trees[request["target"]]
        ops = [
            operations.CommitOperationAdd(path_in_repo=p, path_or_fileobj=str(tree[p])) for p in request["add"]
        ] + [operations.CommitOperationDelete(path_in_repo=p) for p in request["delete"]]
        api.create_commit(
            repo_id=request["repo_id"],
            repo_type=request["repo_type"],
            operations=ops,
            commit_message=request["commit_message"],
            revision=request["revision"],
            parent_commit=request["parent_commit"],
        )
        done.append(request["target"])
    return done


def _commits_sent(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """A plan's commits without their message, which names the commit the plan was built from."""
    return [{k: v for k, v in commit.items() if k != "commit_message"} for commit in plan.get("commits", [])]


def hub_continuity_errors(reference: dict[str, Any], fresh: dict[str, Any], what: str) -> list[str]:
    """Is the upload about to send what `reference` lists, to the Hub `reference` observed?

    An upload observes the Hub again and plans against what it then sees. Until D208 nothing
    compared that with the plan the owner had read: a head that moved after the plan was taken
    was planned around, and commits nobody had seen listed were sent, on top of a state the
    rollback snapshot does not hold. `reference` is the plan that was read (the package's, or
    the committed one); `fresh` is the plan just built. Any difference in a head, in a Hub
    listing, in the staged bytes or in the commits is an error, and the upload stops before
    its first request."""
    errors = []
    for name, entry in sorted(reference["targets"].items()):
        now = fresh["targets"].get(name, {})
        if now.get("hub_revision") != entry["hub_revision"]:
            errors.append(
                f"{name}: the Hub's head is {str(now.get('hub_revision'))[:12]}; {what} observed"
                f" {entry['hub_revision'][:12]}"
            )
        elif now.get("hub") != entry["hub"]:
            errors.append(f"{name}: the Hub lists other files at {entry['hub_revision'][:12]} than {what} recorded")
    if fresh.get("package_digest") != reference.get("package_digest"):
        errors.append(f"the staged bytes hash to {fresh.get('package_digest')}; {what} names {reference.get('package_digest')}")
    if not errors and _commits_sent(fresh) != _commits_sent(reference):
        errors.append(f"the commits this upload would send are not the ones {what} lists")
    return errors


def left_to_change(plan: dict[str, Any]) -> dict[str, int]:
    """Per repository, how many files a publish would still add, update or delete."""
    return {
        name: sum(len(entry["actions"][k]) for k in ("add", "update", "delete"))
        for name, entry in plan["targets"].items()
    }


# --- the upload path, run to the last step before a request (D145) --------------------------


class _RecordingApi:
    """Stands where `huggingface_hub.HfApi` stands in `upload` and sends nothing."""

    def __init__(self) -> None:
        self.commits: list[dict[str, Any]] = []

    def create_commit(self, **kwargs: Any) -> None:
        self.commits.append(kwargs)


class _PlainOperations:
    """Used when `huggingface_hub` is not installed: the same two constructors, hashing here."""

    @dataclass(frozen=True)
    class CommitOperationAdd:
        path_in_repo: str
        path_or_fileobj: str

    @dataclass(frozen=True)
    class CommitOperationDelete:
        path_in_repo: str


def _operation_record(op: Any) -> dict[str, Any]:
    if not hasattr(op, "path_or_fileobj"):
        return {"op": "delete", "path": op.path_in_repo}
    info = getattr(op, "upload_info", None)
    if info is not None:  # the library hashed the file when the operation was made
        return {"op": "add", "path": op.path_in_repo, "size": int(info.size), "sha256": info.sha256.hex()}
    data = Path(op.path_or_fileobj).read_bytes()
    return {"op": "add", "path": op.path_in_repo, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def dry_run_upload(package: Path, work: Path) -> tuple[dict[str, Any], list[str]]:
    """Offline. What `--upload --from-package` would send for this package, sent nowhere.

    The package is verified and held to this checkout exactly as an upload holds it, then
    `upload` itself runs on the package's own plan and bytes with a recording stand-in for the
    API. The operations are `huggingface_hub`'s where it is installed, so the size and SHA-256
    recorded for each file are the ones the library computed. A real upload differs in one
    respect this cannot cover: it observes the Hub again first and names the revision it then
    sees as each commit's parent; here the parent is the revision the package's plan saw.

    `requests_made` is counted, not asserted (D196): the whole path runs where every name
    lookup and socket connect is refused and recorded (`scripts/no_network.py`), and a path
    that reached for the network is an error here."""
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    with no_network.refused() as attempts:
        record, errors = _dry_run_upload(package, work)
    record["requests_made"] = attempts.count
    if attempts.count:
        errors = [*errors, *(f"the dry run reached for the network: {seen}" for seen in attempts.seen)]
    return record, errors


def _dry_run_upload(package: Path, work: Path) -> tuple[dict[str, Any], list[str]]:
    record: dict[str, Any] = {"schema": 1, "package": str(package), "requests_made": 0, "commits": []}
    errors = verify_package(package)
    if errors:
        return record, errors
    plan = json.loads((package / _PACKAGE_PLAN).read_text())
    record |= {
        "package_digest": plan["package_digest"],
        "plan_built_from_commit": plan["built_from_commit"],
        "plan_observed_at": plan["observed_at"],
    }
    errors = package_commit_errors(plan, work)
    if errors:
        return record, errors
    try:
        library: Any = importlib.import_module("huggingface_hub")
        record["operations_from"] = f"huggingface_hub {library.__version__}"
    except ImportError:
        library = _PlainOperations
        record["operations_from"] = "scripts/hf_publish.py (huggingface_hub is not installed)"
    trees = package_trees(package)
    api = _RecordingApi()
    try:
        record["targets_committed"] = upload(plan, trees, api, library)
    except RuntimeError as error:
        return record, [str(error)]
    for commit in api.commits:
        staged = plan["targets"][commit["repo_type"]]["staged"]
        operations = [_operation_record(op) for op in commit["operations"]]
        for op in operations:
            if op["op"] == "add" and (op["sha256"], op["size"]) != (staged[op["path"]]["sha256"], staged[op["path"]]["size"]):
                errors.append(f"{commit['repo_type']} {op['path']}: the operation's size or SHA-256 is not the plan's")
        record["commits"].append(
            {
                "repo_id": commit["repo_id"],
                "repo_type": commit["repo_type"],
                "revision": commit["revision"],
                "parent_commit": commit["parent_commit"],
                "commit_message": commit["commit_message"],
                "files_written": sum(op["op"] == "add" for op in operations),
                "files_deleted": sum(op["op"] == "delete" for op in operations),
                "operations": operations,
            }
        )
    expected = [
        {k: r[k] for k in ("repo_id", "repo_type", "revision", "parent_commit", "commit_message")} | {"add": sorted(r["add"]), "delete": sorted(r["delete"])}
        for r in plan["commits"]
    ]
    issued = [
        {k: c[k] for k in ("repo_id", "repo_type", "revision", "parent_commit", "commit_message")}
        | {
            "add": sorted(op["path"] for op in c["operations"] if op["op"] == "add"),
            "delete": sorted(op["path"] for op in c["operations"] if op["op"] == "delete"),
        }
        for c in record["commits"]
    ]
    if issued != expected:
        errors.append("the commits the upload path issued are not the ones the plan lists")
    return record, errors


# --- the package: the plan and the bytes it names, in one directory (D124) ------------------

_PACKAGE_PLAN = "HF-PUBLISH-PLAN.json"
_PACKAGE_RENDERED = "HF-PUBLISH-PLAN.md"
_PACKAGE_SUMS = "SHA256SUMS"


def write_package(plan: dict[str, Any], trees: dict[str, Tree], out: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    for name, tree in trees.items():
        for hub_path, local in tree.items():
            dest = out / name / hub_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(local, dest)
    (out / _PACKAGE_PLAN).write_text(plan_text(plan))
    (out / _PACKAGE_RENDERED).write_text(render(plan))
    (out / _PACKAGE_SUMS).write_text(checksum_lines(plan))


def rebuild_errors(plan: dict[str, Any], trees: dict[str, Tree]) -> list[str]:
    """Offline (D137). Every file staged from this checkout, the built Space included, has the
    bytes `plan` names, and nothing is staged that it does not name."""
    errors: list[str] = []
    for target in TARGETS:
        now = {path: entry["sha256"] for path, entry in manifest(trees[target.name]).items()}
        errors += check_space_build.staged_differences(target.name, plan["targets"][target.name]["staged"], now)
    return errors


def rebuild_package(out: Path, work: Path) -> tuple[dict[str, Any] | None, list[str]]:
    """Write the committed plan and the bytes it names to `out`, from this checkout alone.

    No request is made, so nothing about the Hub is refreshed: the plan in the package is
    `docs/HF-PUBLISH-PLAN.json` as committed. Nothing is written unless every staged file has
    the bytes that plan names; the package is then held to `verify_package` like any other."""
    if not PLAN_PATH.is_file():
        return None, ["docs/HF-PUBLISH-PLAN.json missing: run `make hf-plan`"]
    plan = json.loads(PLAN_PATH.read_text())
    try:
        trees = stage_all(work)
    except FileNotFoundError as error:
        return plan, [str(error)]
    errors = rebuild_errors(plan, trees) or local_part_errors(plan, local_plan(trees))
    if errors:
        return plan, errors
    write_package(plan, trees, out)
    return plan, verify_package(out)


def package_commit_errors(packaged: dict[str, Any], work: Path) -> list[str]:
    """Is a package's content what this checkout would publish? (D124, D137)

    A package built at HEAD is. So is one that carries the committed plan while this checkout
    still stages, the built Space included, exactly the bytes that plan names: that is what
    `--rebuild-package` writes, and the commit the plan names is by then behind HEAD."""
    if packaged["built_from_commit"] == _git("rev-parse", "HEAD"):
        return []
    if not PLAN_PATH.is_file() or packaged != json.loads(PLAN_PATH.read_text()):
        return [
            "package: built from another commit than this checkout's,"
            " and its plan is not the committed docs/HF-PUBLISH-PLAN.json"
        ]
    errors = snapshot_freshness.commit_errors(
        _ROOT, snapshot_freshness.PLAN, packaged["built_from_commit"], snapshot_freshness.REFRESH_PLAN
    )
    try:
        errors += rebuild_errors(packaged, stage_all(work))
    except FileNotFoundError as error:
        errors.append(str(error))
    return [f"package: {error}" for error in errors]


def package_trees(package: Path) -> dict[str, Tree]:
    return {target.name: _walk(package / target.name) if (package / target.name).is_dir() else {} for target in TARGETS}


def verify_package(package: Path, root: Path = _ROOT) -> list[str]:
    """Offline. The directory holds exactly the files its plan names, with the plan's hashes;
    the plan's own digest, commits and checks are consistent; and the correction checks pass
    on the packaged bytes against this checkout."""
    if not (package / _PACKAGE_PLAN).is_file():
        return [f"{package}: no {_PACKAGE_PLAN}"]
    plan = json.loads((package / _PACKAGE_PLAN).read_text())
    errors = list(plan_errors(plan))
    if plan.get("package_digest") != package_digest(plan):
        errors.append("package: the plan's package_digest is not the digest of its staged files")
    if plan.get("commits") != commit_requests(plan):
        errors.append("package: the plan's commits are not the ones its actions imply")
    sums = package / _PACKAGE_SUMS
    if not sums.is_file() or sums.read_text() != checksum_lines(plan):
        errors.append("package: SHA256SUMS is not the plan's staged files")
    # D145: everything in the directory is accounted for, the page included.
    if (package / _PACKAGE_PLAN).read_text() != plan_text(plan):
        errors.append(f"package: {_PACKAGE_PLAN} is not written as this script writes a plan")
    page = package / _PACKAGE_RENDERED
    if not page.is_file() or page.read_text() != render(plan):
        errors.append(f"package: {_PACKAGE_RENDERED} is not the rendering of the plan beside it")
    expected = {_PACKAGE_PLAN, _PACKAGE_RENDERED, _PACKAGE_SUMS} | {target.name for target in TARGETS}
    for stray in sorted(p.name for p in package.iterdir() if p.name not in expected):
        errors.append(f"package: `{stray}` is in the directory and the plan does not account for it")
    trees = package_trees(package)
    for name, tree in trees.items():
        if manifest(tree) != plan["targets"][name]["staged"]:
            errors.append(f"package: {name}/ does not hold exactly the bytes the plan staged")
    if errors:
        return errors
    errors += check_dataset(trees["dataset"], root)
    errors += check_model(trees["model"], root)
    errors += check_space(trees["space"], root)
    return errors


# --- loading the staged dataset with `datasets` (D124) --------------------------------------


def _front_matter_sha256(readme: str) -> str:
    match = _FRONT_MATTER.match(readme)
    return hashlib.sha256((match.group(0) if match else "").encode()).hexdigest()


def without_dataset_info(readme: str) -> str:
    """The card with the `dataset_info` block cut out of its front matter (it is the last key)."""
    match = _FRONT_MATTER.match(readme)
    if not match or "\ndataset_info:\n" not in match.group(0):
        raise ValueError("no dataset_info block in the front matter")
    head = match.group(0)
    return head[: head.index("\ndataset_info:\n") + 1] + "---\n" + readme[match.end() :]


def load_inputs(tree: Tree) -> dict[str, Any]:
    """What a load depends on: the card's front matter and each config's file."""
    meta = front_matter(tree["README.md"].read_text())
    return {
        "front_matter_sha256": _front_matter_sha256(tree["README.md"].read_text()),
        "data_files": {
            c["data_files"]: hashlib.sha256(tree[c["data_files"]].read_bytes()).hexdigest()
            for c in meta.get("configs", [])
        },
    }


_LOAD_ENVIRONMENT = ("datasets_version", "pyarrow_version", "python_version")


def load_record_differences(committed: dict[str, Any], fresh: dict[str, Any]) -> list[str]:
    """Where a fresh load is not the committed record. The three version keys are reported by
    the caller and not compared: the question is whether another environment loads the same
    rows into the same columns."""
    errors = []
    for key in sorted((set(committed) | set(fresh)) - set(_LOAD_ENVIRONMENT) - {"configs"}):
        if committed.get(key) != fresh.get(key):
            errors.append(f"`{key}` differs from docs/HF-DATASET-LOAD.json")
    then, now = committed.get("configs", {}), fresh.get("configs", {})
    for name in sorted(set(then) | set(now)):
        one, two = then.get(name, {}), now.get(name, {})
        for key in sorted(set(one) | set(two)):
            if one.get(key) != two.get(key):
                errors.append(f"config `{name}`: `{key}` differs from docs/HF-DATASET-LOAD.json")
    return errors


def load_check(work: Path, package: Path | None = None) -> dict[str, Any]:
    """Load every config of the staged dataset the way a reader would, from a directory laid
    out as the Hub repository. Needs `datasets`, which is not one of this project's extras.
    With `package`, the files loaded are that package's `dataset/` and not a fresh staging."""
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("HF_DATASETS_OFFLINE", "1")
    # Imported by name: `datasets` is not installed where `make typecheck` runs.
    datasets: Any = importlib.import_module("datasets")
    pyarrow: Any = importlib.import_module("pyarrow")

    if package is None:
        tree = stage_dataset(work / "dataset")
    else:
        shutil.copytree(package / "dataset", work / "dataset")
        tree = _walk(work / "dataset")
    staged_by_config = staged_configs(tree, front_matter(tree["README.md"].read_text()))

    def load(directory: Path, name: str, cache: str) -> dict[str, Any]:
        staged = staged_by_config[name]
        try:
            loaded = datasets.load_dataset(str(directory), name, split="train", cache_dir=str(work / cache))
        except Exception as error:  # noqa: BLE001 - a failed load is the finding, recorded as one
            return {"loaded": False, "rows_staged": staged["rows"], "error": type(error).__name__}
        return {
            "loaded": loaded.num_rows == staged["rows"],
            "rows_staged": staged["rows"],
            "rows_loaded": loaded.num_rows,
            "features": {column: str(feature) for column, feature in loaded.features.items()},
        }

    configs = {name: load(work / "dataset", name, "cache") for name in staged_by_config}
    # Control: the same files with the card's `dataset_info` removed, for each config that
    # declares its columns. A control that loads means the declaration is not what makes it load.
    shutil.copytree(work / "dataset", work / "control")
    (work / "control" / "README.md").write_text(without_dataset_info(tree["README.md"].read_text()))
    control = {
        name: {k: v for k, v in load(work / "control", name, "control-cache").items() if k != "features"}
        for name, staged in staged_by_config.items()
        if staged["declares_features"]
    }
    return {
        "schema": 1,
        "datasets_version": datasets.__version__,
        "pyarrow_version": pyarrow.__version__,
        "python_version": ".".join(str(v) for v in sys.version_info[:3]),
        "inputs": load_inputs(tree),
        "all_loaded": all(c["loaded"] for c in configs.values()),
        "configs": configs,
        "control_without_declared_features": control,
    }


def load_record_errors(tree: Tree) -> list[str]:
    """The committed load record says every config loaded, and is about these staged files."""
    if not LOAD_PATH.is_file():
        return ["docs/HF-DATASET-LOAD.json missing: run `make hf-load-check` (needs `datasets`)"]
    record = json.loads(LOAD_PATH.read_text())
    errors = []
    if not record["all_loaded"] or not all(c["loaded"] for c in record["configs"].values()):
        errors.append("docs/HF-DATASET-LOAD.json: a config did not load")
    if record["inputs"] != load_inputs(tree):
        errors.append(
            "docs/HF-DATASET-LOAD.json: taken on another card front matter or other config files"
            " (run `make hf-load-check`)"
        )
    return errors


# --- offline gate --------------------------------------------------------------------------


def check() -> list[str]:
    errors: list[str] = []
    if not PLAN_PATH.is_file() or not RENDERED_PATH.is_file():
        errors.append("docs/HF-PUBLISH-PLAN.{json,md} missing: run `make hf-plan`")
    else:
        plan = json.loads(PLAN_PATH.read_text())
        if RENDERED_PATH.read_text() != render(plan):
            errors.append("docs/HF-PUBLISH-PLAN.md is not the rendering of the .json (`--render`)")
        if plan.get("commits") != commit_requests(plan):
            errors.append("docs/HF-PUBLISH-PLAN.json: commits are not the ones its actions imply")
        if plan.get("package_digest") != package_digest(plan):
            errors.append("docs/HF-PUBLISH-PLAN.json: package_digest is not the digest of its staged files")
    with tempfile.TemporaryDirectory() as tmp:
        dataset = stage_dataset(Path(tmp) / "dataset")
        trees = {"dataset": dataset, "model": stage_model(Path(tmp) / "model")}
        errors += check_dataset(dataset)
        errors += load_record_errors(dataset)
        errors += check_model(trees["model"])
        if PLAN_PATH.is_file():
            staged = {name: {path: entry["sha256"] for path, entry in manifest(tree).items()} for name, tree in trees.items()}
            committed = json.loads(PLAN_PATH.read_text())
            errors += snapshot_freshness.plan_errors(_ROOT, committed, staged)
            # D145: not only the bytes. What the plan derived from them (the configs, the check
            # results, the card digest, the lock digest) is what this tree derives now.
            errors += [f"docs/HF-PUBLISH-PLAN.json: {e}" for e in local_part_errors(committed, local_plan(trees))]
            if PLAN_PATH.read_text() != plan_text(committed):
                errors.append("docs/HF-PUBLISH-PLAN.json is not written as this script writes a plan")
    errors += check_space_data()
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--render", action="store_true", help="re-render the .md from the committed .json; no network")
    mode.add_argument("--check", action="store_true", help="offline gate: rendering and correction checks")
    mode.add_argument("--upload", action="store_true", help="apply the plan (needs HF_TOKEN), then re-compare")
    mode.add_argument("--package", type=Path, metavar="DIR", help="write the plan and the staged bytes to DIR")
    mode.add_argument("--verify-package", type=Path, metavar="DIR", help="offline: re-hash and re-check DIR")
    mode.add_argument("--load-check", action="store_true", help="load every staged config with `datasets`")
    mode.add_argument(
        "--rebuild-package",
        type=Path,
        metavar="DIR",
        help="offline: stage from this checkout, require the committed plan's bytes, write them with that plan to DIR",
    )
    mode.add_argument(
        "--dry-run-upload",
        type=Path,
        metavar="DIR",
        help="offline, no credential: run the upload path on DIR with a recording API; nothing is sent",
    )
    parser.add_argument("--from-package", type=Path, metavar="DIR", help="with --upload or --load-check: use DIR's bytes")
    parser.add_argument("--verify", action="store_true", help="with --load-check: compare with the committed record, write nothing")
    parser.add_argument("--report", type=Path, metavar="FILE", help="with --dry-run-upload or --load-check --verify: also write the result")
    args = parser.parse_args(argv)
    if args.from_package and not (args.upload or args.load_check):
        parser.error("--from-package is only meaningful with --upload or --load-check")
    if args.verify and not args.load_check:
        parser.error("--verify is only meaningful with --load-check")
    if args.report and not (args.dry_run_upload or (args.load_check and args.verify)):
        parser.error("--report is only meaningful with --dry-run-upload or --load-check --verify")

    if args.render:
        RENDERED_PATH.write_text(render(json.loads(PLAN_PATH.read_text())))
        return 0
    if args.check:
        errors = check()
        for error in errors:
            print(f"hf-publish: {error}", file=sys.stderr)
        print(f"hf-publish check: {'FAIL' if errors else 'ok'}")
        return 1 if errors else 0
    if args.verify_package:
        errors = verify_package(args.verify_package)
        for error in errors:
            print(f"hf-publish: {error}", file=sys.stderr)
        print(f"hf-publish package {args.verify_package}: {'FAIL' if errors else 'ok'}")
        return 1 if errors else 0
    if args.rebuild_package:
        committed, errors = rebuild_package(args.rebuild_package, _ROOT / "hf")
        for error in errors:
            print(f"hf-publish: {error}", file=sys.stderr)
        if errors:
            print("hf-publish: this checkout does not rebuild the committed plan's bytes", file=sys.stderr)
            return 1
        assert committed is not None
        report = {
            "package": str(args.rebuild_package),
            "package_digest": committed["package_digest"],
            "plan_built_from_commit": committed["built_from_commit"],
            "plan_observed_at": committed["observed_at"],
            "files": sum(len(entry["staged"]) for entry in committed["targets"].values()),
        }
        print(json.dumps(report, indent=1))
        return 0
    if args.dry_run_upload:
        with tempfile.TemporaryDirectory() as tmp:
            dry, errors = dry_run_upload(args.dry_run_upload, Path(tmp))
        dry = {"observed_at": _now(), "errors": errors, "credential_present": _credential() is not None, **dry}
        for error in errors:
            print(f"hf-publish: {error}", file=sys.stderr)
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(dry, indent=1, sort_keys=True) + "\n")
        for commit in dry["commits"]:
            print(
                f"hf-publish dry run: {commit['repo_type']} {commit['repo_id']} parent {commit['parent_commit'][:12]}:"
                f" {commit['files_written']} written, {commit['files_deleted']} deleted (not sent)"
            )
        print(f"hf-publish dry run {args.dry_run_upload}: {'FAIL' if errors else 'ok'}; requests made: {dry['requests_made']}")
        return 1 if errors else 0
    if args.load_check:
        with tempfile.TemporaryDirectory() as tmp:
            record = load_check(Path(tmp), args.from_package)
        if args.verify:
            if not LOAD_PATH.is_file():
                print("hf-publish: docs/HF-DATASET-LOAD.json missing", file=sys.stderr)
                return 1
            committed_record = json.loads(LOAD_PATH.read_text())
            errors = load_record_differences(committed_record, record)
            if not record["all_loaded"]:
                errors.append("a config did not load here")
            for error in errors:
                print(f"hf-publish: {error}", file=sys.stderr)
            environment = {
                key: {"here": record[key], "committed_record": committed_record.get(key)} for key in _LOAD_ENVIRONMENT
            }
            if args.report:
                result = {
                    "schema": 1,
                    "observed_at": _now(),
                    "loaded_from": "package" if args.from_package else "fresh staging",
                    "environment": environment,
                    "inputs": record["inputs"],
                    "rows_loaded": {name: c.get("rows_loaded") for name, c in record["configs"].items()},
                    "same_as_committed_record": not errors,
                    "errors": errors,
                }
                args.report.parent.mkdir(parents=True, exist_ok=True)
                args.report.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n")
            print(json.dumps(environment))
            print(f"hf-publish load check against the committed record: {'FAIL' if errors else 'ok'}")
            return 1 if errors else 0
        LOAD_PATH.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
        print(json.dumps({c: v["loaded"] for c, v in record["configs"].items()}))
        return 0 if record["all_loaded"] else 1

    token = _credential()
    if args.upload and token is None:
        print("hf-publish: --upload needs HF_TOKEN; nothing was staged or uploaded", file=sys.stderr)
        return 2
    if args.from_package:
        errors = verify_package(args.from_package)
        packaged = json.loads((args.from_package / _PACKAGE_PLAN).read_text()) if not errors else {}
        if not errors:
            errors += package_commit_errors(packaged, _ROOT / "hf")
        if errors:
            for error in errors:
                print(f"hf-publish: {error}", file=sys.stderr)
            print("hf-publish: the package does not verify; nothing was uploaded", file=sys.stderr)
            return 1
        trees = package_trees(args.from_package)
    else:
        trees = stage_all(_ROOT / "hf")
    previous = json.loads(PLAN_PATH.read_text()) if PLAN_PATH.is_file() else None
    plan = build_plan(trees)
    left: dict[str, int] = {}
    if args.upload:
        # D208: send what the plan that was read lists, to the Hub it observed, or nothing.
        reference, what = (packaged, "the package's plan") if args.from_package else (previous, "the committed plan")
        moved = hub_continuity_errors(reference, plan, what) if reference is not None else []
        if moved:
            for error in moved:
                print(f"hf-publish: {error}", file=sys.stderr)
            print(
                "hf-publish: refusing to upload: this is not the upload the plan describes; nothing was sent and the"
                " plan was not rewritten. Retake it (`make hf-plan`), commit it, read it, and start the runbook again"
                " (docs/HF-PUBLISH-RUNBOOK.md)",
                file=sys.stderr,
            )
            return 1
        import huggingface_hub

        done = upload(plan, trees, huggingface_hub.HfApi(token=token), huggingface_hub)
        plan = build_plan(trees)
        plan["uploaded"] = bool(done)
        plan["uploaded_targets"] = done
        left = {name: n for name, n in left_to_change(plan).items() if n}
    write_plan(plan)
    if args.package:
        write_package(plan, trees, args.package)
    errors = plan_errors(plan)
    if left:
        errors.append(f"after the upload the Hub still differs from what was staged: {left}")
    for error in errors:
        print(f"hf-publish: {error}", file=sys.stderr)
    summary = {n: {k: len(v) for k, v in e["actions"].items()} for n, e in plan["targets"].items()}
    report = {"plan": str(PLAN_PATH.relative_to(_ROOT)), "uploaded": plan["uploaded"], "actions": summary}
    if previous is not None:
        # D145: what this run changed in the plan besides the date it was observed.
        report["changed_since_previous_plan"] = observed_changes(previous, plan)
    if args.package:
        report["package"] = str(args.package)
        report["package_digest"] = plan["package_digest"]
    print(json.dumps(report, indent=1))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
