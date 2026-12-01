"""Probe what is actually published, write it down, and render it (`docs/DECISIONS.md` D106).

`README.md`, `CITATION.cff`, `llms.txt` and `docs/REPRODUCTION.md` say where the paper, the
data, the probe and the Space can be obtained and which version each one is. Until D106 those
sentences were written by hand from memory of what had been pushed, and three of them were
wrong on the day they were checked. This script asks the hosts and records the answers:

    python3 scripts/check_availability.py            # probe, write docs/AVAILABILITY.{json,md}
    python3 scripts/check_availability.py --render   # re-render the .md from the committed .json

`docs/AVAILABILITY.json` is the observation, with its timestamp; `docs/AVAILABILITY.md` is
rendered from it and from nothing else, so no figure in it is typed. The probe needs the
network and is therefore **not** part of `make validate`. What `make validate` does check,
offline, is that the committed `.md` is the rendering of the committed `.json` and that the
release prose agrees with it (`scripts/check_release_metadata.py`).

A snapshot is true at `observed_at` and says nothing about later. Re-run it after a push, a
deposit or a Hub upload. Of the hosts, a stale snapshot is a dated observation, not an error.
Of this repository it is an error (D125): `make validate` fails once a file the snapshot hashed
has changed or HEAD no longer descends from the commit it names
(`scripts/snapshot_freshness.py`), and the probe refuses a tree with uncommitted changes.

Read-only: every request is an anonymous GET, and `git ls-remote`. Nothing is uploaded,
deposited or pushed.

Schema 2 (D116) adds three things schema 1 could not say. Where the checkout the snapshot was
taken from stands against the version tag and against GitHub `main`: how many commits ahead,
and whether the paper source is still the tagged one. Whether GitHub carries release assets
for each tag, and whether an asset is the file Zenodo holds. And which record the concept DOI
and each version DOI resolve to.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import snapshot_freshness  # noqa: E402

SNAPSHOT_PATH = _ROOT / "docs" / "AVAILABILITY.json"
RENDERED_PATH = _ROOT / "docs" / "AVAILABILITY.md"

GITHUB_REPO = "https://github.com/caiotheodoro/vernier"
CONCEPT_RECID = "24453956"
HUB = "https://huggingface.co"
HUB_DATASET = "caiotheodoro/vernier"
HUB_MODEL = "caiotheodoro/vernier-rung1-probe"
HUB_SPACE = "caiotheodoro/vernier"
VENDOR_ORG = "builddotai"
VENDOR_MISSING = "builddotai/Egocentric-1M"
# A name nobody has registered, requested the same way: the control for what the Hub answers
# when a repository does not exist.
VENDOR_CONTROL = "builddotai/vernier-control-probe-no-such-repository"
ARTICLE = "https://caio.theodoro.dev/blog/vernier-judge-errors-run-one-way"
COLLECTION = (
    "https://huggingface.co/collections/caiotheodoro/"
    "vernier-same-judge-same-6pp-on-2-hands-both-releases-6a9b1bc9fac182a7a2d9c997"
)

# Hub path -> repository path of the file it was exported from. `scripts/export_hf_dataset.py`
# and `scripts/export_hf_model.py` copy these byte for byte, so equal hashes mean the Hub
# serves this checkout's file and unequal hashes mean it serves another revision's.
_DATASET_COPIES = {
    "MEASUREMENT_CARD.json": "MEASUREMENT_CARD.json",
    "results/wave4_analysis.json": "data/wave4_analysis.json",
    "results/margin_exploratory.json": "data/margin_exploratory.json",
    "results/judge_test_retest.json": "data/judge_test_retest.json",
    "results/rung1_distillation.json": "data/rung1_distillation.json",
    "results/e2_full_n10000.json": "data/e2_full_n10000.json",
    "results/e2_100k_eval.json": "data/e2_100k_eval.json",
    "results/e5_full_n2000.json": "data/e5_full_n2000.json",
    "results/eval_baseline_comparison.json": "data/eval_baseline_comparison.json",
    "results/h2_design_effect.S10k-U.json": "data/h2_design_effect.S10k-U.json",
    "results/h2_design_effect.S10k-S.json": "data/h2_design_effect.S10k-S.json",
    "results/cluster_posthoc.json": "data/cluster_posthoc.json",
}
_MODEL_COPIES = {
    "rung1_distillation.json": "data/rung1_distillation.json",
    "rung1_probe.joblib": "data/rung1_probe.joblib",
}
_SPACE_COPIES = {
    "data/stats.json": "space/public/data/stats.json",
    "data/frames.json": "space/public/data/frames.json",
}

# Zenodo answers 403 to urllib's default agent; the request is still an anonymous GET.
_UA = "Mozilla/5.0 (X11; Linux x86_64) vernier-availability-probe"


def _get_final(url: str, timeout: float = 60.0) -> tuple[int, bytes, str]:
    """Status, body, and the URL the request ended at after redirects."""
    request = urllib.request.Request(url, headers={"User-Agent": _UA})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status), response.read(), str(response.geturl())
    except urllib.error.HTTPError as error:
        return int(error.code), b"", str(error.geturl() or url)


def _get(url: str, timeout: float = 60.0) -> tuple[int, bytes]:
    status, body, _ = _get_final(url, timeout)
    return status, body


def _get_json(url: str) -> tuple[int, Any]:
    status, body = _get(url)
    if status != 200:
        return status, None
    return status, json.loads(body)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _md5(data: bytes) -> str:
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


def _git(*args: str) -> tuple[int, str]:
    done = subprocess.run(["git", *args], cwd=_ROOT, capture_output=True, text=True, check=False)
    return done.returncode, done.stdout.strip()


def _is_ancestor(ancestor: str, descendant: str) -> bool | None:
    """None when either commit is not in this clone, so nothing can be said."""
    for rev in (ancestor, descendant):
        if _git("cat-file", "-e", f"{rev}^{{commit}}")[0] != 0:
            return None
    return _git("merge-base", "--is-ancestor", ancestor, descendant)[0] == 0


def _count(spec: str) -> int | None:
    code, out = _git("rev-list", "--count", spec)
    return int(out) if code == 0 else None


def parse_release_assets(html: str, tag: str) -> list[str]:
    """Names of the files uploaded to a tag's release, from GitHub's asset fragment.

    The archives GitHub generates for every tag live under `/archive/`, not `/releases/download/`,
    so a tag nobody attached anything to yields an empty list.
    """
    pattern = re.compile(rf'href="/caiotheodoro/vernier/releases/download/{re.escape(tag)}/([^"]+)"')
    return sorted(set(pattern.findall(html)))


def probe_github_releases(tags: list[str]) -> dict[str, Any]:
    """Uploaded release assets per tag, read from the public pages.

    The REST API would also say whether a release object exists for a tag with no assets; it
    allows 60 anonymous requests an hour per address and is not relied on. What the pages
    show without it is which tag `releases/latest` resolves to and which files were uploaded.
    """
    status, _, final = _get_final(f"{GITHUB_REPO}/releases/latest")
    latest = final.rsplit("/releases/tag/", 1)[1] if status == 200 and "/releases/tag/" in final else None
    assets: dict[str, Any] = {}
    for tag in tags:
        status, body = _get(f"{GITHUB_REPO}/releases/expanded_assets/{tag}")
        entry: dict[str, Any] = {"http_status": status, "uploaded": [] if status == 200 else None}
        if status == 200:
            for name in parse_release_assets(body.decode(errors="replace"), tag):
                file_status, data = _get(f"{GITHUB_REPO}/releases/download/{tag}/{name}")
                entry["uploaded"].append(
                    {
                        "name": name,
                        "http_status": file_status,
                        "size": len(data) if file_status == 200 else None,
                        "md5": _md5(data) if file_status == 200 else None,
                        "sha256": _sha256(data) if file_status == 200 else None,
                    }
                )
        assets[tag] = entry
    return {"latest_release_tag": latest, "assets": assets}


def probe_github() -> dict[str, Any]:
    code, out = _git("ls-remote", "--heads", "--tags", GITHUB_REPO)
    if code != 0:
        raise RuntimeError("git ls-remote failed; cannot observe the GitHub remote")
    main: str | None = None
    heads: dict[str, str] = {}
    tags: dict[str, dict[str, str]] = {}
    for line in out.splitlines():
        sha, ref = line.split("\t")
        if ref.startswith("refs/heads/"):
            heads[ref.removeprefix("refs/heads/")] = sha
        if ref == "refs/heads/main":
            main = sha
        elif ref.startswith("refs/tags/"):
            name = ref.removeprefix("refs/tags/")
            if name.endswith("^{}"):
                tags.setdefault(name.removesuffix("^{}"), {})["commit"] = sha
            else:
                tags.setdefault(name, {})["ref"] = sha
    for entry in tags.values():
        entry.setdefault("commit", entry["ref"])  # a lightweight tag is its own commit
    tags = dict(sorted(tags.items()))
    return {
        "url": GITHUB_REPO,
        "main": main,
        "heads": dict(sorted(heads.items())),
        "tags": tags,
        "releases": probe_github_releases(list(tags)),
    }


def probe_checkout(github: dict[str, Any]) -> dict[str, Any]:
    """Where HEAD stands against the version tag and GitHub `main`. Git only, no network.

    Every count is None in a shallow clone, or where the commit GitHub names is not in this
    clone: a count over a truncated history would be a number that means nothing.
    """
    _, head = _git("rev-parse", "HEAD")
    version = _citation_field("version")
    tag_commit = github["tags"].get(version or "", {}).get("commit")
    main = github["main"]
    shallow = _git("rev-parse", "--is-shallow-repository")[1] == "true"

    def ahead(base: str | None) -> int | None:
        if shallow or not base or _is_ancestor(base, head) is None:
            return None
        return _count(f"{base}..{head}")

    def changed(*paths: str) -> list[str] | None:
        if not tag_commit or _git("cat-file", "-e", f"{tag_commit}^{{commit}}")[0] != 0:
            return None
        code, out = _git("diff", "--name-only", tag_commit, head, "--", *paths)
        return sorted(out.splitlines()) if code == 0 else None

    containing = None
    if not shallow:
        containing = sorted(name for name, sha in github["heads"].items() if _is_ancestor(head, sha))
    return {
        "commit": head,
        "shallow_clone": shallow,
        "version_tag": version,
        "contains_version_tag": _is_ancestor(tag_commit, head) if tag_commit else None,
        "commits_ahead_of_version_tag": ahead(tag_commit),
        "contains_github_main": _is_ancestor(main, head) if main else None,
        "commits_ahead_of_github_main": ahead(main),
        "github_branches_containing_commit": containing,
        "paper_files_changed_since_version_tag": changed("paper"),
        "metadata_files_changed_since_version_tag": changed("CITATION.cff", ".zenodo.json"),
    }


def probe_zenodo() -> dict[str, Any]:
    status, listing = _get_json(
        f"https://zenodo.org/api/records?q=conceptrecid:{CONCEPT_RECID}&all_versions=true&sort=version"
    )
    if status != 200:
        raise RuntimeError(f"Zenodo listing returned HTTP {status}")
    records = []
    for hit in listing["hits"]["hits"]:
        meta = hit["metadata"]
        records.append(
            {
                "record_id": str(hit["id"]),
                "doi": hit["doi"],
                "version": meta.get("version"),
                "publication_date": meta.get("publication_date"),
                "created": hit.get("created"),
                "n_creators": len(meta.get("creators", [])),
                "license": (meta.get("license") or {}).get("id"),
                "files": [
                    {"key": f["key"], "size": f["size"], "checksum": f["checksum"]}
                    for f in hit.get("files", [])
                ],
            }
        )
    records.sort(key=lambda r: str(r["created"]))
    concept_doi = f"10.5281/zenodo.{CONCEPT_RECID}"
    resolution = {}
    for doi in (concept_doi, *(r["doi"] for r in records)):
        status, _, final = _get_final(f"https://doi.org/{doi}")
        match = re.search(r"/records/(\d+)", final)
        resolution[doi] = {"http_status": status, "record_id": match.group(1) if match else None}
    return {"concept_doi": concept_doi, "records": records, "doi_resolution": resolution}


def _compare_copies(base: str, copies: dict[str, str], listed: set[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for hub_path, repo_path in copies.items():
        local = _ROOT / repo_path
        entry: dict[str, Any] = {
            "repo_path": repo_path,
            "repo_sha256": _sha256(local.read_bytes()) if local.is_file() else None,
            "on_hub": hub_path in listed,
            "hub_sha256": None,
            "identical": None,
        }
        if entry["on_hub"]:
            status, body = _get(f"{base}/resolve/main/{hub_path}")
            if status == 200:
                entry["hub_sha256"] = _sha256(body)
                entry["identical"] = entry["hub_sha256"] == entry["repo_sha256"]
        out[hub_path] = entry
    return out


def _hub_repo(kind: str, repo_id: str, copies: dict[str, str]) -> tuple[dict[str, Any], str]:
    status, info = _get_json(f"{HUB}/api/{kind}/{repo_id}")
    web = f"{HUB}/{repo_id}" if kind == "models" else f"{HUB}/{kind}/{repo_id}"
    if status != 200:
        return {"url": web, "http_status": status}, web
    listed = {s["rfilename"] for s in info.get("siblings", [])}
    _, commits = _get_json(f"{HUB}/api/{kind}/{repo_id}/commits/main")
    head = commits[0] if commits else {}
    return (
        {
            "url": web,
            "http_status": status,
            "revision": info.get("sha"),
            "last_modified": info.get("lastModified"),
            "last_commit_title": head.get("title"),
            "private": info.get("private"),
            "gated": info.get("gated"),
            "files": _compare_copies(web, copies, listed),
        },
        web,
    )


def probe_hub() -> dict[str, Any]:
    card_digest = json.loads((_ROOT / "MEASUREMENT_CARD.json").read_text())["content_digest"]
    dataset, dataset_web = _hub_repo("datasets", HUB_DATASET, _DATASET_COPIES)
    status, hub_card = _get_json(f"{dataset_web}/resolve/main/MEASUREMENT_CARD.json")
    dataset["card_digest"] = hub_card["content_digest"] if status == 200 else None
    status, labels = _get(f"{dataset_web}/resolve/main/data/human_labels.jsonl")
    if status == 200:
        passes = [json.loads(line)["pass"] for line in labels.decode().splitlines() if line.strip()]
        dataset["n_primary_labels"] = passes.count("primary")

    model, _ = _hub_repo("models", HUB_MODEL, _MODEL_COPIES)

    space, space_web = _hub_repo("spaces", HUB_SPACE, _SPACE_COPIES)
    status, stats = _get_json(f"{space_web}/resolve/main/data/stats.json")
    if status == 200:
        space["stats_card_digest"] = stats["generated_from"]["card_digest"]
        space["stats_git_rev"] = stats["generated_from"]["git_rev"]
        # D097 retracted the manipulation ECE; a Space still serving one predates it.
        space["serves_retracted_manipulation_ece"] = "ece" in stats["calibration"]["manipulation"]

    return {"repo_card_digest": card_digest, "dataset": dataset, "model": model, "space": space}


def probe_vendor() -> dict[str, Any]:
    status, listing = _get_json(f"{HUB}/api/datasets?author={VENDOR_ORG}")
    missing_status, _ = _get(f"{HUB}/api/datasets/{VENDOR_MISSING}")
    control_status, _ = _get(f"{HUB}/api/datasets/{VENDOR_CONTROL}")
    return {
        "org": VENDOR_ORG,
        "public_datasets": sorted(d["id"] for d in listing) if status == 200 else None,
        "probed": VENDOR_MISSING,
        "probed_http_status_anonymous": missing_status,
        "control": VENDOR_CONTROL,
        "control_http_status_anonymous": control_status,
    }


def _citation_field(name: str) -> str | None:
    match = re.search(rf'^{name}:\s*"?([^"\n]+)"?\s*$', (_ROOT / "CITATION.cff").read_text(), re.MULTILINE)
    return match.group(1).strip() if match else None


def _assets_matching_zenodo(github: dict[str, Any], zenodo: dict[str, Any]) -> dict[str, bool | None]:
    """Per tag with uploaded assets: is some asset byte-identical to a file of that version's deposit.

    None where the tag has assets and Zenodo has no record of that version to compare with.
    """
    deposit_md5 = {
        r["version"]: {f["checksum"].removeprefix("md5:") for f in r["files"]} for r in zenodo["records"]
    }
    out: dict[str, bool | None] = {}
    for tag, entry in github["releases"]["assets"].items():
        uploaded = entry.get("uploaded") or []
        if not uploaded:
            continue
        out[tag] = any(a["md5"] in deposit_md5[tag] for a in uploaded) if tag in deposit_md5 else None
    return out


def derive_release(
    github: dict[str, Any], zenodo: dict[str, Any], hub: dict[str, Any], checkout: dict[str, Any]
) -> dict[str, Any]:
    """The handful of yes/no facts the release prose is held to."""
    version = _citation_field("version")
    deposited = [r["version"] for r in zenodo["records"]]
    tag = github["tags"].get(version or "", {})
    tag_commit = tag.get("commit")
    main = github["main"]
    files = hub["dataset"].get("files", {})
    return {
        "citation_version": version,
        "citation_doi": _citation_field("doi"),
        "deposited_versions": deposited,
        "latest_deposited_version": deposited[-1] if deposited else None,
        "latest_deposited_doi": zenodo["records"][-1]["doi"] if deposited else None,
        "citation_version_is_deposited": version in deposited,
        "version_tag_on_github": bool(tag),
        "version_tag_commit": tag_commit,
        "main_contains_version_tag": _is_ancestor(tag_commit, main) if tag_commit and main else None,
        "prereg_v2_tag_on_github": "prereg-v2" in github["tags"],
        "hub_dataset_card_is_repo_card": hub["dataset"].get("card_digest") == hub["repo_card_digest"],
        "hub_dataset_files_identical": sorted(k for k, v in files.items() if v["identical"] is True),
        "hub_dataset_files_differ": sorted(k for k, v in files.items() if v["identical"] is False),
        "hub_dataset_files_absent": sorted(k for k, v in files.items() if not v["on_hub"]),
        "hub_space_stats_is_repo_stats": hub["space"].get("files", {}).get("data/stats.json", {}).get("identical"),
        "hub_space_serves_retracted_manipulation_ece": hub["space"].get("serves_retracted_manipulation_ece"),
        "checkout_is_version_tag": checkout["commit"] == tag_commit if tag_commit else None,
        "checkout_commits_ahead_of_version_tag": checkout["commits_ahead_of_version_tag"],
        "checkout_commits_ahead_of_github_main": checkout["commits_ahead_of_github_main"],
        "checkout_on_a_github_branch": (
            bool(checkout["github_branches_containing_commit"])
            if checkout["github_branches_containing_commit"] is not None
            else None
        ),
        "paper_source_is_version_tag_source": (
            not checkout["paper_files_changed_since_version_tag"]
            if checkout["paper_files_changed_since_version_tag"] is not None
            else None
        ),
        "github_latest_release_tag": github["releases"]["latest_release_tag"],
        "github_tags_with_uploaded_assets": sorted(
            t for t, e in github["releases"]["assets"].items() if e.get("uploaded")
        ),
        "version_tag_has_uploaded_assets": (
            bool(github["releases"]["assets"].get(version or "", {}).get("uploaded")) if tag else None
        ),
        "github_assets_identical_to_zenodo_file": _assets_matching_zenodo(github, zenodo),
        "concept_doi_resolves_to_version": next(
            (
                r["version"]
                for r in zenodo["records"]
                if r["record_id"] == zenodo["doi_resolution"][zenodo["concept_doi"]]["record_id"]
            ),
            None,
        ),
    }


def probe() -> dict[str, Any]:
    github = probe_github()
    zenodo = probe_zenodo()
    hub = probe_hub()
    checkout = probe_checkout(github)
    # Branch names churn with every working branch; the count and `main` are what is kept.
    github["n_branches"] = len(github.pop("heads"))
    return {
        "schema": 2,
        "observed_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "compared_against_commit": checkout["commit"],
        "release": derive_release(github, zenodo, hub, checkout),
        "checkout": checkout,
        "github": github,
        "zenodo": zenodo,
        "hub": hub,
        "links": {url: _get(url)[0] for url in (ARTICLE, COLLECTION, GITHUB_REPO)},
        "vendor": probe_vendor(),
    }


def _yn(value: object) -> str:
    return {True: "yes", False: "no", None: "not determinable from this clone"}[value]  # type: ignore[index]


def _short(value: object) -> str:
    return f"`{str(value)[:12]}`" if value else "none"


def _num(value: object) -> str:
    return "not determinable from this clone" if value is None else str(value)


def _names(values: list[str] | None) -> str:
    if values is None:
        return "not determinable from this clone"
    return ", ".join(f"`{v}`" for v in values) if values else "none"


def _file_rows(files: dict[str, Any]) -> list[str]:
    rows = ["| Hub file | From | On the Hub | Same bytes as this repository |", "|---|---|---|---|"]
    for hub_path, entry in files.items():
        rows.append(
            f"| `{hub_path}` | `{entry['repo_path']}` | {_yn(entry['on_hub'])} | "
            f"{_yn(entry['identical']) if entry['on_hub'] else 'n/a'} |"
        )
    return rows


def render(snapshot: dict[str, Any]) -> str:
    rel, gh, zen, hub = snapshot["release"], snapshot["github"], snapshot["zenodo"], snapshot["hub"]
    ds, model, space, vendor = hub["dataset"], hub["model"], hub["space"], snapshot["vendor"]
    co, releases = snapshot["checkout"], gh["releases"]
    version = rel["citation_version"]
    identical = rel["github_assets_identical_to_zenodo_file"]
    lines = [
        "# Availability",
        "",
        "<!-- GENERATED by scripts/check_availability.py from docs/AVAILABILITY.json. Do not edit:",
        "     `make validate` fails if this file is not the rendering of that one. -->",
        "",
        f"What was reachable, and at which revision, **observed {snapshot['observed_at']}** by",
        "`scripts/check_availability.py` (anonymous GETs and `git ls-remote`; `make availability`).",
        f"Repository files were compared at commit {_short(snapshot['compared_against_commit'])}.",
        "This is a dated observation. It says nothing about any later moment, and a host that",
        "was up then may not be now.",
        "",
        "## The release in one table",
        "",
        "| Question | Observed |",
        "|---|---|",
        f"| Version `CITATION.cff` names | `{version}` |",
        f"| Versions deposited on Zenodo | {', '.join(f'`{v}`' for v in rel['deposited_versions'])} |",
        f"| Is `{version}` deposited | {_yn(rel['citation_version_is_deposited'])} |",
        f"| DOI `CITATION.cff` carries | `{rel['citation_doi']}`, which is the deposit of "
        f"`{next((r['version'] for r in zen['records'] if r['doi'] == rel['citation_doi']), 'no record found')}` |",
        f"| Git tag `{version}` on GitHub | {_yn(rel['version_tag_on_github'])}, at commit {_short(rel['version_tag_commit'])} |",
        f"| GitHub `main` contains that commit | {_yn(rel['main_contains_version_tag'])} (`main` is {_short(gh['main'])}) |",
        f"| Git tag `prereg-v2` on GitHub | {_yn(rel['prereg_v2_tag_on_github'])} |",
        f"| Hub dataset serves this repository's `MEASUREMENT_CARD.json` | {_yn(rel['hub_dataset_card_is_repo_card'])} |",
        f"| Hub Space serves this repository's `stats.json` | {_yn(rel['hub_space_stats_is_repo_stats'])} |",
        f"| Hub Space still serves the manipulation ECE retracted by D097 | {_yn(rel['hub_space_serves_retracted_manipulation_ece'])} |",
        f"| The compared checkout is the `{version}` tag commit | {_yn(rel['checkout_is_version_tag'])} |",
        f"| Commits the checkout is ahead of the `{version}` tag | {_num(rel['checkout_commits_ahead_of_version_tag'])} |",
        f"| Commits the checkout is ahead of GitHub `main` | {_num(rel['checkout_commits_ahead_of_github_main'])} |",
        f"| `paper/` in the checkout is the `{version}` tag's | {_yn(rel['paper_source_is_version_tag_source'])} |",
        f"| The checkout's commit is on a GitHub branch | {_yn(rel['checkout_on_a_github_branch'])} |",
        f"| Tag GitHub's `releases/latest` resolves to | {_short(rel['github_latest_release_tag'])} |",
        f"| Files uploaded to a GitHub release of `{version}` | {_yn(rel['version_tag_has_uploaded_assets'])} |",
        f"| Version the concept DOI resolves to | {_short(rel['concept_doi_resolves_to_version'])} |",
        "",
        "## The checkout this was compared against",
        "",
        f"Commit {_short(co['commit'])}; `CITATION.cff` there names `{co['version_tag']}`."
        + (" The clone was shallow, so nothing below could be counted." if co["shallow_clone"] else ""),
        "",
        "| Question | Observed |",
        "|---|---|",
        f"| Contains the `{co['version_tag']}` tag commit | {_yn(co['contains_version_tag'])} |",
        f"| Commits ahead of that tag | {_num(co['commits_ahead_of_version_tag'])} |",
        f"| Contains GitHub `main` | {_yn(co['contains_github_main'])} |",
        f"| Commits ahead of GitHub `main` | {_num(co['commits_ahead_of_github_main'])} |",
        f"| GitHub branches that contain the commit | {_names(co['github_branches_containing_commit'])} |",
        f"| Files under `paper/` that differ from the tag | {_names(co['paper_files_changed_since_version_tag'])} |",
        f"| Of `CITATION.cff` and `.zenodo.json`, those that differ from the tag | {_names(co['metadata_files_changed_since_version_tag'])} |",
        "",
        "Where files under `paper/` differ, `make paper` in the checkout builds a document that",
        f"carries the name `{co['version_tag']}` and is not the tagged one; no tag or deposit identifies it.",
        "",
        "## Zenodo",
        "",
        f"Concept DOI (all versions): `{zen['concept_doi']}`.",
        "",
        "| Version | Record | DOI | Deposited (UTC) | `publication_date` on the record | Authors | File | md5 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for record in zen["records"]:
        for f in record["files"]:
            lines.append(
                f"| `{record['version']}` | {record['record_id']} | `{record['doi']}` | {str(record['created'])[:19]}Z | "
                f"{record['publication_date']} | {record['n_creators']} | `{f['key']}` ({f['size']} bytes) | "
                f"`{f['checksum'].removeprefix('md5:')}` |"
            )
    lines += [
        "",
        "### DOI resolution",
        "",
        "| DOI | HTTP status | Resolves to record |",
        "|---|---|---|",
        *[
            f"| `{doi}` | {entry['http_status']} | {entry['record_id'] or 'none'} |"
            for doi, entry in zen["doi_resolution"].items()
        ],
        "",
        "## GitHub",
        "",
        f"`{gh['url']}`. `main` is {_short(gh['main'])}. {gh['n_branches']} branches in all.",
        "",
        "| Tag | Commit | Files uploaded to its release | One is byte-identical to that version's Zenodo file |",
        "|---|---|---|---|",
        *[
            f"| `{name}` | {_short(entry['commit'])} | "
            + (
                ", ".join(f"`{a['name']}` ({_num(a['size'])} bytes)" for a in releases["assets"][name]["uploaded"])
                or "none"
                if releases["assets"][name]["uploaded"] is not None
                else f"not readable (HTTP {releases['assets'][name]['http_status']})"
            )
            + f" | {'n/a' if name not in identical else 'no deposit of that version' if identical[name] is None else _yn(identical[name])} |"
            for name, entry in gh["tags"].items()
        ],
        "",
        f"`releases/latest` resolves to {_short(releases['latest_release_tag'])}.",
        "Uploaded files are read from the public release pages. A release with nothing uploaded",
        "cannot be told apart from a bare tag that way, so this says which files exist, not",
        "whether a release entry does.",
        "",
        "## Hugging Face",
        "",
        "| Repository | Revision | Last modified | Last commit |",
        "|---|---|---|---|",
        *[
            f"| [{label}]({repo['url']}) | {_short(repo.get('revision'))} | {repo.get('last_modified')} | {repo.get('last_commit_title')} |"
            for label, repo in (("dataset", ds), ("model", model), ("Space", space))
        ],
        "",
        f"Dataset card digest on the Hub: `{ds.get('card_digest')}`.",
        f"This repository's: `{hub['repo_card_digest']}`.",
        f"Primary human labels on the Hub: {ds.get('n_primary_labels')}.",
        f"The Space's `stats.json` was built from card `{space.get('stats_card_digest')}` at commit {_short(space.get('stats_git_rev'))}.",
        "",
        "### Dataset files",
        "",
        *_file_rows(ds.get("files", {})),
        "",
        "### Model files",
        "",
        *_file_rows(model.get("files", {})),
        "",
        "### Space files",
        "",
        *_file_rows(space.get("files", {})),
        "",
        "## Other links",
        "",
        "| URL | HTTP status |",
        "|---|---|",
        *[f"| {url} | {status} |" for url, status in snapshot["links"].items()],
        "",
        "## The vendor's organisation",
        "",
        f"Public datasets listed under `{vendor['org']}`: "
        + ", ".join(f"`{d}`" for d in vendor["public_datasets"] or [])
        + ".",
        f"An anonymous request for `{vendor['probed']}` returned HTTP {vendor['probed_http_status_anonymous']}.",
        f"The control, `{vendor['control']}`, a name nobody has registered, returned HTTP {vendor['control_http_status_anonymous']}.",
        "Where the two statuses are equal, the probed name is answered exactly as a repository that",
        "does not exist is; an anonymous request cannot tell that apart from a private one.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--render", action="store_true", help="re-render the .md from the committed .json; no network")
    parser.add_argument(
        "--allow-uncommitted",
        action="store_true",
        help="probe although tracked files differ from HEAD; `make validate` will refuse the result unless the hashed files match",
    )
    args = parser.parse_args(argv)
    if args.render:
        snapshot = json.loads(SNAPSHOT_PATH.read_text())
    else:
        # The snapshot names HEAD and hashes files of the work tree. With uncommitted changes
        # to tracked files those are two different trees and no commit holds what was compared
        # (D125). The files the two probes write do not count: this run rewrites two of them
        # and `make hf-plan`, which the release order runs first, the other two.
        dirty = snapshot_freshness.uncommitted_changes(_ROOT)
        if dirty and not args.allow_uncommitted:
            print(
                "availability: tracked files differ from HEAD, so the snapshot would name a commit that does "
                "not hold what it compared. Commit first. Nothing was probed or written.\n  " + "\n  ".join(dirty),
                file=sys.stderr,
            )
            return 2
        snapshot = probe()
        SNAPSHOT_PATH.write_text(json.dumps(snapshot, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
        snapshot = json.loads(SNAPSHOT_PATH.read_text())  # render what was written, in its key order
    RENDERED_PATH.write_text(render(snapshot))
    print(f"availability: observed {snapshot['observed_at']}; wrote {RENDERED_PATH.relative_to(_ROOT)}")
    for key, value in snapshot["release"].items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
