"""Hold the Space as built here to the bytes the committed publish plan names (D137).

`docs/HF-PUBLISH-PLAN.json` records a SHA-256 for every file a publish would send. The offline
gate (`scripts/hf_publish.py --check`, D125) re-stages the dataset and the model and rechecks
the Space files that are tracked (`space/README.md`, `space/public/`). The Space's bundled
script, stylesheet and `index.html` come out of `npm run build`; they have no tracked
counterpart, so until this check nothing compared the plan's hashes of them with a build.

    make space                              # needs node
    python3 scripts/check_space_build.py    # offline; exit 1 on any difference

It hashes `space/dist/` and `space/README.md` (the tree `hf_publish.stage_space` stages) and
compares the result, both ways, with `targets.space.staged` in the committed plan: a file the
plan names and the build lacks, a file the build wrote and the plan does not name, and a file
whose bytes differ are each an error. It prints the node and npm that are on the path beside
the ones the plan recorded. They are reported and not compared: the claim under test is that
the bytes agree, whatever built them.

`--report FILE` also writes what was compared: the toolchain here, the plan's commit and
package digest, the lock file's digest, and each file's hash on both sides. A report is a
dated observation of one build on one machine; `docs/observations/space-build/` holds the
ones D137 cites.

Standard library only, so the CI job that builds the Space runs it with nothing installed.
It reads the committed plan and a local build and asks the network nothing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
PLAN = "docs/HF-PUBLISH-PLAN.json"


def built_space(root: Path = _ROOT) -> dict[str, Path]:
    """Hub path -> local file: `space/dist/` as built, plus the Space card. Empty if unbuilt."""
    dist = root / "space" / "dist"
    if not (dist / "index.html").is_file():
        return {}
    tree = {p.relative_to(dist).as_posix(): p for p in sorted(dist.rglob("*")) if p.is_file()}
    tree["README.md"] = root / "space" / "README.md"
    return tree


def sha256s(tree: dict[str, Path]) -> dict[str, str]:
    return {path: hashlib.sha256(tree[path].read_bytes()).hexdigest() for path in sorted(tree)}


def staged_differences(name: str, planned: dict[str, Any], now: dict[str, str]) -> list[str]:
    """Both ways: every path the plan staged for `name` and every path staged now."""
    errors = []
    for path in sorted(set(planned) | set(now)):
        then = planned[path]["sha256"] if path in planned else None
        if then == now.get(path):
            continue
        if path not in now:
            errors.append(f"{name} `{path}`: the plan names it and it is not staged here")
        elif then is None:
            errors.append(f"{name} `{path}`: staged here and not named by the plan")
        else:
            errors.append(f"{name} `{path}`: sha256 {now[path]} here, {then} in the plan")
    return errors


def space_build_errors(root: Path = _ROOT, plan: dict[str, Any] | None = None) -> list[str]:
    if plan is None:
        if not (root / PLAN).is_file():
            return [f"{PLAN} is missing: run `make hf-plan`"]
        plan = json.loads((root / PLAN).read_text())
    tree = built_space(root)
    if not tree:
        return ["space/dist/index.html is missing: run `make space` first (needs node)"]
    return staged_differences("space", plan["targets"]["space"]["staged"], sha256s(tree))


def _tool_version(tool: str) -> str | None:
    try:
        return subprocess.run([tool, "--version"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def report(root: Path, plan: dict[str, Any], errors: list[str]) -> dict[str, Any]:
    """What one build was compared with, file by file."""
    now = sha256s(built_space(root))
    planned = plan["targets"]["space"]["staged"]
    lock = root / "space" / "package-lock.json"
    return {
        "schema": 1,
        "observed_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "platform": platform.platform(),
        "node": _tool_version("node"),
        "npm": _tool_version("npm"),
        "package_lock_sha256": hashlib.sha256(lock.read_bytes()).hexdigest() if lock.is_file() else None,
        "plan_built_from_commit": plan["built_from_commit"],
        "plan_package_digest": plan.get("package_digest"),
        "plan_space_build": plan.get("space_build"),
        "identical": not errors,
        "errors": errors,
        "files": {
            path: {"built_sha256": now.get(path), "plan_sha256": planned[path]["sha256"] if path in planned else None}
            for path in sorted(set(now) | set(planned))
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--report", type=Path, metavar="FILE", help="also write what was compared, as JSON")
    args = parser.parse_args(argv)
    plan = json.loads((_ROOT / PLAN).read_text()) if (_ROOT / PLAN).is_file() else None
    errors = space_build_errors(_ROOT, plan)
    for error in errors:
        print(f"space-build: {error}", file=sys.stderr)
    if plan is not None:
        recorded = plan.get("space_build", {})
        print(
            f"space-build: built here with node {_tool_version('node')}, npm {_tool_version('npm')};"
            f" the plan ({plan['built_from_commit'][:12]}) recorded node {recorded.get('node')}, npm {recorded.get('npm')}"
        )
        if not errors:
            print(f"space-build: {len(plan['targets']['space']['staged'])} file(s), each the bytes the plan names")
    if args.report and plan is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report(_ROOT, plan, errors), indent=1, sort_keys=True) + "\n")
    print(f"space-build check: {'FAIL' if errors else 'ok'}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
