"""Mutation tests for the CI-coverage gate and the freeze-base resolver (docs/DECISIONS.md D110).

The committed workflow must pass `scripts/check_ci_workflow.py`; each test below then breaks
it in one way that would stop CI covering something while leaving every gate script in place,
and requires the gate to name the breakage. The resolver is run against scratch repositories
for every event shape a run can have.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import check_ci_workflow as ciw  # noqa: E402
import check_frozen  # noqa: E402
import ci_freeze_base  # noqa: E402
import observe_ci_runs  # noqa: E402

_WORKFLOW = (_REPO / ciw.WORKFLOW).read_text()
_PUSH_LINE = '    branches: [main, "sprint/**", "hillclimb/**", "integration/**", "release/**"]\n'


def _mutate(old: str, new: str) -> str:
    assert old in _WORKFLOW, f"the workflow no longer contains {old!r}: update this test with it"
    return _WORKFLOW.replace(old, new, 1)


def _findings(text: str) -> str:
    return "\n".join(ciw.check(text))


# --- the committed workflow ----------------------------------------------------------------------


def test_the_committed_workflow_passes() -> None:
    assert ciw.check(_WORKFLOW) == []
    assert ciw.main([]) == 0


@pytest.mark.parametrize("branch", ciw.MUST_RUN_ON_PUSH)
def test_a_push_to_each_named_branch_starts_a_run(branch: str) -> None:
    assert ciw.push_matches(branch, ciw.push_patterns(_WORKFLOW))


def test_this_lane_and_the_integration_branch_it_was_cut_from_are_named() -> None:
    assert "hillclimb/w1-integrated-vernier" in ciw.MUST_RUN_ON_PUSH
    assert "hillclimb/w2/vernier-ci-coverage" in ciw.MUST_RUN_ON_PUSH


def test_the_third_wave_lane_and_the_branch_it_was_cut_from_are_named() -> None:
    assert "hillclimb/w2-integrated-vernier" in ciw.MUST_RUN_ON_PUSH
    assert "hillclimb/w3/vernier-ci-green-close" in ciw.MUST_RUN_ON_PUSH


def test_the_fourth_wave_lane_and_the_branch_it_was_cut_from_are_named() -> None:
    assert "hillclimb/w3-integrated-vernier" in ciw.MUST_RUN_ON_PUSH
    assert "hillclimb/w4/vernier-ci-green-close" in ciw.MUST_RUN_ON_PUSH
    assert "hillclimb/w4-integrated-vernier" in ciw.MUST_RUN_ON_PUSH


def test_a_workflow_with_no_concurrency_block_has_no_group_to_lose_a_run_in() -> None:
    start = _WORKFLOW.index("concurrency:\n")
    end = _WORKFLOW.index("\n\n", start)
    assert ciw.check(_WORKFLOW[:start] + _WORKFLOW[end + 2:]) == []


def test_a_branch_outside_the_families_is_not_claimed_to_run_on_push() -> None:
    # Stated, not hidden: such a branch is validated by a pull request or a manual run only.
    assert not ciw.push_matches("scratch/idea", ciw.push_patterns(_WORKFLOW))


# --- branch filters ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("pattern", "branch", "expected"),
    [
        ("main", "main", True),
        ("main", "maintenance", False),
        ("hillclimb/**", "hillclimb/w1-integrated-vernier", True),
        ("hillclimb/**", "hillclimb/w2/vernier-ci-coverage", True),
        ("hillclimb/**", "hillclimb", False),
        ("hillclimb/*", "hillclimb/w2/vernier-ci-coverage", False),
        ("hillclimb/*", "hillclimb/w1-integrated-vernier", True),
        ("**", "anything/at/all", True),
        ("*", "a/b", False),
        ("release/**", "prerelease/x", False),
        ("v1.x", "v1ax", False),
    ],
)
def test_branch_filter_semantics(pattern: str, branch: str, expected: bool) -> None:
    assert ciw.push_matches(branch, [pattern]) is expected


def test_no_branches_filter_means_every_branch() -> None:
    assert ciw.push_matches("anything", None)


@pytest.mark.parametrize("pattern", ["!main", "feature/?", "v[0-9]", "a+", ""])
def test_a_filter_the_gate_cannot_read_is_refused_not_assumed(pattern: str) -> None:
    with pytest.raises(ValueError):
        ciw.branch_filter_regex(pattern)


# --- mutations: triggers -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        (_PUSH_LINE, '    branches: [main, "sprint/**"]\n', "a push to `hillclimb/w1-integrated-vernier` starts no run"),
        (_PUSH_LINE, '    branches: [main, "sprint/**", "hillclimb/*"]\n', "a push to `hillclimb/w2/vernier-ci-coverage` starts no run"),
        (_PUSH_LINE, '    branches: ["sprint/**", "hillclimb/**", "integration/**", "release/**"]\n', "a push to `main` starts no run"),
        (_PUSH_LINE, _PUSH_LINE + "    paths: [src/**]\n", "`push` is narrowed by `paths`"),
        (_PUSH_LINE, _PUSH_LINE + "    paths-ignore: [docs/**]\n", "`push` is narrowed by `paths-ignore`"),
        (_PUSH_LINE, '    branches-ignore: ["hillclimb/**"]\n', "`push` is narrowed by `branches-ignore`"),
        (_PUSH_LINE, '    branches: [main, "!hillclimb/**"]\n', "uses syntax this gate does not verify"),
        ("  pull_request:\n", "", "trigger `pull_request` is gone"),
        ("  pull_request:\n", "  pull_request:\n    branches: [main]\n", "`pull_request` is restricted"),
        ("  pull_request:\n", "  pull_request:\n    paths-ignore: ['**.md']\n", "`pull_request` is narrowed by `paths-ignore`"),
        ("  pull_request:\n", "  pull_request_target:\n", "trigger `pull_request_target`"),
        ("  workflow_dispatch:\n", "", "trigger `workflow_dispatch` is gone"),
        ("  push:\n" + _PUSH_LINE, "", "trigger `push` is gone"),
    ],
)
def test_a_lost_or_narrowed_trigger_is_named(old: str, new: str, expected: str) -> None:
    assert expected in _findings(_mutate(old, new))


# --- mutations: gates made absent, late, conditional or non-fatal --------------------------------


@pytest.mark.parametrize(
    "command",
    [command for commands in ciw.REQUIRED_STEPS.values() for command in commands],
)
def test_removing_a_required_command_is_named(command: str) -> None:
    assert command in _WORKFLOW
    # Every occurrence: the workflow's comments name some of these commands too.
    assert f"no longer runs `{command}`" in _findings(_WORKFLOW.replace(command, "echo skipped"))


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("        run: python scripts/validation_log.py run --output validation-log/validate.log -- make validate\n", "        run: python scripts/validation_log.py run --output validation-log/validate.log -- make validate || true\n", "swallows a failure"),
        ("        run: python scripts/validation_log.py run --output validation-log/validate.log -- make validate\n", "        run: python scripts/validation_log.py run --output validation-log/validate.log -- make validate\n        continue-on-error: true\n", "continue-on-error"),
        ("        run: python scripts/validation_log.py run --output validation-log/validate.log -- make validate\n", "        run: python scripts/validation_log.py run --output validation-log/validate.log -- make validate\n        if: github.ref == 'refs/heads/main'\n", "is conditional"),
        ("        run: python scripts/validation_log.py run --output validation-log/validate.log -- make validate\n", "        run: python scripts/validation_log.py run --output validation-log/validate.log -- make test\n", "no longer runs `make validate`"),
        ("        run: python scripts/secret_scan.py --history\n", "        run: python scripts/secret_scan.py\n", "no longer runs `python scripts/secret_scan.py --history`"),
        ("        run: python scripts/privacy_gate.py --require-history\n", "        run: python scripts/privacy_gate.py\n", "no longer runs `python scripts/privacy_gate.py --require-history`"),
        ("--slow --require-claimed-python ", "--slow ", "no longer runs `python scripts/check_deterministic_artifacts.py --slow --require-claimed-python`"),
        ('            python scripts/check_frozen.py --base "$base"\n', "            python scripts/check_frozen.py\n", "does not run `check_frozen.py --base"),
        ("          base=\"$(python scripts/ci_freeze_base.py)\"\n", "          set +e\n          base=\"$(python scripts/ci_freeze_base.py)\"\n", "swallows a failure"),
        ("  validate:\n    runs-on: ubuntu-24.04\n", "  validate:\n    if: github.event_name == 'pull_request'\n    runs-on: ubuntu-24.04\n", "job `validate` carries `if`"),
        ("  space:\n    runs-on: ubuntu-24.04\n", "  space:\n    continue-on-error: true\n    runs-on: ubuntu-24.04\n", "job `space` carries `continue-on-error`"),
        ("  space:\n    runs-on: ubuntu-24.04\n", "  space:\n    needs: validate\n    runs-on: ubuntu-24.04\n", "job `space` carries `needs`"),
        ("        if: always()\n        run: python scripts/ci_provenance.py", "        if: success()\n        run: python scripts/ci_provenance.py", "is conditional"),
    ],
)
def test_a_gate_that_can_no_longer_fail_the_run_is_named(old: str, new: str, expected: str) -> None:
    assert expected in _findings(_mutate(old, new))


def test_a_gate_moved_after_the_one_it_must_precede_is_named() -> None:
    step = "      - name: make validate (self-attributing validation log)\n        run: python scripts/validation_log.py run --output validation-log/validate.log -- make validate\n"
    moved = _mutate(step, "").replace("      - name: provenance record\n", step + "      - name: provenance record\n", 1)
    assert "before a gate it must follow" in _findings(moved)


def test_a_shallow_checkout_in_either_full_history_job_is_named() -> None:
    assert _WORKFLOW.count("          fetch-depth: 0\n") == len(ciw.FULL_HISTORY_JOBS)
    for job in ciw.FULL_HISTORY_JOBS:
        start = _WORKFLOW.index(f"  {job}:\n")
        broken = _WORKFLOW[:start] + _WORKFLOW[start:].replace("          fetch-depth: 0\n", "", 1)
        assert f"job `{job}` step 1: checkout is shallow" in _findings(broken)


def test_the_history_gates_are_their_own_job_so_a_refusal_there_does_not_skip_validation() -> None:
    import yaml

    jobs = yaml.safe_load(_WORKFLOW)["jobs"]
    assert set(ciw.REQUIRED_STEPS) == set(jobs) == {"history", "validate", "space"}
    assert all("needs" not in job for job in jobs.values())


def test_a_deleted_job_is_named() -> None:
    assert "job `space` is gone" in _findings(_WORKFLOW[: _WORKFLOW.index("  # The Space is")])


# --- mutations: hardening ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("permissions:\n  contents: read\n", "permissions:\n  contents: write\n", "`permissions` is not exactly"),
        ("permissions:\n  contents: read\n", "permissions:\n  contents: read\n  pull-requests: write\n", "`permissions` is not exactly"),
        ("permissions:\n  contents: read\n", "", "`permissions` is not exactly"),
        ("  validate:\n    runs-on: ubuntu-24.04\n", "  validate:\n    permissions:\n      contents: write\n    runs-on: ubuntu-24.04\n", "widens the token's permissions"),
        ("          persist-credentials: false\n", "          persist-credentials: true\n", "persists the token"),
        ("    timeout-minutes: 45\n", "", "job `validate` has no `timeout-minutes`"),
        ("  history:\n    runs-on: ubuntu-24.04\n", "  history:\n    continue-on-error: true\n    runs-on: ubuntu-24.04\n", "job `history` carries `continue-on-error`"),
        ("        if: ${{ !cancelled() }}\n", "        if: ${{ github.ref == 'refs/heads/main' }}\n", "is conditional"),
        ("actions/checkout@11d5960a326750d5838078e36cf38b85af677262", "actions/checkout@v4", "is not pinned to a commit SHA"),
        ("  cancel-in-progress: ${{ github.event_name == 'pull_request' }}\n", "  cancel-in-progress: true\n", "cancels runs for pushed branches"),
        # D126: a group shared by a branch keeps one pending run and cancels the one before it.
        ("github.event_name == 'pull_request' && github.ref || github.sha }}", "github.ref }}", "not keyed by `github.sha`"),
    ],
)
def test_a_loosened_hardening_line_is_named(old: str, new: str, expected: str) -> None:
    assert expected in _findings(_mutate(old, new))


def test_unparseable_yaml_and_a_missing_file_fail(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert "not valid YAML" in _findings("on: [push\n")
    assert _findings("- a\n") == "not a YAML mapping"
    assert ciw.main(["--root", str(tmp_path)]) == 1
    assert "is missing" in capsys.readouterr().err


def test_main_fails_on_a_broken_workflow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = tmp_path / ciw.WORKFLOW
    target.parent.mkdir(parents=True)
    target.write_text(_mutate(_PUSH_LINE, "    branches: [main]\n"))
    assert ciw.main(["--root", str(tmp_path)]) == 1
    assert "REFUSING" in capsys.readouterr().err


def test_makefile_wires_the_gate_into_validate() -> None:
    makefile = (_REPO / "Makefile").read_text()
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert " check-ci-workflow" in validate
    assert "\tpython3 scripts/check_ci_workflow.py\n" in makefile


# --- the observation record ----------------------------------------------------------------------

_SNAPSHOT = {
    "schema": "vernier.ci_runs/1",
    "observed_at": "2000-01-01T00:00:00Z",
    "repository": "o/r",
    "workflow": ".github/workflows/ci.yml",
    "branches": {
        "hillclimb/a": {
            "http_status": 200,
            "total_runs": 1,
            "runs": [
                {
                    "id": 7, "url": "https://example.invalid/7", "event": "push", "head_sha": "a" * 40,
                    "status": "completed", "conclusion": "failure", "attempt": 1,
                    "created_at": "2000-01-01T00:00:00Z", "pull_requests": 0,
                    "jobs": [{"name": "validate", "status": "completed", "conclusion": "failure",
                              "steps": [{"name": "Run make validate", "conclusion": "failure"}]}],
                }
            ],
        },
        "hillclimb/b": {"http_status": 200, "total_runs": 0, "runs": []},
        "hillclimb/c": {"http_status": 404, "total_runs": None, "runs": []},
    },
}


def test_the_rendering_shows_a_failed_run_an_absent_run_and_an_unanswered_query() -> None:
    text = observe_ci_runs.render(_SNAPSHOT)
    assert "| [7](https://example.invalid/7) | `push` | `aaaaaaaaaaaa` | 1 | `completed` | `failure` | 0 |" in text
    assert "| Run make validate | `failure` |" in text
    assert "- run 7, job `validate`: `failure`; failed: `Run make validate`" in text
    assert "No run of the workflow exists for this branch." in text
    assert "HTTP 404: nothing was observed" in text


_HEADS = {
    "http_status": 200,
    "push_filter": ["main", "hillclimb/**"],
    "heads": [
        {"branch": "hillclimb/green", "head_sha": "b" * 40, "push_filter_matches": True, "runs_http_status": 200,
         "runs_for_head": [{"id": 9, "url": "https://example.invalid/9", "event": "push",
                            "head_branch": "hillclimb/green", "status": "completed", "conclusion": "success"}]},
        {"branch": "hillclimb/old", "head_sha": "c" * 40, "push_filter_matches": True, "runs_http_status": 200,
         "runs_for_head": []},
        {"branch": "hillclimb/running", "head_sha": "d" * 40, "push_filter_matches": True, "runs_http_status": 200,
         "runs_for_head": [{"id": 10, "url": "https://example.invalid/10", "event": "push",
                            "head_branch": "hillclimb/running", "status": "in_progress", "conclusion": None}]},
        {"branch": "scratch/idea", "head_sha": "e" * 40, "push_filter_matches": False, "runs_http_status": 403,
         "runs_for_head": None},
    ],
}


def test_a_snapshot_without_remote_heads_renders_as_it_did_before() -> None:
    assert "Every branch of the remote" not in observe_ci_runs.render(_SNAPSHOT)


def test_the_rendering_states_the_limit_the_snapshot_was_taken_with() -> None:
    # A snapshot without the key was taken with the default and renders as it always did (D153).
    default = observe_ci_runs.render(_SNAPSHOT)
    assert f"Newest first, at most {observe_ci_runs.RUNS_PER_BRANCH}:" in default
    wider = observe_ci_runs.render({**_SNAPSHOT, "runs_per_branch": 10})
    assert "Newest first, at most 10:" in wider
    assert wider.replace("at most 10:", f"at most {observe_ci_runs.RUNS_PER_BRANCH}:") == default


def test_the_limit_is_asked_of_the_api_and_recorded_only_when_it_is_not_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def fake(url: str) -> tuple[int, dict[str, object]]:
        asked.append(url)
        return 200, {"total_count": 0, "workflow_runs": []}

    monkeypatch.setattr(observe_ci_runs, "_get_json", fake)
    assert "runs_per_branch" not in observe_ci_runs.observe(["hillclimb/a"])
    assert f"per_page={observe_ci_runs.RUNS_PER_BRANCH}" in asked[-1]
    assert observe_ci_runs.observe(["hillclimb/a"], runs=10)["runs_per_branch"] == 10
    assert "per_page=10" in asked[-1]


def test_an_exact_commit_is_asked_by_sha_kept_out_of_the_branch_heads_and_rendered(monkeypatch: pytest.MonkeyPatch) -> None:
    sha = "0" * 40
    asked: list[str] = []

    def fake(url: str) -> tuple[int, object]:
        asked.append(url)
        if "head_sha=" in url:
            return 200, {"total_count": 1, "workflow_runs": [{
                "id": 44, "html_url": "https://example.invalid/44", "event": "push", "head_sha": sha, "head_branch": "hillclimb/closed",
                "status": "completed", "conclusion": "success", "created_at": "2000-01-01T00:00:00Z",
            }]}
        return 200, {"total_count": 0, "workflow_runs": []}

    monkeypatch.setattr(observe_ci_runs, "_get_json", fake)
    snapshot = observe_ci_runs.observe([], head_shas=[sha])
    assert any(f"head_sha={sha}" in url for url in asked)
    assert "remote_heads" not in snapshot
    head = snapshot["named_heads"]["heads"][0]
    assert head["head_sha"] == sha and head["runs_for_head"][0]["head_sha"] == sha
    assert head["runs_for_head"][0]["created_at"] == "2000-01-01T00:00:00Z"
    text = observe_ci_runs.render(snapshot)
    assert "## Commits named exactly" in text and "`000000000000`" in text
    assert "[44](https://example.invalid/44)" in text and "`hillclimb/closed`" in text
    assert "Every branch of the remote" not in text


def test_a_malformed_exact_commit_is_refused_before_the_network() -> None:
    with pytest.raises(SystemExit):
        observe_ci_runs.main(["--head-sha", "abc"])


@pytest.mark.parametrize("runs", ["0", "101"])
def test_a_limit_outside_one_page_of_the_api_is_refused(runs: str) -> None:
    with pytest.raises(SystemExit):
        observe_ci_runs.main(["--branch", "hillclimb/a", "--runs", runs])


def test_the_head_table_tells_a_green_head_from_one_with_no_run_and_one_not_read() -> None:
    text = observe_ci_runs.render({**_SNAPSHOT, "remote_heads": _HEADS})
    assert "| `hillclimb/green` | `bbbbbbbbbbbb` | yes | 1 | [9](https://example.invalid/9) | `push` | `hillclimb/green` | `success` |" in text
    # A head with no run is said to have none: it is never left out and never read as passing.
    assert "| `hillclimb/old` | `cccccccccccc` | yes | 0 | — | — | — | `no run` |" in text
    assert "| `hillclimb/running` | `dddddddddddd` | yes | 1 | [10](https://example.invalid/10) | `push` | `hillclimb/running` | `in_progress` |" in text
    assert "| `scratch/idea` | `eeeeeeeeeeee` | no | not read | — | — | — | `not read` |" in text
    assert (
        "Branches observed: 4. Head has a run that concluded `success`: 1; `failure`: 0; "
        "no run for the head: 1; anything else (in progress, cancelled, not read): 2. "
        "Branches the push filter does not match: 1."
    ) in text


# D131: the same heads, with the containing branch and the failed steps recorded.
_CONTAINED = {
    **_HEADS,
    "contained_in": {"branch": "hillclimb/green", "head_sha": "b" * 40},
    "heads": [
        {**_HEADS["heads"][0], "ancestor_of_containing_head": True},  # type: ignore[index]
        {**_HEADS["heads"][1], "ancestor_of_containing_head": True},  # type: ignore[index]
        {**_HEADS["heads"][2], "ancestor_of_containing_head": False},  # type: ignore[index]
        {**_HEADS["heads"][3], "ancestor_of_containing_head": None},  # type: ignore[index]
        {"branch": "hillclimb/red", "head_sha": "f" * 40, "push_filter_matches": True, "runs_http_status": 200,
         "ancestor_of_containing_head": True,
         "runs_for_head": [{"id": 11, "url": "https://example.invalid/11", "event": "push",
                            "head_branch": "hillclimb/red", "status": "completed", "conclusion": "failure",
                            "failed_steps": ["validate: Run make validate"]}]},
        {"branch": "hillclimb/stray", "head_sha": "9" * 40, "push_filter_matches": True, "runs_http_status": 200,
         "ancestor_of_containing_head": False,
         "runs_for_head": [{"id": 12, "url": "https://example.invalid/12", "event": "push",
                            "head_branch": "hillclimb/stray", "status": "completed", "conclusion": "failure",
                            "failed_steps": None}]},
    ],
}


def test_a_red_head_is_said_to_be_contained_or_not_and_is_never_relabelled() -> None:
    text = observe_ci_runs.render({**_SNAPSHOT, "remote_heads": _CONTAINED})
    # The red branch keeps `failure`, names the step, and is said to be inside the green head.
    assert "| `hillclimb/red` | `ffffffffffff` | yes | 1 | [11](https://example.invalid/11) | `push` | `hillclimb/red` | `failure` | `validate: Run make validate` | yes |" in text
    # A red branch outside it, whose failed steps were not read, says both.
    assert "| `hillclimb/stray` | `999999999999` | yes | 1 | [12](https://example.invalid/12) | `push` | `hillclimb/stray` | `failure` | not read | no |" in text
    assert "| `hillclimb/old` | `cccccccccccc` | yes | 0 | — | — | — | `no run` | — | yes |" in text
    assert "| `scratch/idea` | `eeeeeeeeeeee` | no | not read | — | — | — | `not read` | — | not read |" in text
    assert (
        "Containing branch: `hillclimb/green` at `bbbbbbbbbbbb`, whose own newest run concluded `success`. "
        "Heads whose newest run is not `success` (failed, absent, unfinished or not read): 5. "
        "Of those, ancestors of the containing head: 2; not ancestors: 2; comparison not answered: 1."
    ) in text
    listed = text.split("Not `success` and not contained", 1)[1]
    assert "- `hillclimb/stray` at `999999999999`: `failure`" in listed
    assert "- `hillclimb/running` at `dddddddddddd`: `in_progress`" in listed
    assert "hillclimb/red" not in listed and "hillclimb/old" not in listed
    # The count of failures is the count of failures: containment moves nothing into `success`.
    assert "Head has a run that concluded `success`: 1; `failure`: 2;" in text


def test_containment_in_a_head_that_did_not_pass_is_said_to_show_nothing() -> None:
    red_target = {**_CONTAINED, "contained_in": {"branch": "hillclimb/red", "head_sha": "f" * 40}}
    text = observe_ci_runs.render({**_SNAPSHOT, "remote_heads": red_target})
    assert "whose own newest run concluded `failure`" in text
    assert "containment says nothing about validation here" in text
    assert "in the history of a commit the workflow passed" not in text
    absent = {**_CONTAINED, "contained_in": {"branch": "hillclimb/gone", "head_sha": None}}
    assert "not among the branches observed" in observe_ci_runs.render({**_SNAPSHOT, "remote_heads": absent})


def test_heads_recorded_before_containment_render_without_the_two_columns() -> None:
    text = observe_ci_runs.render({**_SNAPSHOT, "remote_heads": _HEADS})
    assert "Failed at" not in text and "Containing branch" not in text


def test_ancestry_is_read_from_the_comparison_and_an_unanswered_one_is_not_a_no(monkeypatch: pytest.MonkeyPatch) -> None:
    answers: dict[str, tuple[int, object]] = {
        "b...a": (200, {"ahead_by": 0, "behind_by": 3}),
        "b...c": (200, {"ahead_by": 2, "behind_by": 0}),
        "b...d": (404, None),
    }
    monkeypatch.setattr(observe_ci_runs, "_get_json", lambda url: answers[url.rsplit("/", 1)[1]])
    assert observe_ci_runs._is_ancestor("b", "b") is True
    assert observe_ci_runs._is_ancestor("a", "b") is True
    assert observe_ci_runs._is_ancestor("c", "b") is False
    assert observe_ci_runs._is_ancestor("d", "b") is None


def test_failed_steps_name_the_job_and_a_job_that_failed_without_a_failed_step(monkeypatch: pytest.MonkeyPatch) -> None:
    jobs = {"jobs": [
        {"name": "validate", "status": "completed", "conclusion": "failure",
         "steps": [{"name": "Run make validate", "conclusion": "failure"}, {"name": "later", "conclusion": "skipped"}]},
        {"name": "history", "status": "completed", "conclusion": "failure", "steps": []},
        {"name": "space", "status": "completed", "conclusion": "success", "steps": [{"name": "build", "conclusion": "success"}]},
    ]}
    monkeypatch.setattr(observe_ci_runs, "_get_json", lambda url: (200, jobs))
    assert observe_ci_runs._failed_steps(1) == ["history", "validate: Run make validate"]
    monkeypatch.setattr(observe_ci_runs, "_get_json", lambda url: (500, None))
    assert observe_ci_runs._failed_steps(1) is None


def test_a_branch_list_that_was_not_read_says_so() -> None:
    text = observe_ci_runs.render({**_SNAPSHOT, "remote_heads": {"http_status": 403, "push_filter": None, "heads": []}})
    assert "HTTP 403: the branch list was not read" in text


def test_a_hand_edited_rendering_and_a_half_committed_record_fail(tmp_path: Path) -> None:
    import json

    docs = tmp_path / "docs"
    docs.mkdir()
    assert ciw.check_runs_record(tmp_path) == []
    (docs / "CI-RUNS.json").write_text(json.dumps(_SNAPSHOT))
    assert "both exist or neither" in ciw.check_runs_record(tmp_path)[0]
    (docs / "CI-RUNS.md").write_text(observe_ci_runs.render(_SNAPSHOT))
    assert ciw.check_runs_record(tmp_path) == []
    (docs / "CI-RUNS.md").write_text(observe_ci_runs.render(_SNAPSHOT).replace("`failure`", "`success`"))
    assert "is not the rendering" in ciw.check_runs_record(tmp_path)[0]
    (docs / "CI-RUNS.json").write_text("{}")
    assert "cannot be rendered" in ciw.check_runs_record(tmp_path)[0]


def test_this_repository_s_run_record_is_its_own_rendering() -> None:
    assert ciw.check_runs_record(_REPO) == []


# --- the freeze base -----------------------------------------------------------------------------

_ZERO = "0" * 40


def _git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
    }
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, env=env)
    return proc.stdout.strip()


def _commit(root: Path, message: str) -> str:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--allow-empty", "-m", message)
    return _git(root, "rev-parse", "HEAD")


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    """A clone as CI has it: `origin/main` present, a frozen file and its manifest at the base."""
    upstream = tmp_path / "upstream"
    (upstream / "docs").mkdir(parents=True)
    _git(upstream, "init", "-q", "-b", "main")
    (upstream / "docs" / "RUBRIC.md").write_text("the rubric\n")
    _git(upstream, "add", "-A")
    assert check_frozen.write(upstream) == 0
    _commit(upstream, "base")
    root = tmp_path / "clone"
    _git(tmp_path, "clone", "-q", str(upstream), str(root))
    return root


def _resolve(root: Path, **kwargs: str) -> ci_freeze_base.Resolution:
    args = {"event": "push", "base_ref": "", "before": "", "ref_name": "main", "default_branch": "main", **kwargs}
    return ci_freeze_base.resolve(root, **args)


def _edit_frozen_file_and_its_manifest_line(root: Path) -> None:
    (root / "docs" / "RUBRIC.md").write_text("the rubric, softened\n")
    manifest = root / check_frozen.MANIFEST
    old = check_frozen.read_manifest(manifest)["docs/RUBRIC.md"]
    manifest.write_text(manifest.read_text().replace(old, check_frozen.sha256(root / "docs" / "RUBRIC.md")))


def test_first_push_of_an_integration_branch_is_compared_with_the_default_branch(clone: Path) -> None:
    _git(clone, "checkout", "-q", "-b", "hillclimb/w9-integrated")
    _edit_frozen_file_and_its_manifest_line(clone)
    _commit(clone, "edit a frozen file and its manifest line together")
    # The manifest check alone, which is all a new branch got before D110, passes.
    assert check_frozen.verify(clone) == []
    found = _resolve(clone, before=_ZERO, ref_name="hillclimb/w9-integrated")
    assert (found.base, found.rule) == ("origin/main", "default-branch")
    assert found.base is not None
    findings = check_frozen.verify_against_base(clone, found.base)
    assert any("docs/RUBRIC.md: frozen, and changed" in f for f in findings)
    assert any("line removed or rewritten" in f for f in findings)


@pytest.mark.parametrize("event", ["push", "workflow_dispatch", "schedule"])
def test_every_event_on_a_non_default_branch_gets_the_default_branch(clone: Path, event: str) -> None:
    _git(clone, "checkout", "-q", "-b", "sprint/x")
    first = _commit(clone, "one")
    _commit(clone, "two")
    # Even with a usable previous head: `first..HEAD` would miss what `first` itself changed.
    found = _resolve(clone, event=event, before=first, ref_name="sprint/x")
    assert (found.base, found.rule) == ("origin/main", "default-branch")


def test_a_clean_integration_branch_passes_against_the_resolved_base(clone: Path) -> None:
    _git(clone, "checkout", "-q", "-b", "hillclimb/clean")
    (clone / "README.md").write_text("unfrozen\n")
    _commit(clone, "unfrozen change")
    found = _resolve(clone, before=_ZERO, ref_name="hillclimb/clean")
    assert found.base is not None
    assert check_frozen.verify_against_base(clone, found.base) == []


def test_pull_request_uses_its_base_and_fails_if_the_base_is_absent(clone: Path) -> None:
    _git(clone, "checkout", "-q", "-b", "topic")
    found = _resolve(clone, event="pull_request", base_ref="main", ref_name="7/merge")
    assert (found.base, found.rule) == ("origin/main", "pull-request-base")
    with pytest.raises(ci_freeze_base.BaseError, match="not in this clone"):
        _resolve(clone, event="pull_request", base_ref="gone", ref_name="7/merge")
    with pytest.raises(ci_freeze_base.BaseError, match="no base branch"):
        _resolve(clone, event="pull_request", ref_name="7/merge")


def test_push_to_the_default_branch_uses_the_previous_head(clone: Path) -> None:
    before = _git(clone, "rev-parse", "HEAD")
    _commit(clone, "next")
    found = _resolve(clone, before=before)
    assert (found.base, found.rule) == (before, "previous-head")


@pytest.mark.parametrize("before", ["", _ZERO, "f" * 40])
def test_default_branch_without_a_usable_previous_head_is_manifest_only_and_says_so(
    clone: Path, before: str, capsys: pytest.CaptureFixture[str]
) -> None:
    found = _resolve(clone, before=before)
    assert (found.base, found.rule) == (None, "manifest-only")
    code = ci_freeze_base.main(["--root", str(clone), "--event", "push", "--before", before, "--ref-name", "main", "--default-branch", "main"])
    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == "\n"
    assert "::warning::freeze gate has no base commit" in captured.err


def test_a_forced_push_to_the_default_branch_does_not_use_the_orphaned_head(clone: Path) -> None:
    _commit(clone, "to be discarded")
    orphan = _git(clone, "rev-parse", "HEAD")
    _git(clone, "reset", "-q", "--hard", "HEAD~1")
    _commit(clone, "replacement")
    assert _resolve(clone, before=orphan).rule == "manifest-only"


def test_missing_default_branch_unrelated_history_and_shallow_clones_fail_closed(clone: Path, tmp_path: Path) -> None:
    _git(clone, "checkout", "-q", "-b", "hillclimb/x")
    with pytest.raises(ci_freeze_base.BaseError, match="default branch was not given"):
        _resolve(clone, ref_name="hillclimb/x", default_branch="")
    with pytest.raises(ci_freeze_base.BaseError, match="nothing to be compared with"):
        _resolve(clone, ref_name="hillclimb/x", default_branch="trunk")
    _git(clone, "checkout", "-q", "--orphan", "hillclimb/unrelated")
    _commit(clone, "no shared history")
    with pytest.raises(ci_freeze_base.BaseError, match="shares no history"):
        _resolve(clone, ref_name="hillclimb/unrelated")
    _git(clone, "checkout", "-q", "main")
    _commit(clone, "second")
    shallow = tmp_path / "shallow"
    _git(tmp_path, "clone", "-q", "--depth", "1", f"file://{clone}", str(shallow))
    with pytest.raises(ci_freeze_base.BaseError, match="shallow"):
        _resolve(shallow, ref_name="hillclimb/x")


def test_main_prints_the_base_alone_on_stdout_and_exits_2_when_refusing(
    clone: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _git(clone, "checkout", "-q", "-b", "hillclimb/x")
    argv = ["--root", str(clone), "--event", "push", "--before", _ZERO, "--ref-name", "hillclimb/x"]
    assert ci_freeze_base.main([*argv, "--default-branch", "main"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "origin/main\n"
    assert "[default-branch]" in captured.err
    assert ci_freeze_base.main([*argv, "--default-branch", "trunk"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "REFUSING" in captured.err


def test_this_branch_passes_the_freeze_gate_against_the_base_ci_will_use() -> None:
    if subprocess.run(["git", "-C", str(_REPO), "cat-file", "-e", "origin/main^{commit}"], capture_output=True).returncode != 0:
        pytest.skip("origin/main is not in this clone")
    if _git(_REPO, "rev-parse", "--is-shallow-repository") == "true":
        pytest.skip("shallow clone")
    assert check_frozen.verify_against_base(_REPO, "origin/main") == []


# --- the secret scan says which refs reach a refused blob ---------------------------------------


def test_a_history_refusal_names_the_refs_that_reach_the_blob_and_whether_head_does(
    clone: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import secret_scan

    _git(clone, "checkout", "-q", "-b", "hillclimb/leaky")
    header = "-----BEGIN " + "RSA PRIVATE" + " KEY-----"
    (clone / "fixture.txt").write_text(header + "\n")
    _commit(clone, "a key header on a sibling branch")
    _git(clone, "checkout", "-q", "main")
    # HEAD is clean and the work-tree scan passes; the all-refs scan still refuses, as before.
    assert secret_scan.main(["--root", str(clone)]) == 0
    capsys.readouterr()
    assert secret_scan.main(["--root", str(clone), "--history"]) == 1
    err = capsys.readouterr().err
    assert "HEAD does not reach it; reached by refs/heads/hillclimb/leaky" in err
    _git(clone, "checkout", "-q", "hillclimb/leaky")
    _git(clone, "rm", "-q", "fixture.txt")
    _commit(clone, "removed, still in this branch's history")
    assert secret_scan.main(["--root", str(clone), "--history"]) == 1
    assert "HEAD reaches it; reached by refs/heads/hillclimb/leaky" in capsys.readouterr().err
