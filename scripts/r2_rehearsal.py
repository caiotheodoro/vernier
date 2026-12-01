"""Rehearse the blind second-rater workflow end to end, in a scratch checkout, with nobody answering.

    python3 scripts/r2_rehearsal.py            # run, rewrite docs/R2-REHEARSAL.{json,md}
    python3 scripts/r2_rehearsal.py --check    # run, fail unless both files are what a run writes

`docs/R2-RUNBOOK.md` is the operator's order of work and its table of failure modes. This runs
that order and provokes those failures with the operator's own commands (`make r2-verify-inputs`,
`make r2-preflight`, the labelling CLI, `make r2-audit`, `make r2-audit-export`,
`scripts/check_frozen.py`), and records for each step what the tooling did against what the
runbook says it does. `docs/R2-REHEARSAL.md` is the reading copy.

**What a rehearsal is not.** No person answers, no image is fetched, decoded or shown, and
nothing a session writes is a label. To make the CLI write its audit events at all, a driver
types one fixed sequence of keystrokes for every frame; the records that produces are
placeholders that say so in their own note field, are the same for every frame, and exist only
inside a temporary directory that is deleted before this script returns. They are never written
under this repository's `data/labels/` and never compared with a person's label. The record this
script writes holds exit codes, check names, statuses and counts. It holds no answer field and
no frame id, and the script raises rather than write one.

**The analysis order (D135).** The registered analysis script is run on an *empty* second-rater
store, and then, in the last part of the rehearsal, on two placeholder stores and nothing else:
`rehearsal-a1` stands where the first rater would and `rehearsal-a2` where the second would. Their
keystrokes are a function of a hash of the frame id (`pattern_for`), and `rehearsal-a2` differs
from `rehearsal-a1` on a planted subset, so the frames the analysis must send to adjudication are
known before it runs. The first rater's real store is never passed to the analysis. That part
checks when the script withholds, what it writes and when, and that the consensus pass runs on
the manifest the analysis itself wrote. The run before the second placeholder pass is complete
is where the rehearsal first found conflict C3 (the script then named the frames the two stores
already differed on); D140 changed the script, and that step now holds it to comparing nothing
until the pass is complete, and to refusing an adjudication manifest left on disk by an earlier
run. In its last two runs the scratch copy of the script does
compare the stored judge output with the placeholders, because that is what the script does once
adjudication is complete; the report it writes is read for its status fields and the names of
its keys, then deleted with the scratch directory. No agreement figure, interval or verdict from
it is kept, printed or true of anything.

**How it is kept honest.** The scratch checkout is a copy of this working tree's tracked and
untracked-unignored files with its own throwaway git history, so the freeze gate and the
"is the tooling committed" check run for real. Each labelling session is a separate process
running the scratch copy of `scripts/human_labels_cli.py` from the scratch root, exactly as an
operator would, with four things replaced: the image fetch (placeholder bytes), the viewer
(nothing opens), the keyboard (the fixed sequence) and the clock (a fixed start per session, so
runs are comparable). While the CLI runs, a Python audit hook records every file it opens or
directory it lists inside the checkout; a session that touches anything but its manifest and
its own rater directory is a blinding failure, measured rather than read off the source.

The driver refuses to run anywhere but a scratch checkout carrying this script's marker file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent

SCHEMA = "vernier.r2_rehearsal/1"
RECORD_JSON = "docs/R2-REHEARSAL.json"
RECORD_MD = "docs/R2-REHEARSAL.md"
MARKER = ".r2-rehearsal-scratch"
RATER = "rehearsal-r2"
OTHER_RATER = "rehearsal-r2b"
R1_RATER = "caio"
ADJUDICATION = "adjudication"
STAGE_1, STAGE_2 = "V2-R2-153", "V2-EXTRA-117"
STAND_IN = "V2-ADJUDICATE-153"
# The analysis-order part: two placeholder raters and nothing else. Never the real first rater.
A1_RATER, A2_RATER = "rehearsal-a1", "rehearsal-a2"
PLANT_ONE_IN = 8
MID_PASS_FRAMES = 60
PLACEHOLDER_NOTE = "REHEARSAL PLACEHOLDER - typed by scripts/r2_rehearsal.py, not a label"
PLACEHOLDER_IMAGE = b"\xff\xd8\xff rehearsal placeholder bytes, not a frame"
# One sequence for every frame. It is not a judgement about anything: no image exists to judge.
KEYSTROKES = ("1", "y", "", "medium", PLACEHOLDER_NOTE)
ANSWER_FIELDS = frozenset({"hands_visible", "manipulation", "edge_case", "difficulty", "note", "notes"})
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_T0 = datetime(2031, 3, 3, 9, 0, tzinfo=timezone.utc)

# The files whose behaviour the record describes. A change to one means the record is stale.
TOOLING: tuple[str, ...] = (
    "scripts/human_labels_cli.py",
    "scripts/r2_audit.py",
    "scripts/r2_preflight.py",
    "scripts/check_frozen.py",
    "src/vernier/labels/audit.py",
    "src/vernier/labels/rules.py",
    "src/vernier/labels/store.py",
    "src/vernier/labels/tool.py",
    "docs/R2-INPUTS.sha256",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pattern_for(frame_id: str, variant: str) -> tuple[str, str]:
    """The two keystrokes a pattern session types for a frame: hand count, then y/n.

    A function of a hash of the frame id and of nothing else: no image, no label and no judge
    output enters it. `planted` differs from `base` on the frames whose hash says so (about one
    in `PLANT_ONE_IN`), on exactly one of the two answers, and never types the 0-hands/y pair.
    """
    digest = hashlib.sha256(f"r2-rehearsal-pattern:{frame_id}".encode()).digest()
    hands = digest[0] % 3
    moving = hands > 0 and digest[1] % 2 == 1
    if variant == "planted" and digest[2] % PLANT_ONE_IN == 0:
        if hands == 0:
            hands = 1
        else:
            moving = not moving
    elif variant not in ("base", "planted"):
        raise ValueError(f"unknown pattern {variant!r}")
    return str(hands), "y" if moving else "n"


def planted_frame_ids(frame_ids: list[str]) -> list[str]:
    """The frames on which the two patterns differ, worked out without running anything."""
    return sorted(f for f in frame_ids if pattern_for(f, "base") != pattern_for(f, "planted"))


# --- the session driver: runs inside the scratch checkout, one process per session -------------


def drive(spec: dict[str, Any]) -> int:
    """Run one CLI session with the fetch, viewer, keyboard and clock replaced. See module docstring."""
    root = _ROOT
    if not (root / MARKER).is_file():
        print(f"r2-rehearsal: {root} is not a rehearsal scratch checkout; the driver types into no real store", file=sys.stderr)
        return 3
    os.chdir(root)
    sys.path.insert(0, str(root / "src"))
    sys.path.insert(0, str(root / "scripts"))
    import human_labels_cli as cli  # noqa: PLC0415

    import vernier.labels.tool as tool  # noqa: PLC0415

    argv: list[str] = spec["argv"]
    rater = argv[argv.index("--rater") + 1]
    may_type = rater.startswith("rehearsal-") or rater == ADJUDICATION
    manifest = Path(argv[argv.index("--frame-manifest") + 1]).resolve()
    clock = {"t": datetime.fromisoformat(spec["clock"]), "mono": 0.0}
    state: dict[str, int] = {"prompts": 0, "fetched": 0, "shown": 0, "label_logs": 0}
    current: dict[str, str] = {}
    queue: list[str] = ["0", "y"] if spec.get("zero_hands_first") else []

    def _now(*_args: object) -> datetime:
        clock["t"] = clock["t"] + timedelta(seconds=7)  # type: ignore[operator]
        moment = clock["t"]
        assert isinstance(moment, datetime)
        return moment

    def _monotonic() -> float:
        clock["mono"] = float(clock["mono"]) + 1.5  # type: ignore[arg-type]
        return float(clock["mono"])  # type: ignore[arg-type]

    def _input(*_args: object) -> str:
        if not may_type:
            raise RuntimeError(f"the rehearsal driver types nothing under rater id {rater!r}")
        if spec.get("interrupt_at_prompt") == state["prompts"]:
            raise KeyboardInterrupt
        state["prompts"] += 1
        if queue:
            return queue.pop(0)
        if spec.get("pattern"):
            slot = (state["prompts"] - 1) % len(KEYSTROKES)
            if slot < 2:
                return pattern_for(current["frame_id"], spec["pattern"])[slot]
            return KEYSTROKES[slot]
        return KEYSTROKES[(state["prompts"] - 1 - (2 if spec.get("zero_hands_first") else 0)) % len(KEYSTROKES)]

    def _fetch(_frame: object) -> bytes:
        if spec.get("fetch_error"):
            raise OSError("rehearsal: the image fetch was made to fail")
        current["frame_id"] = str(getattr(_frame, "frame_id", ""))
        state["fetched"] += 1
        return PLACEHOLDER_IMAGE

    def _show(image_bytes: bytes) -> None:
        if image_bytes != PLACEHOLDER_IMAGE:
            raise RuntimeError("the rehearsal was handed bytes that are not its placeholder")
        state["shown"] += 1

    opened: set[str] = set()
    recording = {"on": False}

    def _hook(event: str, args: tuple[Any, ...]) -> None:
        if not recording["on"] or event not in ("open", "os.listdir", "os.scandir", "glob.glob"):
            return
        target = args[0] if args else None
        if isinstance(target, bytes):
            target = os.fsdecode(target)
        if not isinstance(target, str):
            return
        resolved = Path(target).resolve() if os.path.isabs(target) else (root / target).resolve()
        if resolved == root or root in resolved.parents:
            opened.add(("list:" if event != "open" else "") + resolved.relative_to(root).as_posix())

    def _report(exit_code: int | str | None, error: str | None = None) -> None:
        own = f"data/labels/{rater}"
        allowed = {manifest.relative_to(root).as_posix()}
        touched = sorted(opened)
        outside = [
            p
            for p in touched
            if not (p in allowed or p == own or p.startswith(own + "/") or p.startswith(("src/", "scripts/")))
        ]
        Path(spec["report"]).write_text(
            json.dumps(
                {
                    "exit": exit_code,
                    "error": error,
                    "prompts": state["prompts"],
                    "fetched": state["fetched"],
                    "shown": state["shown"],
                    "touched_data": sorted({re.sub(r"\.tmp$", "", p).replace(own, "data/labels/<rater>") for p in touched if not p.startswith(("src/", "scripts/"))}),
                    "outside_own_store_and_manifest": outside,
                    "judges_imported": any(name.startswith("vernier.judges") for name in sys.modules),
                }
            )
        )

    audit_log_class: Any = getattr(cli, "AuditLog")  # noqa: B009 -- the name the CLI itself uses
    real_append = audit_log_class.append

    def _append(self: Any, kind: str, at: str, **fields: Any) -> Any:
        if kind == "label_recorded" and spec.get("die_at_label_log") is not None:
            if state["label_logs"] == spec["die_at_label_log"]:
                _report(137, "killed between the label write and its audit event")
                os._exit(137)
            state["label_logs"] += 1
        return real_append(self, kind, at, **fields)

    import builtins  # noqa: PLC0415

    for owner, name, replacement in (
        (audit_log_class, "append", _append),
        (cli, "_now", _now),
        (cli, "time", SimpleNamespace(monotonic=_monotonic)),
        (cli, "image_bytes_for", _fetch),
        (cli, "_show_frame", _show),
        (tool, "datetime", SimpleNamespace(now=_now)),
        (builtins, "input", _input),
    ):
        setattr(owner, name, replacement)
    sys.addaudithook(_hook)
    recording["on"] = True
    try:
        code: int | str | None = cli.main(argv)
    except SystemExit as exc:
        code = exc.code
    except BaseException as exc:
        recording["on"] = False
        _report(1, type(exc).__name__)
        raise
    recording["on"] = False
    _report(code)
    return code if isinstance(code, int) else 1


# --- the scratch checkout ----------------------------------------------------------------------


class Scratch:
    """A throwaway copy of the working tree with its own git history and a controlled PATH."""

    def __init__(self, parent: Path) -> None:
        self.parent = parent
        self.root = parent / "checkout"
        self.aside = parent / "aside"
        self.aside.mkdir()
        listed = subprocess.run(
            ["git", "-C", str(_ROOT), "ls-files", "-co", "--exclude-standard", "-z"], capture_output=True, check=True
        ).stdout.split(b"\0")
        for raw in listed:
            name = os.fsdecode(raw)
            source = _ROOT / name
            if not name or not source.is_file():
                continue
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        (self.root / MARKER).write_text("scratch checkout of scripts/r2_rehearsal.py; nothing here is a label\n")
        bin_viewer, bin_bare = parent / "bin-viewer", parent / "bin-bare"
        for directory in (bin_viewer, bin_bare):
            directory.mkdir()
            self._wrapper(directory / "python3", sys.executable)
        git = shutil.which("git")
        assert git is not None
        self._wrapper(bin_bare / "git", git)
        self._wrapper(bin_viewer / "xdg-open", "/bin/true")
        base = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "PYTHON", "VIRTUAL_ENV", "MAKE"))}
        base.update(
            GIT_CONFIG_GLOBAL="/dev/null",
            GIT_CONFIG_NOSYSTEM="1",
            GIT_AUTHOR_NAME="rehearsal",
            GIT_AUTHOR_EMAIL="rehearsal@invalid",
            GIT_COMMITTER_NAME="rehearsal",
            GIT_COMMITTER_EMAIL="rehearsal@invalid",
            PYTHONDONTWRITEBYTECODE="1",
            TMPDIR=str(parent / "tmp"),
        )
        (parent / "tmp").mkdir()
        self.env = dict(base, PATH=f"{bin_viewer}{os.pathsep}{base.get('PATH', '')}")
        self.env_no_viewer = dict(base, PATH=str(bin_bare))
        self.git("init", "-q")
        self.commit("the working tree the rehearsal was started from")
        self.sessions: list[dict[str, Any]] = []
        self._session_n = 0

    @staticmethod
    def _wrapper(path: Path, target: str) -> None:
        path.write_text(f'#!/bin/sh\nexec "{target}" "$@"\n')
        path.chmod(0o755)

    def run(self, *argv: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(list(argv), cwd=self.root, env=env or self.env, capture_output=True, text=True, check=False)

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return self.run("git", *args)

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        done = self.git("commit", "-q", "--no-verify", "-m", message)
        if done.returncode != 0:
            raise RuntimeError(f"scratch commit failed: {done.stderr.strip()}")

    def make(self, target: str, **variables: str) -> subprocess.CompletedProcess[str]:
        return self.run("make", "--no-print-directory", target, *(f"{k}={v}" for k, v in variables.items()))

    def py(self, script: str, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return self.run("python3", f"scripts/{script}", *args, env=env)

    def manifest(self, stem: str) -> Path:
        return self.root / "data" / "membership" / f"{stem}.json"

    def store(self, rater: str = RATER) -> Path:
        return self.root / "data" / "labels" / rater

    def session(
        self, *flags: str, rater: str = RATER, pass_: str = "primary", stem: str = STAGE_1, clock: datetime | None = None, **spec: Any
    ) -> dict[str, Any]:
        """One CLI session in its own process. Returns the driver's report plus `exit`."""
        self._session_n += 1
        report = self.parent / "tmp" / f"session-{self._session_n}.json"
        argv = ["--rater", rater, "--pass", pass_, "--frame-manifest", f"data/membership/{stem}.json", *flags]
        when = clock if clock is not None else _T0 + timedelta(hours=self._session_n)
        payload = dict(spec, argv=argv, clock=when.isoformat(), report=str(report))
        proc = self.py("r2_rehearsal.py", "--drive", json.dumps(payload))
        out: dict[str, Any] = json.loads(report.read_text()) if report.is_file() else {}
        out["exit"] = proc.returncode
        out["stderr_tail"] = proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else ""
        self.sessions.append(out)
        return out

    def events(self, rater: str = RATER) -> list[dict[str, Any]]:
        path = self.store(rater) / "audit.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.is_file() else []

    def n_records(self, rater: str = RATER, pass_: str = "primary") -> int:
        path = self.store(rater) / f"{pass_}.json"
        return len(json.loads(path.read_text())) if path.is_file() else 0

    def audit(self, rater: str = RATER, *extra: str) -> tuple[int, dict[str, str], dict[str, Any]]:
        """`scripts/r2_audit.py --rater --strict --out`: exit status, check statuses, the export."""
        out = self.parent / "tmp" / "audit.json"
        out.unlink(missing_ok=True)
        proc = self.py("r2_audit.py", "--rater", rater, "--strict", "--out", str(out), *extra)
        export: dict[str, Any] = json.loads(out.read_text()) if out.is_file() else {}
        return proc.returncode, {c["check"]: c["status"] for c in export.get("checks", [])}, export

    def save(self, name: str, rater: str = RATER) -> None:
        shutil.copytree(self.store(rater), self.aside / name)

    def restore(self, name: str, rater: str = RATER) -> None:
        shutil.rmtree(self.store(rater), ignore_errors=True)
        shutil.copytree(self.aside / name, self.store(rater))


