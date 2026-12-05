"""The post-delete rehearsal through the close of `docs/CLOSE-CHAIN.md`, walked in a scratch repository with synthetic records (D211).

    python3 scripts/close_chain_rehearsal.py            # three scenarios; writes nothing in this checkout

Nothing here is a close, and nothing here is evidence that a step of the real close passes. No
command of the order is run: each phase that writes is one commit of placeholder files at the
paths `scripts/close_chain.py` gives it, each push goes to a scratch bare repository, and the
two places where the real order can refuse are decided by a synthetic observation handed in:
phase 4 by `history_waiver_followup.removal_leaves_only_the_snapshots` (the rule itself, on
made-up lists), and phase 14 by a made-up conclusion of the candidate's hosted run. What it
shows is bookkeeping: that the order can be followed commit by commit and push by push, and
that a refusal at either place leaves no commit, no push and a clean tree behind it.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import close_chain  # noqa: E402
import history_waiver_followup as hwf  # noqa: E402

POST_DELETE, CLOSE = "post-delete-rehearsal", "ci-record-close"
# D221: the walk starts at the post-delete rehearsal wherever the order puts it. D211 typed 4; D216 and D217, merged beside it,
# each put a phase into the order, and the rehearsal is no longer the fourth. The numbers D211's words carry are its branch's.
FIRST = next(i for i, p in enumerate(close_chain.ORDER, start=1) if p.key == POST_DELETE)
SYNTHETIC = "SYNTHETIC placeholder written by scripts/close_chain_rehearsal.py; not a record of anything\n"
_GATES = sorted((*hwf.SNAPSHOT_GATES, "test"))
SCENARIOS: dict[str, dict[str, Any]] = {
    "holds": {"baseline": [], "failed": list(hwf.REQUIRED_SNAPSHOT_TESTS), "candidate_run": "success"},
    "post-delete refuses: the fourth file fails only after the removal": {"baseline": [], "failed": list(hwf.SNAPSHOT_TESTS), "candidate_run": "success"},
    "close refuses: the candidate's hosted run is red": {"baseline": [], "failed": list(hwf.REQUIRED_SNAPSHOT_TESTS), "candidate_run": "failure"},
}


def _git(cwd: Path, *argv: str) -> str:
    env = {"GIT_AUTHOR_NAME": "rehearsal", "GIT_AUTHOR_EMAIL": "rehearsal@example.invalid", "GIT_COMMITTER_NAME": "rehearsal", "GIT_COMMITTER_EMAIL": "rehearsal@example.invalid", "PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": str(cwd)}
    return subprocess.run(["git", *argv], cwd=cwd, capture_output=True, text=True, check=True, env=env).stdout.strip()


def walk(scenario: dict[str, Any]) -> dict[str, Any]:
    """Follow the order from phase 4 in a scratch clone. Returns what was committed and pushed,
    where it stopped, and whether the scratch tree was clean and the remote unmoved at a stop."""
    done: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="vernier-close-rehearsal-") as tmp:
        bare, work = Path(tmp) / "remote.git", Path(tmp) / "work"
        _git(Path(tmp), "init", "-q", "--bare", "-b", "scratch", str(bare))
        _git(Path(tmp), "clone", "-q", str(bare), str(work))
        (work / "README").write_text(SYNTHETIC)
        _git(work, "add", "-A")
        _git(work, "commit", "-q", "-m", "phases 1 to 3: content, space-stats, removal-patch (synthetic)")
        _git(work, "push", "-q", "origin", "HEAD:scratch")
        stopped: str | None = None
        for number, phase in enumerate(close_chain.ORDER[FIRST - 1 :], start=FIRST):
            before, remote_before = _git(work, "rev-parse", "HEAD"), _git(bare, "rev-parse", "scratch")
            if phase.key == POST_DELETE and not hwf.removal_leaves_only_the_snapshots(_GATES, scenario["failed"], [], scenario["baseline"]):
                stopped = f"phase {number} `{phase.key}`: the rule refuses the synthetic observation; the record is not committed"
            elif phase.key == CLOSE and scenario["candidate_run"] != "success":
                stopped = f"phase {number} `{phase.key}`: the candidate's synthetic hosted run is `{scenario['candidate_run']}`; a red head is not closed"
            if stopped:
                unmoved = _git(work, "rev-parse", "HEAD") == before and _git(bare, "rev-parse", "scratch") == remote_before and not _git(work, "status", "--porcelain")
                return {"stopped": stopped, "phases": done, "nothing_left_behind": unmoved, "pushes": sum(1 for p in done if p["push"])}
            if phase.push:
                _git(work, "push", "-q", "origin", "HEAD:scratch")
            for path in sorted({close_chain._bare(w) for w in phase.writes}):
                (work / path).parent.mkdir(parents=True, exist_ok=True)
                (work / path).write_text(SYNTHETIC + f"phase {number} {phase.key}\n")
            if phase.writes:
                _git(work, "add", "-A")
                _git(work, "commit", "-q", "-m", f"phase {number} {phase.key} (synthetic)")
            done.append({"number": number, "phase": phase.key, "push": phase.push, "committed": bool(phase.writes), "head_is_on_the_remote": _git(work, "rev-parse", "HEAD") == _git(bare, "rev-parse", "scratch")})
        return {"stopped": None, "phases": done, "nothing_left_behind": None, "pushes": sum(1 for p in done if p["push"])}


def main() -> int:
    problems = close_chain.violations(close_chain.ORDER)
    print("close-chain-rehearsal: SYNTHETIC. No command of the order was run; no record of this checkout was read or written.")
    print(f"close-chain-rehearsal: the order as modelled has {len(problems)} violation(s).")
    for name, scenario in SCENARIOS.items():
        found = walk(scenario)
        last = found["phases"][-1] if found["phases"] else None
        if found["stopped"]:
            print(f"close-chain-rehearsal: [{name}] REFUSED at {found['stopped']}. Phases walked before it: {len(found['phases'])}; pushes: {found['pushes']}; nothing committed or pushed by the refused phase and the tree clean: {'yes' if found['nothing_left_behind'] else 'NO'}.")
            problems += [] if found["nothing_left_behind"] else [name]
        else:
            ended = bool(last and last["number"] == len(close_chain.ORDER) and last["head_is_on_the_remote"])
            print(f"close-chain-rehearsal: [{name}] walked phases {FIRST} to {last['number'] if last else '-'}; pushes: {found['pushes']}; the last head is on the scratch remote: {'yes' if ended else 'NO'}.")
            problems += [] if ended else [name]
    print("close-chain-rehearsal: this shows the order's bookkeeping only. The real post-delete rehearsal is `make waiver-followup-rehearse`, and the real close asks GitHub.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
