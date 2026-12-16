# TypeT5 replication: 100 functions, 217 labeled types

`typet5-100-run-001` completed with audit findings in 1,875.82 seconds (about 31.3 minutes), excluding private-source copying. All 100 frozen function records were included. They contain 217 labeled type slots: 136 parameter types and 81 return types, across 27 BetterTypes4Py test projects. No selected function was dropped or replaced.

## Main-table metrics

| Model | Exact T1 | Exact T3 | Exact T5 | Base T1 | Base T3 | Base T5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| TypeT5 | 68.2% | 70.0% | 73.7% | 76.0% | 79.7% | 82.9% |
| + TypeCare | 71.9% | 75.6% | 77.0% | 78.3% | 82.9% | 84.8% |
| Relative improvement (%) | 5.4% | 8.0% | 4.5% | 3.0% | 4.0% | 2.3% |

These are per-type accuracies over **217 labeled types**, not whole-function signature accuracies over 100 functions. The wrapper calls the original `return_arg_ret_top_k()` method and extracts `Exact/Total` and `Base/Total` fields at Top-1/3/5, exactly as the authors' main-table printer does. The improvement row uses the original relative-percent formula and rounding, not percentage-point differences.

## Method and approved preparation adjustments

Nicholas explicitly chose 100 whole functions to preserve TypeT5's joint candidate grouping. Selection was without replacement from all 7,547 supplied function records, seed 520, without using correctness or source availability. Supplied predictions, full candidate vectors, reference labels and unlabeled slots were retained. Original similarity models were reused; preprocessing and TypeCare refinement were run fresh, with one worker and private source copies. No model training or baseline inference generation was rerun.

The verified archive was `BetterTypes4Py.verified.tar.zst`, pinned to Hugging Face dataset revision `668e5bd16897b0211305872b3802488a7a64291a`, SHA-256 `aacafb23f350618de547050547e387ee5c301ee3a71a2be2347ea766731c6412`. Extraction prepared 5,928 files from the selected test projects. Nicholas approved these exact adjustments before the successful extraction:

- Map the selected method `DataExtractorPlugin.get_method_signature_hook` from the outdated prediction path `linw1995__data_extractor/data_extractor/contrib/mypy.py` to the same method in `data_extractor/contrib/mypy/__init__.py`. The archived method's signature matches the reference labels. Its source hash is pinned as `8c53df123b42b5463e78b82ffb8ed9b66143bf8aceda0bd629e34ea2581e8052`. The original input path remains in the manifest and per-record lineage; only private execution inputs use the resolved path.
- Omit three non-source symlinks: `ocf__slackbridge/.activate.sh`, `albertyw__albertyw.com/logs/nginx`, and `webrecorder__browsertrix/frontend/.vscode`. Exact link targets and reasons are recorded in the successful preparation receipt.

The initial strict extraction preflight was preserved under `source-preparation-linux`. Successful extraction/verification receipts are under `output/replication/typet5-100-001/source-preparation-linux-002/`.

The researchers' source code was not changed. Seven private diagnostic-folder aliases accommodate their reader's different class-method folder spelling in the `src/` fallback. `diagnostic_aliases.json` records them. The first five-function setup run detected silent omission of two functions due to this naming mismatch and stopped before publishing metrics. A second five-function test, with aliases in place, loaded all five functions and scored all 20 labeled types before the full run was launched. Failed setup artifacts were preserved.

## Audit findings and scope

The independent audit recorded five findings affecting three functions. Four findings concern stored whole-signature correctness flags disagreeing with actual saved prediction vectors; one additional finding concerns a generated-versus-saved candidate type string. The inherited candidate-recording issue was not fixed, and all affected records remain included in the original-evaluator table.

The audit checks normalized whole-record correctness for all functions, including the authors' removal of unlabeled slots. The generated-type string crosscheck is limited to single-slot records; a generated slot alone cannot be compared with an entire multi-slot signature. A passed subcheck would not establish that no other implementation issues exist. The run is labeled `completed_with_audit_findings`.

## Comparison with supplied outputs on the same records

The authors' supplied `output/typet5_result.pkl` could be matched to 99 of the 100 functions after stripping its old absolute dataset prefix and resolving the documented `src/` spelling. Those 99 functions contain 215 labeled types. Their normalized reference labels matched. The supplied artifact does not contain the mapped `DataExtractorPlugin.get_method_signature_hook` record, so it was not substituted or included in the reference comparison.

The following comparison is **only on that common 99-function/215-type intersection**, not the full fresh-run table above:

| After TypeCare | Exact T1 | Exact T3 | Exact T5 | Base T1 | Base T3 | Base T5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Supplied outputs, same intersection | 75.8% | 77.7% | 78.1% | 81.9% | 84.7% | 85.6% |
| Fresh run, same intersection | 72.1% | 75.8% | 77.2% | 78.6% | 83.3% | 85.1% |
| Fresh minus supplied (percentage points) | -3.7 | -1.9 | -0.9 | -3.3 | -1.4 | -0.5 |

Before TypeCare, Exact/Base Top-1 matched the supplied intersection; Top-3/5 differ by 0.4 to 1.0 percentage points. Thus this is not an exact same-record reproduction of the supplied outputs, and the differences cannot be attributed solely to sampling. The precise causes have not been established; no code repair, tolerance-based success claim or statistical-significance claim is made. Reference artifacts also do not establish which exact code/environment produced the published paper numbers.

The complete comparison, coverage, source artifact hash and raw original-evaluator returns are in `supplied_comparison.json`. The supplied artifact SHA-256 is `8bdf2fec97318dd7f041d56ee4edb8de22fc058150e658bab4b3498e4864c4bb`.

## Outputs and checks

`output/replication/typet5-100-run-001/TypeT5/` contains the metrics CSV, raw evaluator returns, result pickle, all 100 per-record prediction/reference results, selected execution inputs, scoring audit, zero intentional annotation skips, seven diagnostic aliases, source/settings metadata, execution log, supplied-output comparison and exact run-time source snapshot under `code_snapshot/`. The original manifest and input prediction file remain unchanged.

Post-run checks verified all 100 target source hashes, required diagnostics, all 100 saved function records, the 217-type denominator, source snapshot hashes, current run-code hashes and exact equality of CSV entries with the original evaluator's raw returns. The TypeGen/Tiger results were preserved. Thirteen focused runner regression tests passed in Linux.

Use `replication/OTHER_MODELS.md` to recreate the preparation and execute a separate run with a new run ID. Large artifacts remain ignored by Git; this small report and the scripts/manifests can be shared after committing/pushing. No commit or push was performed by this experiment.