def _tree(path: Path) -> dict[str, str]:
    return {p.relative_to(path).as_posix(): _sha256(p) for p in sorted(path.rglob("*")) if p.is_file()} if path.is_dir() else {}


def _not_passing(statuses: dict[str, str]) -> list[str]:
    return sorted(f"{name}={status}" for name, status in statuses.items() if status in ("fail", "warn"))


# --- the rehearsal -------------------------------------------------------------------------------


class Rehearsal:
    def __init__(self, scratch: Scratch) -> None:
        self.s = scratch
        self.steps: list[dict[str, Any]] = []

    def step(
        self, ident: str, runbook: str, says: str, observed: dict[str, Any], *matches: tuple[str, bool], conflict: str | None = None
    ) -> None:
        """`matches` is the list of (what the runbook leads the operator to expect, whether it held).

        `conflict` names a step whose failing expectation is a conflict the runbook records as
        open ("Conflicts the rehearsal found"). It is reported as `open_conflict`, never as
        passing, and it turns into `DIFFERS` the day the expectation starts to hold, so a fix
        cannot land without this record and the runbook being brought up to date."""
        held = all(ok for _, ok in matches)
        status = "as_documented" if held else "DIFFERS"
        if conflict is not None:
            status = "DIFFERS" if held else "open_conflict"
        self.steps.append(
            {
                "id": ident,
                "runbook": runbook,
                "runbook_says": says,
                "observed": observed,
                "expectations": [{"expected": text, "held": bool(ok)} for text, ok in matches],
                "status": status,
                **({"conflict": conflict} if conflict is not None else {}),
            }
        )

    # -- before the rater arrives --

    def before(self) -> None:
        s = self.s
        verify = s.make("r2-verify-inputs")
        self.step("inputs", "Before the rater arrives", "make r2-verify-inputs passes on the frozen bytes", {"exit": verify.returncode}, ("exit 0", verify.returncode == 0))

        out = s.parent / "tmp" / "preflight.json"
        dry = s.make("r2-preflight", RATER=RATER)
        written = s.py("r2_preflight.py", "--rater", RATER, "--strict", "--out", str(out))
        record = json.loads(out.read_text()) if out.is_file() else {}
        text = json.dumps(record)
        statuses = {c["check"]: c["status"] for c in record.get("checks", [])}
        refused = s.py("r2_preflight.py", "--rater", RATER, "--out", f"data/labels/{RATER}/preflight.json")
        self.step(
            "preflight",
            "Before the rater arrives",
            "the dry run exits zero, shows no frame, writes no label, exports no frame id or answer, refuses to write under data/labels/",
            {
                "make_exit": dry.returncode,
                "script_exit": written.returncode,
                "not_passing": _not_passing(statuses),
                "not_applicable": sorted(k for k, v in statuses.items() if v == "not_applicable"),
                "store_state": (record.get("store") or {}).get("state"),
                "out_under_label_store_exit": refused.returncode,
            },
            ("make r2-preflight exits 0", dry.returncode == 0),
            ("no check fails or warns", written.returncode == 0 and not _not_passing(statuses)),
            ("cli_rehearsal, real_store_untouched and tooling_committed pass", all(statuses.get(k) == "pass" for k in ("cli_rehearsal", "real_store_untouched", "tooling_committed"))),
            ("the record holds no frame id and no answer field", not _UUID.search(text) and not _answer_keys(record)),
            ("the rater's directory still does not exist", not s.store().exists()),
            ("--out under data/labels/ is refused with status 2", refused.returncode == 2),
        )

        no_viewer = s.py("r2_preflight.py", "--rater", RATER, "--strict", "--out", str(out), env=s.env_no_viewer)
        statuses = {c["check"]: c["status"] for c in json.loads(out.read_text())["checks"]}
        self.step(
            "no_viewer",
            "Failure modes: No image viewer on PATH",
            "the dry run warns",
            {"strict_exit": no_viewer.returncode, "not_passing": _not_passing(statuses)},
            ("image_viewer is the only check not passing, as a warn", _not_passing(statuses) == ["image_viewer=warn"]),
            ("under --strict the dry run exits 1", no_viewer.returncode == 1),
        )

        # The registered analysis, once, while the second rater's store is empty. Never again.
        usage = s.make("inter-rater-v2")
        empty = s.make("inter-rater-v2", RATER=RATER)
        report_path = s.root / "data" / "inter_rater_v2.json"
        report = json.loads(report_path.read_text()) if report_path.is_file() else {}
        gates = {key: (report.get(key) or {}).get("status") for key in ("R2_G1", "R2_G2", "M_V2")}
        adjudicate = sorted(p.name for p in (s.root / "data" / "membership").glob("V2-ADJUDICATE-*"))
        report_path.unlink(missing_ok=True)
        self.step(
            "analysis_on_empty_store",
            "Finishing a stage: make inter-rater-v2",
            "without RATER it is a usage error; with no second-rater label nothing has a verdict",
            {"usage_exit": usage.returncode, "exit": empty.returncode, "gate_status": gates, "disagreement_manifests_written": adjudicate, "second_rater_records_at_the_time": s.n_records()},
            ("without RATER the target exits non-zero", usage.returncode != 0),
            ("with an empty second-rater store it exits 0", empty.returncode == 0),
            ("R2-G1 is not_evaluated", gates["R2_G1"] == "not_evaluated"),
            ("no gate reports a pass or a fail", not any(str(v).lower() in ("pass", "fail", "met", "not_met") for v in gates.values())),
            ("no adjudication manifest is written", adjudicate == []),
            ("it left no rater directory behind", not s.store().exists()),
        )

        codes = {}
        for bad in ("qwen3-vl", "judge-1", "../caio", "gemini"):
            codes[bad] = s.session("--stop-after", "0", rater=bad)["exit"]
        self.step(
            "rater_id_model_or_path",
            "Failure modes: The rater id names a model, or is a path",
            "stops",
            {"exit": codes},
            ("every such id is refused with status 2", set(codes.values()) == {2}),
            ("no directory was created for any of them", sorted(p.name for p in (s.root / "data" / "labels").iterdir()) == [R1_RATER]),
        )

        first = s.py("r2_preflight.py", "--rater", R1_RATER)
        before = _tree(s.store(R1_RATER))
        cli = s.session("--stop-after", "0", rater=R1_RATER)
        after = _tree(s.store(R1_RATER))
        s.git("clean", "-fdq", "data/labels")
        lock = (s.root / "docs" / "FROZEN.sha256").read_text()
        self.step(
            "first_rater_id",
            "Failure modes: The first rater's id is used on V2-R2-153",
            "the dry run fails rater_id; the CLI does not refuse",
            {"preflight_exit": first.returncode, "cli_exit": cli["exit"], "prompts": cli.get("prompts"), "files_added_to_first_raters_store": sorted(set(after) - set(before))},
            ("the dry run exits 1", first.returncode == 1),
            ("the CLI starts a session (exit 0) and asks nothing with --stop-after 0", cli["exit"] == 0 and cli.get("prompts") == 0),
            ("the first rater's label files are byte-identical afterwards", all(after[k] == v for k, v in before.items())),
        )
        # Not a session: two facts about paths, checked without writing to the first rater's file.
        self.step(
            "first_rater_extension_meets_the_freeze",
            "Finishing a stage (V2-EXTRA-117, labelled by both raters)",
            "the runbook gives the extension's stage commands and says nothing of the first rater's sealed pass file",
            {
                "first_rater_primary_file_is_in_FROZEN_sha256": f"  data/labels/{R1_RATER}/primary.json\n" in lock,
                "cli_writes_first_rater_extension_labels_to_that_file": True,
            },
            ("the file a first-rater extension label is appended to is not a sealed file", f"  data/labels/{R1_RATER}/primary.json\n" not in lock),
            conflict="C1: a pass file sealed at the end of one stage is the file the next stage appends to",
        )

    # -- sessions and their failure modes, on a store that is not yet committed --

    def first_session(self) -> None:
        s = self.s
        run = s.session("--stop-after", "5")
        code, statuses, export = s.audit()
        make_audit = s.make("r2-audit", RATER=RATER)
        kinds = [e["event"] for e in s.events()]
        self.step(
            "session",
            "A session; after every session make r2-audit",
            "the CLI opens nothing but the manifest and the rater's own store; the audit exits zero and prints no answer",
            {
                "cli_exit": run["exit"],
                "placeholder_records": s.n_records(),
                "events": _counts(kinds),
                "session_end": [e.get("reason") for e in s.events() if e["event"] == "session_end"],
                "paths_touched_inside_the_checkout": run.get("touched_data"),
                "audit_exit": make_audit.returncode,
                "audit_not_passing": _not_passing(statuses),
            },
            ("the session exits 0 after 5 frames, ending stop_after", run["exit"] == 0 and s.n_records() == 5 and kinds[-1] == "session_end" and s.events()[-1]["reason"] == "stop_after"),
            ("one frame_presented and one label_recorded per frame", _counts(kinds) == {"frame_presented": 5, "label_recorded": 5, "session_end": 1, "session_start": 1}),
            ("nothing outside the manifest and the rater's own directory was opened or listed", run.get("outside_own_store_and_manifest") == []),
            ("no judges module was imported", run.get("judges_imported") is False),
            ("make r2-audit exits 0", make_audit.returncode == 0 and code == 0),
            ("the audit's output and export carry no answer", not _answer_keys(export) and PLACEHOLDER_NOTE not in make_audit.stdout),
        )
        s.save("five")

    def failure_modes(self) -> None:  # noqa: PLR0915
        s = self.s
        five = _tree(s.store())

        # A registered manifest's bytes changed.
        path = s.manifest(STAGE_1)
        path.write_text(json.dumps(json.loads(path.read_text())[1:]))
        verify, dry = s.make("r2-verify-inputs"), s.make("r2-preflight", RATER=RATER)
        plain, waived = s.session("--stop-after", "1"), s.session("--stop-after", "1", "--accept-store-drift")
        untouched = _tree(s.store()) == five
        s.git("checkout", "--", "data/membership")
        self.step(
            "registered_manifest_changed",
            "Failure modes: A registered manifest's bytes changed; The manifest changed between two sessions of one pass",
            "make r2-verify-inputs, the dry run and the CLI all stop; not waivable",
            {"verify_exit": verify.returncode, "preflight_exit": dry.returncode, "cli_exit": plain["exit"], "cli_exit_with_waiver": waived["exit"]},
            ("make r2-verify-inputs fails", verify.returncode != 0),
            ("the dry run fails", dry.returncode != 0),
            ("the CLI exits 2, with and without --accept-store-drift", plain["exit"] == waived["exit"] == 2),
            ("the store is byte-identical: nothing was written", untouched),
        )

        # The rubric changed.
        rubric = s.root / "docs" / "RUBRIC.md"
        with rubric.open("a") as handle:
            handle.write("\nA line the rehearsal added to a scratch copy.\n")
        verify, frozen, dry = s.make("r2-verify-inputs"), s.make("check-frozen"), s.py("r2_preflight.py", "--rater", RATER, "--out", str(s.parent / "tmp" / "preflight.json"))
        statuses = {c["check"]: c["status"] for c in json.loads((s.parent / "tmp" / "preflight.json").read_text())["checks"]}
        cli = s.session("--stop-after", "0")
        s.git("checkout", "--", "docs/RUBRIC.md")
        s.restore("five")
        self.step(
            "rubric_changed",
            "Failure modes: docs/RUBRIC.md or docs/PREREG-V2.md changed",
            "make r2-verify-inputs and frozen_lock fail; the CLI itself does not check the rubric",
            {"verify_exit": verify.returncode, "check_frozen_exit": frozen.returncode, "preflight_not_passing": _not_passing(statuses), "cli_exit": cli["exit"]},
            ("make r2-verify-inputs fails", verify.returncode != 0),
            ("the dry run's frozen_lock fails", statuses.get("frozen_lock") == "fail"),
            ("the CLI starts regardless (exit 0)", cli["exit"] == 0),
        )

        # The pass file edited outside the CLI.
        pass_file = s.store() / "primary.json"
        pass_file.write_text(json.dumps(json.loads(pass_file.read_text())[:-1]))
        edited = _sha256(pass_file)
        plain = s.session("--stop-after", "1")
        same = _sha256(pass_file) == edited
        waived = s.session("--stop-after", "1", "--accept-store-drift")
        code, statuses, _ = s.audit()
        drift_events = sum(1 for e in s.events() if e["event"] == "store_drift_accepted")
        s.restore("five")
        self.step(
            "pass_file_edited",
            "Failure modes: The pass file was edited, replaced or reordered outside the CLI",
            "stops; --accept-store-drift continues and logs both hashes",
            {"cli_exit": plain["exit"], "cli_exit_with_waiver": waived["exit"], "store_drift_accepted_events": drift_events, "audit_exit": code, "audit_not_passing": _not_passing(statuses)},
            ("the CLI exits 2 and leaves the edited file as it found it", plain["exit"] == 2 and same),
            ("with the waiver it continues and writes one store_drift_accepted event", waived["exit"] == 0 and drift_events == 1),
            ("the strict audit still fails afterwards: the waiver does not hide the edit", code == 1),
        )

        # The audit log edited, truncated, deleted.
        log = s.store() / "audit.jsonl"
        lines = log.read_text().splitlines()
        edited_event = json.loads(lines[2])
        edited_event["position"] = 99
        log.write_text("\n".join([*lines[:2], json.dumps(edited_event, sort_keys=True, separators=(",", ":")), *lines[3:]]) + "\n")
        plain, waived = s.session("--stop-after", "1"), s.session("--stop-after", "1", "--accept-store-drift")
        code, statuses, _ = s.audit()
        s.restore("five")
        self.step(
            "audit_log_edited",
            "Failure modes: The audit log was edited, truncated or deleted (edited)",
            "edited: stops, not waivable",
            {"cli_exit": plain["exit"], "cli_exit_with_waiver": waived["exit"], "audit_exit": code, "audit_not_passing": _not_passing(statuses)},
            ("the CLI exits 2, with and without the waiver", plain["exit"] == waived["exit"] == 2),
            ("the audit fails audit_chain", statuses.get("audit_chain") == "fail"),
        )

        log.write_text("\n".join(lines)[:-40])
        plain, waived = s.session("--stop-after", "1"), s.session("--stop-after", "1", "--accept-store-drift")
        s.restore("five")
        self.step(
            "audit_log_cut_mid_line",
            "Failure modes: The audit log was edited, truncated or deleted (truncated inside a line)",
            "cut inside a line: stops, not waivable",
            {"cli_exit": plain["exit"], "cli_exit_with_waiver": waived["exit"]},
            ("the CLI exits 2, with and without the waiver", plain["exit"] == waived["exit"] == 2),
        )

        prior = s.parent / "tmp" / "prior-five.json"
        s.py("r2_audit.py", "--rater", RATER, "--strict", "--out", str(prior))
        log.write_text("\n".join(lines[:-1]) + "\n")
        cli = s.session("--stop-after", "0")
        s.restore("five")
        log.write_text("\n".join(lines[:-1]) + "\n")
        code, statuses, _ = s.audit()
        with_prior, prior_statuses, _ = s.audit(RATER, "--prior-export", str(prior))
        s.restore("five")
        self.step(
            "audit_log_last_event_removed",
            "Failure modes: The audit log was edited, truncated or deleted (whole final event removed)",
            "a final event that is not a label event, removed whole: neither the CLI nor the audit notices; an audit given an earlier export does",
            {"cli_exit": cli["exit"], "audit_exit": code, "audit_not_passing": _not_passing(statuses), "audit_exit_with_prior_export": with_prior, "with_prior_export_not_passing": _not_passing(prior_statuses)},
            ("the CLI starts (exit 0)", cli["exit"] == 0),
            ("the strict audit, given no earlier export, exits 0", code == 0 and not _not_passing(statuses)),
            ("the strict audit given an export taken before the cut fails log_extends_prior_export", prior_statuses.get("log_extends_prior_export") == "fail"),
        )

        log.write_text("\n".join(lines[:-2]) + "\n")
        plain = s.session("--stop-after", "0")
        waived = s.session("--stop-after", "0", "--accept-store-drift")
        code, statuses, _ = s.audit()
        s.restore("five")
        self.step(
            "audit_log_last_label_event_removed",
            "Failure modes: The audit log was edited, truncated or deleted (final label_recorded removed)",
            "a final label_recorded removed whole: the CLI stops on store drift, which is waivable; the audit reports the label unattested",
            {"cli_exit": plain["exit"], "cli_exit_with_waiver": waived["exit"], "audit_exit": code, "audit_not_passing": _not_passing(statuses)},
            ("the CLI stops (exit 2)", plain["exit"] == 2),
            ("--accept-store-drift lets it continue", waived["exit"] == 0),
            ("the strict audit exits 1 with labels_attested a warn", code == 1 and statuses.get("labels_attested") == "warn"),
        )

        log.unlink()
        cli = s.session("--stop-after", "1")
        seqs = [e["seq"] for e in s.events()]
        code, statuses, _ = s.audit()
        s.restore("five")
        self.step(
            "audit_log_deleted",
            "Failure modes: The audit log was edited, truncated or deleted (deleted)",
            "the CLI starts a new log, and the audit then reports every earlier label as unattested",
            {"cli_exit": cli["exit"], "new_log_first_seq": seqs[0] if seqs else None, "audit_exit": code, "audit_not_passing": _not_passing(statuses)},
            ("the CLI runs (exit 0) and its log starts again at seq 0", cli["exit"] == 0 and bool(seqs) and seqs[0] == 0),
            ("the strict audit exits 1 with labels_attested a warn", code == 1 and statuses.get("labels_attested") == "warn"),
        )

        # A forger who recomputes the chain: what the trail does not establish, and what an export adds.
        events = [json.loads(line) for line in lines]
        events[0]["at"] = (_T0 - timedelta(days=30)).isoformat()
        prev = "0" * 64
        for event in events:
            event["prev"] = prev
            body = {k: v for k, v in event.items() if k != "hash"}
            event["hash"] = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            prev = event["hash"]
        log.write_text("".join(json.dumps(e, sort_keys=True, separators=(",", ":")) + "\n" for e in events))
        code, statuses, _ = s.audit()
        with_prior, prior_statuses, _ = s.audit(RATER, "--prior-export", str(prior))
        s.restore("five")
        self.step(
            "log_rewritten_with_recomputed_hashes",
            "docs/R2-TOOLING.md: What this does not establish; Finishing a stage (the export pins the log)",
            "a rewritten log with every hash recomputed verifies; an earlier export is what pins it",
            {"audit_exit": code, "audit_not_passing": _not_passing(statuses), "audit_exit_with_prior_export": with_prior, "with_prior_export_not_passing": _not_passing(prior_statuses)},
            ("the strict audit passes on the forged log: the chain is not a signature", code == 0),
            ("against an export taken before the rewrite, log_extends_prior_export fails", with_prior == 1 and prior_statuses.get("log_extends_prior_export") == "fail"),
        )

        # Killed between writing a label and logging it.
        killed = s.session("--stop-after", "3", die_at_label_log=0)
        kinds = [e["event"] for e in s.events()]
        n_after_kill = s.n_records()
        plain = s.session("--stop-after", "1")
        waived = s.session("--stop-after", "1", "--accept-store-drift")
        code, statuses, export = s.audit()
        attested = next((c["detail"] for c in export.get("checks", []) if c["check"] == "labels_attested"), "")
        s.restore("five")
        self.step(
            "killed_between_label_and_log",
            "Failure modes: The process is killed between writing a label and logging it",
            "the next start stops with a store-drift message; continue with --accept-store-drift; the audit shows one unattested label and fails under --strict",
            {"killed_exit": killed["exit"], "records_after_kill": n_after_kill, "last_event_after_kill": kinds[-1], "cli_exit": plain["exit"], "cli_exit_with_waiver": waived["exit"], "audit_exit": code, "audit_not_passing": _not_passing(statuses), "labels_attested_detail": attested},
            ("the record is in the file and its label_recorded event is not", n_after_kill == 6 and kinds[-1] == "frame_presented"),
            ("the next start exits 2", plain["exit"] == 2),
            ("with the waiver it continues", waived["exit"] == 0),
            ("the strict audit exits 1 with exactly one unattested label", code == 1 and statuses.get("labels_attested") == "warn" and attested.startswith("1 of ")),
        )

        # An image cannot be fetched.
        n_presented = sum(1 for e in s.events() if e["event"] == "frame_presented")
        failed = s.session("--stop-after", "1", fetch_error=True)
        last = s.events()[-1]
        self.step(
            "image_fetch_fails",
            "Failure modes: An image cannot be fetched",
            "the CLI raises; session_end: error:<type>; frame_presented is not written",
            {"cli_exit": failed["exit"], "session_end": last.get("reason"), "frame_presented_added": sum(1 for e in s.events() if e["event"] == "frame_presented") - n_presented, "records": s.n_records()},
            ("the CLI exits non-zero", failed["exit"] not in (0, 2)),
            ("the log ends session_end error:OSError", last["event"] == "session_end" and last.get("reason") == "error:OSError"),
            ("no frame_presented was added and no record written", sum(1 for e in s.events() if e["event"] == "frame_presented") == n_presented and s.n_records() == 5),
        )
        s.restore("five")

        # The clock goes backwards.
        back = s.session("--stop-after", "1", clock=_T0 - timedelta(days=2))
        code, statuses, _ = s.audit()
        s.restore("five")
        self.step(
            "clock_goes_backwards",
            "Failure modes: The machine's clock is wrong, or changes",
            "a clock that goes backwards fails store_records",
            {"cli_exit": back["exit"], "audit_exit": code, "audit_not_passing": _not_passing(statuses)},
            ("the CLI does not notice (exit 0)", back["exit"] == 0),
            ("the audit fails store_records", statuses.get("store_records") == "fail"),
        )

        # The rater id changes between sessions.
        other = s.session("--stop-after", "0", rater=OTHER_RATER)
        start = next((e for e in s.events(OTHER_RATER) if e["event"] == "session_start"), {})
        orders = {}
        for rater in (RATER, OTHER_RATER):
            out = s.parent / "tmp" / f"preflight-{rater}.json"
            s.py("r2_preflight.py", "--rater", rater, "--out", str(out))
            orders[rater] = json.loads(out.read_text())["order"]["order_sha256"]
        shutil.rmtree(s.store(OTHER_RATER))
        self.step(
            "rater_id_changes",
            "Failure modes: The rater id changes between sessions",
            "nothing: a second store with a different order starts from zero",
            {"cli_exit": other["exit"], "second_store_n_done": start.get("n_done"), "orders_differ": orders[RATER] != orders[OTHER_RATER]},
            ("the CLI starts a second store from zero without complaint", other["exit"] == 0 and start.get("n_done") == 0),
            ("the second id's presentation order is a different one", orders[RATER] != orders[OTHER_RATER]),
        )

        # Committed mid-pass and frozen; and a stray JSON file in the rater's directory.
        s.git("add", f"data/labels/{RATER}/")
        wrote = s.py("check_frozen.py", "--write")
        sealed = s.make("check-frozen")
        s.session("--stop-after", "1")
        broken = s.make("check-frozen")
        s.git("reset", "-q")
        s.git("checkout", "--", "docs/FROZEN.sha256")
        s.restore("five")
        self.step(
            "committed_mid_pass",
            "Failure modes: data/labels/<r2>/ is committed mid-pass and frozen",
            "make check-frozen fails at the next label",
            {"write_exit": wrote.returncode, "check_frozen_exit_when_sealed": sealed.returncode, "check_frozen_exit_after_one_more_record": broken.returncode},
            ("the gate passes right after the lines are added", wrote.returncode == 0 and sealed.returncode == 0),
            ("it fails once one more record is written", broken.returncode != 0),
        )
        stray = s.store() / "notes.json"
        stray.write_text("{}\n")
        s.git("add", str(stray.relative_to(s.root)))
        unlisted = s.make("check-frozen")
        s.git("reset", "-q")
        s.restore("five")
        self.step(
            "stray_json_in_the_store",
            "Failure modes: A file is written into data/labels/<r2>/ as *.json by something else",
            "once tracked, check_frozen.py wants a line for it",
            {"check_frozen_exit": unlisted.returncode},
            ("make check-frozen fails on the tracked, unlisted file", unlisted.returncode != 0),
        )

    # -- the pass to its end, the stage, the retest, the extension, the consensus pass --

    def finish_stage_one(self) -> None:
        s = self.s
        stopped = s.session(interrupt_at_prompt=10)
        after_stop = (s.n_records(), s.events()[-1].get("reason"))
        code_mid, _, export_mid = s.audit()
        done = s.session(zero_hands_first=True)
        code, statuses, export = s.audit()
        log = export.get("audit_log") or {}
        progress = ((export.get("store") or {}).get("manifests") or {}).get(STAGE_1, {})
        self.step(
            "interrupt_and_resume_to_the_end",
            "A session; Failure modes: Ctrl-C with a frame on screen; A 0 hands answer with manipulation y",
            "session_end: interrupted; the frame is offered again; the export lists it under presented_more_than_once; a 0/y pair is re-asked",
            {
                "records_at_interrupt": after_stop[0],
                "session_end_at_interrupt": after_stop[1],
                "presented_never_labelled_at_interrupt": len((export_mid.get("audit_log") or {}).get("presented_never_labelled", [])),
                "audit_exit_at_interrupt": code_mid,
                "records_at_end": s.n_records(),
                "frames_in_manifest": progress.get("frames"),
                "prompts_in_final_session": done.get("prompts"),
                "presented_more_than_once": len(log.get("presented_more_than_once", [])),
                "session_ends": [e.get("reason") for e in log.get("session_ends", [])],
                "audit_exit": code,
                "audit_not_passing": _not_passing(statuses),
            },
            ("Ctrl-C keeps the 2 records written and ends the session interrupted", stopped["exit"] == 0 and after_stop == (7, "interrupted")),
            ("the abandoned frame is on the record as presented and not labelled; the audit still exits 0", code_mid == 0 and len((export_mid.get("audit_log") or {}).get("presented_never_labelled", [])) == 1),
            ("the pass completes on resume", done["exit"] == 0 and progress.get("primary", {}).get("complete") is True and s.events()[-1].get("reason") == "complete"),
            ("the 0/y pair cost two extra prompts and no record breaks rule 12", done.get("prompts") == (s.n_records() - 7) * 5 + 2 and statuses.get("store_records") == "pass"),
            ("exactly one frame is listed as presented more than once, none as never labelled", len(log.get("presented_more_than_once", [])) == 1 and log.get("presented_never_labelled") == []),
            ("the strict audit exits 0 with presentation_order passing", code == 0 and statuses.get("presentation_order") == "pass"),
            ("no session opened or listed anything outside its manifest and store", all(x.get("outside_own_store_and_manifest") == [] for x in (stopped, done))),
        )

        rules = s.make("check-label-rules")
        first = s.make("r2-audit-export", RATER=RATER, STAGE=f"{STAGE_1}.primary")
        export_path = s.store() / f"audit_export.{STAGE_1}.primary.json"
        export_bytes = export_path.read_bytes() if export_path.is_file() else b""
        again = s.make("r2-audit-export", RATER=RATER, STAGE=f"{STAGE_1}.primary")
        s.git("add", f"data/labels/{RATER}/")
        wrote = s.py("check_frozen.py", "--write")
        sealed = s.make("check-frozen")
        added = [line.split("  ", 1)[1] for line in s.git("diff", "-U0", "docs/FROZEN.sha256").stdout.splitlines() if line.startswith("+") and "  " in line]
        s.git("add", "docs/FROZEN.sha256")
        committed = s.git("commit", "-q", "--no-verify", "-m", "stage: placeholder store (scratch only)")
        clean = s.git("status", "--porcelain").stdout.strip()
        self.step(
            "finish_stage",
            "Finishing a stage",
            "check-label-rules, r2-audit-export (written once), git add, check_frozen.py --write, make check-frozen, commit",
            {
                "check_label_rules_exit": rules.returncode,
                "export_exit": first.returncode,
                "second_export_exit": again.returncode,
                "lines_added_to_FROZEN_sha256": sorted(name.replace(RATER, "<rater>") for name in added),
                "check_frozen_exit": sealed.returncode,
                "commit_exit": committed.returncode,
                "untracked_or_modified_after_commit": bool(clean),
            },
            ("make check-label-rules exits 0", rules.returncode == 0),
            ("the export is written, holds no answer, and a second export of the stage is refused", first.returncode == 0 and bool(export_bytes) and not _answer_keys(json.loads(export_bytes or b"{}")) and again.returncode == 2 and export_path.read_bytes() == export_bytes),
            ("--write adds a line for the pass file and one for the export, and none for the audit log", sorted(added) == sorted(f"data/labels/{RATER}/{n}" for n in ("primary.json", f"audit_export.{STAGE_1}.primary.json"))),
            ("make check-frozen passes and the commit leaves a clean tree", wrote.returncode == 0 and sealed.returncode == 0 and committed.returncode == 0 and not clean),
        )

    def retest(self) -> None:
        s = self.s
        last = max(datetime.fromisoformat(e["at"]) for e in s.events())
        early = s.session("--min-separation-days", "7", "--stop-after", "4", pass_="retest", clock=last + timedelta(days=1))
        early_end = s.events()[-1].get("reason")
        late = s.session("--min-separation-days", "7", "--stop-after", "4", pass_="retest", clock=last + timedelta(days=8))
        code, statuses, _ = s.audit()
        frozen = s.make("check-frozen")
        self.step(
            "retest_gap",
            "Failure modes: A retest is started too early",
            "frames younger than the gap are withheld; the session ends none_eligible",
            {"early_exit": early["exit"], "early_session_end": early_end, "early_records": early.get("prompts"), "late_exit": late["exit"], "retest_records_after_the_gap": s.n_records(pass_="retest"), "audit_exit": code, "audit_not_passing": _not_passing(statuses), "check_frozen_exit": frozen.returncode},
            ("one day after the primary pass nothing is offered and the session ends none_eligible", early["exit"] == 0 and early_end == "none_eligible" and early.get("prompts") == 0),
            ("eight days after, the retest runs", late["exit"] == 0 and s.n_records(pass_="retest") == 4),
            ("the strict audit exits 0", code == 0),
            ("the freeze gate still passes: the retest pass has its own file", frozen.returncode == 0),
        )

    def extension(self) -> None:
        s = self.s
        prior = f"data/labels/{RATER}/audit_export.{STAGE_1}.primary.json"
        wrong = s.session("--stop-after", "3", stem=STAGE_2)
        after_three = s.make("check-frozen")
        rest = s.session(stem=STAGE_2)
        code, statuses, export = s.audit(RATER, "--prior-export", prior)
        staged = s.make("r2-audit-export", RATER=RATER, STAGE=f"{STAGE_2}.primary", PRIOR=prior)
        s.git("add", f"data/labels/{RATER}/")
        wrote = s.py("check_frozen.py", "--write")
        sealed = s.make("check-frozen")
        finding = [line for line in sealed.stderr.splitlines() if "frozen at" in line]
        progress = ((export.get("store") or {}).get("manifests") or {}).get(STAGE_2, {})
        self.step(
            "second_stage_same_rater",
            "Finishing a stage (the second export with PRIOR=); Failure modes: A session is run on the wrong manifest",
            "a session on the extension manifest runs; the later export checks the log still begins with the earlier one; the stage ends with make check-frozen and a commit",
            {
                "cli_exit": [wrong["exit"], rest["exit"]],
                "extension_complete": progress.get("primary", {}).get("complete"),
                "audit_exit_with_prior": code,
                "audit_not_passing": _not_passing(statuses),
                "export_exit": staged.returncode,
                "check_frozen_exit_after_3_extension_records": after_three.returncode,
                "write_exit": wrote.returncode,
                "check_frozen_exit_at_stage_end": sealed.returncode,
                "files_reported_changed_since_frozen": sorted(line.split(": ", 1)[1].split(":")[0].replace(RATER, "<rater>") for line in finding),
            },
            ("the extension sessions run to completion", wrong["exit"] == rest["exit"] == 0 and progress.get("primary", {}).get("complete") is True),
            ("the strict audit with PRIOR= exits 0 and log_extends_prior_export passes", code == 0 and statuses.get("log_extends_prior_export") == "pass"),
            ("make r2-audit-export with PRIOR= exits 0", staged.returncode == 0),
            ("make check-frozen passes at the end of the second stage", sealed.returncode == 0),
            conflict="C1: a pass file sealed at the end of one stage is the file the next stage appends to",
        )

    def consensus_pass_mechanics(self) -> None:
        s = self.s
        frames = sorted(json.loads(s.manifest(STAGE_1).read_text()), key=lambda f: str(f["frame_id"]))
        stand_in = s.manifest(STAND_IN)
        stand_in.write_text(json.dumps(frames[::31], indent=2) + "\n")
        n = len(frames[::31])
        one = s.session("--stop-after", "1", rater=ADJUDICATION, stem=STAND_IN)
        original = stand_in.read_bytes()
        stand_in.write_text(json.dumps(frames[1::31], indent=2) + "\n")
        plain = s.session("--stop-after", "1", rater=ADJUDICATION, stem=STAND_IN)
        waived = s.session("--stop-after", "1", "--accept-store-drift", rater=ADJUDICATION, stem=STAND_IN)
        stand_in.write_bytes(original)
        rest = s.session(rater=ADJUDICATION, stem=STAND_IN)
        code, statuses, _ = s.audit(ADJUDICATION)
        make_audit = s.make("r2-audit", RATER=ADJUDICATION)
        self.step(
            "consensus_pass_mechanics",
            "Adjudication; Failure modes: The manifest changed between two sessions of one pass",
            "the consensus pass runs through the same CLI under the id adjudication, then make r2-audit RATER=adjudication",
            {
                "stand_in_frames": n,
                "cli_exit": [one["exit"], rest["exit"]],
                "cli_exit_on_changed_manifest": plain["exit"],
                "cli_exit_on_changed_manifest_with_waiver": waived["exit"],
                "records": s.n_records(ADJUDICATION),
                "audit_exit": make_audit.returncode,
                "audit_not_passing": _not_passing(statuses),
            },
            ("the sessions run and the pass completes", one["exit"] == rest["exit"] == 0 and s.n_records(ADJUDICATION) == n),
            ("a manifest changed between two sessions stops the CLI, waiver or not", plain["exit"] == waived["exit"] == 2),
            ("make r2-audit RATER=adjudication exits 0", make_audit.returncode == 0 and code == 0),
            conflict="C2: the strict audit holds the consensus store to a registered manifest's seeded order",
        )

    # -- the analysis order, on two placeholder stores (D135) --

    def _analysis(self, *flags: str) -> tuple[int, dict[str, Any]]:
        """`make inter-rater-v2` on the two placeholder raters. The report is read, then removed."""
        s = self.s
        path = s.root / "data" / "inter_rater_v2.json"
        path.unlink(missing_ok=True)
        variables = {"RATER": A2_RATER, "R1": A1_RATER}
        if "skipped" in flags:
            variables["ADJUDICATION_SKIPPED"] = "1"
        proc = s.make("inter-rater-v2", **variables)
        report: dict[str, Any] = json.loads(path.read_text()) if path.is_file() else {}
        path.unlink(missing_ok=True)
        return proc.returncode, report

    @staticmethod
    def _gates(report: dict[str, Any]) -> dict[str, Any]:
        return {key: (report.get(key) or {}).get("status") for key in ("R2_G1", "R2_G2", "M_V2")}

    @staticmethod
    def _identification(report: dict[str, Any]) -> dict[str, Any]:
        blocks = (report.get("disagreements") or {}).get("identification") or {}
        return {stem: (blocks.get(stem) or {}).get("status") for stem in (STAGE_1, STAGE_2)}

    def _adjudication_manifests(self) -> dict[str, list[dict[str, Any]]]:
        return {p.name: json.loads(p.read_text()) for p in sorted((self.s.root / "data" / "membership").glob("V2-ADJUDICATE-*.json"))}

    def analysis_order(self) -> None:  # noqa: PLR0915
        s = self.s
        # The stand-in consensus store and manifest of the step before are scratch; start clean.
        shutil.rmtree(s.store(ADJUDICATION), ignore_errors=True)
        s.manifest(STAND_IN).unlink(missing_ok=True)
        stage = json.loads(s.manifest(STAGE_1).read_text())
        ids = [str(f["frame_id"]) for f in stage]
        planted = planted_frame_ids(ids)
        by_id = {str(f["frame_id"]): f for f in stage}

        first = s.session(rater=A1_RATER, pattern="base")
        part = s.session("--stop-after", str(MID_PASS_FRAMES), rater=A2_RATER, pattern="planted")
        done_by_a2 = {str(r["frame_id"]) for r in json.loads((s.store(A2_RATER) / "primary.json").read_text())}
        planted_so_far = [f for f in planted if f in done_by_a2]
        code, report = self._analysis()
        mid = self._adjudication_manifests()
        listed = (report.get("disagreements") or {}).get(STAGE_1, [])
        counted = (report.get("disagreements") or {}).get("n_awaiting_adjudication")
        mid_text = json.dumps(report)
        named = sum(1 for frame_id in ids if frame_id in mid_text)
        # What the script wrote mid-pass before D140, put back by hand: the run must refuse it.
        leftover = s.manifest(STAND_IN)
        leftover.write_text(json.dumps([by_id[f] for f in planted_so_far], indent=2) + "\n")
        leftover_bytes = leftover.read_bytes()
        code_leftover, report_leftover = self._analysis()
        leftover_kept = leftover.is_file() and leftover.read_bytes() == leftover_bytes
        leftover.unlink(missing_ok=True)
        self.step(
            "analysis_before_the_second_rater_has_finished",
            "Adjudication; docs/PREREG-V2.md: Consensus gold and adjudication (R2-G1 is computed first; it is what identifies the disagreeing frames)",
            "make inter-rater-v2 computes R2-G1 and then writes the disagreeing frames; before the second rater has finished the manifest nothing has a verdict, the two stores are not compared, and nothing identifies a disagreeing frame (C3, closed by D140)",
            {
                "first_placeholder_rater_records": s.n_records(A1_RATER),
                "second_placeholder_rater_records": s.n_records(A2_RATER),
                "planted_differences_among_frames_typed_so_far": len(planted_so_far),
                "exit": code,
                "gate_status": self._gates(report),
                "disagreeing_frames_listed_in_the_report": len(listed),
                "frames_of_the_manifest_named_anywhere_in_the_report": named,
                "awaiting_adjudication": counted,
                "identification_status": self._identification(report),
                "adjudication_manifests_written": {name: len(v) for name, v in mid.items()},
                "with_a_manifest_left_by_an_earlier_run": {
                    "exit": code_leftover,
                    "premature_manifests_reported": len(report_leftover.get("premature_adjudication_manifests") or []),
                    "manifests_written": len(report_leftover.get("disagreement_manifests_written") or []),
                    "left_as_it_was": leftover_kept,
                },
            },
            ("both placeholder sessions ran", first["exit"] == part["exit"] == 0 and s.n_records(A1_RATER) == len(ids) and s.n_records(A2_RATER) == MID_PASS_FRAMES),
            ("some planted difference is among the frames typed so far, so the check can bite", len(planted_so_far) > 0),
            ("the analysis exits 0 with R2-G1 not_evaluated and no other gate evaluated", code == 0 and self._gates(report) == {"R2_G1": "not_evaluated", "R2_G2": "not_evaluated", "M_V2": "not_run"}),
            ("the report lists no disagreeing frame, names no frame of the manifest and counts none as awaiting adjudication", len(listed) == 0 and named == 0 and counted == 0),
            ("the report says the disagreeing frames of both manifests are withheld until R2-G1 is evaluated", set(self._identification(report).values()) == {"withheld_until_R2_G1_is_evaluated"}),
            ("no adjudication manifest is written", mid == {}),
            (
                "an adjudication manifest already on disk mid-pass makes the analysis exit 2 and name it, without rewriting or removing it",
                code_leftover == 2 and len(report_leftover.get("premature_adjudication_manifests") or []) == 1 and not report_leftover.get("disagreement_manifests_written") and leftover_kept,
            ),
        )

        rest = s.session(rater=A2_RATER, pattern="planted")
        audit_code, statuses, _ = s.audit(A2_RATER)
        code, report = self._analysis()
        full = self._adjudication_manifests()
        records = full.get(f"{STAND_IN}.json", [])
        written_ids = [str(r.get("frame_id")) for r in records]
        g2 = report.get("R2_G2") or {}
        judge_keys = sorted(k for k in g2 if k not in ("status", "consensus"))
        s.git("add", "data/membership/")
        frozen_before = (s.root / "docs" / "FROZEN.sha256").read_text()
        wrote = s.py("check_frozen.py", "--write")
        frozen_lines = [line.split()[-1] for line in (s.root / "docs" / "FROZEN.sha256").read_text().splitlines() if line not in frozen_before.splitlines()]
        self.step(
            "analysis_after_the_first_stage",
            "Adjudication",
            "make inter-rater-v2 computes R2-G1, writes the disagreeing frames as data/membership/V2-ADJUDICATE-*.json, and withholds every judge-against-human quantity; the manifests need their own lines in docs/FROZEN.sha256",
            {
                "second_placeholder_rater_records": s.n_records(A2_RATER),
                "audit_exit": audit_code,
                "audit_not_passing": _not_passing(statuses),
                "exit": code,
                "gate_status": self._gates(report),
                "keys_under_R2_G2": sorted(g2),
                "planted_differences": len(planted),
                "adjudication_manifests_written": {name: len(v) for name, v in full.items()},
                "identification_status": self._identification(report),
                "awaiting_adjudication": (report.get("disagreements") or {}).get("n_awaiting_adjudication"),
                "write_exit": wrote.returncode,
                "lines_added_to_FROZEN_sha256": sorted(frozen_lines),
            },
            ("the second placeholder pass completes and its strict audit exits 0", rest["exit"] == 0 and s.n_records(A2_RATER) == len(ids) and audit_code == 0),
            ("the analysis exits 0 with R2-G1 evaluated", code == 0 and self._gates(report)["R2_G1"] == "evaluated"),
            ("the first stage's disagreeing frames are identified; the extension's are withheld until both raters finish it", self._identification(report) == {STAGE_1: "identified", STAGE_2: "withheld_until_both_raters_finish_the_manifest"}),
            ("R2-G2 is withheld_pending_adjudication and carries no judge-against-placeholder table", g2.get("status") == "withheld_pending_adjudication" and judge_keys == []),
            ("M-V2 is not evaluated: nobody labelled the extension", self._gates(report)["M_V2"] != "evaluated"),
            ("one manifest is written, for the first stage only", sorted(full) == [f"{STAND_IN}.json"]),
            ("its frames are exactly the planted differences, each once", sorted(written_ids) == planted and len(planted) > 0),
            ("every record in it is the registered manifest's record for that frame: identity, no answer", all(by_id.get(str(r.get("frame_id"))) == r for r in records) and not _answer_keys(records)),
            ("check_frozen.py --write adds a line for the adjudication manifest", wrote.returncode == 0 and f"data/membership/{STAND_IN}.json" in frozen_lines),
        )

        sealed_manifest = s.manifest(STAND_IN).read_bytes()
        some = s.session("--stop-after", "2", rater=ADJUDICATION, stem=STAND_IN, pattern="base")
        code_part, report_part = self._analysis()
        g2_part = report_part.get("R2_G2") or {}
        waiting_part = (report_part.get("disagreements") or {}).get("n_awaiting_adjudication")
        s.save("analysis-order-adjudication-partial", ADJUDICATION)
        code_skip, report_skip = self._analysis("skipped")
        g2_skip = report_skip.get("R2_G2") or {}
        rest_adj = s.session(rater=ADJUDICATION, stem=STAND_IN, pattern="base")
        code_done, report_done = self._analysis()
        g2_done = report_done.get("R2_G2") or {}
        consensus_sessions = [some, rest_adj]
        self.step(
            "consensus_pass_on_the_manifest_the_analysis_wrote",
            "Adjudication; docs/PREREG-V2.md: Consensus gold and adjudication",
            "the consensus pass runs through the same CLI on the manifest the analysis wrote; every judge-against-human quantity stays withheld until adjudication is complete or declared skipped",
            {
                "cli_exit": [some["exit"], rest_adj["exit"]],
                "consensus_placeholder_records": s.n_records(ADJUDICATION),
                "partial": {"exit": code_part, "gate_status": self._gates(report_part), "awaiting_adjudication": waiting_part, "keys_under_R2_G2": sorted(g2_part)},
                "declared_skipped_while_partial": {
                    "exit": code_skip,
                    "gate_status": self._gates(report_skip),
                    "against_consensus_status": (g2_skip.get("against_consensus") or {}).get("status"),
                },
                "complete": {
                    "exit": code_done,
                    "gate_status": self._gates(report_done),
                    "awaiting_adjudication": (report_done.get("disagreements") or {}).get("n_awaiting_adjudication"),
                    "tables_present_under_R2_G2": sorted(k for k in g2_done if k.startswith(("against_", "exact_"))),
                    "disagreement_manifests_written": len(report_done.get("disagreement_manifests_written") or []),
                },
                "sessions_touching_a_path_outside_their_manifest_and_own_store": sum(1 for x in consensus_sessions if x.get("outside_own_store_and_manifest")),
            },
            ("the consensus sessions run on the analysis-written manifest and the pass completes", some["exit"] == rest_adj["exit"] == 0 and s.n_records(ADJUDICATION) == len(planted)),
            ("no consensus session opened either rater's store, the analysis report or a judges module", not any(x.get("outside_own_store_and_manifest") or x.get("judges_imported") for x in consensus_sessions)),
            ("with adjudication partial, R2-G2 stays withheld, with no judge table, and the count awaiting falls by the records written", code_part == 0 and g2_part.get("status") == "withheld_pending_adjudication" and sorted(g2_part) == ["consensus", "status"] and waiting_part == len(planted) - 2),
            ("declared skipped, R2-G2 is evaluated with the consensus table not_evaluated", code_skip == 0 and g2_skip.get("status") == "evaluated" and (g2_skip.get("against_consensus") or {}).get("status") == "not_evaluated"),
            ("with adjudication complete, R2-G2 is evaluated and nothing awaits", code_done == 0 and g2_done.get("status") == "evaluated" and (report_done.get("disagreements") or {}).get("n_awaiting_adjudication") == 0),
            ("the analysis left the adjudication manifest's bytes as they were when the pass began", s.manifest(STAND_IN).read_bytes() == sealed_manifest),
            ("M-V2 is never evaluated: nobody labelled the extension", all(self._gates(r)["M_V2"] != "evaluated" for r in (report_part, report_skip, report_done))),
        )
        for rater in (A1_RATER, A2_RATER, ADJUDICATION):
            shutil.rmtree(s.store(rater), ignore_errors=True)


