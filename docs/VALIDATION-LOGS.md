# Validation-log provenance

D236 adopts one evidence rule: a new local validation or orchestrator log must say what produced it before anyone has to trust surrounding prose. The format is `validation-log-v2`, implemented by `scripts/validation_log.py`.

## The envelope

The first line is one line and the command is its last field:

```text
validation-log-v2 start=<UTC> head=<full commit> python=Python <version> python_executable=<interpreter> cwd=<directory> worktree=<clean|dirty> command=<argv>
```

The command's combined output follows. The last line is:

```text
validation-log-v2 rc=<exit status> end=<UTC>
```

`head` is read from git before the command starts. `python` and `python_executable` are the interpreter running the wrapper; for this repository that is the interpreter whose environment runs the gates. `worktree` is the pre-command dirty bit. A log with `worktree=dirty` is evidence of that dirty work tree, not evidence of the clean commit named by `head`; do not prose-upgrade it.

## Take a local validation log

For the full local validation use:

```bash
make validate-log
```

That writes under the ignored `scratch/` directory and runs `make -k validate`. For any other validation command, or for a log outside the tree, use the wrapper directly:

```bash
python3 scripts/validation_log.py run --output /tmp/validate-example.log -- make -k validate
python3 scripts/validation_log.py check /tmp/validate-example.log
```

The wrapper uses no shell, streams output while the command runs, and exits with the command's status. Do not return to `tee`, a bare redirect, or a hand-written first line. Do not put secrets in the command line: they would become part of the evidence.

## Orchestrators that capture output

An orchestrator that runs validation inside a scratch clone must take provenance before the command starts, not after the command has had a chance to change the tree. The pattern is:

```python
started = vlog.utc_now()
header = vlog.provenance_header(command, work, started_at=started)
run = run_the_command_somehow()
log = vlog.wrap_captured_output(command, work, run.stdout + run.stderr, run.returncode, started_at=started, header_line=header)
```

`scripts/history_waiver_followup.py` uses this pattern for its captured validation and narrowed-gate logs. The digest recorded beside such a log is the digest of the wrapped bytes a reader can inspect.

## Hosted evidence is not edited

A raw GitHub log is evidence only as the bytes GitHub served. Never prepend or append provenance to a `hosted-<run>-<job>.log` copy: rule 12 of the evidence archive holds that file to the served digest, size, line count and kept line numbers. Its attribution comes from the run observation (run id, job, head commit and conclusion) plus the uploaded CI provenance artifact.

The CI validate job now invokes the wrapper. As a result:

- the canonical file `validation-log/validate.log` is uploaded as its own artifact, separate from the `ci-provenance` reports whose committed observation shape predates this rule;
- the same header and trailer are streamed into the visible GitHub step output;
- the raw whole-job log remains unedited and still follows the hosted-log rule.

## Observe the hosted validation-log artifact

GitHub's artifact is the durable form of the canonical file, but the artifact service is not itself the archive. Once a run has finished, observe it read-only:

```bash
make evidence-archive-observe-validation-log RUN=<run id>   # needs GITHUB_TOKEN for the zip download
```

The command downloads the one artifact named `validation-log-<run head>` and stores the zip byte for byte under `docs/archive/objects/`. It never unzips onto disk and never edits the bytes into a more convenient log. The manifest records what the API said of the run, artifact, validate job and step; `make check-evidence-archive` then reopens the zip only in memory and holds it to rule 15 of `scripts/evidence_archive.py`: exactly one `validate.log`, a canonical v2 envelope, the same head as the run and artifact name, `worktree=clean`, command `make validate`, and a return code consistent with the validate step's conclusion. If a later archive run-observation disagrees on a stable run or artifact field, the gate fails.

The release-hygiene reconciliation is deliberately narrow (D252). A zip under `docs/archive/objects/` is not admitted by extension or directory: it must be named by the SHA-256 of its own bytes, backed by exactly one rule-15 manifest entry that passes the same internal consistency checks, and have the simple contiguous stored-or-deflate container shape with no encryption, comments, extra fields, member/central-directory padding, compressed-stream trailing data or bytes outside the archive structure. Its `validate.log` must be text without inlined image data. The privacy scan reads that member in memory in the work tree and release trees; the secret scan does so in the work tree and in history, so exempting the container does not make its evidence content opaque to those gates. Anything else named `*.zip` remains forbidden, including a zip elsewhere in the tree, an unregistered archive object, an extra-member archive, or a rule-15 zip under the wrong content address.

A failure run is still observable. The artifact of a red run is evidence of a red validation: its trailer keeps the nonzero return code, and neither the observer nor the archive rule rewrites it into success. If GitHub serves no artifact, serves more than one, serves bytes whose digest or size contradicts its own artifact record, or serves a zip whose log is malformed or inconsistent, the command writes nothing.

## Migration rule for old logs

The archive already contains older validation logs in several weaker shapes. They remain byte-for-byte legacy evidence. The gate exempts exactly the digests enumerated in `LEGACY_UNPROVENANCED_VALIDATION_LOGS`; it does not describe those objects as canonical and it does not let the absence of one old header justify the next one.

When writing or verifying a new report:

1. run new local validation through the wrapper;
2. cite the canonical file, and archive it with `add-cited` if the report relies on it;
3. cite raw hosted logs only under the hosted naming rule, with the run observation behind them;
4. if an old local log was never archived, do not invent an envelope for it — declare it not held, or make any exceptional legacy digest addition explicitly in a dated decision entry.

`add-cited` refuses a new local file whose name marks it as validation/orchestrator evidence when the envelope is absent or malformed. That refusal is the migration enforcement point: future evidence is attributable without trusting the report author's memory.

## Portable successor references and the log cascade

`python_executable` and `cwd` are deliberately kept in the v2 envelope: they are evidence of the producing machine. They are not portable references. Once a log is archived, later prose and generated evidence cite the archive object and digest — `docs/archive/objects/<sha256><suffix> (sha256:<digest>)` — not the `/tmp/`, `/home/`, `.git/` or runner-local path in the original report. Historical reports are never edited to make that correction; `docs/observations/evidence-path-portability/cascade.json` and `.md` are the generated successor-reference tables.

The portable execution comparison key of a canonical log is only `head`, `python`, `worktree`, `command` and `rc`. It excludes the machine-local paths and the timestamps. It is a comparison key, not an identity or a validation verdict: the byte identity remains the SHA-256 of the whole log, and a dirty worktree remains dirty evidence.

For hosted runs the durable cascade is:

```bash
make evidence-archive-cascade-validation-logs
# or, before a run observation has been archived:
make evidence-archive-cascade-validation-logs RUNS='<run id> [<run id>...]'
```

The cascade reads artifact names already recorded in committed run observations, plus any explicit run ids given to it, and then uses the same rule-15 observer as the single-run command. It stores only the zip GitHub serves, never extracts it to disk, never rewrites red output into green, and can be repeated after an interruption. `make check-evidence-path-portability` is offline and fails when a validation-log artifact listed by an archived run observation remains outside the evidence archive. A local verifier log that was never captured is not invented by this cascade: it remains absent or must be declared not held under the report that cites it.

## What this does not prove

The envelope does not prove that a command measured what its name claims, that the dirty bit covers every side effect outside git, or that nobody edited the log between the run and archiving. The archive's content address covers post-archiving edits; CI's artifact and run observation cover the hosted path. The envelope closes the narrower gap D230 left visible: a local validation log no longer has to be anonymous about head, interpreter and command.
