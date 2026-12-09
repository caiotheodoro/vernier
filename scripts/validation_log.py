#!/usr/bin/env python3
"""Run a validation command with a self-attributing log, or check such a log.

The canonical format is deliberately small and line-oriented:

    validation-log-v2 start=<UTC> head=<full commit> python=Python <version> \
        python_executable=<interpreter> cwd=<directory> worktree=<clean|dirty> command=<argv>
    <the command's combined stdout/stderr, byte stream decoded as text>
    validation-log-v2 rc=<exit status> end=<UTC>

(`python_executable` is written as one field; the wrapped line above is only this docstring's.)
The command field is last so spaces in it are data, not syntax. A log is evidence of the work
tree named by `head` plus its dirty bit; it is not upgraded into evidence of a clean commit when
`worktree=dirty`. `docs/VALIDATION-LOGS.md` is the migration guide.

    python3 scripts/validation_log.py run --output scratch/validate.log -- make validate
    python3 scripts/validation_log.py check scratch/validate.log

`run` uses no shell, streams the command's output while writing it, and exits with the command's
status. `check` is offline and only checks the format and self-consistency of the lines above:
it does not claim that the named commit exists in the reading clone.
"""

from __future__ import annotations

import argparse
import platform
import re
import shlex
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

FORMAT = "validation-log-v2"
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
MACHINE_LOCAL_PROVENANCE_FIELDS = ("python_executable", "cwd")
PORTABLE_EXECUTION_FIELDS = ("head", "python", "worktree", "command", "rc")
_HEADER_RE = re.compile(
    r"^validation-log-v2 start=(?P<start>\S+) head=(?P<head>[0-9a-f]{40}) "
    r"python=(?P<python>Python \d+\.\d+\.\d+) python_executable=(?P<python_executable>.*?) "
    r"cwd=(?P<cwd>.*?) worktree=(?P<worktree>clean|dirty) command=(?P<command>.+)$"
)
_TRAILER_RE = re.compile(r"^validation-log-v2 rc=(?P<rc>-?\d+) end=(?P<end>\S+)$")
_HOSTED_LOG_NAME = re.compile(r"hosted-\d{11}-[a-z0-9_.-]+\.log")
_VALIDATION_WORD = re.compile(r"(?:^|[-_.])validat(?:e|ion)(?:[-_.]|$)")


def utc_now() -> str:
    return datetime.now(UTC).strftime(TIME_FORMAT)


def _valid_utc(words: str) -> bool:
    try:
        datetime.strptime(words, TIME_FORMAT)
    except ValueError:
        return False
    return True


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip() or "git exited nonzero"
        raise ValueError(f"cannot read git provenance in {cwd}: {detail}")
    return proc.stdout.strip()


def provenance_header(command: list[str], cwd: Path, *, started_at: str | None = None) -> str:
    """The first line of a canonical log for `command` run in `cwd`, read before it starts."""
    if not command:
        raise ValueError("no command given")
    directory = cwd.absolute()
    head = _git(directory, "rev-parse", "HEAD")
    dirty = bool(_git(directory, "status", "--porcelain"))
    executable = str(Path(sys.executable).absolute())
    fields = {
        "start": started_at or utc_now(),
        "head": head,
        "python": f"Python {platform.python_version()}",
        "python_executable": executable,
        "cwd": str(directory),
        "worktree": "dirty" if dirty else "clean",
        "command": shlex.join(command),
    }
    if any("\n" in value or "\r" in value for value in fields.values()):
        raise ValueError("a provenance field contains a newline")
    return (
        f"{FORMAT} start={fields['start']} head={fields['head']} python={fields['python']} "
        f"python_executable={fields['python_executable']} cwd={fields['cwd']} "
        f"worktree={fields['worktree']} command={fields['command']}"
    )


def provenance_trailer(returncode: int, *, ended_at: str | None = None) -> str:
    """The last line of a canonical log."""
    return f"{FORMAT} rc={returncode} end={ended_at or utc_now()}"


def wrap_captured_output(
    command: list[str],
    cwd: Path,
    output: str,
    returncode: int,
    *,
    started_at: str,
    ended_at: str | None = None,
    header_line: str | None = None,
) -> str:
    """Put the canonical provenance envelope around output an orchestrator has already captured.

    The orchestrator still chooses when the command starts; `started_at` must be taken before it
    runs the command. Pass `header_line` when the tree may change while the command runs: the
    dirty bit and head are provenance of the inputs, not of the aftermath. The body is otherwise
    verbatim apart from the newline needed to keep the trailer on its own line.
    """
    first = header_line or provenance_header(command, cwd, started_at=started_at)
    body = output if not output or output.endswith("\n") else output + "\n"
    return f"{first}\n{body}{provenance_trailer(returncode, ended_at=ended_at)}\n"


def parse_provenance(text: str) -> dict[str, str] | None:
    """The header and trailer fields of a canonical log, or None when it is not one."""
    lines = text.splitlines()
    if len(lines) < 2:
        return None
    first, last = _HEADER_RE.fullmatch(lines[0]), _TRAILER_RE.fullmatch(lines[-1])
    if first is None or last is None:
        return None
    return {**first.groupdict(), **last.groupdict()}


