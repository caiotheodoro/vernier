"""What makes the fourth named test file fail on the tree the waiver's removal leaves: a probe.

D149 named `tests/test_hf_dry_run.py` as the fourth file that fails "when the removal's new
entry makes the plan stale", and the rehearsal's rule is equality with the four names. Two full
rehearsals of the thirteenth integration ended with that file passing. This probe asks, of one
commit at a time and without running `make validate`, the two questions the rule's sentence
turns on:

- does the file fail on the commit **as committed**, before any removal, and in which tests;
- does it fail on the tree **the removal leaves** (the removal applied in a scratch remote and
  clone, `make space-stats`, a commit), and in which tests.

Beside the test file's own answer it asks the checkout directly, by `scripts/hf_publish.py`'s
own functions, where the committed plan's derived half is not what the tree derives. A commit
may be probed with files of another commit laid over it (`--overlay PATH=COMMIT`): an older plan,
or the test file as it was before a change. An overlay is a constructed tree and is recorded
as one.

    python3 scripts/waiver_fourth_file_probe.py probe --id ID --commit SHA [--overlay PATH=SHA ...] [--tests FILE ...] --out-dir DIR [--scratch DIR]
    python3 scripts/waiver_fourth_file_probe.py collect --from DIR      # -> docs/observations/waiver-rehearsal/fourth-file-probes.json

`probe` deletes a branch of its own scratch remote and of nothing else, reaches no network
(git may use the file transport only), and writes one JSON file and its pytest logs under
`--out-dir`, which is outside the tree. `collect` writes the tracked evidence file from those
files and changes nothing else. Neither is part of `make validate`; a probe is not a rehearsal
and no rule reads it.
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
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import history_waiver_cleanup as hwc  # noqa: E402
import secret_scan  # noqa: E402

EVIDENCE = "docs/observations/waiver-rehearsal/fourth-file-probes.json"
SCHEMA = "vernier.waiver_fourth_file_probes/1"
FOURTH = "tests/test_hf_dry_run.py"
STATES = ("as_committed", "after_the_removal")

# Run inside the scratch clone, with that clone's own scripts: the comparison the fourth file's
# first holding test makes, reported and not asserted.
_DERIVED = r"""
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, "scripts")
import hf_publish
if not all(hasattr(hf_publish, n) for n in ("local_plan", "local_part", "local_part_errors")):
    print(json.dumps({"asked": False, "why": "this commit's scripts/hf_publish.py has no derived half (before D145)"}))
    raise SystemExit(0)
with tempfile.TemporaryDirectory() as tmp:
    trees = {"dataset": hf_publish.stage_dataset(Path(tmp) / "ds"), "model": hf_publish.stage_model(Path(tmp) / "model")}
    now = hf_publish.local_plan(trees)
plan = json.loads(hf_publish.PLAN_PATH.read_text())
then = hf_publish.local_part(plan)
moved = {}
for name in ("dataset", "model"):
    a, b = then["targets"][name], now["targets"][name]
    keys = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
    files = []
    if "staged" in keys and isinstance(a.get("staged"), dict) and isinstance(b.get("staged"), dict):
        fa, fb = a["staged"].get("files", a["staged"]), b["staged"].get("files", b["staged"])
        if isinstance(fa, dict) and isinstance(fb, dict):
            files = sorted(p for p in set(fa) | set(fb) if fa.get(p) != fb.get(p))
    if keys:
        moved[name] = {"keys": keys, "staged_files": files}
