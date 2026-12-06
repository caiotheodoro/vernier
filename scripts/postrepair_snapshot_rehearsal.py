"""Rehearse the post-repair four-file snapshot in a scratch clone; observe or upload nothing.

The wave-20 snapshot fixed point is real, but every content repair after it invalidates the
strict postcommit invariant: `scripts/snapshot_fixed_point.py` then reports that commits after
the snapshot head changed files outside the four snapshot files. That is the state every
future integration close starts from, and it is the state the close machinery must recover
from *last*: the retake is only in order once composition is correct and validation of the
exact content head exists, because a snapshot taken earlier would be invalidated by the very
repairs it does not describe.

This script rehearses that recovery end to end, offline, in a scratch clone with a local bare
repository standing in for the remote:

    python3 scripts/postrepair_snapshot_rehearsal.py --run SCRATCH   # write the evidence
    python3 scripts/postrepair_snapshot_rehearsal.py --check         # hold the committed evidence to its rendering

What is genuine and what is simulated, exactly:

- **Genuine:** the git history (a clone of this repository), the invalidation detection, the
  pre- and postcommit fixed-point checks (`scripts/snapshot_fixed_point.py`, with a read-only
  `git ls-remote` of the scratch remote), the exact-four-file commit discipline, the .md
  renderings (`--render` of both snapshot generators), and the negative control that a further
  content commit after the retake breaks the fixed point again.
- **Simulated:** the two network probe writes. In the real operation `make hf-plan` and
  `make availability` observe the Hub, Zenodo and GitHub and write the four files. Here the
  rehearsal edits only the commit fields of the two .json files to the scratch head and a
  rehearsal timestamp, then regenerates both .md files with the genuine offline renderers.
  The scratch commits exist in no hosted repository, so nothing the scratch snapshots say is
  an observation of anything. The genuine network operation is a separate, dated execution on
  a pushed branch (docs/DECISIONS.md D280's pattern); this rehearsal exists to prove the
  detection/commit/restoration discipline in the post-repair start state, not to replace the
  probes.

The evidence is written to `docs/observations/postrepair-snapshot-rehearsal/rehearsal.{json,md}`;
the .md is rendered from the .json and from nothing else. `--check` compares the committed
pair byte for byte with a fresh rendering and holds the recorded outcome fields to the values
the rehearsal asserts. Nothing here contacts a publication host, and no step of `--run`
touches the checkout it is invoked from beyond reading it.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import snapshot_freshness as sf  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
EVIDENCE_DIR = "docs/observations/postrepair-snapshot-rehearsal"
EVIDENCE_JSON = f"{EVIDENCE_DIR}/rehearsal.json"
EVIDENCE_MD = f"{EVIDENCE_DIR}/rehearsal.md"
SNAPSHOT_COMMIT_MESSAGE = "integration: retake publish plan and availability snapshot"
REHEARSAL_BRANCH = "postrepair-rehearsal-close"
SCHEMA = 1


def _git(root: Path, *args: str) -> tuple[int, str, str]:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    return done.returncode, done.stdout.strip(), done.stderr.strip()


def _run(root: Path, argv: list[str]) -> tuple[int, str]:
    done = subprocess.run(argv, cwd=root, capture_output=True, text=True, check=False)
    return done.returncode, (done.stdout + done.stderr).strip()


def _fixed_point(root: Path, mode: str, *, branch: bool) -> dict[str, Any]:
    argv = [sys.executable, "scripts/snapshot_fixed_point.py", f"--check-{mode}"]
    if branch:
        argv += ["--branch", REHEARSAL_BRANCH, "--remote", "rehearsal"]
    code, out = _run(root, argv)
    errors = [line.split(": ", 1)[1] for line in out.splitlines() if line.startswith("snapshot-fixed-point: ")]
    return {"mode": mode, "exit_code": code, "errors": errors, "ok": code == 0}


def _simulated_probe_write(work: Path, head: str, stamp: str) -> list[str]:
    """Write the two .json files as a stand-in for the network probes, then render genuinely.

    Only the fields a probe sets from the outside world are written here: which commit the
    snapshot was taken on, when, and the tree-cleanliness boolean the probe recomputes. Every
    other byte is the committed observation carried forward, which is exactly what makes this
    a simulation: no host was asked anything. The .md files are then regenerated with the
    genuine offline renderers, so the rendering half of the retake is real.
    """
    notes: list[str] = []
    edits = (
        (sf.PLAN, "built_from_commit"),
        (sf.AVAILABILITY, "compared_against_commit"),
    )
    for rel, key in edits:
        path = work / rel
        data = json.loads(path.read_text())
        data[key] = head
        data["observed_at"] = stamp
        if "tracked_files_differ_from_commit" in data:
            data["tracked_files_differ_from_commit"] = False
        path.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
        notes.append(f"{rel}: {key} set to scratch head {head[:12]} (simulated probe write)")
    for argv in (
        [sys.executable, "scripts/hf_publish.py", "--render"],
        [sys.executable, "scripts/check_availability.py", "--render"],
    ):
        code, out = _run(work, argv)
        if code != 0:
            notes.append(f"renderer {' '.join(argv[1:2])} exited {code}: {out[:200]}")
    return notes


def rehearse(scratch: Path, source: Path = _ROOT) -> dict[str, Any]:
    """Run the post-repair snapshot rehearsal in `scratch` and return the evidence record."""
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(parents=True)
    evidence: dict[str, Any] = {
        "schema": SCHEMA,
        "rehearsed_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source_head": None,
        "probe_writes": "simulated",
        "simulation_note": (
            "the two network probe writes are stand-ins: only the commit and timestamp fields of the two "
            ".json files were edited, and both .md files were regenerated with the genuine offline renderers; "
            "the invalidation detection, the fixed-point checks, the exact-four-file commit discipline and the "
            "negative control are the genuine scripts running on a genuine git clone"
        ),
        "upload_or_publication": "none: every step is local; the only remote is a scratch bare repository",
        "steps": [],
    }

    def step(name: str, **fields: Any) -> None:
        evidence["steps"].append({"name": name, **fields})

    remote = scratch / "remote.git"
    code, out = _run(scratch, ["git", "init", "--bare", str(remote)])
    if code != 0:
        raise RuntimeError(f"git init --bare failed: {out}")
    work = scratch / "work"
    code, out = _run(scratch, ["git", "clone", str(source), str(work)])
    if code != 0:
        raise RuntimeError(f"git clone failed: {out}")
    code, lane_head, _ = _git(work, "rev-parse", "HEAD")
    evidence["lane_head_at_clone"] = lane_head
    code, out, err = _git(work, "checkout", "-b", REHEARSAL_BRANCH)
    if code != 0:
        raise RuntimeError(f"checkout failed: {err}")
    _git(work, "config", "user.name", "Caio Theodoro")
    _git(work, "config", "user.email", "48462974+caiotheodoro@users.noreply.github.com")
    # Manufacture the post-repair start state: content commits after the last snapshot head,
    # standing in for the composition repairs an integration lands before its close. Without
    # one the clone may sit exactly on a fixed point and there is nothing to detect.
    repair = work / "docs" / "rehearsal-composition-repair.txt"
    repair.write_text("simulated post-snapshot composition repair; never committed in the real tree\n")
    _git(work, "add", "--", "docs/rehearsal-composition-repair.txt")
    code, out, err = _git(work, "commit", "-m", "rehearsal: simulated composition repair after the snapshot head")
    if code != 0:
        raise RuntimeError(f"simulated repair commit failed: {err}")
    step("simulated-composition-repair", note="one content commit after the snapshot head, standing in for integration repairs")
    code, head, _ = _git(work, "rev-parse", "HEAD")
    evidence["source_head"] = head
    # The built Space is gitignored, so a clone lacks it; the fixed-point checks hold the
    # build to the plan's bytes. Copying the build is exact here because no commit in the
    # rehearsal touches a Space build input.
    dist_src = source / "space" / "dist"
    if (dist_src / "index.html").is_file():
        shutil.copytree(dist_src, work / "space" / "dist")
        step("space-build-carried", copied=True, note="space/dist copied; no rehearsal commit touches a Space build input")
    else:
        step("space-build-carried", copied=False, note="no built space/dist in the source checkout; checks will report it")

    code, out, err = _git(work, "remote", "add", "rehearsal", str(remote))
    code, out, err = _git(work, "push", "rehearsal", REHEARSAL_BRANCH)
    if code != 0:
        raise RuntimeError(f"push to scratch remote failed: {err}")
    step("content-head-pushed", branch=REHEARSAL_BRANCH, head=head)

    # Phase 1: the post-repair start state. The clone's HEAD descends from the last real
    # snapshot head but carries content commits after it, so the strict invariant must fail.
    detection = _fixed_point(work, "postcommit", branch=False)
    step(
        "invalidation-detected",
        **detection,
        expect="nonempty errors naming commits outside the four snapshot files",
    )

    # Phase 2: the retake. Simulated probe writes, genuine renderings, then the genuine
    # precommit fixed-point check with the scratch remote standing in for the hosted one.
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    notes = _simulated_probe_write(work, head, stamp)
    step("simulated-probe-writes", notes=notes)
    pre = _fixed_point(work, "precommit", branch=True)
    step("precommit-fixed-point", **pre)

    # Phase 3: the commit. It must be exactly the four snapshot files and nothing else.
    for rel in sorted(sf.SNAPSHOT_FILES):
        code, out, err = _git(work, "add", "--", rel)
    code, out, err = _git(work, "commit", "-m", SNAPSHOT_COMMIT_MESSAGE)
    if code != 0:
        raise RuntimeError(f"snapshot commit failed: {err}")
    code, snap_head, _ = _git(work, "rev-parse", "HEAD")
    code, names, _ = _git(work, "diff", "--name-only", "HEAD^", "HEAD", "--")
    committed = sorted(line for line in names.splitlines() if line)
    exact = committed == sorted(sf.SNAPSHOT_FILES)
    step(
        "snapshot-commit",
        message=SNAPSHOT_COMMIT_MESSAGE,
        commit=snap_head,
        files=committed,
        exactly_the_four_files=exact,
    )
    post = _fixed_point(work, "postcommit", branch=True)
    step("postcommit-fixed-point", **post)

    # Phase 4: negative control. One more content commit after the retake must break the
    # fixed point again: every content repair invalidates it, which is why the retake is last.
    marker = work / "docs" / "rehearsal-negative-control.txt"
    marker.write_text("post-repair invalidation control; never committed in the real tree\n")
    code, out, err = _git(work, "add", "--", "docs/rehearsal-negative-control.txt")
    code, out, err = _git(work, "commit", "-m", "rehearsal: negative control content commit")
    control = _fixed_point(work, "postcommit", branch=False)
    step(
        "negative-control-invalidation",
        **control,
        expect="the fixed point breaks again on one further content commit",
    )

    # Verdict fields the check mode holds.
    detection_ok = (not detection["ok"]) and any("outside the four snapshot files" in e for e in detection["errors"])
    control_ok = (not control["ok"]) and any("outside the four snapshot files" in e or "does not descend" in e for e in control["errors"])
    evidence["outcome"] = {
        "invalidation_detected_before_retake": detection_ok,
        "precommit_fixed_point_ok": pre["ok"],
        "snapshot_commit_exactly_four_files": exact,
        "snapshot_commit_message": SNAPSHOT_COMMIT_MESSAGE,
        "postcommit_fixed_point_ok": post["ok"],
        "negative_control_breaks_fixed_point": control_ok,
    }
    evidence["outcome"]["rehearsal_holds"] = all(
        v is True for k, v in evidence["outcome"].items() if k != "snapshot_commit_message"
    )
    return evidence


def render(evidence: dict[str, Any]) -> str:
    """The markdown rendering of the evidence record; no figure in it is typed."""
    outcome = evidence["outcome"]
    rows = [
        "| step | mode | exit | errors |",
        "|---|---|---|---|",
    ]
    for step in evidence["steps"]:
        if "mode" in step:
            errs = "<br>".join(e.replace("|", "\\|") for e in step["errors"]) or "none"
            rows.append(f"| {step['name']} | {step['mode']} | {step['exit_code']} | {errs} |")
        elif step["name"] == "snapshot-commit":
            rows.append(
                f"| snapshot-commit | — | — | exactly the four files: {str(step['exactly_the_four_files']).lower()} |"
            )
        else:
            rows.append(f"| {step['name']} | — | — | — |")
    yesno = {True: "yes", False: "no"}
    lines = [
        "<!-- GENERATED by scripts/postrepair_snapshot_rehearsal.py from rehearsal.json. Do not edit:",
        "     `--check` fails if this file is not the rendering of that one. -->",
        "",
        "# Post-repair snapshot rehearsal",
        "",
        f"- Rehearsed at: `{evidence['rehearsed_at']}`.",
        f"- Source head of the scratch clone: `{evidence['source_head']}`.",
        f"- Probe writes: **{evidence['probe_writes']}** — {evidence['simulation_note']}.",
        f"- Upload or publication: {evidence['upload_or_publication']}.",
        "",
        "## Outcome",
        "",
        "| assertion | holds |",
        "|---|---|",
        f"| the post-repair invalidation was detected before the retake | {yesno[outcome['invalidation_detected_before_retake']]} |",
        f"| the precommit fixed-point check passed on the pushed scratch head | {yesno[outcome['precommit_fixed_point_ok']]} |",
        f"| the snapshot commit changed exactly the four snapshot files | {yesno[outcome['snapshot_commit_exactly_four_files']]} |",
        f"| the postcommit fixed-point check passed after it | {yesno[outcome['postcommit_fixed_point_ok']]} |",
        f"| one further content commit broke the fixed point again (negative control) | {yesno[outcome['negative_control_breaks_fixed_point']]} |",
        f"| **the rehearsal holds** | **{yesno[outcome['rehearsal_holds']]}** |",
        "",
        "## Steps",
        "",
        *rows,
        "",
        "This is a rehearsal in a scratch clone, not the close. The genuine network operation is",
        "a separate dated execution on a pushed branch; the close retake is in order only after",
        "composition is correct and validation of the exact content head exists, because every",
        "content commit after a snapshot invalidates the fixed point the negative control",
        "demonstrates.",
        "",
    ]
    return "\n".join(lines)


def check(root: Path = _ROOT) -> list[str]:
    """Why the committed evidence is not what a fresh rendering of it asserts."""
    errors: list[str] = []
    json_path = root / EVIDENCE_JSON
    md_path = root / EVIDENCE_MD
    if not json_path.is_file():
        return [f"{EVIDENCE_JSON} is missing"]
    try:
        evidence = json.loads(json_path.read_text())
    except ValueError:
        return [f"{EVIDENCE_JSON} is not valid JSON"]
    if evidence.get("schema") != SCHEMA:
        errors.append(f"{EVIDENCE_JSON} is not schema {SCHEMA}")
    outcome = evidence.get("outcome", {})
    for key in (
        "invalidation_detected_before_retake",
        "precommit_fixed_point_ok",
        "snapshot_commit_exactly_four_files",
        "postcommit_fixed_point_ok",
        "negative_control_breaks_fixed_point",
        "rehearsal_holds",
    ):
        if outcome.get(key) is not True:
            errors.append(f"{EVIDENCE_JSON} outcome {key} is not true: a failed rehearsal is not evidence the path works")
    if outcome.get("snapshot_commit_message") != SNAPSHOT_COMMIT_MESSAGE:
        errors.append("the rehearsal commit message is not the close's snapshot commit message")
    if evidence.get("probe_writes") != "simulated":
        errors.append("probe_writes is not honestly labelled simulated")
    commit_step = next((s for s in evidence.get("steps", []) if s.get("name") == "snapshot-commit"), None)
    if commit_step is None:
        errors.append("the evidence has no snapshot-commit step")
    elif sorted(commit_step.get("files", [])) != sorted(sf.SNAPSHOT_FILES):
        errors.append("the snapshot-commit step did not change exactly the four snapshot files")
    head = evidence.get("source_head") or ""
    if not re.fullmatch(r"[0-9a-f]{40}", head):
        errors.append("source_head is not a full commit hash")
    if not md_path.is_file():
        errors.append(f"{EVIDENCE_MD} is missing")
    elif md_path.read_text() != render(evidence):
        errors.append(f"{EVIDENCE_MD} is not the rendering of {EVIDENCE_JSON} (`--render-evidence`)")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", type=Path, metavar="SCRATCH", help="execute the offline rehearsal in SCRATCH and write the committed evidence")
    mode.add_argument("--check", action="store_true", help="offline gate: the committed evidence holds and its .md is the rendering")
    mode.add_argument("--render-evidence", action="store_true", help="re-render the evidence .md from its .json; no network")
    args = parser.parse_args(argv)
    if args.check:
        errors = check()
        for error in errors:
            print(f"postrepair-snapshot-rehearsal: {error}", file=sys.stderr)
        print(f"postrepair-snapshot-rehearsal check: {'FAIL' if errors else 'ok'}")
        return 1 if errors else 0
    if args.render_evidence:
        evidence = json.loads((_ROOT / EVIDENCE_JSON).read_text())
        (_ROOT / EVIDENCE_MD).write_text(render(evidence))
        print(f"rendered {EVIDENCE_MD}")
        return 0
    evidence = rehearse(args.run)
    out_dir = _ROOT / EVIDENCE_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "rehearsal.json").write_text(json.dumps(evidence, indent=1, sort_keys=True) + "\n")
    (out_dir / "rehearsal.md").write_text(render(evidence))
    print(f"postrepair-snapshot-rehearsal: evidence written; rehearsal_holds={evidence['outcome']['rehearsal_holds']}")
    return 0 if evidence["outcome"]["rehearsal_holds"] else 1


if __name__ == "__main__":
    sys.exit(main())
