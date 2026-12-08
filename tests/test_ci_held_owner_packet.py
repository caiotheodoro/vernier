"""The owner's packet on the held CI run is computed, whole, and decides nothing.

`scripts/ci_held_owner_packet.py` writes `docs/observations/held-run-owner-packet/packet.json`
and `docs/CI-HELD-RUN-OWNER-PACKET.md`. These tests hold:

- the committed files are what the script computes now, and every completeness check holds;
- the receipt is tied to three other committed things: the archived observation's digest, the
  bytes under `ci-runs-held/`, and the pins in `tests/test_dinov2_tolerances.py`;
- each completeness check fails when the thing it reads is altered in a copy (a check that
  cannot fail is not a check);
- the three dispositions are the unchanged gate's readings, and `release` agrees with the
  rehearsal `docs/DINOV2-OWNER-DECISION.json` records; in clones with history they are
  rehearsed through the packet-removal completion state, with the stale intermediate kept visible;
- what moves with every integration is not stored, and the archive is no more than one wave behind;
- nothing was decided: the run is still held, no rule or gate knows the packet, no entry of
  `docs/DECISIONS.md` chooses a disposition, and the target is not a prerequisite of `validate`.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import check_ci_observations as gate  # noqa: E402
import ci_held_owner_packet as packet  # noqa: E402
import dinov2_observations as obs  # noqa: E402
import evidence_archive as ea  # noqa: E402

_HELD = "46605091535"


@pytest.fixture(scope="module")
def record() -> dict[str, Any]:
    return packet.build(_REPO)


def _copy(tmp_path: Path) -> Path:
    """The files the completeness checks read, without git history."""
    root = tmp_path / "copy"
    shutil.copytree(_REPO / obs.OBSERVATIONS_DIR, root / obs.OBSERVATIONS_DIR)
    shutil.copytree(_REPO / ea.ARCHIVE, root / ea.ARCHIVE)
    for rel in {gate.SNAPSHOT, obs.TOLERANCE_SOURCE, *packet.REHEARSAL_INPUT_FILES}:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_REPO / rel, root / rel)
    return root


def _failing(root: Path) -> list[str]:
    return [c["check"] for c in packet.completeness(root)[_HELD]["checks"] if not c["holds"]]


def test_the_committed_packet_is_what_the_script_computes_and_the_evidence_is_whole(record: dict[str, Any]) -> None:
    findings, notes = packet.check(_REPO)
    assert findings == []
    assert json.loads((_REPO / packet.RECORD).read_text()) == json.loads(packet._dump(record))
    assert (_REPO / packet.RENDERING).read_text() == packet.render_markdown(record)
    assert record["held_runs"] == obs.held_runs(_REPO) == [_HELD]
    assert record["evidence_whole"] is True
    assert len(record["evidence"][_HELD]["checks"]) == 12 and all(c["holds"] for c in record["evidence"][_HELD]["checks"])


def test_the_receipt_is_of_the_bytes_committed_pinned_and_archived() -> None:
    import ast

    # read, not imported: that module imports the package and its data dependencies
    tree = ast.parse((_REPO / "tests" / "test_dinov2_tolerances.py").read_text())
    pinned = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "_HELD_PINNED")

    receipt = json.loads((_REPO / packet.RECEIPT).read_text())
    assert receipt["schema"] == packet.RECEIPT_SCHEMA and sorted(receipt["runs"]) == [_HELD]
    got = receipt["runs"][_HELD]
    served = {f"{obs.HELD_DIR}/{_HELD}/{name}": entry["sha256"] for name, entry in got["members"].items()}
    assert served == pinned  # the pins D164 set, which the gate's test holds to the bytes on disk
    for rel, digest in served.items():
        assert packet._sha((_REPO / rel).read_bytes()) == digest, rel
    entry, body = ea._observations(_REPO, ea.load_manifest(_REPO))[_HELD]
    commit = json.loads((_REPO / obs.HELD_DIR / _HELD / obs.PROVENANCE).read_text())["git"]["commit"]
    archived = [a for a in body["artifacts"] if a["name"] == f"{packet.ARTIFACT_PREFIX}{commit}"]
    assert len(archived) == 1
    assert archived[0]["digest"] == f"sha256:{got['zip_sha256']}" == got["artifact"]["digest"]
    assert archived[0]["id"] == got["artifact"]["id"] and archived[0]["size_in_bytes"] == got["zip_bytes"]
    assert got["artifact"]["expired"] is False
    # the archive's observation was taken before the receipt, by another command, and both name one expiry
    assert body["retrieved_utc"] < receipt["retrieved_utc"] and archived[0]["expires_at"] == got["artifact"]["expires_at"]
    assert ea.is_object(_REPO, entry["object"])


def test_no_token_or_zip_is_kept() -> None:
    names = sorted(p.name for p in (_REPO / packet.PACKET_DIR).iterdir())
    allowed = sorted(Path(rel).name for rel in (packet.RECORD, packet.RECEIPT, packet.REHEARSAL))
    assert set(names) <= set(allowed) and {Path(packet.RECORD).name, Path(packet.RECEIPT).name} <= set(names)
    if (_REPO / packet.REHEARSAL).is_file():  # git's path lines and four exit codes: no token is in it either
        rehearsed = (_REPO / packet.REHEARSAL).read_text()
        assert "Bearer" not in rehearsed and "ghp_" not in rehearsed and "github_pat_" not in rehearsed
    text = (_REPO / packet.RECEIPT).read_text()
    assert "Bearer" not in text and "token" not in text.lower() and "ghp_" not in text and "github_pat_" not in text


def _edit_json(path: Path, edit: Any) -> None:
    value = json.loads(path.read_text())
    edit(value)
    path.write_text(json.dumps(value, indent=1, sort_keys=True) + "\n")


def _drop_run_from_record(snapshot: dict[str, Any]) -> None:
    for branch in snapshot["branches"].values():
        branch["runs"] = [r for r in branch.get("runs") or [] if str(r["id"]) != _HELD]
    for head in snapshot.get("remote_heads", {}).get("heads", []):
        head["runs_for_head"] = [r for r in head.get("runs_for_head") or [] if str(r["id"]) != _HELD]


def _observation_path(root: Path) -> Path:
    return root / str(ea._observations(root, ea.load_manifest(root))[_HELD][0]["object"])


def _drop_observation(root: Path) -> None:
    rel = ea._observations(root, ea.load_manifest(root))[_HELD][0]["object"]
    _edit_json(root / ea.MANIFEST, lambda m: m.__setitem__("objects", [e for e in m["objects"] if e["object"] != rel]))


def _drop_observation_backing(root: Path) -> None:
    rel = ea._observations(root, ea.load_manifest(root))[_HELD][0]["object"]

    def edit(manifest: dict[str, Any]) -> None:
        entry = next(e for e in manifest["objects"] if e["object"] == rel)
        entry["backs"] = []

    _edit_json(root / ea.MANIFEST, edit)


_ATTACKS: list[tuple[str, Any, str]] = [
    (
        "a held report is edited",
        lambda root: (root / obs.HELD_DIR / _HELD / obs.REPLAY).write_text((root / obs.HELD_DIR / _HELD / obs.REPLAY).read_text() + " "),
        "the files in the zip are the files committed, byte for byte, and no others",
    ),
    (
        "a file is added beside the held reports",
        lambda root: (root / obs.HELD_DIR / _HELD / "note.json").write_text("{}\n"),
        "the three reports a run uploads are committed, and nothing else",
    ),
    (
        "held.json records another digest",
        lambda root: _edit_json(root / obs.HELD_DIR / obs.HELD_RECORD, lambda r: r["held_runs"][_HELD]["files"].__setitem__(obs.PROVENANCE, "0" * 64)),
        f"{obs.HELD_DIR}/{obs.HELD_RECORD} records these bytes",
    ),
    (
        "the run record drops the run",
        lambda root: _edit_json(root / gate.SNAPSHOT, _drop_run_from_record),
        f"{gate.SNAPSHOT} lists the run on the commit its provenance record names",
    ),
    (
        "the archive loses its observation of the run",
        _drop_observation,
        f"{ea.ARCHIVE}/ holds GitHub's answer for the run: finished, on that commit",
    ),
    (
        "the archived observation is of an unfinished run",
        lambda root: _edit_json(_observation_path(root), lambda b: b["run"].__setitem__("status", "in_progress")),
        f"{ea.ARCHIVE}/ holds GitHub's answer for the run: finished, on that commit",
    ),
    (
        "the archived observation object is edited without changing its JSON",
        lambda root: _observation_path(root).write_bytes(_observation_path(root).read_bytes() + b"\n"),
        "the archived observation object is named by the digest of its bytes",
    ),
    (
        "the archived observation backs no report that names the run",
        _drop_observation_backing,
        "the archived observation is filed as backing an archived report that names the run",
    ),
    (
        "the archive and the run record disagree on how the run ended",
        lambda root: _edit_json(_observation_path(root), lambda b: b["run"].__setitem__("conclusion", "failure")),
        "the archive and the run record give the run one conclusion",
    ),
    (
        "the archived observation lists no provenance artifact",
        lambda root: _edit_json(_observation_path(root), lambda b: b.__setitem__("artifacts", [])),
        "the archived observation names one provenance artifact of that commit, with a digest",
    ),
    (
        "the receipt is missing",
        lambda root: (root / packet.RECEIPT).unlink(),
        f"{packet.RECEIPT} has the run",
    ),
    (
        "the receipt is of another zip",
        lambda root: _edit_json(root / packet.RECEIPT, lambda r: r["runs"][_HELD].__setitem__("zip_sha256", "0" * 64)),
        "the zip GitHub served has the digest the archived observation gives",
    ),
    (
        "the API's digest in the receipt is not the zip's",
        lambda root: _edit_json(root / packet.RECEIPT, lambda r: r["runs"][_HELD]["artifact"].__setitem__("digest", "sha256:" + "0" * 64)),
        "the zip GitHub served has the digest the archived observation gives",
    ),
    (
        "the zip held a file that is not committed",
        lambda root: _edit_json(root / packet.RECEIPT, lambda r: r["runs"][_HELD]["members"].__setitem__("extra.json", {"sha256": "0" * 64, "bytes": 1})),
        "the files in the zip are the files committed, byte for byte, and no others",
    ),
    (
        "the zip lacked a file that is committed",
        lambda root: _edit_json(root / packet.RECEIPT, lambda r: r["runs"][_HELD]["members"].pop(obs.REEXTRACTION)),
        "the files in the zip are the files committed, byte for byte, and no others",
    ),
    (
        "an earlier fetch is said to have served another zip",
        lambda root: _edit_json(root / packet.RECEIPT, lambda r: r["runs"][_HELD]["fetched_before"][0].__setitem__("zip_sha256", "0" * 64)),
        "every earlier dated fetch of the artifact served the same zip",
    ),
]


def test_the_copy_the_attacks_start_from_is_whole(tmp_path: Path) -> None:
    assert _failing(_copy(tmp_path)) == []


@pytest.mark.parametrize(("name", "attack", "expected"), _ATTACKS, ids=[a[0] for a in _ATTACKS])
def test_each_completeness_check_fails_on_what_it_reads(tmp_path: Path, name: str, attack: Any, expected: str) -> None:
    root = _copy(tmp_path)
    attack(root)
    assert expected in _failing(root), name


def test_every_completeness_check_is_attacked(record: dict[str, Any]) -> None:
    assert {c["check"] for c in record["evidence"][_HELD]["checks"]} == {expected for _, _, expected in _ATTACKS}


def test_check_refuses_a_stale_record_a_stray_file_and_a_receipt_of_a_run_not_held(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    (root / packet.RENDERING).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_REPO / packet.RENDERING, root / packet.RENDERING)
    assert packet.check(root, env={})[0] == []
    _edit_json(root / packet.RECORD, lambda r: r["decision"].__setitem__("status", "decided"))
    (root / packet.PACKET_DIR / "a.zip").write_bytes(b"x")
    _edit_json(root / packet.RECEIPT, lambda r: r["runs"].__setitem__("1", r["runs"][_HELD]))
    findings = packet.check(root, env={})[0]
    assert any(packet.RECORD in f and "regenerate" in f for f in findings)
    assert any("a.zip" in f for f in findings)
    assert any("that are not held" in f for f in findings)


def test_once_nothing_is_held_the_packet_must_go(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    shutil.copyfile(_REPO / packet.RENDERING, root / packet.RENDERING)
    shutil.rmtree(root / obs.HELD_DIR)
    findings, _ = packet.check(root, env={})
    # one finding per file of the packet that is still there: the record, the receipt, the rehearsal, the page
    left = [rel for rel in (packet.RECORD, packet.RECEIPT, packet.REHEARSAL, packet.RENDERING) if (root / rel).is_file()]
    assert len(left) == 4 and len(findings) == len(left) and all("none is filed under" in f for f in findings)
    assert all(any(rel in f for f in findings) for rel in left)
    shutil.rmtree(root / packet.PACKET_DIR)
    (root / packet.RENDERING).unlink()
    assert packet.check(root, env={})[0] == []
    assert packet.build(root)["decision"]["status"] == "nothing is held"


def test_observing_writes_nothing_unless_github_serves_the_zip(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    before = (root / packet.RECEIPT).read_bytes()
    asked: list[str] = []

    def expired(url: str, *, raw: bool = False) -> tuple[int, Any]:
        asked.append(url)
        return (410, None) if raw else (200, {"id": 1, "expired": True})

    with pytest.raises(SystemExit, match="nothing written"):
        packet.observe_artifacts(root, get=expired)
    assert (root / packet.RECEIPT).read_bytes() == before
    assert asked and all(url.startswith(f"{ea.API}/repos/{ea.REPO}/actions/artifacts/") for url in asked)


def test_the_receipt_can_be_rebuilt_from_a_zip_of_the_committed_files(tmp_path: Path) -> None:
    """The observing code path, without the network: a zip of the committed bytes gives the committed members."""
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path in sorted((_REPO / obs.HELD_DIR / _HELD).iterdir()):
            archive.writestr(path.name, path.read_bytes())
    committed = json.loads((_REPO / packet.RECEIPT).read_text())["runs"][_HELD]

    def served(url: str, *, raw: bool = False) -> tuple[int, Any]:
        return (200, buffer.getvalue()) if raw else (200, dict(committed["artifact"]))

    root = _copy(tmp_path)
    (root / packet.RECEIPT).unlink()  # a first fetch: nothing earlier to be held to
    receipt = packet.observe_artifacts(root, now="2000-01-01T00:00:00Z", get=served)
    assert receipt["runs"][_HELD]["members"] == committed["members"]
    assert receipt["runs"][_HELD]["artifact"] == committed["artifact"]
    assert "fetched_before" not in receipt["runs"][_HELD]
    # a second fetch of other bytes is refused and writes nothing: the zip above is not the zip GitHub served
    with pytest.raises(SystemExit, match="the earlier receipt stands"):
        packet.observe_artifacts(_copy(tmp_path / "second"), now="2000-01-02T00:00:00Z", get=served)
    # a second fetch of the same bytes carries the first one's date and digest forward
    (root / packet.RECEIPT).write_text(json.dumps(receipt))
    again = packet.observe_artifacts(root, now="2000-01-02T00:00:00Z", get=served)
    assert again["runs"][_HELD]["fetched_before"] == [{"retrieved_utc": "2000-01-01T00:00:00Z", "zip_sha256": receipt["runs"][_HELD]["zip_sha256"]}]


def test_the_committed_receipt_is_a_second_fetch_of_the_same_zip_and_an_altered_earlier_digest_fails(tmp_path: Path) -> None:
    run = json.loads((_REPO / packet.RECEIPT).read_text())["runs"][_HELD]
    assert run["fetched_before"] and all(f["zip_sha256"] == run["zip_sha256"] for f in run["fetched_before"])
    assert all(f["retrieved_utc"] < json.loads((_REPO / packet.RECEIPT).read_text())["retrieved_utc"] for f in run["fetched_before"])
    name = "every earlier dated fetch of the artifact served the same zip"
    assert name in [c["check"] for c in packet.completeness(_REPO)[_HELD]["checks"]]
    root = _copy(tmp_path)
    assert _failing(root) == []

    def alter(receipt: dict[str, Any]) -> None:
        receipt["runs"][_HELD]["fetched_before"][0]["zip_sha256"] = "0" * 64

    _edit_json(root / packet.RECEIPT, alter)
    assert _failing(root) == [name]


def test_the_dispositions_are_the_unchanged_gates_readings(record: dict[str, Any]) -> None:
    d = record["dispositions"]
    assert tuple(sorted(d)) == tuple(sorted(packet.DISPOSITIONS))
    # retain is the tree as it is: the gate passes, ends NOT CLOSED, and admitting is refused
    findings, _ = gate.check(_REPO)
    assert d["retain"]["gate_findings"] == findings == []
    assert d["retain"]["gate_exit_code"] == 0 and d["retain"]["ends_not_closed"] is True and d["retain"]["admit_held_exit_code"] == 1
    assert d["retain"]["held_after"] == [_HELD] and d["retain"]["files_that_change"] == []
    # release under the rule as written is refused, for the one reason D141 names
    refused, _ = gate.check(_REPO, admit_held=True)
    assert d["release"]["gate_findings"] == refused and len(refused) == 1 and refused[0].endswith(obs.REOPEN)
    assert d["release"]["gate_exit_code"] == 1 and d["release"]["held_after"] == [] and _HELD in d["release"]["admitted_after"]
    # withdraw is silent: the gate passes and no line says a run was ever refused
    assert d["withdraw"]["gate_findings"] == [] and d["withdraw"]["gate_exit_code"] == 0
    assert d["withdraw"]["ends_not_closed"] is False and d["withdraw"]["admit_held_exit_code"] == 0
    assert d["withdraw"]["held_after"] == [] and _HELD not in d["withdraw"]["admitted_after"]
    assert d["withdraw"]["the_rule_reads"] == d["retain"]["the_rule_reads"]
    # only release changes what the rule reads, and it lowers nothing the tolerance is set from
    for kind in d["release"]["the_rule_reads"]:
        after, now = d["release"]["the_rule_reads"][kind], d["retain"]["the_rule_reads"][kind]
        assert after["largest_committed"] == now["largest_committed"] and after["largest_in"] == now["largest_in"]
        assert after["machines_on_file"] == now["machines_on_file"] + 1 and after["machine_spread"] > now["machine_spread"]


def test_release_agrees_with_the_rehearsal_the_rule_package_records(record: dict[str, Any]) -> None:
    import dinov2_owner_decision as pkg

    committed = json.loads((_REPO / pkg.RECORD).read_text())
    after = committed["after_the_owner_step"]
    release = record["dispositions"]["release"]
    assert after["runs_moved"] == [_HELD]
    assert after["unchanged_gate"]["findings"] == release["gate_findings"]
    assert {o: v["refuses_after"] for o, v in release["by_comparison"].items()} == {o: v["refuses"] for o, v in after["options"].items()}
    assert sorted(release["by_comparison"]) == sorted(pkg.OPTIONS)
    # the comparison that edits nothing is the one that refuses: no disposition closes the run without an entry
    assert release["by_comparison"]["affirm-d141"] == {"edits_the_rule": False, "refuses_after": True}
    assert all(v["edits_the_rule"] for o, v in release["by_comparison"].items() if not v["refuses_after"])


def test_what_moves_with_an_integration_is_computed_and_not_stored(record: dict[str, Any]) -> None:
    stored = (_REPO / packet.RECORD).read_text() + (_REPO / packet.RENDERING).read_text()
    margin = packet.run_record_margin(_REPO, _HELD)
    assert margin is not None and margin["newer_runs_before_it_drops"] >= 0
    assert margin["branch"] not in stored  # where the run record lists the run
    naming = packet.reports_naming(_REPO, _HELD)
    assert naming and not any(n["object"] in stored for n in naming)  # which reports name it
    assert "integration_wave" not in stored and "newest_closed_wave" not in stored
    # so a later archived wave or a retaken run record leaves the record as it is
    manifest = ea.load_manifest(_REPO)
    assert all(e["object"] != packet.RECORD for e in manifest["objects"])


def test_the_archive_is_at_most_one_wave_behind_and_holds_the_twelfth_wave_closed() -> None:
    lag = packet.archive_lag(_REPO, env={})
    assert lag["integration_wave"] is not None and lag["newest_closed_wave"] is not None
    assert 0 <= lag["lag"] <= packet.MAX_ARCHIVE_LAG
    assert (lag["next_command"] is None) == (lag["lag"] == 0)
    assert lag["open_waves"] == {}
    closure = next(c for c in ea.wave_closure(_REPO, ea.load_manifest(_REPO)) if c["wave"] == 12)
    assert closure["state"] == ea.CLOSED and closure["runs_lacking"] == [] and sorted(closure["roles"]) == sorted(ea.ROLES)
    # the twelfth verifier named the held run; the archive backs it
    assert 12 in {n["wave"] for n in packet.reports_naming(_REPO, _HELD)}
    # every scratch log its reports name in backticks, of a kind the archive takes, is held
    # of the newest wave: every scratch file its reports name is held or is declared not held; none is passed over
    cited = packet.cited_files(_REPO)
    assert cited and all(c["state"] in ("held", "declared not held") for c in cited)
    assert all(c["archived"] == (c["state"] == "held") for c in cited)


def test_an_archive_ahead_of_the_run_record_is_not_a_negative_lag() -> None:
    """Wave 13 closed no run record, so `docs/CI-RUNS.json` names wave 12 while the archive holds wave 13 closed.

    Read from the run record alone the lag was minus one. The archive's own reports, about a
    commit this one descends from, say which integration the tree is of at least.
    """
    record_only, _ = ea.integration_wave(_REPO, env={})
    lag = packet.archive_lag(_REPO, env={})
    assert lag["integration_wave"] >= max(record_only or 0, lag["newest_closed_wave"])
    assert lag["lag"] >= 0
    closure = next(c for c in ea.wave_closure(_REPO, ea.load_manifest(_REPO)) if c["wave"] == 13)
    assert closure["state"] == ea.CLOSED
    assert 13 in {n["wave"] for n in packet.reports_naming(_REPO, _HELD)}


def test_a_tree_two_waves_ahead_of_its_archive_is_refused() -> None:
    lag = packet.archive_lag(_REPO, env={})
    ahead = f"hillclimb/w{lag['newest_closed_wave'] + 2}-integrated-{ea.PROJECT}"
    findings, _ = packet.status(_REPO, env={"GITHUB_REF_NAME": ahead})
    assert any("waves behind" in f for f in findings)
    one = f"hillclimb/w{lag['newest_closed_wave'] + 1}-integrated-{ea.PROJECT}"
    findings, notes = packet.status(_REPO, env={"GITHUB_REF_NAME": one})
    assert findings == [] and any("make evidence-archive-close WAVE=" in n for n in notes)


def test_a_held_run_the_run_record_no_longer_lists_is_refused(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    assert packet.status(root, env={})[0] == []
    _edit_json(root / gate.SNAPSHOT, _drop_run_from_record)
    assert any("does not list it" in f for f in packet.status(root, env={})[0])


def test_nothing_was_decided_and_nothing_knows_the_packet(capsys: pytest.CaptureFixture[str], record: dict[str, Any]) -> None:
    assert record["decision"] == {"status": packet.NOT_DECIDED, "whose": record["decision"]["whose"], "written_here": "none"}
    for rel in ("scripts/dinov2_observations.py", "scripts/check_ci_observations.py", "scripts/check_dinov2_reextraction.py", "scripts/dinov2_owner_decision.py", "scripts/evidence_archive.py"):
        assert "ci_held_owner_packet" not in (_REPO / rel).read_text(), rel
    assert obs.HEADROOM_MIN == 5.0 and obs.HEADROOM_MAX == 10.0
    assert obs.held_runs(_REPO) == [_HELD]
    assert packet.main(["--check"]) == 0
    assert packet.NOT_DECIDED in capsys.readouterr().out.strip().splitlines()[-1]
    assert gate.main([]) == 0
    assert "NOT CLOSED" in capsys.readouterr().out.strip().splitlines()[-1]
    # the page names no disposition as the one to take
    page = (_REPO / packet.RENDERING).read_text().lower()
    assert "recommends a disposition" in page and "we recommend" not in page and "should be" not in page


def test_the_targets_are_not_prerequisites_of_validate() -> None:
    makefile = (_REPO / "Makefile").read_text()
    for target in ("ci-held-owner-packet", "check-ci-held-owner-packet", "ci-held-owner-packet-status", "ci-held-owner-packet-observe"):
        assert f"\n{target}:" in makefile, target
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "ci-held-owner-packet" not in validate


# --- the dispositions in clones with history (taken once at a commit, like the receipt) ---


def _rehearsal() -> dict[str, Any]:
    stored: dict[str, Any] = json.loads((_REPO / packet.REHEARSAL).read_text())
    return stored


def test_the_stored_rehearsal_is_of_the_bytes_here_and_decides_nothing(record: dict[str, Any]) -> None:
    stored = _rehearsal()
    findings, notes = packet.rehearsal_errors(_REPO)
    assert findings == [] and len(notes) == len(packet.DISPOSITIONS)
    assert stored["decision"] == packet.NOT_DECIDED and stored["held_runs"] == [_HELD]
    assert stored["inputs_sha256"] == packet.rehearsal_inputs(_REPO)
    assert stored["input_files"] == packet.rehearsal_input_files(_REPO)
    assert stored["report_files"] == packet.rehearsal_report_files(_REPO)
    assert set(stored["input_files"]) == set(packet.REHEARSAL_INPUT_FILES)
    assert stored["input_dependency_detection"].startswith("input_files fingerprints")
    assert "new commit" in stored["retake_rollback"] and "never rewrite" in stored["retake_rollback"]
    assert record["history_rehearsal"] == stored
    assert "## The same steps in clones that have this history" in packet.render_markdown(record)
    # nothing was moved in this tree by taking it
    assert obs.held_runs(_REPO) == [_HELD] and not (_REPO / obs.RUNS_DIR / _HELD).exists()


def test_the_rehearsed_paths_are_git_s_and_agree_with_the_copies_without_history(record: dict[str, Any]) -> None:
    stored = _rehearsal()["dispositions"]
    held_files = sorted(p.name for p in (_REPO / obs.HELD_DIR / _HELD).iterdir())
    assert stored["retain"]["changed_by_the_step"] == [] and stored["retain"]["changed_further_by_the_rewrites"] == []
    retain_rewrites = stored["retain"]["gates_after_the_rewrites"]
    assert retain_rewrites["scripts/ci_held_owner_packet.py --check"]["exit_code"] == 1
    assert all(v["exit_code"] == 0 for command, v in retain_rewrites.items() if command != "scripts/ci_held_owner_packet.py --check")
    assert stored["withdraw"]["changed_by_the_step"] == sorted([*[f"D  {obs.HELD_DIR}/{_HELD}/{name}" for name in held_files], f"D  {obs.HELD_DIR}/{obs.HELD_RECORD}"])
    assert stored["release"]["changed_by_the_step"] == sorted(
        [*[f"R  {obs.HELD_DIR}/{_HELD}/{name} -> {obs.RUNS_DIR}/{_HELD}/{name}" for name in held_files], f"D  {obs.HELD_DIR}/{obs.HELD_RECORD}"]
    )
    # the gate's exit code in a clone with history is the one it gave on the copy without
    for name in packet.DISPOSITIONS:
        in_clone = stored[name]["gates_after_the_step"]["scripts/check_ci_observations.py"]["exit_code"]
        assert in_clone == record["dispositions"][name]["gate_exit_code"], name


def test_the_rehearsal_shows_the_stale_packet_and_the_completed_post_decision_state() -> None:
    """The negative intermediate state stays visible: the packet refuses until its files are removed; completion is then rehearsed."""
    assert "FileNotFoundError" not in json.dumps(_rehearsal())
    stored = _rehearsal()["dispositions"]
    rm_packet = f"git rm -q -r {packet.PACKET_DIR}"
    rm_page = f"git rm -q {packet.RENDERING}"
    for name in ("release", "withdraw"):
        assert stored[name]["gates_after_the_rewrites"]["scripts/ci_held_owner_packet.py --check"]["exit_code"] != 0
        assert stored[name]["gates_after_the_rewrites"]["scripts/dinov2_owner_decision.py --check"]["exit_code"] == 0
        assert stored[name]["rewrites"]["scripts/dinov2_owner_decision.py --write"] == 0
        assert stored[name]["completion_steps"] == [rm_packet, rm_page]
        assert any(line.startswith(f"D  {packet.PACKET_DIR}/") for line in stored[name]["changed_by_completion"])
        assert any(line == f"D  {packet.RENDERING}" for line in stored[name]["changed_by_completion"])
        final = stored[name]["gates_after_completion"]
        assert final["scripts/ci_held_owner_packet.py --check"]["exit_code"] == 0
        assert final["scripts/dinov2_owner_decision.py --check"]["exit_code"] == 0
        assert final["scripts/evidence_archive.py --check"]["exit_code"] == 0
        assert set(stored[name]["rewrites"]) == {" ".join(c) for c in packet.REHEARSAL_REWRITES}
    assert stored["release"]["gates_after_completion"]["scripts/check_ci_observations.py"]["exit_code"] == 1
    assert stored["withdraw"]["gates_after_completion"]["scripts/check_ci_observations.py"]["exit_code"] == 0
    retain_final = stored["retain"]["gates_after_completion"]
    assert stored["retain"]["completion_steps"] == []
    assert retain_final["scripts/ci_held_owner_packet.py --check"]["exit_code"] == 1
    assert all(v["exit_code"] == 0 for command, v in retain_final.items() if command != "scripts/ci_held_owner_packet.py --check")


def test_a_rehearsal_of_other_bytes_a_decided_one_and_a_stray_file_are_refused(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    assert packet.rehearsal_errors(root)[0] == []
    report = root / obs.HELD_DIR / _HELD / obs.REEXTRACTION
    report.write_bytes(report.read_bytes() + b"\n")
    findings = packet.rehearsal_errors(root)[0]
    assert any("retake it" in f and str(report.relative_to(root)) in f and "changed" in f for f in findings)
    drift = packet.rehearsal_input_drift(root)
    assert drift["report_files"]["changed"] == [str(report.relative_to(root))]
    assert drift["programs"] == {"changed": [], "added": [], "removed": []}
    root = _copy(tmp_path / "program")
    program = root / "scripts" / "dinov2_owner_decision.py"
    program.write_text(program.read_text() + "\n# a changed gate program\n")
    findings = packet.rehearsal_errors(root)[0]
    assert any("gate programs" in f and "scripts/dinov2_owner_decision.py" in f and "retake it" in f for f in findings)
    drift = packet.rehearsal_input_drift(root)
    assert drift["programs"]["changed"] == ["scripts/dinov2_owner_decision.py"]
    root = _copy(tmp_path / "decided")
    _edit_json(root / packet.REHEARSAL, lambda r: r.__setitem__("decision", "release"))
    assert any("decides nothing" in f for f in packet.rehearsal_errors(root)[0])
    root = _copy(tmp_path / "absent")
    (root / packet.REHEARSAL).unlink()
    findings, notes = packet.rehearsal_errors(root)
    assert findings == [] and "no rehearsal in a clone with history is on file" in notes[0]
    (_copy(tmp_path / "stray") / packet.PACKET_DIR / "notes.txt").write_text("release it\n")
    stray = [p.name for p in (tmp_path / "stray" / "copy" / packet.PACKET_DIR).iterdir() if f"{packet.PACKET_DIR}/{p.name}" not in (packet.RECORD, packet.RECEIPT, packet.REHEARSAL)]
    assert stray == ["notes.txt"]


def test_rehearsing_refuses_a_tree_without_history(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="cannot rehearse here"):
        packet.rehearse_in_history(_copy(tmp_path))


def test_packet_retake_hash_consequences_and_rollback_are_explicit() -> None:
    consequences = packet.evidence_hash_consequences(_REPO)
    by_file = {row["file"]: row for row in consequences["files"]}
    assert sorted(by_file) == sorted([packet.RECORD, packet.RECEIPT, packet.REHEARSAL, packet.RENDERING])
    assert all(row["bound_by"] == "docs/OWNER-DECISION-DOSSIER.json" for row in by_file.values())
    assert consequences["stale"] == [] and all(row["binding_is_current"] for row in by_file.values())
    assert "new commit" in consequences["rollback"] and "no pushed or archived evidence is rewritten" in consequences["rollback"]
    findings, notes = packet.status(_REPO, env={})
    assert findings == [] and any("evidence hashes" in note for note in notes) and any("evidence rollback" in note for note in notes)
