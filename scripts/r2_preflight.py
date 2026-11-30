"""Dry run of the blind second-rater workflow: everything that can be checked before a rater
sits down, with no frame shown and no answer asked for (`docs/R2-RUNBOOK.md`).

    python3 scripts/r2_preflight.py --rater <r2>                 # offline, seconds
    python3 scripts/r2_preflight.py --rater <r2> --images        # ...plus every frame's image bytes
    python3 scripts/r2_preflight.py --rater <r2> --manifest V2-EXTRA-117 --out /tmp/preflight.json

**What a dry run is here.** It runs the labelling CLI's own start-up gates and one session with
`--stop-after 0` against a scratch copy of the label store. That session opens and closes the
audit log and presents nothing: no image is fetched for display, no viewer opens, no prompt is
read, no label record is built. The scratch store is deleted afterwards. The rater's real
directory under `data/labels/` is hashed before and after and must be byte-identical; if the
directory does not exist yet, it must still not exist.

**What this never does.** It never writes under `data/labels/`, never prints a frame id or an
image, never reads an answer field of a label, never opens judge output, and never opens a
rater directory other than the one named. It produces no label, real or simulated. `--out`
refuses a path under `data/labels/`: a JSON file there matches the freeze pattern of
`scripts/check_frozen.py` and would be sealed as if it were a label store.

**Checks.** Each is `pass`, `fail`, `warn` or `not_applicable`. Exit status is 1 on a `fail`,
and under `--strict` on a `warn` too. `--images` needs the evaluation parquets (network on a
first run, then cached) and is the only check that does; without it the check is reported as
`not_applicable`, not as passed.

**Limits.** A passing dry run says the machine and the repository are ready. It says nothing
about whether the rater is blind, whether the clock is right, or whether the viewer shows the
frame the CLI just wrote (`docs/R2-RUNBOOK.md`, "Failure modes").
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

import human_labels_cli as cli_mod  # noqa: E402
import r2_audit as audit_mod  # noqa: E402

from vernier.labels.audit import AUDIT_LOG_NAME, ANSWER_FIELDS, AuditLog, AuditLogError, chain_problems, sha256_file  # noqa: E402
from vernier.models import PassType  # noqa: E402

EXPORT_SCHEMA = "vernier.r2_preflight/1"
MANIFESTS = audit_mod.MANIFESTS
Check = dict[str, Any]

# docs/PREREG-V2.md, "Raters": the first rater's store, and the id the adjudication pass uses.
R1_RATER = "caio"
ADJUDICATION_RATER = "adjudication"
# The manifest the first rater has already primary-labelled and does not relabel.
R1_LABELLED_MANIFEST = MANIFESTS[0]

# Paths whose uncommitted modification would mean the run is not on the committed tooling.
_TOOLING_PATHS: tuple[str, ...] = (
    *audit_mod.BLIND_SOURCES,
    "scripts/r2_audit.py",
    "scripts/r2_preflight.py",
    "scripts/build_v2_r2_manifests.py",
    "docs/RUBRIC.md",
    "docs/PREREG-V2.md",
    "data/membership",
)

_JPEG_MAGIC = b"\xff\xd8\xff"

_check = audit_mod._check
_skipped = audit_mod._skipped


def _tree_hashes(directory: Path) -> dict[str, str | None] | None:
    """`relative path -> sha256` for every file under `directory`, or `None` if it is absent."""
    if not directory.exists():
        return None
    return {
        str(path.relative_to(directory)): sha256_file(path)
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def _git(root: Path, *args: str) -> str | None:
    try:
        proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    except OSError:
        return None
    return proc.stdout if proc.returncode == 0 else None


# --- checks ------------------------------------------------------------------------------------


def frozen_lock_checks(root: Path) -> list[Check]:
    """`make check-frozen`'s two locks, run as the subprocesses the Makefile runs."""
    checks: list[Check] = []
    for name, argv in (
        ("frozen_lock", ["scripts/check_frozen.py"]),
        ("release_frozen_lock", ["scripts/build_release.py", "--check-frozen"]),
    ):
        if not (root / argv[0]).is_file() or _git(root, "rev-parse", "--git-dir") is None:
            checks.append(_skipped(name, "not a git checkout holding the freeze gate"))
            continue
        proc = subprocess.run([sys.executable, *argv], cwd=root, capture_output=True, text=True, check=False)
        problems = [] if proc.returncode == 0 else [line for line in (proc.stderr or proc.stdout).splitlines() if line][:10]
        checks.append(_check(name, problems, detail=" ".join(argv)))
    return checks


