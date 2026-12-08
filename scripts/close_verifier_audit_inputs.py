"""Input surface of the close verifier's adversarial audit.

This module is deliberately dependency-free so both the audit generator and the close-order
model can use the same paths without importing each other. `READS` is not a glob-wide guess:
it is the committed input surface the audit's render can read, including the inputs of the
stored held-run rehearsal whose freshness the audit evaluates. The two audit outputs are not
inputs; making them so would make the packet self-referential rather than fixed-point
regenerable.
"""

INPUT = "docs/observations/close-verifier-adversarial-audit/w16-verifier-input.json"
OUT_JSON = "docs/observations/close-verifier-adversarial-audit/audit.json"
OUT_MD = "docs/observations/close-verifier-adversarial-audit/audit.md"
OUTPUTS = (OUT_JSON, OUT_MD)

# Keep this list semantic rather than merely recursive. For example, the owner dossier's
# evidence files are not listed merely because their names appear in `FIXED_EVIDENCE`: the
# audit compares path strings and close-order structure, not those files' bytes. By contrast,
# every report under the two ci-runs observation directories is listed because the stored
# held-run rehearsal's input fingerprint scans exactly those reports.
READS = (
    INPUT,
    "docs/CI-RUNS.json",
    "docs/CI-RED-HISTORY.json",
    "docs/HANDOFF.md",
    "docs/DECISIONS.md",
    "pyproject.toml",
    "Makefile",
    "docs/REGISTERED-BOUNDARY-FUZZ.json",
    "docs/REGISTERED-BOUNDARY-FUZZ-BASELINE.json",
    "docs/REGISTERED-BOUNDARY-FUZZ-RULES-1-22.json",
    "docs/boundary/BOUNDARY-ADOPTION-DECISION.json",
    "docs/boundary/BOUNDARY-ADOPTION-DECISION.md",
    "docs/boundary/BOUNDARY-ADOPTION-PROVENANCE.json",
    "docs/boundary/BOUNDARY-ADOPTION-PROVENANCE.md",
    "docs/boundary/REGISTERED-BOUNDARY-SURVIVORS.json",
    "docs/observations/held-run-owner-packet/history-rehearsal.json",
    "docs/observations/ci-runs/**",
    "docs/observations/ci-runs-held/**",
    "scripts/close_verifier_adversarial_audit.py",
    "scripts/close_verifier_audit_inputs.py",
    "scripts/close_chain.py",
    "scripts/owner_decision_dossier.py",
    "scripts/boundary_adoption_package.py",
    "scripts/check_registered_boundaries.py",
    "scripts/fuzz_registered_boundaries.py",
    "scripts/compact_json.py",
    "scripts/boundary_survivor_prototypes.py",
    "scripts/registered_boundary_adoption_attacks.py",
    "scripts/ci_held_owner_packet.py",
    "scripts/dinov2_owner_decision.py",
    "scripts/check_ci_observations.py",
    "scripts/dinov2_observations.py",
    "scripts/evidence_archive.py",
    "scripts/check_dinov2_reextraction.py",
)

# Representatives of every semantic dependency class. They are the mutation-control surface:
# removing one must be reported rather than silently narrowing the close-order cascade. The
# complete input list above remains the close model's dependency list.
REQUIRED = (
    INPUT,
    "docs/CI-RUNS.json",
    "docs/CI-RED-HISTORY.json",
    "docs/HANDOFF.md",
    "docs/DECISIONS.md",
    "pyproject.toml",
    "Makefile",
    "docs/REGISTERED-BOUNDARY-FUZZ.json",
    "docs/boundary/BOUNDARY-ADOPTION-PROVENANCE.json",
    "docs/observations/held-run-owner-packet/history-rehearsal.json",
    "docs/observations/ci-runs/**",
    "docs/observations/ci-runs-held/**",
    "scripts/close_verifier_adversarial_audit.py",
    "scripts/close_chain.py",
    "scripts/boundary_adoption_package.py",
    "scripts/compact_json.py",
    "scripts/ci_held_owner_packet.py",
    "scripts/dinov2_observations.py",
)


def dependency_surface_problems(reads: tuple[str, ...] = READS, outputs: tuple[str, ...] = OUTPUTS) -> list[str]:
    """Why a claimed dependency surface cannot be the audit's fixed-point surface."""
    import fnmatch

    out: list[str] = []
    missing = [path for path in REQUIRED if path not in reads]
    if missing:
        out.append("required input(s) missing: " + ", ".join(missing))
    duplicated = sorted({path for path in reads if reads.count(path) != 1})
    if duplicated:
        out.append("input(s) listed more than once: " + ", ".join(duplicated))
    self_referential = [path for path in outputs if any(fnmatch.fnmatchcase(path, pattern) for pattern in reads)]
    if self_referential:
        out.append("output(s) are also inputs: " + ", ".join(self_referential))
    return out
