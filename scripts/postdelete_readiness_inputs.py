"""Dependency surface of the post-delete execution-readiness package.

This module is deliberately dependency-free so the generator, its tests and any close-order
tooling can share one exact input surface. The surface is not a hand-maintained list of the
scripts that happened to matter once: the script half is the transitive closure of sibling
Python modules reachable from the generator and from the scripts its operator commands invoke.
That is the dependency-aware property the artifact pins: when a merge adds an import anywhere
in that closure, the new file joins the pinned surface and the committed package is stale until
regenerated.
"""

from __future__ import annotations

import ast
import fnmatch
from pathlib import Path

JSON_PATH = Path("docs/POSTDELETE-EXECUTION-READINESS.json")
MD_PATH = Path("docs/POSTDELETE-EXECUTION-READINESS.md")
OUTPUTS = (JSON_PATH, MD_PATH)
FULL_RUN = Path("docs/observations/waiver-rehearsal/d178-full-run.json")
W20_INTERRUPTED_RUN = Path("docs/observations/waiver-rehearsal/w20-interrupted-run.json")
W20_INTERRUPTED_LOG = Path("docs/observations/waiver-rehearsal/w20-interrupted-waiver-followup-rehearse.log")
W21_INTERRUPTED_RUN = Path("docs/observations/waiver-rehearsal/w21-interrupted-run.json")
W21_INTERRUPTED_HARVEST = Path("docs/observations/waiver-rehearsal/w21-second-rehearsal-interruption-harvest.json")
W21_INTERRUPTED_INPUTS = (W21_INTERRUPTED_RUN, W21_INTERRUPTED_HARVEST)
W21_SECOND_INTERRUPTED_RUN = Path("docs/observations/waiver-rehearsal/w21-second-interrupted-run.json")
W21_SECOND_INTERRUPTED_HARVEST = Path("docs/observations/waiver-rehearsal/w21-second-interrupted-harvest.json")
W21_SECOND_INTERRUPTED_STDOUT = Path("docs/observations/waiver-rehearsal/w21-second-interrupted-followup-rehearsal.out")
W21_SECOND_INTERRUPTED_PREFLIGHT = Path("docs/observations/waiver-rehearsal/w21-second-interrupted-preflight.out")
W21_SECOND_INTERRUPTED_INPUTS = (
    W21_SECOND_INTERRUPTED_RUN,
    W21_SECOND_INTERRUPTED_HARVEST,
    W21_SECOND_INTERRUPTED_STDOUT,
    W21_SECOND_INTERRUPTED_PREFLIGHT,
)
W24_INTERRUPTED_RUN = Path("docs/observations/waiver-rehearsal/w24-interrupted-run.json")
W24_INTERRUPTED_HARVEST = Path("docs/observations/waiver-rehearsal/w24-interrupted-harvest.json")
W24_INTERRUPTED_STATUS = Path("docs/observations/waiver-rehearsal/w24-interrupted-status-before-heavy.out")
W24_INTERRUPTED_INPUTS = (
    W24_INTERRUPTED_RUN,
    W24_INTERRUPTED_HARVEST,
    W24_INTERRUPTED_STATUS,
)
MAKEFILE = Path("Makefile")

# The generator itself determines the rendering. `waiver_rule_decision.py` is also an entry
# point because the exact success-branch operator command invokes it even though the renderer
# does not import it. Every sibling module reachable from either file is discovered, not typed
# out again here.
SCRIPT_ENTRYPOINTS = (
    Path("scripts/postdelete_execution_readiness.py"),
    Path("scripts/waiver_rule_decision.py"),
    Path("scripts/heavyweight_environment_contract.py"),
    # `post_delete_cascade.py` invokes these artifact lanes in fresh Python
    # subprocesses. They are operator-command dependencies even though a static
    # import scan no longer reaches them through the cascade module.
    Path("scripts/d347_allowlist_owner_packet.py"),
    Path("scripts/integration_report_wording.py"),
    Path("scripts/postdelete_validation_log_precondition.py"),
    Path("scripts/closeorder_rehearsal_precondition_cascade.py"),
)
NON_SCRIPT_INPUTS = (MAKEFILE, FULL_RUN, W20_INTERRUPTED_RUN, W20_INTERRUPTED_LOG, *W21_INTERRUPTED_INPUTS, *W21_SECOND_INTERRUPTED_INPUTS, *W24_INTERRUPTED_INPUTS)

