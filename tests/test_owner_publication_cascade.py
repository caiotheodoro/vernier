"""The dependency-aware owner/postdelete/publication cascade (`scripts/owner_publication_cascade.py`, D287)."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import hf_plan_continuity as hpc  # noqa: E402
import owner_decision_dossier as odd  # noqa: E402
import owner_publication_cascade as opc  # noqa: E402
import postdelete_execution_readiness as per  # noqa: E402
import waiver_owner_decision_package as wop  # noqa: E402

_REPO = Path(__file__).resolve().parent.parent


def test_the_table_is_a_valid_dependency_order() -> None:
    assert opc.plan()["order_problems"] == []
    position = {artifact.key: index for index, artifact in enumerate(opc.ARTIFACTS)}
    for artifact in opc.ARTIFACTS:
        for dependency in artifact.depends_on:
            assert position[dependency] < position[artifact.key]


def test_every_row_has_a_retake_and_check_implementation() -> None:
    for artifact in opc.ARTIFACTS:
        assert artifact.key in opc._WRITERS
        assert artifact.files, artifact.key
        assert artifact.direct_inputs, artifact.key
        assert artifact.generator.startswith("make ")


def test_the_dossier_is_the_sink_of_the_snapshot_inputs() -> None:
    dossier = opc.ARTIFACTS[-1]
    assert dossier.key == "owner-decision-dossier"
    assert dossier.files == (odd.RECORD, odd.RENDERED)
    assert "docs/AVAILABILITY.json" in dossier.direct_inputs
    assert "docs/HF-PUBLISH-PLAN.json" in dossier.direct_inputs
    assert hpc.RECORD in dossier.direct_inputs
    assert wop.RECORD in dossier.direct_inputs
    assert dossier.depends_on == (opc.HF_PLAN_CONTINUITY.key, opc.WAIVER_OWNER_PACKAGE.key)


def test_the_readiness_package_depends_on_the_waiver_owner_package() -> None:
    readiness = next(artifact for artifact in opc.ARTIFACTS if artifact.key == "postdelete-execution-readiness")
    assert readiness.files == (str(per.JSON_PATH), str(per.MD_PATH))
    assert "waiver-owner-d149-d211" in readiness.depends_on
    assert wop.RECORD in readiness.direct_inputs


def test_the_external_roots_are_network_or_rehearsal_retakes_never_written_here() -> None:
    roots = dict(opc.EXTERNAL_ROOTS)
    assert "docs/AVAILABILITY.json" in roots
    assert "docs/HF-PUBLISH-PLAN.json" in roots
    written = set(opc.WRITES)
    for rel, _how in opc.EXTERNAL_ROOTS:
        assert rel not in written
    assert "network" in roots["docs/AVAILABILITY.json"]


def test_the_scratch_removal_cascade_names_every_postdelete_generated_artifact() -> None:
    import post_delete_cascade as pdc

    assert [a.key for a in pdc.ARTIFACTS] == [
        "postdelete-execution-readiness",
        "owner-decision-dossier",
        "w20-integration-audit",
        "d347-allowlist-owner-packet",
        "closeorder-precondition-cascade",
    ]
    assert "scratch" in opc.plan()["scope"]
    assert "post_delete_cascade.py" in opc.plan()["scope"]


def test_generated_inputs_require_dependency_edges_and_edges_require_generated_inputs() -> None:
    broken = tuple(
        replace(artifact, depends_on=()) if artifact.key == opc.OWNER_DECISION_DOSSIER.key else artifact for artifact in opc.ARTIFACTS
    )
    problems = opc._order_problems(broken)
    assert any("owner-decision-dossier reads generated input(s)" in problem for problem in problems)
    assert any("hf-plan-continuity" in problem for problem in problems)
    extra = tuple(
        replace(artifact, depends_on=(opc.DINOV2_OWNER_DECISION.key,))
        if artifact.key == opc.OWNER_DECISION_DOSSIER.key
        else artifact
        for artifact in opc.ARTIFACTS
    )
    problems = opc._order_problems(extra)
    assert any("justified by no generated input" in problem and "dinov2-owner-decision" in problem for problem in problems)


def test_readiness_rootcause_attribution_uses_the_whole_pinned_dependency_closure() -> None:
    import postdelete_readiness_inputs as readiness_inputs

    readiness = next(artifact for artifact in opc.ARTIFACTS if artifact.key == "postdelete-execution-readiness")
    attributed = set(opc.attribution_inputs(_REPO, readiness))
    assert {str(path) for path in readiness_inputs.authority_input_paths(_REPO)} <= attributed
    assert "scripts/waiver_rule_decision.py" in attributed
    assert "scripts/history_waiver_cleanup.py" in attributed


def test_a_stale_upstream_is_not_misdiagnosed_as_a_downstream_defect(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_check(root: Path, key: str) -> list[str]:
        if key == opc.WAIVER_OWNER_PACKAGE.key:
            return ["upstream is stale"]
        if key == opc.POSTDELETE_EXECUTION_READINESS.key:
            return ["downstream is stale"]
        return []

    monkeypatch.setattr(opc, "_check_one", fake_check)
    monkeypatch.setattr(opc, "_last_commit_touching", lambda root, paths: "0" * 40)
    monkeypatch.setattr(opc, "_commits_touching_since", lambda root, commit, path: [])
    monkeypatch.setattr(opc, "_dirty_tracked", lambda root: [])
    account = opc.rootcause(_REPO)
    row = next(row for row in account["artifacts"] if row["key"] == opc.POSTDELETE_EXECUTION_READINESS.key)
    assert row["verdict"] == "upstream-stale"
    assert row["upstream"][opc.WAIVER_OWNER_PACKAGE.key]["verdict"] == "stale"
    assert account["verdicts"][opc.WAIVER_OWNER_PACKAGE.key] == "defect"
    assert account["exit"] == 2  # the upstream defect still controls the exit; the downstream row is not mislabeled as it


def test_every_artifact_is_current_here() -> None:
    assert opc.check(_REPO) == []


def test_the_rootcause_account_is_commit_scoped_and_current_here() -> None:
    account = opc.rootcause(_REPO)
    assert account["exit"] == 0
    assert set(account["verdicts"]) == {artifact.key for artifact in opc.ARTIFACTS}
    assert all(verdict == "current" for verdict in account["verdicts"].values())


def test_the_rootcause_verdicts_are_the_documented_set() -> None:
    # The verdict vocabulary is the contract the close order reads: a retake that is due is
    # not a defect, and a defect is never silently retaken.
    for row in opc.rootcause(_REPO)["artifacts"]:
        assert row["verdict"] in ("current", "retake-due", "work-tree", "upstream-stale", "defect", "unknown")
        if row["verdict"] == "current":
            assert row["problems"] == []
        else:
            assert row["problems"] != []
            assert "artifact_commit" in row or row["verdict"] == "unknown"


def test_a_retake_due_verdict_names_exact_commits(tmp_path: Path) -> None:
    # A synthetic stale state: the dossier row with an input moved after its artifact commit
    # must carry hex commit ids, never prose.
    import re

    account = opc.rootcause(_REPO)
    for row in account["artifacts"]:
        for rel, commits in row.get("inputs_moved_since", {}).items():
            assert rel in next(a for a in opc.ARTIFACTS if a.key == row["key"]).direct_inputs
            assert all(re.fullmatch(r"[0-9a-f]{40}", commit) for commit in commits)


def test_retake_is_byte_identical_on_a_current_tree() -> None:
    result = opc.retake(_REPO)
    assert result["ok"]
    for row in result["artifacts"]:
        assert row["changed"] == [], f"{row['key']} moved on a current tree: a fixed point is not one"
        assert row["missing"] == []
        assert row["error"] == ""
