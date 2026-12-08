# wave25run-48050750295-harvest

Wave-26 worker lane `wave25-exacthosted-redrun-48050750295-harvest`. Red evidence accretion for
hosted run [48050750295](https://github.com/caiotheodoro/vernier/actions/runs/48050750295), the
final-head run of the wave-25 integrated head `b4f11d827b61c192adc3b5fddb030d969a6268ed` on
`hillclimb/w25-integrated-vernier`. The run is terminal: `completed` / `failure` — validate
failure, space failure, history success. Nothing here is validation-green evidence, and nothing
here reran, triggered or cancelled a hosted job.

The lawful order of the wave-24 final-run lane (`scripts/finalrun_48022881658_completion_ledger.py`)
was followed, each mutating step committed before the next began:

1. **Terminal gate** (network, read-only): the run and its jobs were read and classified
   `terminal-red` at exactly the wave-25 final head. An unfinished run would have been neither
   red nor green and no mutation would have been lawful.
2. **Run record** — `make ci-runs-all BRANCH=hillclimb/w25-integrated-vernier CONTAINED_IN=hillclimb/w25-integrated-vernier HEAD_SHA=b4f11d827b61c192adc3b5fddb030d969a6268ed`
   then `make ci-runs-status`; committed alone as `evidence: record final wave-25 hosted runs`.
3. **Red ledger** — `make ci-red-history-observe`, `make ci-red-history`,
   `make check-ci-red-history STRICT=1` (passed: 332 red runs kept, observation of
   2026-12-08T12:54:27Z read 438 runs, 397 on history); committed alone as
   `evidence: ledger final wave-25 red runs`, before archive commits moved outside the ledger
   horizon.
4. **Wave-25 archive** — `make evidence-archive-close WAVE=25 REPORTS=/home/ubuntu/repos/hillclimb-notes/w25-reports ABOUT_BRANCH=hillclimb/w25-integrated-vernier ABOUT_COMMIT=b4f11d827b61c192adc3b5fddb030d969a6268ed`.
   Both wave-25 reports are now archived byte-for-byte (content-addressed by SHA-256) and every
   run the reports name is observed; committed as `evidence: archive wave-25 reports and run
   observations`. **The wave remains open**, honestly: no report of wave 25 can name run
   48050750295 (it was created after both reports were written), and the archive files a run
   observation only under a report that names it, so no finished run on the commit the wave is
   about is observed. This is open debt, not concealed breakage — the same structural finding
   the wave-25 verifier recorded as B1/B2. It is neither erased nor reinterpreted here.
5. **Validation-log artifact** — `python3 scripts/wave25run_48050750295_harvest.py
   validation-artifact-outcome`: the artifact `validation-log-b4f11d827b61c192adc3b5fddb030d969a6268ed`
   was acceptable under rule 15 and is archived exactly as GitHub served it as
   `docs/archive/objects/4b5c3992ba1b066c3ba56e7c28305fdc94b338a1562f7651c9e2c14942adf30f.zip`
   (whose SHA-256 is its filename digest). Unlike the wave-24 final run — whose cancelled
   validate job forced a rule-15 refusal — this validate job failed but its canonical v2 log is
   complete (`rc=2`, 27 lines). The failure is red evidence, not validation. The outcome is
   machine-pinned in `validation-artifact-outcome.json` and held to the offline fixed point
   `python3 scripts/wave25run_48050750295_harvest.py --check` and
   `tests/test_wave25run_48050750295_harvest.py`.
6. **Offline checks** — `scripts/check_ci_workflow.py`, `scripts/ci_red_history.py --check`,
   `scripts/evidence_archive.py --check` all pass; they read committed evidence and are not
   validation-green evidence. `make check-frozen`, `make privacy-gate` and `make secret-scan`
   pass. `make check-ci-red-history STRICT=1` passed at the ledger commit, before the archive
   commits; at the lane head it refuses with the standard horizon disclosure — the archive
   commits after the observation's commit are more than a record of runs, so the ledger cannot
   be said to reach HEAD. That is the documented shape of every integration tail (the wave-25
   verifier accepted the same shape with one ledger-only tail commit): the integration retakes
   `make ci-red-history-observe` and commits the ledger before the push meant to be the last.
   It is not a green claim and not concealed.

Durable step logs are outside tracked evidence under `.git/w26-logs/` of the worker checkout.