def rater_checks(root: Path, rater: str, manifest: str, pass_: PassType) -> list[Check]:
    problems: list[str] = []
    try:
        cli_mod._validate_rater_id(rater)
    except ValueError as exc:
        problems.append(str(exc))
    if rater == R1_RATER and manifest == R1_LABELLED_MANIFEST and pass_ == "primary":
        problems.append(
            f"{R1_RATER!r} is the first rater, who has already primary-labelled {manifest} and does not "
            "relabel it (docs/PREREG-V2.md, Raters)"
        )
    if rater == ADJUDICATION_RATER and manifest in MANIFESTS:
        problems.append(
            f"{ADJUDICATION_RATER!r} is the consensus pass's id; it runs on a manifest of disagreeing "
            "frames written by scripts/inter_rater_v2.py, not on a registered manifest"
        )
    return [_check("rater_id", problems, detail="a plain name, no model, not the first rater on frames already labelled")]


def tooling_checks(root: Path) -> tuple[list[Check], dict[str, Any]]:
    """The checkout is a commit, and the labelling path is that commit's bytes."""
    head = _git(root, "rev-parse", "HEAD")
    record: dict[str, Any] = {
        "commit": head.strip() if head else None,
        "cli_sha256": sha256_file(root / "scripts" / "human_labels_cli.py"),
        "rubric_sha256": sha256_file(root / "docs" / "RUBRIC.md"),
        "rubric_rev": cli_mod._RUBRIC_REV,
    }
    if head is None:
        return [_skipped("tooling_committed", "not a git checkout")], record
    dirty = _git(root, "status", "--porcelain", "--", *_TOOLING_PATHS)
    problems = [f"uncommitted change: {line.strip()}" for line in (dirty or "").splitlines() if line.strip()]
    check = _check("tooling_committed", problems[:10], warn=True, detail="labelling path, rubric, registration and manifests equal HEAD")
    return [check], record


def rubric_checks(root: Path) -> list[Check]:
    """The rubric the rater reads carries the revision the CLI stamps on every label."""
    text = (root / "docs" / "RUBRIC.md").read_text() if (root / "docs" / "RUBRIC.md").is_file() else ""
    problems = [] if cli_mod._RUBRIC_REV in text else [f"docs/RUBRIC.md does not carry revision {cli_mod._RUBRIC_REV}"]
    return [_check("rubric_revision", problems, detail=f"the CLI records rubric_rev {cli_mod._RUBRIC_REV}")]


def environment_checks() -> list[Check]:
    opener = "open" if shutil.which("open") else "xdg-open" if shutil.which("xdg-open") else None
    viewer = _check(
        "image_viewer",
        [] if opener else ["neither `open` nor `xdg-open` is on PATH: the CLI will print a file path for each frame instead of opening it"],
        warn=True,
        detail=opener or "",
    )
    scratch_problems: list[str] = []
    try:
        with tempfile.NamedTemporaryFile(dir=tempfile.gettempdir(), suffix=".jpg") as handle:
            handle.write(_JPEG_MAGIC)
    except OSError as exc:
        scratch_problems.append(f"cannot write the frame scratch file under {tempfile.gettempdir()}: {exc}")
    return [viewer, _check("scratch_writable", scratch_problems, detail="where the CLI writes the frame it shows")]


def order_record(root: Path, rater: str, manifest: str, pass_: PassType) -> dict[str, Any]:
    """A digest of this rater's seeded order. The order itself is not exported: it is frame ids,
    and a rater who reads the dry-run output must learn nothing about what comes when."""
    path = root / "data" / "membership" / f"{manifest}.json"
    frames = cli_mod._load_frame_manifest(path)
    order = cli_mod._manifest_order(frames, path, pass_, rater)
    return {
        "frames": len(frames),
        "order_sha256": hashlib.sha256("\n".join(frame.frame_id for frame in order).encode()).hexdigest(),
    }


