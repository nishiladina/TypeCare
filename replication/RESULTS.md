# Original-model subset replication results

All three original-model subset runs have completed using supplied baseline predictions and trained similarity models, fresh static-analysis preprocessing and fresh TypeCare refinement. The researchers' algorithm/evaluator source files remain unchanged. Each run used one worker, isolated source copies and separate output folders.

## Fresh-run main table

| Model | Exact T1 | Exact T3 | Exact T5 | Base T1 | Base T3 | Base T5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Tiger | 68.0% | 74.0% | 77.0% | 80.0% | 86.0% | 89.0% |
| + TypeCare | 75.0% | 79.0% | 82.0% | 84.0% | 91.0% | 93.0% |
| Relative improvement (%) | 10.3% | 6.8% | 6.5% | 5.0% | 5.8% | 4.5% |
| TypeGen | 60.0% | 66.0% | 67.0% | 72.0% | 79.0% | 81.0% |
| + TypeCare | 63.0% | 71.0% | 73.0% | 75.0% | 82.0% | 84.0% |
| Relative improvement (%) | 5.0% | 7.6% | 9.0% | 4.2% | 3.8% | 3.7% |
| TypeT5 | 68.2% | 70.0% | 73.7% | 76.0% | 79.7% | 82.9% |
| + TypeCare | 71.9% | 75.6% | 77.0% | 78.3% | 82.9% | 84.8% |
| Relative improvement (%) | 5.4% | 8.0% | 4.5% | 3.0% | 4.0% | 2.3% |

Improvement rows use the original evaluators' relative-percent formula and rounding, not percentage-point differences. These are subset results, not the paper's full-data percentages.

## Populations and execution

| Run | Data and scored population | Processing time | Audit findings |
| --- | --- | ---: | --- |
| `tiger-100-run-001` | 100 ManyTypes4Py individual type targets, 92 projects | 22.1 min | 13 findings, 7 targets |
| `typegen-100-run-001` | Exactly the same 100 targets and labels as Tiger | 8.7 min | 1 finding, 1 target |
| `typet5-100-run-001` | 100 BetterTypes4Py functions, 27 projects, **217 labeled types** | 31.3 min | 5 findings, 3 functions |

Times exclude private-source copying. Tiger/TypeGen are paired on identical targets; TypeT5 uses its original different dataset and whole-function grouping. Do not treat these model rows as a controlled comparison across one shared dataset. TypeGen retains two zero-candidate targets as misses; none of its 100 selected targets was replaced. TypeT5 retains all 100 functions, including the approved mapped source path, and excludes unlabeled reference slots only as the original code does.

The adopted approach preserves the original implementation, including the inherited candidate-recording issue. All runs are labeled `completed_with_audit_findings`. Tables use the original evaluator methods, with findings disclosed, rather than repairing strings/flags or dropping affected cases. TypeT5's main table uses original per-type `Exact/Total` and `Base/Total` fields, not whole-function signature accuracy. Its audit of normalized whole-signature flags is a separate diagnostic.

## Reference comparison and limits

- TypeGen: all 100 records matched the supplied result artifact, baseline metrics matched exactly, and after-TypeCare differences were at most one percentage point across the six metrics. Differences remain; an exact match is not claimed.
- TypeT5: 99 functions/215 labeled types matched the supplied artifact. The artifact lacks the one function whose source path required the approved mapping. On that common intersection, after-TypeCare differences range from -3.7 to -0.5 percentage points, and some baseline Top-3/5 metrics differ by up to 1.0 point. The full fresh-run table above remains over all 100 functions/217 types.
- Tiger: its completed fresh table and audit are recorded in its report. A same-target supplied-output comparison was not part of this TypeGen/TypeT5 comparison step.

The causes of same-record differences have not been established. They cannot be explained solely by smaller sample size. The supplied outputs do not themselves establish the exact environment/code that produced the published paper table. No formal significance test or arbitrary tolerance has been used to declare the runs matching. Completion means the subset experiments ran and their artifacts were checked; it does not mean exact numerical reproduction of the paper is established.

## Reports, code and outputs

- `manifests/tiger-100-001/results.md`: Tiger methods, table, audit and run evidence.
- `manifests/typegen-100-001/results.md`: TypeGen table, zero candidates, intentional annotation skips, private folder alias and reference comparison.
- `manifests/typet5-100-001/results.md`: TypeT5 table, 217-type denominator, approved data adjustments, private folder aliases, audit scope and reference comparison.
- `DOCKER_STORAGE.md`: persistent Linux setup and Tiger reproduction.
- `OTHER_MODELS.md`: reproducible TypeGen/TypeT5 input preparation, dry checks and run commands.

Each model's detailed artifacts are local under `output/replication/<run-id>/<model>/`. Prepared sources and private diagnostics remain in Docker volume `typecare-replication-data`; result tables, metadata and logs are in the Windows checkout. Exact run-time source snapshots are included for TypeGen and TypeT5. Original Tiger/pilot artifacts and author-supplied reference files were preserved.

All runs use new IDs and refuse overwrite. Frozen manifests and small reports/scripts can be committed and pushed for team access; datasets and large outputs remain ignored and need separate sharing. Nothing was committed or pushed by these runs. The new-model and CrossDomainTypes4Py extensions remain separate project workstreams.
