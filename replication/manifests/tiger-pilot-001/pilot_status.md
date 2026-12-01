# Tiger pilot execution status

The first 20-target pilot completed preprocessing and refinement, but failed the independent candidate audit. Nicholas subsequently chose to preserve the authors' code and evaluate its saved output using the authors' original evaluator. That table is now available as an implementation-replication result, with the unresolved audit findings disclosed. It is not a validated match to the paper's full-dataset results.

## Original-evaluator table

| Model | Exact T1 | Exact T3 | Exact T5 | Base T1 | Base T3 | Base T5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Tiger | 75.0% | 80.0% | 80.0% | 90.0% | 95.0% | 95.0% |
| + TypeCare | 80.0% | 80.0% | 85.0% | 90.0% | 95.0% | 100.0% |
| Relative improvement (%) | 6.7% | 0.0% | 6.2% | 0.0% | 0.0% | 5.3% |

This table covers all 20 frozen pilot targets. Improvement uses the original evaluator's relative-percent formula and rounding, not percentage points. Exact scores use its stored correctness flags; Base scores use its saved prediction strings. The findings below remain unresolved. With 20 targets, one target changes accuracy by five percentage points.

`replication/evaluate_saved.py` called the unchanged `analysis.return_top_k()` and `analysis.return_base_top_k()` methods and extracted the same tuple fields used for Tiger by `PrintTable.print_main_table`. No inference, preprocessing or refinement was rerun, and no candidate strings or correctness flags were repaired. It checked recorded code hashes, dependency versions and target identities. Original saved files, including the failed audit and run status, were preserved.

The export is under `output/replication/tiger-pilot-run-002/Tiger/author-evaluation/`: `metrics.csv`, `metrics.md`, and `evaluation_info.json` (raw evaluator returns and provenance). This report provides a small Git-shareable copy of the table; large local artifacts remain ignored. These files have not been committed or pushed.

## Runs and checks

- `tiger-smoke-001`: one-target container test completed and passed the audit. Its perfect accuracy is a setup check, not benchmark evidence.
- `tiger-pilot-run-001`: interrupted during private source copying, before preprocessing, because copying through Docker's Windows folder connection was slow. Its incomplete workspace is preserved; do not resume it.
- `tiger-pilot-run-002`: private sources prepared on Windows, then preprocessing and refinement executed in Docker with one worker on all 20 frozen targets. Processing and audit took 471.97 seconds (about 7.9 minutes), excluding host preparation. All 20 targets have saved prediction records. The audit found four discrepancies affecting two targets, and stopped before writing `metrics.csv`.
- The runner's five regression checks passed. They cover paired scoring, incorrect correctness flags, reused augmented candidate strings, omitted targets and refusal to overwrite an existing run.

## Evidence of the inherited bug

`run/rerank.py::check_var_change` constructs `preds` separately for each generated candidate in its first loop. Its later loop creates every candidate's `AnalysisResult` using the final value of `preds`, rather than that candidate's own types. Diagnostics and correctness bookkeeping can therefore refer to a different type from the saved prediction string.

| Target | Generated candidate 10 | Saved candidate 10 | Recorded exact correctness |
| --- | --- | --- | --- |
| `icgood/pymap`, `Subscriptions.__init__`, `base_dir` | `str` | `Optional[str]` | Correct, although the saved string does not exactly match reference `str` |
| `trezor/trezor-firmware`, `info`, `name` | `int` | `str` | Incorrect, although the saved string exactly matches reference `str` |

Each target produces two audit findings: the candidate-string mismatch and the inconsistent exact-correctness flag. These findings do not establish the size or direction of any change to final Top-K accuracy.

Local evidence is in `output/replication/tiger-pilot-run-002/Tiger/`: `scoring_audit.json`, `target_results.json`, `result.pkl`, `run_info.json` and `run.log`. Fresh diagnostics and candidate-generation files remain in that run's private workspace under `data/replication/`. Large artifacts remain ignored by Git; this small report and the frozen manifest can be shared with the team.

## Adopted approach and remaining work

No shared TypeCare algorithm or evaluator files have been changed. Nicholas chose to run the original implementation, preserve all 20 targets and disclose the audit discrepancy as a limitation. The separate original-evaluator export implements that decision without removing the audit safeguard from the experiment runner. Do not silently discard the two affected targets, overwrite this run or describe the discrepancy as resolved.

Next, compare against author-provided outcomes restricted to the same targets where available, determine the final subset size, and prepare separate original-model runs for TypeGen and TypeT5. This pilot alone does not complete all three-model replication work. The full-paper aggregate table describes a different target population and is not an exact numerical acceptance target for this pilot.