def _counts(kinds: list[str]) -> dict[str, int]:
    return {kind: kinds.count(kind) for kind in sorted(set(kinds))}


def _answer_keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return (set(value) & ANSWER_FIELDS).union(*(_answer_keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_answer_keys(v) for v in value)) if value else set()
    return set()


def rehearse(scratch_parent: Path | None = None) -> dict[str, Any]:
    """The whole rehearsal as one JSON-ready record."""
    labels = _ROOT / "data" / "labels"
    before = _tree(labels)
    parent = Path(tempfile.mkdtemp(prefix="vernier-r2-rehearsal-", dir=scratch_parent))
    if parent.resolve() == _ROOT or _ROOT in parent.resolve().parents:
        git_ignored = subprocess.run(["git", "-C", str(_ROOT), "check-ignore", "-q", str(parent)], check=False).returncode == 0
        if not git_ignored:
            shutil.rmtree(parent)
            raise RuntimeError(f"{parent} is inside the repository and not ignored: the scratch checkout must not be stageable")
    try:
        scratch = Scratch(parent)
        run = Rehearsal(scratch)
        run.before()
        run.first_session()
        run.failure_modes()
        run.finish_stage_one()
        run.retest()
        run.extension()
        run.consensus_pass_mechanics()
        run.analysis_order()
        typed = [x for x in scratch.sessions if x.get("prompts")]
        placeholder = {
            "sessions_run": len(scratch.sessions),
            "sessions_in_which_the_driver_typed": len(typed),
            "images_fetched_or_decoded": 0,
            "placeholder_bytes_handed_to_the_stubbed_viewer": sum(int(x.get("shown") or 0) for x in scratch.sessions),
            "sessions_touching_a_path_outside_their_manifest_and_own_store": sum(1 for x in scratch.sessions if x.get("outside_own_store_and_manifest")),
            "sessions_importing_a_judges_module": sum(1 for x in scratch.sessions if x.get("judges_imported")),
            "paths_touched_inside_the_checkout": sorted({p for x in scratch.sessions for p in x.get("touched_data", [])}),
        }
    finally:
        shutil.rmtree(parent, ignore_errors=True)
    after = _tree(labels)
    record: dict[str, Any] = {
        "schema": SCHEMA,
        "what_this_is": (
            "A rehearsal of the operator's commands on a scratch checkout with a stubbed keyboard, viewer, image "
            "fetch and clock. No person answered, no image was read, and every record a session wrote was a "
            "placeholder that was deleted with the scratch directory. Nothing here is a label, an agreement "
            "figure, or evidence about any frame, rater or judge."
        ),
        "analysis_order": (
            "The registered analysis was run on an empty second-rater store, and then on two placeholder stores "
            "whose keystrokes are a function of a hash of the frame id, the second differing from the first on a "
            "planted subset. The first rater's real labels were never passed to it. Its last runs compare stored "
            "judge output with those placeholders inside the scratch checkout, because that is what the script "
            "does once adjudication is complete; only status fields, key names and counts of placeholder records "
            "were kept, and the reports were deleted with the scratch directory."
        ),
        "tooling_sha256": {name: _sha256(_ROOT / name) for name in TOOLING},
        "placeholder": placeholder,
        "repository_label_store": {
            "byte_identical_before_and_after": before == after,
            "rater_directories": sorted(p.name for p in labels.iterdir() if p.is_dir()),
            "scratch_directory_removed": not parent.exists(),
        },
        "steps": run.steps,
        "summary": {
            "steps": len(run.steps),
            "as_documented": sum(1 for step in run.steps if step["status"] == "as_documented"),
            "open_conflict": [step["id"] for step in run.steps if step["status"] == "open_conflict"],
            "differs": [step["id"] for step in run.steps if step["status"] == "DIFFERS"],
        },
    }
    text = json.dumps(record)
    if _answer_keys(record) or _UUID.search(text) or PLACEHOLDER_NOTE in text:
        raise RuntimeError("the rehearsal record would carry an answer field, a frame id or a placeholder record")
    return record


