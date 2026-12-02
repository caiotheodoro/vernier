"""Ask GitHub for every run's uploaded DINOv2 report, and write down what each measured.

    python3 scripts/observe_dinov2_runs.py            # network, read-only; needs GITHUB_TOKEN
    python3 scripts/observe_dinov2_runs.py --keep DIR # also keep the downloaded files under DIR

Every run of the validation workflow uploads a `ci-provenance` artifact, on failure too. When
the run got as far as the re-extraction step, the artifact holds `dinov2-reextraction.json`: the
runner's CPU, its library versions and how far a fresh DINOv2 extraction lay from the frozen
features. The reports of a few runs are committed in full under `docs/observations/ci-runs/`.
This script reads the report of *every* run GitHub still has, whatever the run concluded, and
writes one compact record per run to `docs/observations/dinov2-reextraction/runner-survey.json`
(`docs/DECISIONS.md` D158). Runs are not selected by outcome: a run whose re-extraction failed
uploads its report as well, and is listed with its verdict.

What a record holds is copied from the downloaded files, never typed: the environment fields
that name the arithmetic (CPU model, the instruction-set flags the report keeps, thread count,
library versions), the feature comparison, the largest confidence difference of the fresh
extraction and of the replay, and the SHA-256 of each downloaded file. For a run whose
directory is committed, `scripts/dinov2_observations.py` holds the survey's digests to the
committed bytes; for the others the survey is the only committed trace, and what ties it to
GitHub is the artifact id and the digest GitHub's API gave for the archive, which a reader with
a token can check while the artifact is retained and nothing offline can.

Read-only: GETs to api.github.com and to the signed download URL GitHub redirects to (the
token is not sent to the second host and is never written). Artifact downloads need a token.
Not part of `make validate`.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import urllib.error
import urllib.request
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import dinov2_observations as obs  # noqa: E402

REPO = "caiotheodoro/vernier"
WORKFLOW_FILE = "ci.yml"
API = "https://api.github.com"
SURVEY_PATH = _ROOT / obs.DRIFT_DIR / obs.SURVEY
SCHEMA = "vernier.dinov2_runner_survey.v1"
_PAGE = 100


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


def _headers() -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "vernier-observe-dinov2-runs"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _get_json(url: str) -> Any:
    with urllib.request.urlopen(urllib.request.Request(url, headers=_headers()), timeout=60) as response:
        return json.loads(response.read())


def _download(url: str) -> bytes:
    """The archive behind an artifact URL. GitHub answers with a redirect to a signed URL on
    another host, which refuses a request that carries the API token."""
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(urllib.request.Request(url, headers=_headers()), timeout=60) as response:
            return bytes(response.read())
    except urllib.error.HTTPError as exc:
        location = exc.headers.get("Location") if exc.code in (301, 302, 303, 307, 308) else None
        if not location:
            raise
    with urllib.request.urlopen(urllib.request.Request(location, headers={"User-Agent": "vernier-observe-dinov2-runs"}), timeout=120) as response:
        return bytes(response.read())


def list_runs() -> list[dict[str, Any]]:
    """Every run of the workflow GitHub lists, newest first, whatever it concluded."""
    runs: list[dict[str, Any]] = []
    page = 1
    while True:
        body = _get_json(f"{API}/repos/{REPO}/actions/workflows/{WORKFLOW_FILE}/runs?per_page={_PAGE}&page={page}")
        batch = body.get("workflow_runs") or []
        runs += batch
        if len(batch) < _PAGE:
            return runs
        page += 1


def summarise(report: dict[str, Any], replay: dict[str, Any] | None) -> dict[str, Any]:
    """What the survey keeps of one run's report. Pure: the fields are copied, none is derived
    except the two maxima over the report's prediction blocks."""
    env = report.get("environment") or {}
    features = report.get("features") or {}
    fresh = report.get("predictions_from_fresh_features") or {}
    frozen = report.get("predictions_from_frozen_features") or {}
    blocks = [*fresh.values(), *frozen.values()]
    if replay is not None:
        blocks += list((replay.get("predictions_from_frozen_features") or {}).values())
    return {
        "environment": {name: env.get(name) for name in obs.SURVEY_ENVIRONMENT_FIELDS},
        "features": {name: features.get(name) for name in obs.SURVEY_FEATURE_FIELDS},
        "max_abs_confidence_diff": max((float(b["max_abs_confidence_diff"]) for b in fresh.values()), default=None),
        "max_abs_replay_confidence_diff": max((float(b["max_abs_confidence_diff"]) for b in frozen.values()), default=None),
        "n_class_changed": sum(int(b.get("n_class_changed") or 0) for b in blocks),
        "n_preprocessed_inputs_differing": len((report.get("preprocessed_inputs") or {}).get("frames_differing") or []),
        "verdict": report.get("verdict"),
    }


class SurveyChanged(Exception):
    """A run already in the survey was read again and its record is not the one on file."""


