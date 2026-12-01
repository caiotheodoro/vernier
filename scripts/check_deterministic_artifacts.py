"""Deterministic-artifact gate: every committed artifact a generator claims to reproduce is
regenerated and compared byte for byte with what is committed.

`AGENTS.md` rule 2 says a number in prose must equal the file that produces it;
`scripts/check_prose_figures.py` enforces that half. This enforces the other half: that the
file is what its generator writes from the committed inputs. Without it a result file can be
edited by hand, or left stale after its inputs moved, and every downstream gate agrees with it.

The gate never leaves the tree changed: outputs are snapshotted first and restored afterwards,
pass or fail. `paper/generated/provenance.tex` stamps the content commit (D111), so its
`\\vernierGitRev` line is excluded from the comparison and nothing else is.

One thing a byte comparison cannot cover is a float32 forward pass of a vision backbone: it
is not bit-identical across CPUs (`docs/DECISIONS.md` D127 has the measurement). The two
prediction files that depend on one are therefore regenerated here from committed, pinned
features, byte for byte and offline like everything else, and `--slow` adds the other half:
`scripts/check_dinov2_reextraction.py` re-runs the backbone over the network and requires
bit-identical preprocessed inputs, identical predicted classes, and features and confidences
within a stated tolerance of the committed ones. It writes nothing in the tree.

Byte identity is claimed on Python 3.11 only (`docs/DECISIONS.md` D102 F4: `sum()` on floats is
compensated from 3.12, and the card digest differs on 3.13). On another interpreter the gate
says it checked nothing and exits 0, or refuses with `--require-claimed-python` (CI), rather
than report a difference that is not drift.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_CLAIMED_PYTHON = (3, 11)
_VOLATILE = {
    "paper/generated/provenance.tex": re.compile(rb"^\\newcommand\{\\vernierGitRev\}\{[^}]*\}\n", re.M),
}


@dataclass(frozen=True)
class Generator:
    name: str
    argv: tuple[str, ...]
    outputs: tuple[str, ...]  # files or directories, relative to the repository root
    slow: bool = False
    ok_exit_codes: tuple[int, ...] = (0,)


GENERATORS: tuple[Generator, ...] = (
    Generator("fixtures", ("scripts/generate_fixtures.py",), ("tests/fixtures/valid", "tests/fixtures/malformed")),
    Generator("v2-manifests", ("scripts/build_v2_r2_manifests.py", "--check"), ("data/membership/V2-R2-153.json", "data/membership/V2-EXTRA-117.json")),
    Generator("agreement", ("scripts/wave4_analysis.py",), ("data/wave4_analysis.json",)),
    Generator("margin", ("scripts/margin_analysis.py",), ("data/margin_exploratory.json",)),
    Generator("cluster-posthoc", ("scripts/cluster_posthoc.py",), ("data/cluster_posthoc.json",)),
    Generator("net-overcall", ("scripts/net_overcall_posthoc.py",), ("data/net_overcall_posthoc.json",)),
    Generator("ppi-coverage", ("scripts/ppi_coverage_posthoc.py",), ("data/ppi_coverage_posthoc.json",)),
    Generator(
        "h6-diagnostics",
        ("scripts/h6_negative_diagnostics.py",),
        ("data/h6_negative_diagnostics.json", "docs/H6-NEGATIVE-DIAGNOSTICS.md"),
    ),
    Generator(
        "uncertainty",
        ("scripts/uncertainty_sensitivity.py",),
        ("data/uncertainty_sensitivity.json", "docs/UNCERTAINTY-SENSITIVITY.md"),
    ),
    Generator(
        "h6-all-labels",
        ("scripts/h6_all_labels_posthoc.py",),
        ("data/h6_all_labels_posthoc.json", "docs/H6-ALL-LABELS-POSTHOC.md"),
    ),
    # emit_card exits 1 when the card's verdict is NOT_VERIFIED, which is the committed verdict;
    # the exit code is the verdict, not a failure to write. Both are accepted; the bytes decide.
    Generator("card", ("scripts/emit_card.py",), ("MEASUREMENT_CARD.json",), ok_exit_codes=(0, 1)),
    Generator("paper-tables", ("scripts/export_paper_tables.py",), ("paper/generated",)),
    Generator("space-stats", ("scripts/export_space_data.py", "--stats-only"), ("space/public/data/stats.json",)),
    # The committed probe on the committed features (D127): offline, a few seconds.
    Generator("h6-a8-audit", ("scripts/h6_a8_audit.py",), ("data/h6_a8_predictions.json",)),
    Generator(
        "h6-all-labels-extract",
        ("scripts/h6_all_labels_posthoc.py", "--extract"),
        ("data/h6_all_labels_predictions.json", "data/h6_all_labels_posthoc.json", "docs/H6-ALL-LABELS-POSTHOC.md"),
    ),
)


@dataclass(frozen=True)
class NumericCheck:
    """A slow check that compares numerically instead of by bytes, and says why it must."""

    name: str
    argv: tuple[str, ...]
    report_flag: str  # passed with a path when the caller wants what was measured saved


# Run with `--slow`: they need the network and minutes. Each exits nonzero on disagreement.
NUMERIC_CHECKS: tuple[NumericCheck, ...] = (
    NumericCheck("dinov2-reextraction", ("scripts/check_dinov2_reextraction.py",), "--report"),
)


def run_numeric_check(root: Path, numeric: NumericCheck, report: Path | None) -> list[str]:
    """Run one numeric check, its output passed through. Returns the reasons it failed."""
    argv = [sys.executable, *numeric.argv]
    if report is not None:
        argv += [numeric.report_flag, str(report)]
    proc = subprocess.run(argv, cwd=root, check=False)
    if proc.returncode != 0:
        return [f"{numeric.name}: exited {proc.returncode}"]
    return []


def _files(root: Path, outputs: tuple[str, ...]) -> list[Path]:
    found: list[Path] = []
    for rel in outputs:
        path = root / rel
        if path.is_dir():
            found.extend(p for p in path.rglob("*") if p.is_file())
        elif path.is_file():
            found.append(path)
    return sorted(found)


def _comparable(root: Path, path: Path, data: bytes) -> bytes:
    pattern = _VOLATILE.get(path.relative_to(root).as_posix())
    return pattern.sub(b"", data) if pattern else data


def snapshot(root: Path, outputs: tuple[str, ...]) -> dict[Path, bytes]:
    return {path: path.read_bytes() for path in _files(root, outputs)}


def restore(root: Path, outputs: tuple[str, ...], before: dict[Path, bytes]) -> None:
    for path in _files(root, outputs):
        if path not in before:
            path.unlink()
    for path, data in before.items():
        if not path.is_file() or path.read_bytes() != data:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)


def compare(root: Path, before: dict[Path, bytes], after: dict[Path, bytes]) -> list[str]:
    drift = []
    for path in sorted(before.keys() | after.keys()):
        rel = path.relative_to(root).as_posix()
        if path not in after:
            drift.append(f"{rel}: committed, but the generator no longer writes it")
        elif path not in before:
            drift.append(f"{rel}: written by the generator, but not committed")
        elif _comparable(root, path, before[path]) != _comparable(root, path, after[path]):
            old = hashlib.sha256(before[path]).hexdigest()[:12]
            new = hashlib.sha256(after[path]).hexdigest()[:12]
            drift.append(f"{rel}: committed {old}, regenerated {new}")
    return drift


def check(root: Path, generator: Generator) -> list[str]:
    before = snapshot(root, generator.outputs)
    if not before:
        return [f"{generator.name}: none of {list(generator.outputs)} exists"]
    try:
        proc = subprocess.run(
            [sys.executable, *generator.argv], cwd=root, capture_output=True, text=True, check=False
        )
        if proc.returncode not in generator.ok_exit_codes:
            tail = (proc.stderr or proc.stdout).strip().splitlines()[-3:]
            return [f"{generator.name}: generator exited {proc.returncode}: {' | '.join(tail)}"]
        return compare(root, before, snapshot(root, generator.outputs))
    finally:
        restore(root, generator.outputs, before)


def uncommitted(root: Path, generator: Generator) -> list[str]:
    """Outputs that differ from HEAD: the comparison would be against a hand edit, not a commit."""
    proc = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain", "--", *generator.outputs],
        capture_output=True, text=True, check=True,
    )
    return [line[3:] for line in proc.stdout.splitlines()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument(
        "--slow",
        action="store_true",
        help="include generators marked slow, and the numeric checks that need the network",
    )
    parser.add_argument(
        "--numeric-report",
        type=Path,
        default=None,
        help="with --slow: save what the numeric check measured to this JSON file",
    )
    parser.add_argument(
        "--require-claimed-python",
        action="store_true",
        help="fail, rather than skip with a notice, on an interpreter other than the claimed one (CI sets this)",
    )
    parser.add_argument("--only", action="append", default=[], help="run only this generator (repeatable)")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if sys.version_info[:2] != _CLAIMED_PYTHON:
        found = ".".join(map(str, sys.version_info[:2]))
        claimed = ".".join(map(str, _CLAIMED_PYTHON))
        message = f"byte identity is claimed on Python {claimed} only; this is {found}"
        if args.require_claimed_python:
            print(f"deterministic-artifacts: REFUSING, {message}.", file=sys.stderr)
            return 2
        print(f"deterministic-artifacts: SKIPPED, NOTHING WAS CHECKED: {message}.", file=sys.stderr)
        return 0
    known = {g.name for g in GENERATORS} | {n.name for n in NUMERIC_CHECKS}
    unknown = sorted(set(args.only) - known)
    if unknown:
        print(f"deterministic-artifacts: unknown generator(s) {unknown}; known: {sorted(known)}", file=sys.stderr)
        return 2
    selected = [g for g in GENERATORS if (g.name in args.only if args.only else args.slow or not g.slow)]
    numeric = [n for n in NUMERIC_CHECKS if (n.name in args.only if args.only else args.slow)]
    skipped = [g.name for g in GENERATORS if g not in selected] + [n.name for n in NUMERIC_CHECKS if n not in numeric]
    failures = 0
    for generator in selected:
        dirty = uncommitted(root, generator)
        drift = check(root, generator)
        if dirty:
            drift.append(f"{generator.name}: outputs differ from HEAD before regeneration: {dirty}")
        if drift:
            failures += 1
            for line in drift:
                print(f"deterministic-artifacts: DRIFT {line}", file=sys.stderr)
        else:
            print(f"deterministic-artifacts: {generator.name}: regenerates byte for byte")
    numeric_failures = 0
    for check_ in numeric:
        sys.stdout.flush()
        problems = run_numeric_check(root, check_, args.numeric_report)
        if problems:
            numeric_failures += 1
            for line in problems:
                print(f"deterministic-artifacts: DISAGREES {line}", file=sys.stderr)
        else:
            print(f"deterministic-artifacts: {check_.name}: agrees within its stated tolerances")
    if skipped:
        print(f"deterministic-artifacts: not run: {skipped}")
    if failures or numeric_failures:
        print(
            f"deterministic-artifacts: REFUSING, {failures} of {len(selected)} generator(s) drifted"
            f" and {numeric_failures} of {len(numeric)} numeric check(s) disagreed.",
            file=sys.stderr,
        )
        return 1
    print(
        f"deterministic-artifacts: {len(selected)} generator(s) reproduce the committed bytes"
        + (f"; {len(numeric)} numeric check(s) agree." if numeric else ".")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
