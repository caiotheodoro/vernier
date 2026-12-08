# Heavyweight validation environment contract

<!-- Rendered by scripts/heavyweight_environment_contract.py from docs/HEAVYWEIGHT-ENVIRONMENT-CONTRACT.json. Do not edit: tests/test_heavyweight_environment_contract.py fails if this file is not that rendering. -->

**This page separates environment provisioning defects from scientific/content failures. It does not retake validation, install dependencies, excuse the negative rehearsal, or claim a close.**

## The contract

Full validation's dependency contract is the CI install command `pip install -e ".[dev,data,stats,probes,judges,cloud]" -c constraints.txt`. The workflow carries that command: `true`.

| module | import name | contract group | declaring extra | heavyweight | constraint pin | required for |
|---|---|---|---|---:|---|---|
| `numpy` | `numpy` | `dinov2-replay-and-typecheck` | `probes` | false | `2.4.3` | the DINOv2 replay/re-extraction environment report; the probe replay arithmetic |
| `pillow` | `PIL` | `dinov2-replay-and-typecheck` | `probes` | false | `12.3.0` | frame decoding and preprocessing behind DINOv2 feature extraction |
| `scikit-learn` | `sklearn` | `dinov2-replay-and-typecheck` | `probes` | false | `1.8.0` | the committed linear probe behind the DINOv2 prediction replay |
| `torch` | `torch` | `dinov2-replay-and-typecheck` | `probes` | true | `2.14.0` | DINOv2 feature extraction; the DINOv2 prediction replay's environment report; strict typechecking of scripts that import torch |
| `transformers` | `transformers` | `dinov2-replay-and-typecheck` | `probes` | true | `5.16.1` | loading the DINOv2 backbone; the DINOv2 prediction replay's environment report; strict typechecking of scripts that import transformers |
| `aiohttp` | `aiohttp` | `strict-typecheck-cloud` | `cloud` | false | `3.14.3` | strict typechecking of cloud/modal_qwen3vl.py; the cloud smoke-test client's HTTP session |
| `modal` | `modal` | `strict-typecheck-cloud` | `cloud` | false | `1.5.5` | strict typechecking of cloud/modal_qwen3vl.py; deploying the OpenAI-compatible Qwen3-VL server |

Full validation requires the project environment CI installs, including the probes and cloud extras; a missing declared module is an environment-provisioning defect before it is any scientific or content result.

The machine-readable probe is `python3 scripts/heavyweight_environment_contract.py --probe`. It writes nothing. A nonzero probe means the current Python cannot produce full-validation evidence until provisioned; it is not itself a negative validation result.

## Strict-typecheck environment boundary

The exact Makefile command is `python3 -m mypy src/vernier tests scripts cloud`. Because its surfaces are `src/vernier`, `tests`, `scripts`, `cloud`, the cloud modules `aiohttp`, `modal` are part of strict typecheck's executable environment even though they are lightweight deployment/client modules. The heavyweight modules are `torch`, `transformers`.

If this command cannot resolve aiohttp, modal, torch or another contract module, the execution is an environment-provisioning defect: it establishes neither strict-type cleanliness nor a strict-type regression.

## Preserved wave-22 negative evidence read through the contract

| file | sha256 | bytes | origin |
|---|---|---:|---|
| `docs/observations/waiver-rehearsal/postdelete-failed-6af3dc85abfb-20261207T023654Z.json` | `54c773d3b78ab07c8899e368216ef6d3b6a38ac57e0889675cb49c1ce8c44be9` | 10033 | the exact completed wave-22 post-delete rehearsal record that did not hold |
| `docs/observations/waiver-rehearsal/postdelete-failed-6af3dc85abfb-20261207T023654Z.md` | `4bbb8d58564ef47be73a308e550acf14a0ed25b9dbf5c04f614a052c789ebc4b` | 11361 | the exact rendered companion of that negative rehearsal record |
| `docs/observations/waiver-rehearsal/postdelete-failed-6af3dc85abfb-20261207T023654Z.validate.log` | `177664aeb79be62796b3ae10751a567fddd87065bae43d76615313cc9657f13a` | 45602 | the exact detailed validation log preserved with that negative rehearsal |

The rehearsal ran at `2026-12-07T01:15:35Z` on commit `6af3dc85abfbafb5399564a43f117cf9eebb8489` with Python `3.11.18`. `validate_ran` is `true` and `all_ok` is `false`: it remains completed negative evidence. The record's validation-log digest is `177664aeb79be62796b3ae10751a567fddd87065bae43d76615313cc9657f13a`; the preserved bytes hash to `177664aeb79be62796b3ae10751a567fddd87065bae43d76615313cc9657f13a`.

### Validation rows

| row | classification | basis |
|---|---|---|
| `check-hf-publish` | expected post-delete snapshot casualty | D211 expects the snapshot-bearing gates to fail after the removal appends a decision entry |
| `check-release-metadata` | expected post-delete snapshot casualty | D211 expects the snapshot-bearing gates to fail after the removal appends a decision entry |
| `test` | aggregate target; read its file rows | the target mixes expected snapshot casualties with file rows classified separately below |
| `typecheck` | environment provisioning defect | every observed mypy error is a missing declared contract-module import or its source-line cascade |
| `tests/test_check_release_metadata.py` | expected post-delete snapshot casualty | the rehearsal record expected this snapshot test file under D211 |
| `tests/test_dinov2_reextraction.py` | environment provisioning defect | the test failed while importing a declared DINOv2 dependency, before any feature, prediction or tolerance comparison ran |
| `tests/test_hf_publish.py` | expected post-delete snapshot casualty | the rehearsal record expected this snapshot test file under D211 |
| `tests/test_snapshot_freshness.py` | expected post-delete snapshot casualty | the rehearsal record expected this snapshot test file under D211 |
| `tests/test_w20_integration_audit.py` | content/procedural defect independent of the Python environment | the failure is a generated wave-20 audit byte-currentness mismatch inside the post-removal tree, not a missing dependency |

### Independent pre-validation failures

- `apply-removal after the deletion`: content/procedural defect independent of the Python environment — the step compares the removal's file shape or cascade shape before validation and does not import the heavyweight stack.
- `post-delete cascade`: content/procedural defect independent of the Python environment — the step compares the removal's file shape or cascade shape before validation and does not import the heavyweight stack.

### What the dependency rows do and do not say

`tests/test_dinov2_reextraction.py` is classified as `environment provisioning defect` because its failure block imports missing module(s) `torch`. No DINOv2 feature/prediction agreement or disagreement is measured by a run that stops at the missing import.

`typecheck` is classified as `environment provisioning defect`: every observed mypy error is a missing declared contract-module import or its source-line cascade. Source lines needed for that classification are read at the rehearsed commit `6af3dc85abfbafb5399564a43f117cf9eebb8489`, not reinterpreted from a later work tree.

## Boundary

- the torch/transformers absence explains only the rows whose observed error is that absence or its direct typecheck cascade.
- the same negative rehearsal independently carries post-removal file/cascade shape failures and the wave-20 audit failure; those are not environmental and are not excused.
- provisioning the dependencies would make the rows executable evidence; it would not by itself make the rehearsal hold.
- a future heavyweight validation started without this contract is a provisioning refusal, not a completed negative rehearsal.
- the exact strict-typecheck target includes cloud/, so lightweight cloud-only aiohttp/modal are part of its executable environment even though they are not heavyweight scientific-replay dependencies.
- a strict-typecheck run stopped by missing aiohttp, modal, torch or another contract module is evidence neither of type cleanliness nor of a type regression; scoped mypy over other files remains scoped evidence only.