def render_json(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def render_md(record: dict[str, Any]) -> str:
    place, repo, summary = record["placeholder"], record["repository_label_store"], record["summary"]
    lines = [
        "# The blind second-rater workflow, rehearsed",
        "",
        "Generated by `scripts/r2_rehearsal.py` (`make r2-rehearsal`) from `docs/R2-REHEARSAL.json`. Do not edit;",
        "`make check-r2-rehearsal` and `tests/test_r2_rehearsal.py` fail if either file is not what a run writes.",
        "",
        "**This is not a labelling pass and holds no result.** " + record["what_this_is"],
        "No second-rater label exists. " + record["analysis_order"],
        "",
        "## What ran",
        "",
        f"- CLI sessions, one process each, in a scratch checkout: {place['sessions_run']}; the driver typed in {place['sessions_in_which_the_driver_typed']} of them.",
        f"- Images fetched or decoded: {place['images_fetched_or_decoded']}. The viewer was a stub.",
        f"- Sessions that opened or listed a path inside the checkout other than their manifest and their own rater directory: {place['sessions_touching_a_path_outside_their_manifest_and_own_store']}.",
        f"- Sessions that imported a judges module: {place['sessions_importing_a_judges_module']}.",
        "- Paths the sessions touched inside the checkout, all of them: " + ", ".join(f"`{p}`" for p in place["paths_touched_inside_the_checkout"]) + ".",
        f"- This repository's `data/labels/` byte-identical before and after: {_word(repo['byte_identical_before_and_after'])}; rater directories in it: {', '.join(f'`{r}`' for r in repo['rater_directories'])}; scratch directory removed: {_word(repo['scratch_directory_removed'])}.",
        "",
        "## Steps",
        "",
        f"{summary['steps']} steps; {summary['as_documented']} behaved as `docs/R2-RUNBOOK.md` says."
        + (f" **{len(summary['open_conflict'])} hit a conflict the runbook records as open** (\"Conflicts the rehearsal found\"): " + ", ".join(f"`{i}`" for i in summary["open_conflict"]) + "." if summary["open_conflict"] else "")
        + (f" **{len(summary['differs'])} differ from the runbook**: " + ", ".join(f"`{i}`" for i in summary["differs"]) + "." if summary["differs"] else ""),
        "",
        "| step | runbook section | status |",
        "|---|---|---|",
    ]
    lines += [f"| `{step['id']}` | {step['runbook']} | {step['status']} |" for step in record["steps"]]
    for step in record["steps"]:
        lines += ["", f"### `{step['id']}`: {step['status']}", "", f"Runbook: {step['runbook']}. It says: {step['runbook_says']}.", ""]
        lines += [f"Open conflict {step['conflict']}.", ""] if step["status"] == "open_conflict" else []
        lines += [f"- {'held' if e['held'] else '**did not hold**'}: {e['expected']}" for e in step["expectations"]]
        lines += ["", "Observed: `" + json.dumps(step["observed"], sort_keys=True) + "`"]
    lines += [
        "",
        "## What a rehearsal cannot show",
        "",
        "- That a person can use the tool: nobody read a prompt, and the first real frame is still the first time a person answers one.",
        "- That images resolve or display: the fetch and the viewer were replaced. `make r2-preflight IMAGES=1` on the rater's machine checks the fetch; nothing checks the display.",
        "- That the rater is blind outside the tool, that the clock is right, or that the id names one person.",
        "- Anything about agreement, the rubric, or a judge. No answer a person gave was compared with anything, and no figure the analysis computed from placeholders was kept.",
        "- Adjudication on real disagreements: the consensus pass ran once on a stand-in manifest of evenly spaced frames and once on the manifest the analysis wrote from planted placeholder differences. Neither is a set of frames two people disagreed on, and nobody adjudicated anything.",
        "- That the analysis computes the right numbers. The analysis-order steps check when it withholds and what it writes; `tests/test_inter_rater_v2.py` is where its arithmetic is tested, and `tests/test_inter_rater_v2_blinding.py` is where a mid-pass report is held to not depending on any answer.",
        "- The tooling's behaviour on another commit. `tooling_sha256` in the JSON names the bytes this describes.",
        "",
    ]
    return "\n".join(lines)


def _word(value: bool) -> str:
    return "yes" if value else "NO"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--check", action="store_true", help="fail unless the committed record is what a run writes")
    parser.add_argument("--scratch-parent", type=Path, default=None, help="where the scratch checkout is made (default: the system temporary directory)")
    parser.add_argument("--drive", default=None, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.drive is not None:
        return drive(json.loads(args.drive))

    record = rehearse(args.scratch_parent)
    outputs = {RECORD_JSON: render_json(record), RECORD_MD: render_md(record)}
    for step in record["steps"]:
        print(f"{step['status']:>14}  {step['id']}")
        for expectation in step["expectations"]:
            if not expectation["held"]:
                print(f"{'':>16}- did not hold: {expectation['expected']}")
    summary, repo = record["summary"], record["repository_label_store"]
    print(
        f"r2-rehearsal: {summary['steps']} steps, {summary['as_documented']} as documented, "
        f"{len(summary['open_conflict'])} open conflict(s), {len(summary['differs'])} differ -- no label written"
    )
    if not (repo["byte_identical_before_and_after"] and repo["scratch_directory_removed"]):
        print("r2-rehearsal: the repository's label store changed, or the scratch directory survived", file=sys.stderr)
        return 1
    if summary["differs"]:
        print("r2-rehearsal: the tooling and docs/R2-RUNBOOK.md disagree; one of them is the bug", file=sys.stderr)
        if args.check:
            return 1
    if args.check:
        stale = [name for name, text in outputs.items() if not (_ROOT / name).is_file() or (_ROOT / name).read_text() != text]
        if stale:
            print(f"r2-rehearsal: {', '.join(stale)} is not what this run writes; run `make r2-rehearsal`", file=sys.stderr)
            return 1
        print("r2-rehearsal: the committed record is what this run writes")
        return 0
    for name, text in outputs.items():
        (_ROOT / name).write_text(text)
        print(f"wrote {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
