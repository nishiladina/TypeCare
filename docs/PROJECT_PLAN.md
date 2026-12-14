# TypeCare project plan

Updated November 30, 2026, from Nicholas's description following the TA meeting.

The project has three experimental parts: replicate TypeCare's effectiveness experiment on subsets of the original datasets, evaluate a new inference model with TypeCare on original data, and evaluate the original inference models with TypeCare on CrossDomainTypes4Py. Every part will produce the same six accuracy measures as the supplied main-table reference, with rows before and after TypeCare.

## 1. Replication on original dataset subsets

Use the authors' experiment method and evaluation rules on fixed subsets, rather than attempting the complete original datasets. Keep the original model/data pairings: TypeT5 on BetterTypes4Py, and Tiger and TypeGen on ManyTypes4Py.

Use the supplied baseline candidates and pretrained similarity models where appropriate, explicitly recording their provenance. Regenerate static-analysis diagnostics and TypeCare's refined predictions for the selected targets. Evaluating the authors' saved final outputs is an environment/evaluator check, not completion of this fresh replication.

Save target IDs, selection policy, sample seed where used, model/data/code versions, commands, exclusions and outputs. Keep each target's surrounding project code. A smaller set of prediction targets does not require stripping away the project context used by TypeCare.

The result is a subset replication. Compare the before/after effect on that subset. Where available, compare against author-provided outcomes restricted to the same targets to separate sampling differences from execution differences. Full-paper aggregate accuracy is context, not an exact acceptance target for a different subset.

## 2. New-model extension on original datasets

The new model is **Type4Py**, confirmed by Nicholas on November 30. Blair and AJ own this integration. Compare Type4Py alone against Type4Py plus TypeCare on identical original-dataset targets, using the same six accuracy metrics.

The team replaced the originally proposed PYInfer with Type4Py. The repository's `origin/type4py-extension` branch contains Type4Py code and saved results on the 2,687 ManyTypes4Py targets defined by the supplied Tiger manifest, comprising 1,847 parameter targets and 840 return targets. This is the complete target list used by that experiment, not all annotations in the full ManyTypes4Py dataset. No BetterTypes4Py new-model run was found. Final dataset coverage and the scoring issues in the audit still need resolution before declaring the workstream complete.

## 3. CrossDomainTypes4Py extension with original models

Nicholas and Nishil own the new-dataset integration. Use a manageable, explicitly selected subset of CrossDomainTypes4Py, covering web and scientific domains under a recorded selection policy. The intended original models are TypeT5, Tiger and TypeGen.

Prepare pinned source repositories, check overlap with known original data, select annotated targets, preserve reference answers separately, and hide the target annotation consistently with the original experiment. Generate fresh original-model candidates for these new targets, adapt them to TypeCare's input format, run fresh static analysis and refinement, then evaluate before and after on the same targets.

The existing downloader supplies source repositories and exact commits. It does not yet supply evaluation targets, overlap filtering, model predictions, TypeCare integration or measured extension results.

## Shared output table

For each model and experimental dataset/subset, report:

| Row | Exact T1 | Exact T3 | Exact T5 | Base T1 | Base T3 | Base T5 |
| --- | --- | --- | --- | --- | --- | --- |
| Model alone | Accuracy | Accuracy | Accuracy | Accuracy | Accuracy | Accuracy |
| Model + TypeCare | Accuracy | Accuracy | Accuracy | Accuracy | Accuracy | Accuracy |
| Difference | Relative gain | Relative gain | Relative gain | Relative gain | Relative gain | Relative gain |

T1/T3/T5 mean Top-1/Top-3/Top-5 accuracy. Use the paper's normalization and Exact Match/Base Match definitions. The reference image's Difference rows show relative percentage improvement, not percentage-point change: `(after - before) / before * 100`. Preserve and document the original evaluator's rounding behavior. If the baseline is zero, show an undefined relative gain rather than dividing by zero. Percentage-point changes can be reported separately and labeled explicitly.