def image_checks(root: Path, manifest: str, enabled: bool) -> list[Check]:
    """Every frame of the manifest resolves to JPEG bytes. Nothing is displayed or written."""
    if not enabled:
        return [_skipped("frame_images", "not run; pass --images (needs the evaluation parquets)")]
    frames = cli_mod._load_frame_manifest(root / "data" / "membership" / f"{manifest}.json")
    missing = 0
    not_jpeg = 0
    first_error = ""
    # The name the CLI itself calls, looked up on the CLI module rather than imported again.
    fetch = getattr(cli_mod, "image_bytes_for")  # noqa: B009
    for frame in frames:
        try:
            payload = fetch(frame)
        except Exception as exc:  # noqa: BLE001 -- any failure to fetch is the finding
            missing += 1
            first_error = first_error or f"{type(exc).__name__}: {str(exc)[:200]}"
            continue
        if not payload.startswith(_JPEG_MAGIC):
            not_jpeg += 1
    problems: list[str] = []
    if missing:
        problems.append(f"{missing} of {len(frames)} frames have no image bytes (first error: {first_error})")
    if not_jpeg:
        problems.append(f"{not_jpeg} of {len(frames)} frames returned bytes that are not a JPEG")
    return [_check("frame_images", problems, detail=f"{len(frames)} frames resolve to JPEG bytes")]


def store_state(root: Path, rater: str, manifest: str, pass_: PassType) -> tuple[list[Check], dict[str, Any]]:
    """Fresh start or resume, read from the rater's own directory and nothing else."""
    store_dir = root / "data" / "labels" / rater
    if not store_dir.is_dir():
        return [], {"state": "fresh", "files": {}}
    export: dict[str, Any] = {}
    checks = [c for c in audit_mod.store_checks(root, rater, export) if c["check"] != "rater_is_a_person"]
    progress = export.get("store", {}).get("manifests", {}).get(manifest, {}).get(pass_, {})
    record = {
        "state": "resume",
        "files": export.get("store", {}).get("files", {}),
        "labelled": progress.get("labelled"),
        "complete": progress.get("complete"),
    }
    return [dict(c, check=f"existing_store:{c['check']}") for c in checks], record


def rehearsal(root: Path, rater: str, manifest: str, pass_: PassType) -> tuple[list[Check], dict[str, Any]]:
    """One real CLI session with `--stop-after 0` on a scratch copy of the rater's store."""
    real_dir = root / "data" / "labels" / rater
    before = _tree_hashes(real_dir)
    manifest_path = root / "data" / "membership" / f"{manifest}.json"
    problems: list[str] = []
    record: dict[str, Any] = {}
    saved_root = cli_mod._LABEL_STORE_ROOT
    with tempfile.TemporaryDirectory(prefix="vernier-r2-dryrun-") as scratch:
        scratch_root = Path(scratch) / "labels"
        scratch_root.mkdir()
        if real_dir.is_dir():
            shutil.copytree(real_dir, scratch_root / rater)
        log = AuditLog(scratch_root / rater)
        try:
            events_before = len(log.read()) if log.path.is_file() else 0
        except AuditLogError:
            events_before = 0
        cli_mod._LABEL_STORE_ROOT = scratch_root
        captured = io.StringIO()
        try:
            with contextlib.redirect_stdout(captured), contextlib.redirect_stderr(captured):
                status: int | str | None = cli_mod.main(
                    ["--rater", rater, "--pass", pass_, "--frame-manifest", str(manifest_path), "--stop-after", "0"]
                )
        except SystemExit as exc:
            status = exc.code
        finally:
            cli_mod._LABEL_STORE_ROOT = saved_root
        record["cli_exit_status"] = status
        if status != 0:
            refusal = [line for line in captured.getvalue().splitlines() if line.strip()]
            problems.append(f"the CLI refused to start (exit {status}): {refusal[-1][:400] if refusal else 'no message'}")
        else:
            try:
                events = log.read()
            except AuditLogError as exc:
                events = []
                problems.append(f"the rehearsal's audit log does not read back: {exc}")
            problems += chain_problems(events)[:5]
            new = [str(event.get("event")) for event in events[events_before:]]
            record["events_written"] = new
            if new != ["session_start", "session_end"]:
                problems.append(f"expected a session_start and a session_end and nothing between, got {new}")
            start = events[events_before] if len(events) > events_before else {}
            record["manifest_sha256"] = start.get("manifest_sha256")
            record["n_done"] = start.get("n_done")
            record["n_pending"] = start.get("n_pending")
            scratch_before = {k: v for k, v in (before or {}).items() if k != AUDIT_LOG_NAME}
            scratch_after = {k: v for k, v in (_tree_hashes(scratch_root / rater) or {}).items() if k != AUDIT_LOG_NAME}
            if scratch_after != scratch_before:
                problems.append("the zero-frame session changed a file other than the audit log in the scratch store")
    checks = [_check("cli_rehearsal", problems, detail="start-up gates and a zero-frame session on a scratch store")]
    after = _tree_hashes(real_dir)
    untouched = [] if after == before else [f"{real_dir} changed during the dry run"]
    checks.append(_check("real_store_untouched", untouched, detail="data/labels/<rater>/ is byte-identical, or still absent"))
    return checks, record