# Representatives of every semantic dependency class. These are not the whole surface; they
# are the inputs whose absence cannot be justified merely because a static import was edited.
REQUIRED_INPUTS = (
    MAKEFILE,
    Path("scripts/postdelete_execution_readiness.py"),
    Path("scripts/postdelete_readiness_inputs.py"),
    Path("scripts/close_chain.py"),
    Path("scripts/history_waiver_followup.py"),
    Path("scripts/history_waiver_cleanup.py"),
    Path("scripts/waiver_rehearsal_chain.py"),
    Path("scripts/waiver_rule_decision.py"),
    Path("scripts/post_delete_cascade.py"),
    Path("scripts/heavyweight_environment_contract.py"),
    FULL_RUN,
    W20_INTERRUPTED_RUN,
    W20_INTERRUPTED_LOG,
    *W21_INTERRUPTED_INPUTS,
    *W21_SECOND_INTERRUPTED_INPUTS,
    *W24_INTERRUPTED_INPUTS,
)


def sibling_imports(source: Path, scripts_dir: Path) -> list[Path]:
    """Sibling script modules imported by `source`, in deterministic order."""
    tree = ast.parse(source.read_text(), filename=str(source))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return sorted(Path("scripts") / f"{name}.py" for name in names if (scripts_dir / f"{name}.py").is_file())


def script_dependency_closure(root: Path, entrypoints: tuple[Path, ...] = SCRIPT_ENTRYPOINTS) -> tuple[Path, ...]:
    """The transitive sibling-import closure of the script entry points under `root`.

    Only imports that resolve to files beside the entry point count. Standard-library and
    package imports are environment dependencies, not repository-authored inputs of this
    generated package. Missing entry points are errors rather than silently narrow surfaces.
    """
    scripts_dir = root / "scripts"
    queue = list(dict.fromkeys(entrypoints))
    seen: list[Path] = []
    while queue:
        rel = queue.pop(0)
        if rel in seen:
            continue
        source = root / rel
        if not source.is_file():
            raise FileNotFoundError(f"dependency entry point is missing: {rel}")
        seen.append(rel)
        for dep in sibling_imports(source, scripts_dir):
            if dep not in seen and dep not in queue:
                queue.append(dep)
    return tuple(seen)


def authority_input_paths(root: Path) -> tuple[Path, ...]:
    """Every repository file whose bytes pin the generated readiness package."""
    paths = [*NON_SCRIPT_INPUTS, *script_dependency_closure(root)]
    return tuple(dict.fromkeys(paths))


def dependency_surface_problems(
    inputs: tuple[Path, ...],
    outputs: tuple[Path, ...] = OUTPUTS,
    required: tuple[Path, ...] = REQUIRED_INPUTS,
) -> list[str]:
    """Why a claimed input surface cannot be the readiness package's fixed-point surface."""
    problems: list[str] = []
    missing = [str(path) for path in required if path not in inputs]
    if missing:
        problems.append("required input(s) missing: " + ", ".join(missing))
    duplicated = sorted(str(path) for path in set(inputs) if inputs.count(path) != 1)
    if duplicated:
        problems.append("input(s) listed more than once: " + ", ".join(duplicated))
    self_referential = [
        str(output)
        for output in outputs
        if any(fnmatch.fnmatchcase(str(output), str(pattern)) for pattern in inputs)
    ]
    if self_referential:
        problems.append("output(s) are also inputs: " + ", ".join(self_referential))
    return problems
