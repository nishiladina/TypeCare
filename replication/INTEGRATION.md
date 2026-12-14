# Replication and Type4Py integration validation

Checked December 14, 2026 against main at `36e4ee7` (merged Type4Py PR #1). This document covers original-model replication compatibility, not scientific validation of the Type4Py extension's results.

## Shared-code changes

The recorded subset experiments ran before the Type4Py merge, using the original researchers' implementation. Their frozen outputs, checksums, manifests, reference labels, accuracy tables and audit findings remain unchanged.

The integrated checkout retains main's Type4Py additions to analysis/preprocessing/configuration and its portable checkout-relative root. The original Tiger, TypeGen and TypeT5 analysis class definitions are unchanged. Preprocessing adds an optional limit and a completed-output skip; our wrappers use isolated workspaces and validate that every selected target has the required diagnostics.

Main also added zero-baseline guards in `ProblemList.return_base_top_k()` and `print_base_top_k()`. The original Exact printing method already had a similar guard. The recorded-table verifier accepts the two additional guards only if removing exactly those additions reconstructs the snapshot's original LF-normalized evaluator SHA-256. The real TypeT5 normalizer must still match its recorded source hash exactly. Unrelated source edits are rejected, and all recorded table values must still match. This preserves historical provenance rather than replacing original snapshot hashes with new ones.

## Completed validation

- Trial merge of replication and main: no Git conflicts.
- `python -m unittest discover -s replication -p 'test_*.py'`: 19 tests pass in the Linux Docker environment; Windows passes with one Linux-only symlink test skipped.
- Offline, read-only Docker execution of `python -B replication/recorded_results.py verify`: exact before/after table and relative-gain matches for Tiger (100 types), TypeGen (100 types) and TypeT5 (217 types in 100 functions). No simplified normalizer is used.
- Read-only full-input dry checks passed against the combined checkout and existing prepared Linux volume: all 100 Tiger targets, all 100 TypeGen targets (including two empty candidate lists), and all 100 TypeT5 functions/217 labeled types. Prediction/model/source hashes and pinned dependency versions validated.
- Combined imports of all four analysis and preprocessing classes passed with the real dependencies: Tiger, TypeGen, TypeT5 and Type4Py.
- `zstd` is available in the replication image; the ManyTypes4Py acquisition recipe now invokes the downloader inside Docker rather than requiring host Python/zstd.

Use the exact-table command in `README.md` to repeat the portable verification. Use the three dry-check commands in `DOCKER_STORAGE.md` and `OTHER_MODELS.md` after preparing the datasets to validate computational-rerun inputs. Those dry checks do not run static analysis or refinement.

## Scope and final submission

The compatibility check did not rerun the full experiments, train models, generate new baseline predictions, or overwrite any experiment output. A fresh computational rerun can differ from the saved results. The original candidate-recording issue and previously observed supplied-output differences remain disclosed in `RESULTS.md`.

For the replication contribution, the repository contains methods, frozen samples, all six measured before/after metrics, data acquisition instructions, dependency/setup commands, fresh-run recipes, portable recorded outputs and exact-table verification. Large benchmark files are intentionally obtained separately rather than committed. Include any additional plot/table generation steps if the final report introduces new derived artifacts.

This does not complete the team's final submission by itself. The report and slides must describe the subset scope, compare with the published paper, disclose threats/findings, and credit contributions. Extension numbers and their reproducibility instructions must be validated separately. Historical planning/audit documents describe their stated dates and should not be mistaken for current branch status. Before PR #2 is merged, use branch `replication`; after merging, the same replication entry points are available on main.