# --- entry point -------------------------------------------------------------------------------


def preflight(
    root: Path = _ROOT, rater: str = "", manifest: str = MANIFESTS[0], pass_: PassType = "primary", images: bool = False
) -> dict[str, Any]:
    """The whole dry run as one JSON-ready record. Holds no answer field and no frame id."""
    if manifest not in MANIFESTS:
        raise ValueError(f"{manifest!r} is not a registered manifest ({', '.join(MANIFESTS)})")
    export: dict[str, Any] = {"schema": EXPORT_SCHEMA, "rater": rater, "manifest": manifest, "pass": pass_}
    saved_audit_root = audit_mod._ROOT
    audit_mod._ROOT = root
    try:
        checks = audit_mod.frozen_input_checks(root) + audit_mod.blinding_checks(root) + frozen_lock_checks(root)
        checks += rubric_checks(root)
        tooling, export["tooling"] = tooling_checks(root)
        checks += tooling
        id_checks = rater_checks(root, rater, manifest, pass_)
        checks += id_checks
        checks += environment_checks()
        frozen_ok = all(c["status"] != "fail" for c in checks if c["check"] in ("manifest_hashes", "manifests_blind"))
        if id_checks[0]["status"] == "fail" or not frozen_ok:
            checks.append(_skipped("cli_rehearsal", "not run: the rater id or the manifests failed above"))
            checks.append(_skipped("frame_images", "not run: the rater id or the manifests failed above"))
        else:
            export["order"] = order_record(root, rater, manifest, pass_)
            existing, export["store"] = store_state(root, rater, manifest, pass_)
            checks += existing
            rehearsed, export["rehearsal"] = rehearsal(root, rater, manifest, pass_)
            checks += rehearsed
            checks += image_checks(root, manifest, images)
    finally:
        audit_mod._ROOT = saved_audit_root
    export["checks"] = checks
    export["summary"] = {
        status: sum(1 for c in checks if c["status"] == status) for status in ("pass", "fail", "warn", "not_applicable")
    }
    leaked = audit_mod._answer_keys(export) | (set(export) & ANSWER_FIELDS)
    if leaked:
        raise RuntimeError(f"the preflight export would carry answer field(s) {sorted(leaked)}")
    return export


def _refuse_out(root: Path, out: Path) -> str | None:
    labels = (root / "data" / "labels").resolve()
    resolved = out.resolve()
    if resolved == labels or labels in resolved.parents:
        return f"--out {out} is under data/labels/: only the labelling CLI and the final audit export write there"
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rater", required=True, help="the id the rater will label under")
    parser.add_argument("--manifest", default=MANIFESTS[0], choices=list(MANIFESTS), help="registered manifest to rehearse")
    parser.add_argument("--pass", dest="pass_", default="primary", choices=["primary", "retest"])
    parser.add_argument("--images", action="store_true", help="also resolve every frame's image bytes (network on a first run)")
    parser.add_argument("--strict", action="store_true", help="exit 1 on a warn as well as on a fail")
    parser.add_argument("--out", type=Path, default=None, metavar="PATH", help="write the dry-run record as JSON; not under data/labels/")
    args = parser.parse_args(argv)

    if args.out is not None and (refusal := _refuse_out(_ROOT, args.out)) is not None:
        parser.error(refusal)
    export = preflight(_ROOT, args.rater, args.manifest, args.pass_, args.images)
    for check in export["checks"]:
        print(f"{check['status']:>14}  {check['check']}" + (f"  ({check['detail']})" if check["detail"] else ""))
        for problem in check["problems"]:
            print(f"{'':>16}- {problem}")
    store = export.get("store")
    if store is not None:
        print(
            f"store: {store['state']}"
            + (f", {store['labelled']} label(s) already on {args.manifest} ({args.pass_})" if store["state"] == "resume" else "")
        )
    if args.out is not None:
        args.out.write_text(json.dumps(export, indent=2, sort_keys=True) + "\n")
        print(f"wrote {args.out}")
    summary = export["summary"]
    failed = summary["fail"] + (summary["warn"] if args.strict else 0)
    print(
        f"r2-preflight: {summary['pass']} pass, {summary['fail']} fail, {summary['warn']} warn, "
        f"{summary['not_applicable']} not applicable -- no frame shown, no label written"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
