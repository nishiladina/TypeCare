# TypeGen replication: paired 100-target subset

`typegen-100-run-001` completed with audit findings in 521.76 seconds (about 8.7 minutes), excluding private-source copying. It includes exactly the same 100 target identities and reference labels as the Tiger subset: 62 parameter types and 38 return types across 92 ManyTypes4Py projects. No targets were substituted or dropped.

| Model | Exact T1 | Exact T3 | Exact T5 | Base T1 | Base T3 | Base T5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| TypeGen | 60.0% | 66.0% | 67.0% | 72.0% | 79.0% | 81.0% |
| + TypeCare | 63.0% | 71.0% | 73.0% | 75.0% | 82.0% | 84.0% |
| Relative improvement (%) | 5.0% | 7.6% | 9.0% | 4.2% | 3.8% | 3.7% |

The table uses the unchanged original TypeGen `return_top_k()` and `return_base_top_k()` methods and original relative-percent rounding. It is a subset result, not an exact match to the full-paper aggregate table. We reused supplied baseline predictions and similarity models, then regenerated preprocessing diagnostics and TypeCare refinement on private source copies. No inference-model training or generation was rerun.

## Input and implementation details

Two selected targets have zero supplied TypeGen candidates: `SUNET/cnaas-nms`, `insert_job_id`, and `barufa/TriviaSolver`, `Method.solve`. Both remain in the denominator and count as misses before and after TypeCare. The setup invokes the original removed-annotation annotator/checker for these targets without inserting predictions. The original analysis then keeps their empty before/after solution lists. The other 98 targets have supplied candidates.

The authors' TypeGen annotator intentionally returns `None` for five candidate strings, in five records, so no modified diagnostics file is produced for those candidates. The harness confirmed each skip by invoking the original annotator; otherwise missing diagnostics remain an error. These skips are recorded in `annotation_skips.json`. Original candidate vectors and ranking behavior, including candidate lists longer than ten, were preserved.

The original `TypeGenAnalysis.get_result_path` looks under a directory named `data/Tiger`. A relative alias inside this run's private workspace points `data/Tiger` to fresh `data/TypeGen` diagnostics. It does not read the Tiger experiment's diagnostics or alter the authors' source files.

## Audit limitation

One independent finding affects one target: `kelsos/test-environment-scripts`, `Api.payment`, parameter `request`. Generated candidate 10 was recorded as `OpenChannelRequest`, while the saved prediction string was `ManageChannelRequest`. The inherited candidate-recording issue is not repaired. The original evaluator's outputs above retain the original strings and correctness bookkeeping, as requested. This finding alone does not establish its effect on aggregate accuracy.

## Same-target reference comparison

All 100 records and their normalized reference labels matched the authors' supplied `output/typegen_result.pkl` after removing its stored `repos/<owner>/<repo>/` prefix. The six baseline metrics matched exactly. After TypeCare, the supplied same-target table is Exact 62.0/70.0/72.0 and Base 76.0/82.0/83.0; the fresh table above is Exact 63.0/71.0/73.0 and Base 75.0/82.0/84.0. Differences are at most one percentage point, but are not all zero. Their causes have not been established, and this does not establish an exact match to the published full-paper table or statistical significance.

Use `supplied_comparison_normalized.json` for this valid comparison. The earlier `supplied_comparison.json` is a preserved naming-only diagnostic from before old artifact prefixes were normalized; it found no exact unnormalized string matches and did not compute comparison metrics. The supplied artifact SHA-256 is `0a9a69465bb99c72625b5afab370720274fae2ac7a993010bc3ca8b70e4f2c16`.

## Artifacts and reproducibility

Outputs are under `output/replication/typegen-100-run-001/TypeGen/`, including `metrics.csv`, `author_evaluation.json`, `result.pkl`, `target_results.json`, `scoring_audit.json`, `annotation_skips.json`, `selected_inputs.json`, `run_info.json` and `run.log`. An exact source snapshot matching this run's code hashes is saved under `code_snapshot/`. Private working sources/diagnostics are under `/typecare-data/runs/typegen-100-run-001/TypeGen/workspace` in Docker volume `typecare-replication-data`.

The first five-target setup run stopped because the harness initially treated an intentionally skipped invalid candidate as a missing-file error. A second isolated five-target setup test completed after validation was corrected; the failed setup artifacts were preserved. This did not change the frozen 100-target selection. The full run retained all 100 records.

The completed run's source snapshot predates later TypeT5-specific path-routing support in the shared wrapper. The authors' algorithm/evaluator source files were not modified. The same original methods are used by the current wrapper, with TypeGen's private diagnostics alias maintained.

To repeat after preparing the shared sample and verified inputs, use a new run ID:

```powershell
docker exec -w /home/TypeCare typecare-storage python -B replication/run_models.py --model TypeGen --run-id typegen-yourname-001 --workers 1
```

Keep the supplied prediction file, reference labels, model weights and prepared benchmark sources unchanged. This small report and the scripts/manifests can be committed; large artifacts remain ignored and must be shared separately if needed. No commit or push was performed by running this experiment.
