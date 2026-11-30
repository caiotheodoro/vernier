"""Live, read-only probe of what Build AI's Hugging Face org publishes, for the coverage ledger.

`scripts/coverage_accounting.py` is offline: it can say what this repository's committed
records carry, never what the upstream releases ship. This script is the dated, networked half.
It reads public metadata only -- the org's dataset listing, each repo's file listing, and the
parquet *footers* of the two ungated evaluation releases (schema and row count; no row is read,
no image is downloaded, no gated file is opened) -- and writes
`data/coverage_upstream_probe.json`, stamped with when it ran.

What it can and cannot establish:

- The org listing is the evidence for whether a named release exists. An unauthenticated
  request for one repo cannot tell "absent" from "private": the Hub answers both the same way,
  which the probe demonstrates each run by requesting a name that cannot exist (`control`).
- A parquet footer establishes the columns a release ships. It is exact for the six evaluation
  parquets and says nothing about the raw corpora, whose per-clip JSON sidecars sit inside tar
  shards this probe does not open. For those it counts files by kind from the public listing.
- It is a snapshot. `retrieved_utc` is part of the artifact; the ledger prints it beside
  everything it takes from here.

Not part of `make validate` (it needs the network and the Hub changes under it). Run it with
`make coverage-probe`, then `make coverage-accounting`.
"""

from __future__ import annotations

import argparse
import json
import re
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
_OUT = "data/coverage_upstream_probe.json"
_ORG = "builddotai"
_API = "https://huggingface.co/api/datasets"

# Names the project's documents discuss. `Egocentric-1M` is the announced release
# docs/UPSTREAM-FINDINGS.md F6 could not find.
_NAMED_RELEASES = (
    "Egocentric-10K",
    "Egocentric-100K",
    "Egocentric-10K-Evaluation",
    "Egocentric-100K-Evaluation",
    "Egocentric-1M",
)
# A repo name that cannot exist: what the Hub answers for it is the baseline against which an
# answer for a named-but-unlisted release has to be read.
_CONTROL_NAME = "vernier-probe-control-no-such-dataset"
_FOOTER_REPOS = ("Egocentric-10K-Evaluation", "Egocentric-100K-Evaluation")
_RAW_REPOS = ("Egocentric-10K", "Egocentric-100K")

# The 10K corpus nests workers under `factory_001/workers/worker_001/`; the 100K corpus uses
# `factory001/worker001/`. Both are matched; anything else is counted by suffix only.
_FACTORY_WORKER = re.compile(r"^(factory[^/]*)/(?:workers/)?(worker_?\d[^/]*)/")


def _status(url: str) -> int:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=60) as response:
            return int(response.status)
    except urllib.error.HTTPError as error:
        return int(error.code)


def _get_json(url: str) -> Any:
    with urllib.request.urlopen(url, timeout=120) as response:
        return json.load(response)


def summarize_listing(listing: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The org's dataset listing reduced to what the ledger uses, in a stable order."""
    return sorted(
        (
            {
                "id": str(d["id"]),
                "gated": d.get("gated"),
                "head_sha": d.get("sha"),
                "last_modified": d.get("lastModified"),
            }
            for d in listing
        ),
        key=lambda d: str(d["id"]),
    )


def summarize_tree(paths: list[str]) -> dict[str, Any]:
    """A raw corpus's public file listing, counted by kind. Workers are `(factory, worker)`
    directory pairs, as in `scripts/check_corpus_manifest.py` (D071)."""
    suffixes: Counter[str] = Counter()
    with_tar: set[tuple[str, str]] = set()
    with_intrinsics: set[tuple[str, str]] = set()
    for path in paths:
        name = path.rsplit("/", 1)[-1]
        suffixes[name.rsplit(".", 1)[-1] if "." in name.lstrip(".") else "(none)"] += 1
        match = _FACTORY_WORKER.match(path)
        if not match:
            continue
        pair = (match.group(1), match.group(2))
        if name.endswith(".tar"):
            with_tar.add(pair)
        if name == "intrinsics.json":
            with_intrinsics.add(pair)
    return {
        "n_files": len(paths),
        "files_by_suffix": dict(sorted(suffixes.items())),
        "n_tar_shards": suffixes.get("tar", 0),
        "n_factories": len({f for f, _ in with_tar | with_intrinsics}),
        "n_worker_dirs_with_tar": len(with_tar),
        "n_worker_dirs_with_intrinsics": len(with_intrinsics),
        "n_worker_dirs_with_tar_but_no_intrinsics": len(with_tar - with_intrinsics),
        "n_worker_dirs_with_intrinsics_but_no_tar": len(with_intrinsics - with_tar),
    }


def _footers(repo: str, revision: str) -> list[dict[str, Any]]:
    import pyarrow.parquet as pq
    from huggingface_hub import HfFileSystem

    fs = HfFileSystem()
    out: list[dict[str, Any]] = []
    for path in sorted(fs.glob(f"datasets/{_ORG}/{repo}@{revision}/*.parquet")):
        with fs.open(path, "rb") as handle:
            parquet = pq.ParquetFile(handle)
            out.append(
                {
                    "file": str(path).rsplit("/", 1)[-1],
                    "num_rows": int(parquet.metadata.num_rows),
                    "columns": [{"name": f.name, "type": str(f.type)} for f in parquet.schema_arrow],
                }
            )
    return out


def probe() -> dict[str, Any]:
    listing = summarize_listing(_get_json(f"{_API}?author={_ORG}&limit=1000"))
    listed = {d["id"] for d in listing}
    named = []
    for name in _NAMED_RELEASES:
        repo_id = f"{_ORG}/{name}"
        named.append(
            {
                "id": repo_id,
                "in_org_listing": repo_id in listed,
                "unauthenticated_http_status": _status(f"{_API}/{repo_id}"),
            }
        )
    by_id = {d["id"]: d for d in listing}
    footers = {
        f"{_ORG}/{repo}": {
            "revision": by_id[f"{_ORG}/{repo}"]["head_sha"],
            "parquets": _footers(repo, str(by_id[f"{_ORG}/{repo}"]["head_sha"])),
        }
        for repo in _FOOTER_REPOS
        if f"{_ORG}/{repo}" in by_id
    }
    trees = {}
    for repo in _RAW_REPOS:
        repo_id = f"{_ORG}/{repo}"
        if repo_id not in by_id:
            continue
        detail = _get_json(f"{_API}/{repo_id}")
        trees[repo_id] = {
            "revision": detail.get("sha"),
            **summarize_tree([str(s["rfilename"]) for s in detail.get("siblings", [])]),
        }
    return {
        "generated_by": "scripts/probe_upstream_releases.py",
        "retrieved_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "authenticated": False,
        "org": _ORG,
        "org_datasets": listing,
        "named_releases": named,
        "control": {
            "id": f"{_ORG}/{_CONTROL_NAME}",
            "note": "a name that cannot exist; its status is what 'absent' looks like unauthenticated",
            "unauthenticated_http_status": _status(f"{_API}/{_ORG}/{_CONTROL_NAME}"),
        },
        "evaluation_parquet_footers": footers,
        "raw_corpus_file_listings": trees,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=_ROOT / _OUT)
    args = parser.parse_args(argv)
    result = probe()
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
