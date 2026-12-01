# Tiger replication: 100-target subset

Run `tiger-100-run-001` finished with status `completed_with_audit_findings`. All 100 selected targets have saved results and all required preprocessing diagnostics were verified. No selected target was dropped or replaced. Processing and evaluation took 1,326.75 seconds (about 22.1 minutes), excluding private-source preparation.

## Original-evaluator results

| Model | Exact T1 | Exact T3 | Exact T5 | Base T1 | Base T3 | Base T5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Tiger | 68.0% | 74.0% | 77.0% | 80.0% | 86.0% | 89.0% |
| + TypeCare | 75.0% | 79.0% | 82.0% | 84.0% | 91.0% | 93.0% |
| Relative improvement (%) | 10.3% | 6.8% | 6.5% | 5.0% | 5.8% | 4.5% |

The improvement row uses the original evaluator's relative-percent formula and rounding. For example, Exact Top-1 improves by 7 percentage points, which is a 10.3% relative improvement. Each target contributes one percentage point of accuracy to this 100-target sample.

## Method and scope

- Frozen selection: `targets.csv`, seed 520, sampled from the complete supplied 2,687-target Tiger list without using correctness or file availability.
- Coverage: 100 targets across 92 ManyTypes4Py projects; 62 parameter types and 38 return types. The original 20 pilot targets are included.
- Inputs: authors' supplied Tiger candidate predictions and two pretrained similarity models, with hashes checked against the frozen reference inputs.
- Fresh work: static-analysis preprocessing and TypeCare reranking/augmentation on private source copies, using one worker.
- Evaluation: unchanged `return_top_k()` and `return_base_top_k()` methods, with the same Tiger fields used in the original main-table printer. No correctness flags or candidate strings were repaired.
- Environment: Python 3.11.13; LibCST 0.4.2; Pyright 1.1.414; scikit-learn 1.6.1; NumPy 1.26.4; Transformers 4.55.2; TypeT5 source revision `d8ff8638f4d00f03042db5780a8d4fa09a72916d`.

This is a fresh TypeCare subset run using supplied baseline predictions, not retraining or regenerating Tiger's predictions. It covers Tiger only, not the separate TypeGen/TypeT5 replication runs or either extension. The target population differs from the full-paper experiment, so these percentages do not establish an exact numerical match to the published aggregate table.

## Audit limitation

The independent audit recorded 13 findings affecting 7 distinct targets: 8 generated-versus-saved candidate-string discrepancies and 5 correctness-flag discrepancies. Multiple findings can concern the same target. These are recorded implementation inconsistencies, not missing targets or failed processing jobs. The inherited candidate-recording issue remains unresolved, as Nicholas chose to preserve the authors' implementation and evaluator. All affected targets remain in the reported table.

The run is deliberately labeled `completed_with_audit_findings`. Treat the table as the original implementation's reported metrics, with this limitation disclosed; do not claim the audit passed or that the issue was fixed. The findings alone do not quantify their effect on aggregate Top-K accuracy.

## Saved artifacts and verification

The Windows checkout contains `output/replication/tiger-100-run-001/Tiger/` with:

- `metrics.csv`: the table above.
- `author_evaluation.json`: raw original-evaluator returns, target count and audit limitation.
- `result.pkl`: saved analysis object.
- `target_results.json`: reference types and ranked before/after prediction strings for all 100 targets.
- `scoring_audit.json`: all 13 findings.
- `run_info.json`: completion status, settings, code/input/model hashes, dependency versions and elapsed time.
- `run.log`: execution log.

Private project copies and fresh diagnostics are in Docker volume `typecare-replication-data` at `/typecare-data/runs/tiger-100-run-001/Tiger/workspace`. Prepared benchmark projects remain at `/typecare-data/benchmarks/tiger-100-001/ManyTypes4Py/repos`.

Post-run checks verified all 100 target source hashes against the preparation receipt, required diagnostics for every target, unchanged code/model hashes, and exact agreement between `metrics.csv` and the saved original-evaluator returns. The original 20-target pilot and its outputs were preserved. No shared authors' algorithm or evaluator files were edited.

## Reproduce

Follow `replication/DOCKER_STORAGE.md` for the environment, reference-input and source-preparation steps. The executed experiment command, from PowerShell in the checkout, was:

```powershell
docker exec -w /home/TypeCare typecare-storage python -B replication/run_subset.py --selection tiger-100-001 --evaluation author --run-id tiger-100-run-001 --workers 1
```

That run ID now exists and must not be overwritten. For a separate reproduction use a new ID, such as `tiger-100-blair-001`, with the same selection, evaluation mode and worker count. Do not change the checkout while its experiment runs. The source data and large outputs are local/ignored; this small report and the scripts/manifests can be committed and shared through GitHub. No commit or push has been made as part of running the experiment.