def merge(previous: list[dict[str, Any]], fresh: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The survey's records after a retake: every earlier record stays, and a run read again
    must give the record it gave before. Pure.

    GitHub deletes a run's artifact after its retention period. A retake that listed only what
    GitHub still serves would drop a measurement because it had become uncheckable, which is
    the wrong direction; and one that replaced a record would edit an observation. A run
    GitHub no longer serves keeps its record, marked as not read again."""
    read_again = {str(r["run_id"]): r for r in fresh}
    out: dict[str, dict[str, Any]] = {}
    for record in previous:
        run_id = str(record["run_id"])
        earlier = {k: v for k, v in record.items() if k != "not_read_again_at_the_last_retake"}
        if run_id in read_again:
            if read_again[run_id] != earlier:
                raise SurveyChanged(f"run {run_id} was read again and its record differs from the one on file")
            out[run_id] = earlier
        else:
            out[run_id] = {**earlier, "not_read_again_at_the_last_retake": True}
    for run_id, record in read_again.items():
        out.setdefault(run_id, record)
    return [out[run_id] for run_id in sorted(out, key=int)]


def observe(keep: Path | None = None, previous: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    runs = list_runs()
    records: list[dict[str, Any]] = []
    without: dict[str, int] = {}
    for run in sorted(runs, key=lambda r: int(r["id"])):
        artifacts = (_get_json(f"{API}/repos/{REPO}/actions/runs/{run['id']}/artifacts").get("artifacts")) or []
        live = [a for a in artifacts if not a.get("expired") and str(a.get("name", "")).startswith("ci-provenance")]
        if not live:
            key = f"no ci-provenance artifact retained ({run.get('conclusion')})"
            without[key] = without.get(key, 0) + 1
            continue
        for artifact in live:
            archive = _download(str(artifact["archive_download_url"]))
            files = {info.filename: zipfile.ZipFile(io.BytesIO(archive)).read(info) for info in zipfile.ZipFile(io.BytesIO(archive)).infolist()}
            if keep is not None:
                target = keep / str(run["id"])
                target.mkdir(parents=True, exist_ok=True)
                for name, data in files.items():
                    (target / Path(name).name).write_bytes(data)
            if obs.REEXTRACTION not in files:
                key = f"artifact holds no {obs.REEXTRACTION}: the run stopped before the re-extraction step ({run.get('conclusion')})"
                without[key] = without.get(key, 0) + 1
                continue
            report = json.loads(files[obs.REEXTRACTION])
            replay = json.loads(files[obs.REPLAY]) if obs.REPLAY in files else None
            records.append(
                {
                    "run_id": str(run["id"]),
                    "head_sha": run.get("head_sha"),
                    "head_branch": run.get("head_branch"),
                    "created_at": run.get("created_at"),
                    "conclusion": run.get("conclusion"),
                    "artifact": {
                        "id": artifact.get("id"),
                        "name": artifact.get("name"),
                        "archive_digest_per_github": artifact.get("digest"),
                        "archive_sha256_as_downloaded": hashlib.sha256(archive).hexdigest(),
                    },
                    "files_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())},
                    "report_names_this_run": str((report.get("environment") or {}).get("github_run_id")) == str(run["id"])
                    and (report.get("environment") or {}).get("github_sha") == run.get("head_sha"),
                    **summarise(report, replay),
                }
            )
            print(f"observe-dinov2-runs: run {run['id']} ({run.get('conclusion')}): report read", flush=True)
    return {
        "schema": SCHEMA,
        "what": (
            "One record per run of the validation workflow whose uploaded ci-provenance artifact holds a DINOv2 "
            "re-extraction report, whatever the run concluded. Fields are copied from the downloaded files. "
            "scripts/observe_dinov2_runs.py, D158. An observation, not a gate."
        ),
        "repository": REPO,
        "workflow": WORKFLOW_FILE,
        "observed_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n_runs_listed": len(runs),
        "n_runs_by_conclusion": {
            str(k): sum(1 for r in runs if r.get("conclusion") == k) for k in sorted({r.get("conclusion") for r in runs}, key=str)
        },
        "n_runs_without_a_report": dict(sorted(without.items())),
        "runs": merge(previous or [], records),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--keep", type=Path, default=None, help="also keep each downloaded file under this directory")
    parser.add_argument("--out", type=Path, default=SURVEY_PATH)
    args = parser.parse_args(argv)
    if not os.environ.get("GITHUB_TOKEN"):
        print("observe-dinov2-runs: GITHUB_TOKEN is not set; GitHub does not serve an artifact archive without one.", file=sys.stderr)
        return 2
    previous = json.loads(args.out.read_text()).get("runs") if args.out.is_file() else None
    try:
        survey = observe(args.keep, previous)
    except SurveyChanged as exc:
        print(f"observe-dinov2-runs: REFUSING to write: {exc}. An observation is added, never edited.", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(survey, indent=2, sort_keys=True) + "\n")
    print(f"observe-dinov2-runs: {len(survey['runs'])} report(s) of {survey['n_runs_listed']} run(s) listed, written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
