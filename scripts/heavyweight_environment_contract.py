"""The heavyweight validation dependency contract, and the wave-22 negative rehearsal read through it.

`make validate` is not a minimal-dependency command in this repository. Its test and typecheck
steps import the DINOv2/probe stack, and CI installs the `probes` extra before validation. A
worker Python without that stack cannot produce either a positive or a scientific negative
validation result: it can only produce an environment-provisioning defect. This module makes
that contract explicit, probes the current Python on request, and classifies the preserved
wave-22 post-delete validation log without hiding the independent content/procedural defects
in the same record.

    python3 scripts/heavyweight_environment_contract.py --write
    python3 scripts/heavyweight_environment_contract.py --check
    python3 scripts/heavyweight_environment_contract.py --probe

`--write` and `--check` are offline and environment-independent: they read committed bytes.
`--probe` writes nothing and exits nonzero when the current Python lacks a declared module.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any, cast

sys.path.insert(0, str(Path(__file__).resolve().parent))

import history_waiver_followup as hwf  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
W22_RECORD_JSON = Path("docs/observations/waiver-rehearsal/postdelete-failed-6af3dc85abfb-20261207T023654Z.json")
W22_RECORD_MD = Path("docs/observations/waiver-rehearsal/postdelete-failed-6af3dc85abfb-20261207T023654Z.md")
W22_VALIDATE_LOG = Path("docs/observations/waiver-rehearsal/postdelete-failed-6af3dc85abfb-20261207T023654Z.validate.log")
OUT_JSON = Path("docs/HEAVYWEIGHT-ENVIRONMENT-CONTRACT.json")
OUT_MD = Path("docs/HEAVYWEIGHT-ENVIRONMENT-CONTRACT.md")
SCHEMA = "vernier.heavyweight-environment-contract/1"
CI_INSTALL_COMMAND = 'pip install -e ".[dev,data,stats,probes,judges,cloud]" -c constraints.txt'

# The modules directly imported by scripts/check_dinov2_reextraction.py:environment(), plus
# the cloud-only modules that the exact strict-typecheck target must resolve because it includes
# cloud/.  The heavyweight part of the contract is torch/transformers; aiohttp/modal are not
# heavyweight, but their absence still makes strict typecheck environmentally unexecutable.  In
# either case a missing module is provisioning evidence only.  `import_name` is the Python module
# spelling and `distribution` is the packaging spelling pinned by constraints.txt.
MODULE_CONTRACT: dict[str, dict[str, Any]] = {
    "numpy": {
        "import_name": "numpy",
        "distribution": "numpy",
        "heavyweight": False,
        "extra": "probes",
        "contract_group": "dinov2-replay-and-typecheck",
        "required_for": ["the DINOv2 replay/re-extraction environment report", "the probe replay arithmetic"],
    },
    "pillow": {
        "import_name": "PIL",
        "distribution": "pillow",
        "heavyweight": False,
        "extra": "probes",
        "contract_group": "dinov2-replay-and-typecheck",
        "required_for": ["frame decoding and preprocessing behind DINOv2 feature extraction"],
    },
    "scikit-learn": {
        "import_name": "sklearn",
        "distribution": "scikit-learn",
        "heavyweight": False,
        "extra": "probes",
        "contract_group": "dinov2-replay-and-typecheck",
        "required_for": ["the committed linear probe behind the DINOv2 prediction replay"],
    },
    "torch": {
        "import_name": "torch",
        "distribution": "torch",
        "heavyweight": True,
        "extra": "probes",
        "contract_group": "dinov2-replay-and-typecheck",
        "required_for": [
            "DINOv2 feature extraction",
            "the DINOv2 prediction replay's environment report",
            "strict typechecking of scripts that import torch",
        ],
    },
    "transformers": {
        "import_name": "transformers",
        "distribution": "transformers",
        "heavyweight": True,
        "extra": "probes",
        "contract_group": "dinov2-replay-and-typecheck",
        "required_for": [
            "loading the DINOv2 backbone",
            "the DINOv2 prediction replay's environment report",
            "strict typechecking of scripts that import transformers",
        ],
    },
    "aiohttp": {
        "import_name": "aiohttp",
        "distribution": "aiohttp",
        "heavyweight": False,
        "extra": "cloud",
        "contract_group": "strict-typecheck-cloud",
        "required_for": [
            "strict typechecking of cloud/modal_qwen3vl.py",
            "the cloud smoke-test client's HTTP session",
        ],
    },
    "modal": {
        "import_name": "modal",
        "distribution": "modal",
        "heavyweight": False,
        "extra": "cloud",
        "contract_group": "strict-typecheck-cloud",
        "required_for": [
            "strict typechecking of cloud/modal_qwen3vl.py",
            "deploying the OpenAI-compatible Qwen3-VL server",
        ],
    },
}
HEAVYWEIGHT_MODULES = tuple(key for key, row in MODULE_CONTRACT.items() if row["heavyweight"])
TYPECHECK_CLOUD_MODULES = tuple(key for key, row in MODULE_CONTRACT.items() if row["contract_group"] == "strict-typecheck-cloud")
TYPECHECK_COMMAND = "python3 -m mypy src/vernier tests scripts cloud"
DINOV2_TEST = "tests/test_dinov2_reextraction.py"
W20_AUDIT_TEST = "tests/test_w20_integration_audit.py"
EXPECTED_SNAPSHOT_TARGETS = {"check-hf-publish", "check-release-metadata"}

_MYPY_ERROR = re.compile(r"^((?:src|tests|scripts|cloud)/[^\s:]+):(\d+): error: (.+?) \[([A-Za-z0-9_-]+)\]\s*$", re.M)
_MODULE_NOT_FOUND = re.compile(r"ModuleNotFoundError: No module named '([^']+)'")
_FAILED_TEST_FILE = re.compile(r"^FAILED (tests/[\w.]+\.py)::", re.M)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _file_fact(root: Path, rel: Path, origin: str) -> dict[str, Any]:
    path = root / rel
    data = path.read_bytes()
    return {"path": str(rel), "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "origin": origin}


def _constraint_pin(root: Path, distribution: str) -> str | None:
    for line in (root / "constraints.txt").read_text().splitlines():
        if line.startswith(f"{distribution}=="):
            return line.split("==", 1)[1].split(" ", 1)[0]
    return None


def _declared_in_extra(root: Path, distribution: str, extra: str) -> bool:
    """Whether pyproject names this exact distribution in the named optional-dependencies extra."""
    parsed = tomllib.loads((root / "pyproject.toml").read_text())
    requirements = parsed.get("project", {}).get("optional-dependencies", {}).get(extra, [])
    prefix = distribution.lower()
    return any(str(requirement).lower().startswith(prefix) for requirement in requirements)


def contract_surface(root: Path) -> dict[str, Any]:
    """The declared contract, tied to the files that declare it rather than typed from memory."""
    workflow = (root / ".github/workflows/ci.yml").read_text()
    rows = []
    for key, spec in MODULE_CONTRACT.items():
        distribution = cast(str, spec["distribution"])
        rows.append(
            {
                "name": key,
                "import_name": spec["import_name"],
                "distribution": distribution,
                "heavyweight": spec["heavyweight"],
                "contract_group": spec["contract_group"],
                "declaring_extra": spec["extra"],
                "required_for": list(spec["required_for"]),
                # Kept under its wave-22 name because the registered-boundary boolean inventory
                # already admits it. It remains a literal fact about the probes extra;
                # `declaring_extra` says where the module's contract declaration belongs.
                "declared_in_probes_extra": _declared_in_extra(root, distribution, "probes"),
                "constraint_pin": _constraint_pin(root, distribution),
            }
        )
    return {
        "install_command": CI_INSTALL_COMMAND,
        "ci_workflow_carries_install_command": CI_INSTALL_COMMAND in workflow,
        "modules": rows,
        "strict_typecheck": {
            "command": TYPECHECK_COMMAND,
            "command_surfaces": ["src/vernier", "tests", "scripts", "cloud"],
            "cloud_modules": list(TYPECHECK_CLOUD_MODULES),
            "heavyweight_modules": list(HEAVYWEIGHT_MODULES),
            "truthful_boundary": (
                "If this command cannot resolve aiohttp, modal, torch or another contract module, the execution is an "
                "environment-provisioning defect: it establishes neither strict-type cleanliness nor a strict-type regression"
            ),
        },
        "reading": (
            "Full validation requires the project environment CI installs, including the probes and cloud extras; "
            "a missing declared module is an environment-provisioning defect before it is any scientific or content result"
        ),
    }


def module_available(import_name: str) -> bool:
    try:
        return importlib.util.find_spec(import_name) is not None
    except (ImportError, AttributeError, ValueError):
        return False


def environment_probe(root: Path = ROOT) -> dict[str, Any]:
    """The current Python against the contract. Diagnostic only; nothing is installed."""
    rows = []
    missing = []
    version_mismatches = []
    for key, spec in MODULE_CONTRACT.items():
        import_name = cast(str, spec["import_name"])
        distribution = cast(str, spec["distribution"])
        constraint_pin = _constraint_pin(root, distribution)
        present = module_available(import_name)
        try:
            version: str | None = importlib.metadata.version(distribution)
        except importlib.metadata.PackageNotFoundError:
            version = None
        if not present:
            missing.append(key)
        version_matches = present and version is not None and constraint_pin is not None and version == constraint_pin
        if present and not version_matches:
            version_mismatches.append(key)
        rows.append(
            {
                "name": key,
                "import_name": import_name,
                "distribution": distribution,
                "heavyweight": spec["heavyweight"],
                "contract_group": spec["contract_group"],
                "declaring_extra": spec["extra"],
                "present": present,
                "distribution_version": version,
                "constraint_pin": constraint_pin,
                "version_matches_constraint": version_matches,
            }
        )
    return {
        "python": sys.version.split()[0],
        "python_executable": sys.executable,
        "modules": rows,
        "missing": missing,
        "version_mismatches": version_mismatches,
        "satisfies_contract": not missing and not version_mismatches,
        "install_command": CI_INSTALL_COMMAND,
        "reading": "a nonzero probe is an environment-provisioning refusal input, not validation evidence and not a negative scientific result",
    }


def _validate_step(rehearsal: dict[str, Any]) -> dict[str, Any]:
    for step in rehearsal["steps"]:
        if step["step"] == hwf.VALIDATE_STEP:
            return cast(dict[str, Any], step)
    raise ValueError(f"the preserved record has no step {hwf.VALIDATE_STEP!r}")


def _failure_blocks(log_text: str) -> list[str]:
    failures = re.search(r"(?m)^=+ FAILURES =+$", log_text)
    summary = re.search(r"(?m)^=+ short test summary info =+$", log_text)
    if failures is None or summary is None or summary.start() <= failures.end():
        return []
    after = log_text[failures.end() : summary.start()]
    headers = list(re.finditer(r"(?m)^_{3,}\s+test[^\n]*?\s+_{3,}$", after))
    return [after[match.start() : headers[index + 1].start() if index + 1 < len(headers) else len(after)] for index, match in enumerate(headers)]


def missing_modules_by_test_file(log_text: str) -> dict[str, list[str]]:
    """Declared or undeclared import failures inside each pytest failure block, keyed by test file."""
    found: dict[str, set[str]] = {}
    for block in _failure_blocks(log_text):
        files = set(re.findall(r"tests/test_[\w.]+\.py", block))
        missing = set(_MODULE_NOT_FOUND.findall(block))
        for path in files:
            found.setdefault(path, set()).update(missing)
    return {path: sorted(modules) for path, modules in sorted(found.items())}


def _source_line(root: Path, rel: str, line_number: int, source_revision: str | None = None) -> str:
    try:
        if source_revision is not None:
            shown = subprocess.run(["git", "show", f"{source_revision}:{rel}"], cwd=root, capture_output=True, text=True, check=False)
            if shown.returncode != 0:
                return ""
            lines = shown.stdout.splitlines()
        else:
            lines = (root / rel).read_text().splitlines()
        return lines[line_number - 1]
    except (IndexError, OSError):
        return ""


def _contract_module_key(module: str | None) -> str | None:
    if module is None:
        return None
    for key, spec in MODULE_CONTRACT.items():
        import_name = cast(str, spec["import_name"])
        if module == import_name or module.startswith(import_name + "."):
            return key
    return None


def _contract_module_in_source(source_line: str) -> str | None:
    for key, spec in MODULE_CONTRACT.items():
        if cast(str, spec["import_name"]) in source_line:
            return key
    return None


def _missing_module_classification(key: str, cascade: bool = False) -> str:
    prefix = "cascade of a missing declared" if cascade else "missing declared"
    if key in HEAVYWEIGHT_MODULES:
        return f"{prefix} heavyweight module"
    if key in TYPECHECK_CLOUD_MODULES:
        return f"{prefix} strict-typecheck cloud module"
    return f"{prefix} contract module"


def analyze_mypy(root: Path, log_text: str, source_revision: str | None = None) -> dict[str, Any]:
    """Classify the typecheck output in a validation log.

    An `import-not-found` error naming a declared heavyweight module is provisioning.  An
    `unused-ignore` on a source line that itself uses that module is its cascade: the missing
    import makes the module object untyped, so the ignore disappears with the same provisioning
    defect.  Every other error remains a content/type defect.
    """
    start = log_text.find("python3 -m mypy")
    if start < 0:
        return {"mypy_output_present": False, "source_revision": source_revision, "errors": [], "classification": "no typecheck output in this log", "content_errors": []}
    end = log_text.find("python3 scripts/generate_fixtures.py", start)
    section = log_text[start:end if end >= 0 else len(log_text)]
    errors = []
    content_errors = []
    for match in _MYPY_ERROR.finditer(section):
        path, line_text, message, code = match.groups()
        line_number = int(line_text)
        module_match = re.search(r'module named "([^"]+)"', message)
        module = module_match.group(1) if module_match else None
        source_line = _source_line(root, path, line_number, source_revision)
        module_key = _contract_module_key(module)
        cascade_key = _contract_module_in_source(source_line)
        if code == "import-not-found" and module_key is not None:
            classification = _missing_module_classification(module_key)
        elif code == "unused-ignore" and cascade_key is not None:
            classification = _missing_module_classification(cascade_key, cascade=True)
        else:
            classification = "content/type defect"
            content_errors.append(f"{path}:{line_number}")
        errors.append(
            {
                "path": path,
                "line": line_number,
                "code": code,
                "message": message.strip(),
                "module_named": module,
                "source_line": source_line.strip(),
                "classification": classification,
            }
        )
    if errors and not content_errors:
        classification = "environment provisioning defect"
        basis = "every observed mypy error is a missing declared contract-module import or its source-line cascade"
    elif errors:
        classification = "mixed environment/content failure"
        basis = "at least one observed mypy error is not explained by the declared dependency contract"
    else:
        classification = "no typecheck failure evidence in this log"
        basis = "no mypy error line was observed"
    return {
        "mypy_output_present": True,
        "source_revision": source_revision,
        "errors": errors,
        "classification": classification,
        "basis": basis,
        "content_errors": content_errors,
    }


def analyze_dinov2_test(log_text: str) -> dict[str, Any]:
    by_file = missing_modules_by_test_file(log_text)
    missing = by_file.get(DINOV2_TEST, [])
    missing_declared = [name for name in missing if name in {cast(str, row["import_name"]) for row in MODULE_CONTRACT.values()}]
    if missing_declared:
        classification = "environment provisioning defect"
        basis = "the test failed while importing a declared DINOv2 dependency, before any feature, prediction or tolerance comparison ran"
    elif missing:
        classification = "environment provisioning defect outside the declared contract"
        basis = "the test failed on an import, but that import is not one this contract declares"
    else:
        classification = "content/scientific failure evidence"
        basis = "no missing-module import failure is observed in this test's failure block"
    return {
        "test_file": DINOV2_TEST,
        "failed_in_log": DINOV2_TEST in set(_FAILED_TEST_FILE.findall(log_text)),
        "missing_modules_in_failure_block": missing,
        "missing_declared_modules": missing_declared,
        "classification": classification,
        "basis": basis,
        "scientific_reading": "No DINOv2 feature/prediction agreement or disagreement is measured by a run that stops at the missing import",
    }


def _classify_target(item: str, mypy: dict[str, Any]) -> dict[str, str]:
    if item in EXPECTED_SNAPSHOT_TARGETS:
        return {
            "item": item,
            "kind": "expected post-delete snapshot casualty",
            "basis": "D211 expects the snapshot-bearing gates to fail after the removal appends a decision entry",
        }
    if item == "typecheck":
        return {"item": item, "kind": cast(str, mypy["classification"]), "basis": cast(str, mypy["basis"])}
    if item == "test":
        return {
            "item": item,
            "kind": "aggregate target; read its file rows",
            "basis": "the target mixes expected snapshot casualties with file rows classified separately below",
        }
    return {"item": item, "kind": "unclassified", "basis": "no rule in this artifact covers the row"}


def _classify_file(item: str, expected: set[str], dinov2: dict[str, Any]) -> dict[str, str]:
    if item in expected:
        return {
            "item": item,
            "kind": "expected post-delete snapshot casualty",
            "basis": "the rehearsal record expected this snapshot test file under D211",
        }
    if item == DINOV2_TEST:
        return {"item": item, "kind": cast(str, dinov2["classification"]), "basis": cast(str, dinov2["basis"])}
    if item == W20_AUDIT_TEST:
        return {
            "item": item,
            "kind": "content/procedural defect independent of the Python environment",
            "basis": "the failure is a generated wave-20 audit byte-currentness mismatch inside the post-removal tree, not a missing dependency",
        }
    return {"item": item, "kind": "unclassified", "basis": "no rule in this artifact covers the row"}


def build(root: Path) -> dict[str, Any]:
    harvested = json.loads((root / W22_RECORD_JSON).read_text())
    rehearsal = harvested["removal_rehearsal"]
    validate = _validate_step(rehearsal)
    observed = validate["observed"]
    log_text = (root / W22_VALIDATE_LOG).read_text()
    log_sha256 = sha256_file(root / W22_VALIDATE_LOG)
    mypy = analyze_mypy(root, log_text, source_revision=cast(str, rehearsal["head_commit"]))
    dinov2 = analyze_dinov2_test(log_text)
    expected_files = set(observed["expected_test_files"])
    target_rows = [_classify_target(item, mypy) for item in observed["targets_failed"]]
    file_rows = [_classify_file(item, expected_files, dinov2) for item in observed["test_files_failed"]]
    prevalidation_failures = [
        {
            "step": step["step"],
            "kind": "content/procedural defect independent of the Python environment",
            "basis": "the step compares the removal's file shape or cascade shape before validation and does not import the heavyweight stack",
        }
        for step in rehearsal["steps"]
        if step is not validate and not step["ok"]
    ]
    return {
        "schema": SCHEMA,
        "generated_by": "python3 scripts/heavyweight_environment_contract.py --write",
        "decides": "nothing. This artifact classifies provisioning and content/procedural failure rows in preserved negative evidence; it does not retake validation, excuse the rehearsal, repair the environment, or claim a scientific result",
        "dependency_contract": contract_surface(root),
        "wave22_negative_rehearsal": {
            "evidence_files": [
                _file_fact(root, W22_RECORD_JSON, "the exact completed wave-22 post-delete rehearsal record that did not hold"),
                _file_fact(root, W22_RECORD_MD, "the exact rendered companion of that negative rehearsal record"),
                _file_fact(root, W22_VALIDATE_LOG, "the exact detailed validation log preserved with that negative rehearsal"),
            ],
            "head_commit": rehearsal["head_commit"],
            "observed_at": rehearsal["observed_at"],
            "python": rehearsal["python"],
            "validate_ran": rehearsal["validate_ran"],
            "all_ok": rehearsal["all_ok"],
            "completion": "completed negative rehearsal",
            "validate_log_sha256_in_record": observed["log_sha256"],
            "validate_log_sha256_of_preserved_bytes": log_sha256,
            "prevalidation_failures": prevalidation_failures,
            "target_rows": target_rows,
            "test_file_rows": file_rows,
            "typecheck_analysis": mypy,
            "dinov2_analysis": dinov2,
        },
        "taxonomy": {
            "environment provisioning defect": "the command could not start the check it was asked to perform because the worker Python lacked a declared dependency; this is evidence about provisioning, neither positive nor negative scientific/content evidence",
            "content/procedural defect independent of the Python environment": "a comparison of repository content, generated bytes or procedure failed independently of dependency provisioning",
            "expected post-delete snapshot casualty": "a failure D211 expects from the removal's decision-entry movement until close-order snapshots are retaken",
        },
        "boundary": [
            "the torch/transformers absence explains only the rows whose observed error is that absence or its direct typecheck cascade",
            "the same negative rehearsal independently carries post-removal file/cascade shape failures and the wave-20 audit failure; those are not environmental and are not excused",
            "provisioning the dependencies would make the rows executable evidence; it would not by itself make the rehearsal hold",
            "a future heavyweight validation started without this contract is a provisioning refusal, not a completed negative rehearsal",
            "the exact strict-typecheck target includes cloud/, so lightweight cloud-only aiohttp/modal are part of its executable environment even though they are not heavyweight scientific-replay dependencies",
            "a strict-typecheck run stopped by missing aiohttp, modal, torch or another contract module is evidence neither of type cleanliness nor of a type regression; scoped mypy over other files remains scoped evidence only",
        ],
    }


def _rows(items: list[str]) -> str:
    return ", ".join(f"`{item}`" for item in items) or "none"


def render(record: dict[str, Any]) -> str:
    contract = record["dependency_contract"]
    w22 = record["wave22_negative_rehearsal"]
    lines = [
        "# Heavyweight validation environment contract",
        "",
        f"<!-- Rendered by scripts/heavyweight_environment_contract.py from {OUT_JSON}. Do not edit: tests/test_heavyweight_environment_contract.py fails if this file is not that rendering. -->",
        "",
        "**This page separates environment provisioning defects from scientific/content failures. It does not retake validation, install dependencies, excuse the negative rehearsal, or claim a close.**",
        "",
        "## The contract",
        "",
        f"Full validation's dependency contract is the CI install command `{contract['install_command']}`. The workflow carries that command: `{str(contract['ci_workflow_carries_install_command']).lower()}`.",
        "",
        "| module | import name | contract group | declaring extra | heavyweight | constraint pin | required for |",
        "|---|---|---|---|---:|---|---|",
    ]
    for row in contract["modules"]:
        lines.append(
            f"| `{row['name']}` | `{row['import_name']}` | `{row['contract_group']}` | `{row['declaring_extra']}` | {str(row['heavyweight']).lower()} | `{row['constraint_pin']}` | {'; '.join(row['required_for'])} |"
        )
    lines.extend(
        [
            "",
            contract["reading"] + ".",
            "",
            "The machine-readable probe is `python3 scripts/heavyweight_environment_contract.py --probe`. It writes nothing. A nonzero probe means the current Python cannot produce full-validation evidence until provisioned; it is not itself a negative validation result.",
            "",
            "## Strict-typecheck environment boundary",
            "",
            f"The exact Makefile command is `{contract['strict_typecheck']['command']}`. Because its surfaces are {', '.join(f'`{surface}`' for surface in contract['strict_typecheck']['command_surfaces'])}, the cloud modules {_rows(contract['strict_typecheck']['cloud_modules'])} are part of strict typecheck's executable environment even though they are lightweight deployment/client modules. The heavyweight modules are {_rows(contract['strict_typecheck']['heavyweight_modules'])}.",
            "",
            contract["strict_typecheck"]["truthful_boundary"] + ".",
            "",
            "## Preserved wave-22 negative evidence read through the contract",
            "",
            "| file | sha256 | bytes | origin |",
            "|---|---|---:|---|",
        ]
    )
    for evidence in w22["evidence_files"]:
        lines.append(f"| `{evidence['path']}` | `{evidence['sha256']}` | {evidence['bytes']} | {evidence['origin']} |")
    lines.extend(
        [
            "",
            f"The rehearsal ran at `{w22['observed_at']}` on commit `{w22['head_commit']}` with Python `{w22['python']}`. `validate_ran` is `{str(w22['validate_ran']).lower()}` and `all_ok` is `{str(w22['all_ok']).lower()}`: it remains completed negative evidence. The record's validation-log digest is `{w22['validate_log_sha256_in_record']}`; the preserved bytes hash to `{w22['validate_log_sha256_of_preserved_bytes']}`.",
            "",
            "### Validation rows",
            "",
            "| row | classification | basis |",
            "|---|---|---|",
        ]
    )
    for row in [*w22["target_rows"], *w22["test_file_rows"]]:
        lines.append(f"| `{row['item']}` | {row['kind']} | {row['basis']} |")
    lines.extend(["", "### Independent pre-validation failures", ""])
    if w22["prevalidation_failures"]:
        for row in w22["prevalidation_failures"]:
            lines.append(f"- `{row['step']}`: {row['kind']} — {row['basis']}.")
    else:
        lines.append("- none")
    dinov2 = w22["dinov2_analysis"]
    mypy = w22["typecheck_analysis"]
    lines.extend(
        [
            "",
            "### What the dependency rows do and do not say",
            "",
            f"`{DINOV2_TEST}` is classified as `{dinov2['classification']}` because its failure block imports missing module(s) {_rows(dinov2['missing_modules_in_failure_block'])}. {dinov2['scientific_reading']}.",
            "",
            f"`typecheck` is classified as `{mypy['classification']}`: {mypy['basis']}. Source lines needed for that classification are read at the rehearsed commit `{mypy['source_revision']}`, not reinterpreted from a later work tree.",
            "",
            "## Boundary",
            "",
        ]
    )
    lines.extend(f"- {boundary}." for boundary in record["boundary"])
    lines.append("")
    return "\n".join(lines)


def write(root: Path) -> None:
    record = build(root)
    (root / OUT_JSON).write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    (root / OUT_MD).write_text(render(record))


def check(root: Path) -> list[str]:
    try:
        record = build(root)
    except (KeyError, TypeError, ValueError, json.JSONDecodeError, OSError) as exc:
        return [f"the heavyweight environment evidence cannot be read: {exc!r}"]
    problems = []
    if (root / OUT_JSON).read_text() != json.dumps(record, indent=2, ensure_ascii=False) + "\n":
        problems.append(f"{OUT_JSON} is not what `scripts/heavyweight_environment_contract.py --write` writes now")
    if (root / OUT_MD).read_text() != render(record):
        problems.append(f"{OUT_MD} is not what `scripts/heavyweight_environment_contract.py --write` writes now")
    contract = record["dependency_contract"]
    if not contract["ci_workflow_carries_install_command"]:
        problems.append("the CI workflow does not carry the install command the contract names")
    makefile = (root / "Makefile").read_text()
    pyproject = (root / "pyproject.toml").read_text()
    if contract["strict_typecheck"]["command"] not in makefile:
        problems.append("the Makefile typecheck target is not the exact strict-typecheck command the contract names")
    if not re.search(r"(?ms)^\[tool\.mypy\].*?^strict = true$", pyproject):
        problems.append("pyproject.toml no longer declares strict mypy")
    if "neither strict-type cleanliness nor a strict-type regression" not in contract["strict_typecheck"]["truthful_boundary"]:
        problems.append("the strict-typecheck boundary no longer refuses both cleanliness and regression readings of an environment failure")
    for row in contract["modules"]:
        if row["constraint_pin"] is None:
            problems.append(f"dependency `{row['name']}` is not pinned in constraints.txt")
        if not _declared_in_extra(root, row["distribution"], row["declaring_extra"]):
            problems.append(f"dependency `{row['name']}` is not declared in the `{row['declaring_extra']}` extra")
        if row["declaring_extra"] == "probes" and row["declared_in_probes_extra"] is not True:
            problems.append(f"dependency `{row['name']}` belongs to the probes extra but is not declared there")
    w22 = record["wave22_negative_rehearsal"]
    if w22["validate_log_sha256_in_record"] != w22["validate_log_sha256_of_preserved_bytes"]:
        problems.append("the preserved validation log is not the bytes the negative record pins")
    rows = [*w22["target_rows"], *w22["test_file_rows"]]
    if any(row["kind"] == "unclassified" for row in rows):
        problems.append("a validation row is unclassified")
    by_item = {row["item"]: row for row in rows}
    if by_item.get("typecheck", {}).get("kind") != "environment provisioning defect":
        problems.append("the typecheck row is not classified as the environment-provisioning defect its log shows")
    if by_item.get(DINOV2_TEST, {}).get("kind") != "environment provisioning defect":
        problems.append("the DINOv2 row is not classified as the environment-provisioning defect its log shows")
    if by_item.get(W20_AUDIT_TEST, {}).get("kind") != "content/procedural defect independent of the Python environment":
        problems.append("the wave-20 audit row is not carried as an independent content/procedural defect")
    if len(w22["prevalidation_failures"]) != 2:
        problems.append("the independent post-removal file/cascade shape failures are not both visible")
    if "not by itself make the rehearsal hold" not in record["boundary"][2]:
        problems.append("the boundary no longer says provisioning the environment would not make the negative rehearsal hold")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--probe", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.write:
        write(root)
        print(f"heavyweight-environment-contract: wrote {OUT_JSON} and {OUT_MD}")
        return 0
    if args.probe:
        probe = environment_probe(root)
        print(json.dumps(probe, indent=2, ensure_ascii=False))
        if probe["satisfies_contract"]:
            print("heavyweight-environment-contract: the current Python satisfies the declared module contract")
            return 0
        problems = []
        if probe["missing"]:
            problems.append("missing " + ", ".join(probe["missing"]))
        if probe["version_mismatches"]:
            problems.append("version mismatch " + ", ".join(probe["version_mismatches"]))
        print("heavyweight-environment-contract: REFUSING as validation evidence, " + "; ".join(problems), file=sys.stderr)
        return 1
    problems = check(root)
    for problem in problems:
        print(f"heavyweight-environment-contract: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("heavyweight-environment-contract: dependency contract and wave-22 failure taxonomy are current; environment and content/procedural defects are separated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