Use the same targets and candidate/scoring conventions within each before/after comparison. Record target counts and failures. Do not compare different target populations as though they isolate TypeCare's effect. Do not equate a five-percentage-point tolerance with a statistical significance test. No additional hypothesis test is an adopted requirement of this plan.

## Sampling and execution approach

Start with a few targets to verify each pipeline, then choose the final manageable sample sizes after measuring runtime and resource use. Sample sizes remain to be decided; none are claimed as already approved or run. Select before inspecting accuracy. Include several repositories and record parameter/return and type-category coverage. Prefer a fixed random or stratified policy over simply taking the first alphabetically listed repositories.

Use limited workers, save resumable intermediate outputs, and keep fresh outputs separate from supplied results. For the CrossDomain extension, first prove that each original model can generate candidates on a few new targets; this is a larger integration task than reranking existing candidates.

## Replication branch and integration rules

The replication branch is named `replication` and starts from `main` at commit `22199f804566cacd346e7289334bd7f211a3e1e4`. The shorter branch name does not change the agreed use of original-dataset subsets.

Put replication-specific helpers and instructions under `replication/`. Minimize changes to shared TypeCare files. Review the Type4Py branch before changing shared runners, configuration or scoring; reuse reviewed changes where appropriate rather than developing competing implementations. Coordinate any shared evaluation fixes and test the integrated pipeline after merging.

Preserve supplied inputs and original outputs. New runs must use dedicated paths such as `data/replication/<run-id>/<model>/` and `output/replication/<run-id>/<model>/`. A runner must refuse an existing run directory by default. Explicit resume must verify that targets, model, code and settings match the saved run metadata. Git branches do not isolate ignored datasets or output files. `replication/run_subset.py` now implements these protections for the frozen Tiger selections (20 and 100 targets), including private project copies, one-worker execution and an independent scoring audit. The 100-target profile uses persistent Linux storage for benchmark sources/workspaces and exports outputs to the checkout. Nicholas chose to retain the authors' original code and evaluator, with audit discrepancies disclosed; use explicit `--evaluation author` for this approach. Its 100-target run has now completed with all selected targets processed; see `replication/manifests/tiger-100-001/results.md` for the metrics and unresolved audit findings. Other model runners still need equivalent validation.

## Completion evidence

Each workstream needs a runnable command sequence, declared dependencies and paths, fixed target manifest, baseline candidates, fresh TypeCare results, verified six-metric table, and an explanation of exclusions and limitations. Saved result files demonstrate an execution artifact, but their metrics still need consistency checks. The Type4Py substitution is confirmed; reconcile the issues in `PROJECT_AUDIT_2026-11-30.md` before treating the new-model results as final.

The original-model subset runs have now completed: Tiger and TypeGen on the identical 100 ManyTypes4Py type targets, and TypeT5 on 100 BetterTypes4Py functions containing 217 labeled types. Their original-evaluator tables, audits, settings and repeat-run instructions are recorded in `replication/RESULTS.md` and model-specific reports. Nicholas approved the whole-function TypeT5 unit, one archived-file path mapping and three non-source link omissions; private folder aliases meet the original readers' expected paths without editing their source. TypeGen's two zero-candidate cases remain included as misses. Thirteen focused wrapper tests and post-run artifact/source checks passed.

Completion here means the subset experiments ran, not exact reproduction of published percentages. Same-target comparison with supplied outputs matches all 100 TypeGen targets (baseline identical, after metrics differ by at most 1 percentage point) and 99 TypeT5 functions/215 types (after metrics differ by up to 3.7 points). The supplied TypeT5 output lacks the mapped function, and some baseline Top-3/5 values also differ. These differences and inherited audit findings remain documented and unresolved. They have not been attributed solely to sampling, declared statistically significant or silently repaired. The new-model and new-dataset extensions remain separate workstreams; their completion is not implied by these runs.

Final project deadline in the course handout: December 15, 2026, 11:55 p.m. EST.