print(json.dumps({
    "asked": True,
    "local_part_errors": hf_publish.local_part_errors(plan, now),
    "targets_not_equal": moved,
    "derived_half_is_the_checkouts": not moved and not hf_publish.local_part_errors(plan, now),
    "plan_built_from_commit": plan.get("built_from_commit"),
}))
"""


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _env(work: Path | None = None) -> dict[str, str]:
    env = {**os.environ, "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ.get('PATH', '')}"}
    for name in ("GITHUB_TOKEN", "GH_TOKEN", "HF_TOKEN"):
        env.pop(name, None)
    env |= {
        "GIT_AUTHOR_NAME": "probe", "GIT_AUTHOR_EMAIL": "probe@example.invalid",
        "GIT_COMMITTER_NAME": "probe", "GIT_COMMITTER_EMAIL": "probe@example.invalid",
        "GIT_ALLOW_PROTOCOL": "file", "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
    }  # fmt: skip
    if work is not None:
        env["PYTHONPATH"] = str(work / "src")  # the package under test is the scratch clone's
    return env


def _sh(cwd: Path, *argv: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(argv), cwd=cwd, capture_output=True, text=True, check=False, env=env)


def parse_pytest(text: str) -> dict[str, Any]:
    """Failed node ids, whole, and the summary line, from `pytest -q -rf` output."""
    failed = sorted(set(re.findall(r"^FAILED (.+?)(?: - .*)?$", text, re.M)))
    summary = re.findall(r"^=*\s*(\d+ (?:passed|failed|skipped|error)[^=\n]*?) in [\d.]+s", text, re.M)
    return {"failed": failed, "files_failed": sorted({node.split("::", 1)[0] for node in failed}), "summary": summary}


def _measure(work: Path, tests: list[str], log: Path) -> dict[str, Any]:
    env = _env(work)
    present = [t for t in tests if (work / t).exists()]
    out: dict[str, Any] = {"tests_asked": tests, "tests_present": present}
    if present:
        run = _sh(work, sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rf", *present, env=env)
        text = run.stdout + run.stderr
        log.write_text(text)
        out |= {"pytest_exit": run.returncode, **parse_pytest(run.stdout), "log_sha256": hashlib.sha256(text.encode()).hexdigest()}
    derived = _sh(work, sys.executable, "-c", _DERIVED, env=env)
    try:
        out["derived_half"] = json.loads(derived.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        out["derived_half"] = {"asked": False, "why": "the probe did not run to its end", "exit": derived.returncode, "stderr_tail": derived.stderr.strip().splitlines()[-3:]}
    return out


def probe(root: Path, ident: str, commit: str, overlays: list[tuple[str, str]], tests: list[str], out_dir: Path, scratch: Path | None) -> dict[str, Any]:
    waivers = secret_scan.HISTORY_WAIVERS
    commit = hwc._git(root, "rev-parse", f"{commit}^{{commit}}").strip()
    overlays = [(path, hwc._git(root, "rev-parse", f"{src}^{{commit}}").strip()) for path, src in overlays]
    refs = hwc._refs(root)
    reaching = sorted(ref for ref, tip in refs.items() if any(sha in hwc._objects(root, tip) for sha in waivers))
    record: dict[str, Any] = {
        "id": ident,
        "commit": commit,
        "overlays": [{"path": p, "from_commit": s} for p, s in overlays],
        "kind": "constructed" if overlays else "observed",
        "started_utc": _now(),
        "python": ".".join(str(n) for n in sys.version_info[:3]),
        "probed_by_script_at": hwc._git(root, "rev-parse", "HEAD").strip(),
        "tests": tests,
    }
    env = _env()
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vernier-fourth-file-", dir=scratch) as tmp:
        bare, work = Path(tmp) / "remote.git", Path(tmp) / "work"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "scratch-unused", str(bare)], check=True, capture_output=True)
        hwc.quiet_background_maintenance(bare)
        # The scratch remote holds the commit under test, every ref that reaches a waived blob,
        # and the commits overlays are read from. It is not the whole remote a rehearsal builds.
        specs = [f"+{commit}:refs/heads/under-test"]
        specs += sorted({f"+{ref}:refs/heads/{hwc.short_ref(ref)}" for ref in reaching if not ref.startswith("refs/tags/")})
        specs += [f"+{src}:refs/heads/overlay-source-{i}" for i, (_, src) in enumerate(overlays)]
        hwc._git(bare, "fetch", "-q", "--no-tags", root.resolve().as_uri(), *specs)
        hwc._git(bare, "symbolic-ref", "HEAD", "refs/heads/under-test")
        doomed = sorted(ref for ref, tip in hwc._refs(bare).items() if any(sha in hwc._objects(bare, tip) for sha in waivers))
        record["refs_deleted_on_the_scratch_remote"] = [hwc.short_ref(r) for r in doomed]
        subprocess.run(["git", "clone", "-q", "--no-local", str(bare), str(work)], check=True, capture_output=True, env=env)
        hwc.quiet_background_maintenance(work)
        if overlays:
            for path, src in overlays:
                subprocess.run(["git", "checkout", "-q", src, "--", path], cwd=work, check=True, capture_output=True, env=env)
            subprocess.run(["git", "commit", "-q", "-m", "probe: overlay"], cwd=work, check=True, capture_output=True, env=env)
            record["overlay_changed"] = hwc._git(work, "diff", "--name-only", "HEAD~1", "HEAD").split()

        record[STATES[0]] = _measure(work, tests, out_dir / f"{ident}.{STATES[0]}.log")

        for ref in doomed:
            hwc._git(bare, "update-ref", "-d", ref)
        subprocess.run(["git", "fetch", "-q", "--prune", "origin"], cwd=work, check=True, capture_output=True, env=env)
        removal = _sh(work, sys.executable, "scripts/history_waiver_cleanup.py", "apply-removal", env=env)
        stats = _sh(work, "make", "space-stats", env=env)
        subprocess.run(["git", "add", "-A"], cwd=work, check=True, capture_output=True, env=env)
        committed = _sh(work, "git", "commit", "-q", "-m", "probe: the tree the removal leaves", env=env)
        record["removal"] = {
            "apply_removal_exit": removal.returncode,
            "space_stats_exit": stats.returncode,
            "commit_exit": committed.returncode,
            "files_changed": hwc._git(work, "diff", "--name-only", "HEAD~1", "HEAD").split() if committed.returncode == 0 else [],
            "entry_appended": re.findall(r"^## (D\d{3}) — The history waiver is removed", (work / hwc.DECISIONS_DOC).read_text(), re.M),
        }
        record[STATES[1]] = _measure(work, tests, out_dir / f"{ident}.{STATES[1]}.log")
    record["ended_utc"] = _now()
    (out_dir / f"{ident}.json").write_text(json.dumps(record, indent=1) + "\n")
    return record


def collect(root: Path, source: Path) -> dict[str, Any]:
    probes = [json.loads(p.read_text()) for p in sorted(source.glob("*.json"))]
    probes.sort(key=lambda p: (p["kind"] != "observed", p["started_utc"], p["id"]))
    record = {
        "schema": SCHEMA,
        "what": (
            "Probes of the fourth named test file, each in a scratch remote and clone: the file run on a commit as "
            "committed and again on the tree the waiver's removal leaves, with the checkout's own account of the "
            "plan's derived half beside it. Written by scripts/waiver_fourth_file_probe.py collect from the files "
            "probe wrote. A probe with overlays is a constructed tree. None is a rehearsal: `make validate` was not run."
        ),
        "fourth_file": FOURTH,
        "probes": probes,
    }
    (root / EVIDENCE).write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("probe")
    p.add_argument("--id", required=True)
    p.add_argument("--commit", required=True)
    p.add_argument("--overlay", action="append", default=[], metavar="PATH=COMMIT")
    p.add_argument("--tests", nargs="*", default=[FOURTH])
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--scratch", type=Path, default=None)
    c = sub.add_parser("collect")
    c.add_argument("--from", dest="source", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "probe":
        if _ROOT in args.out_dir.resolve().parents and ".git" not in args.out_dir.resolve().parts:
            print("waiver-fourth-file-probe: REFUSING: --out-dir is inside the work tree", file=sys.stderr)
            return 2
        overlays = [tuple(o.split("=", 1)) for o in args.overlay]
        found = probe(_ROOT, args.id, args.commit, overlays, list(args.tests), args.out_dir, args.scratch)
        for state in STATES:
            m = found[state]
            print(f"{args.id} {state}: failed {m.get('failed')}; derived half is the checkout's: {m['derived_half'].get('derived_half_is_the_checkouts')}")
        return 0
    record = collect(_ROOT, args.source)
    print(f"waiver-fourth-file-probe: wrote {EVIDENCE} ({len(record['probes'])} probes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
