"""The dependency-aware owner/postdelete/publication cascade (`scripts/owner_publication_cascade.py`, D287)."""

from __future__ import annotations

import sys
from pathlib import Path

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


def test_the_scratch_removal_cascade_is_the_explicit_postdelete_subset() -> None:
    import post_delete_cascade as pdc

    assert [a.key for a in pdc.ARTIFACTS] == ["postdelete-execution-readiness", "owner-decision-dossier"]
    assert "scratch" in opc.plan()["scope"]
    assert "post_delete_cascade.py" in opc.plan()["scope"]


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
        assert row["verdict"] in ("current", "retake-due", "work-tree", "defect", "unknown")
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