def portable_execution_key(text: str) -> dict[str, str] | None:
    """The execution fields of a canonical log that can be compared across machines.

    This is not a content identity and never replaces the SHA-256 of the log bytes: two runs of
    the same command on the same clean head can have the same key. It deliberately excludes the
    machine-local `python_executable` and `cwd` fields and the start/end times so a verifier can
    say whether two logs purport to measure the same execution without depending on paths that
    exist only on the machine that produced them.
    """
    fields = parse_provenance(text)
    if fields is None:
        return None
    return {key: fields[key] for key in PORTABLE_EXECUTION_FIELDS}


def machine_local_provenance(text: str) -> dict[str, str] | None:
    """The canonical provenance fields whose paths are local to the producing machine."""
    fields = parse_provenance(text)
    if fields is None:
        return None
    return {key: fields[key] for key in MACHINE_LOCAL_PROVENANCE_FIELDS}


def validate_text(text: str) -> list[str]:
    """Format findings for one canonical validation log. Empty means it is well-formed."""
    lines = text.splitlines()
    if len(lines) < 2:
        return [f"not a {FORMAT} log: it has fewer than two lines"]
    findings: list[str] = []
    first, last = _HEADER_RE.fullmatch(lines[0]), _TRAILER_RE.fullmatch(lines[-1])
    if first is None:
        findings.append(
            f"first line is not `{FORMAT} start=... head=... python=... python_executable=... cwd=... worktree=... command=...`"
        )
    if last is None:
        findings.append(f"last line is not `{FORMAT} rc=... end=...`")
    if first is None or last is None:
        return findings
    fields = {**first.groupdict(), **last.groupdict()}
    for key in ("start", "end"):
        if not _valid_utc(fields[key]):
            findings.append(f"{key} is not UTC in YYYY-MM-DDTHH:MM:SSZ form")
    if _valid_utc(fields["start"]) and _valid_utc(fields["end"]) and fields["end"] < fields["start"]:
        findings.append("end is before start")
    for key in ("python_executable", "cwd"):
        if not Path(fields[key]).is_absolute():
            findings.append(f"{key} is not an absolute path")
    if not text.endswith("\n"):
        findings.append("the log does not end with a newline")
    return findings


def is_validation_log_name(file_name: str) -> bool:
    """Whether a cited local log's name says it is validation/orchestrator evidence.

    Raw hosted logs are exempt here: their bytes must remain exactly what GitHub served, and the
    archive's rule 12 binds them to the run, job and commit instead. Every local name containing
    a `validate`/`validation` segment, and every `orchestrator-*.log`, is held to the envelope.
    """
    name = Path(file_name).name.lower()
    if not name.endswith(".log") or _HOSTED_LOG_NAME.fullmatch(name):
        return False
    stem = name[: -len(".log")]
    return stem.startswith("orchestrator-") or _VALIDATION_WORD.search(stem) is not None


def run_logged(command: list[str], output: Path, cwd: Path) -> int:
    """Run `command` without a shell, stream its combined output, and write the canonical log."""
    if not command:
        print("validation-log: no command given (use `--` before it)", file=sys.stderr)
        return 2
    started = utc_now()
    try:
        first = provenance_header(command, cwd, started_at=started)
    except (OSError, ValueError) as exc:
        print(f"validation-log: REFUSING before running: {exc}", file=sys.stderr)
        return 2
    output.parent.mkdir(parents=True, exist_ok=True)
    returncode = 127
    with output.open("w", encoding="utf-8", newline="\n") as log:
        for line in (first + "\n",):
            log.write(line)
            sys.stdout.write(line)
            sys.stdout.flush()
        try:
            proc = subprocess.Popen(
                command,
                cwd=cwd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                bufsize=1,
            )
        except OSError as exc:
            line = f"validation-log: command did not start: {exc}\n"
            log.write(line)
            sys.stdout.write(line)
        else:
            assert proc.stdout is not None
            for line in proc.stdout:
                log.write(line)
                sys.stdout.write(line)
                sys.stdout.flush()
            returncode = proc.wait()
        last = provenance_trailer(returncode) + "\n"
        log.write(last)
        sys.stdout.write(last)
        sys.stdout.flush()
    return returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    subparsers = parser.add_subparsers(dest="subcommand", required=True)
    run = subparsers.add_parser("run", help="run a command and write a canonical provenance log")
    run.add_argument("--output", type=Path, required=True, help="where the log is written")
    run.add_argument("--cwd", type=Path, default=Path.cwd(), help="directory to run in (default: this one)")
    run.add_argument("command", nargs=argparse.REMAINDER, help="the command and its arguments; put `--` before them")
    check = subparsers.add_parser("check", help="offline: check canonical provenance logs")
    check.add_argument("logs", type=Path, nargs="+")
    args = parser.parse_args(argv)

    if args.subcommand == "check":
        bad = 0
        for path in args.logs:
            try:
                text = path.read_text()
            except (OSError, UnicodeDecodeError) as exc:
                print(f"validation-log: {path}: cannot be read as text: {exc}", file=sys.stderr)
                bad += 1
                continue
            findings = validate_text(text)
            if findings:
                bad += 1
                for finding in findings:
                    print(f"validation-log: {path}: {finding}", file=sys.stderr)
            else:
                fields = parse_provenance(text) or {}
                print(f"validation-log: {path}: {FORMAT}, head {fields.get('head', '?')[:12]}, rc {fields.get('rc', '?')}")
        return 1 if bad else 0

    command = list(args.command)
    if command and command[0] == "--":
        command = command[1:]
    return run_logged(command, args.output, args.cwd)


if __name__ == "__main__":
    raise SystemExit(main())
