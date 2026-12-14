# TypeGen and TypeT5 subset replication

Use the frozen manifests already in `replication/manifests/`. Obtain the shared replication branch (or main after PR #2 is merged) before using these instructions on another machine. Follow `DOCKER_STORAGE.md` first to create the `typecare-replication` image, checkout mount, persistent volume and `typecare-storage` container. These instructions reuse those dependencies and the prepared Tiger 100-target benchmark. Run commands from PowerShell in the checkout.

The recorded experiments used unchanged researchers' algorithm, preprocessor and evaluator files. The integrated checkout retains Type4Py additions and two evaluator zero-baseline guards; see `INTEGRATION.md` for compatibility checks. New wrappers route private paths, validate inputs, record known implementation discrepancies and call original methods. Experiments use one worker and a new run ID each time. Never change branches or edit the checkout while its experiment is running.

## Reference inputs

The additional supplied files are in the authors' v1.0.2 `pre_computed.tar.zst`. On a fresh checkout, extract only these entries, refusing overwrite:

```powershell
docker exec -w /home/TypeCare typecare-storage tar --keep-old-files -xf pre_computed.tar.zst prediction/TypeGen/transformed_result.json prediction/TypeT5/transformed_result.json prediction/typesim_model/random_forest_model.pkl prediction/typesim_model/ret_random_forest_model.pkl
```

If the inputs already exist, skip extraction and let the runner verify their hashes. TypeGen uses the same two `many_*` similarity models as Tiger; TypeT5 uses `random_forest_model.pkl` and `ret_random_forest_model.pkl`. The wrapper pins hashes of all model/input files.

## TypeGen: same 100 targets as Tiger

`manifests/typegen-100-001/targets.csv` contains all 100 Tiger target identities with identical reference labels, mapped to the TypeGen prediction file's indices. No substitution is made for missing predictions. Two records have no supplied candidates; they remain in the accuracy denominator as misses before and after. TypeGen candidate lists can contain more than ten items: keep the supplied vectors intact and let the original code apply its ranking behavior.

After preparing the Tiger benchmark with `DOCKER_STORAGE.md`, register its verified sources for the paired TypeGen manifest. This creates a separate receipt without duplicating or changing benchmark sources:

```powershell
docker exec -w /home/TypeCare typecare-storage python -B replication/register_typegen_sources.py
docker exec -w /home/TypeCare typecare-storage python -B replication/run_models.py --model TypeGen --run-id typegen-yourname-001 --check
```

The original TypeGen reader hardcodes `data/Tiger`. A private relative folder alias points it to that TypeGen run's newly generated `data/TypeGen` diagnostics. It never points to the Tiger experiment's diagnostics. For zero-candidate records, the wrapper uses the original annotator/checker to generate only the removed-annotation baseline, without inventing predictions. Candidates intentionally rejected by the original annotator are recorded in `annotation_skips.json`; unexpected missing diagnostics stop the run.

Then run, when ready:

```powershell
docker exec -w /home/TypeCare typecare-storage python -B replication/run_models.py --model TypeGen --run-id typegen-yourname-001 --workers 1
```

The original TypeGen main-table methods `return_top_k()` and `return_base_top_k()` supply all six metrics and relative improvements.

## TypeT5: 100 whole functions, 217 labeled types

Nicholas selected the whole-function sampling option to preserve the original joint candidate grouping. `manifests/typet5-100-001/targets.csv` fixes 100 functions across 27 projects, sampled from all 7,547 supplied records with seed 520. They contain 136 labeled parameter types and 81 labeled return types. The main-table denominator is **217 types**, not 100 functions; unlabeled reference slots remain in the original input and are handled by the authors' code.

Download and verify the 1,227,034,764-byte BetterTypes4Py archive at pinned Hugging Face revision `668e5bd16897b0211305872b3802488a7a64291a`, SHA-256 `aacafb23f350618de547050547e387ee5c301ee3a71a2be2347ea766731c6412`. Skip download if this verified destination already exists:

```powershell
docker exec -w /home/TypeCare typecare-storage python -B replication/download_bettertypes.py
```

The authors' archive required four explicit data adjustments, approved by Nicholas before extraction: resolve `linw1995__data_extractor/data_extractor/contrib/mypy.py` to the same selected method in `data_extractor/contrib/mypy/__init__.py`, and omit three non-source symlinks for virtual-environment activation, nginx logs and VSCode settings. The mapped method's signature matches the reference labels; source SHA-256 is pinned as `8c53df123b42b5463e78b82ffb8ed9b66143bf8aceda0bd629e34ea2581e8052`. No function, candidate vector or reference answer is replaced. Raw frozen input paths remain recorded; the wrapper routes the approved file path only in private execution inputs.

```powershell
docker exec -w /home/TypeCare typecare-storage python -B replication/prepare_sources.py --dataset BetterTypes4Py --approved-typet5-adjustments --archive /home/TypeCare/BetterTypes4Py.verified.tar.zst --manifest /home/TypeCare/replication/manifests/typet5-100-001/targets.csv --destination /typecare-data/benchmarks/typet5-100-001 --report-dir /home/TypeCare/output/replication/typet5-100-001/source-preparation-linux-002
docker exec -w /home/TypeCare typecare-storage python -B replication/run_models.py --model TypeT5 --run-id typet5-yourname-001 --check
```

Preparation refuses existing destinations and receipts, extracts only selected **test** projects, verifies all 100 selected source files, and records the exact path mapping/link omissions. The original failed preflight was preserved on Nicholas's machine in `source-preparation-linux`; teammates can directly use the successful `source-preparation-linux-002` recipe. The runner uses the latter receipt.

Some original file paths resolve through the authors' `src/` fallback. Their TypeT5 reader uses a different spelling for class-method diagnostic directories in that fallback. Private relative aliases provide that expected spelling, leaving researchers' source files and source contents unchanged. `diagnostic_aliases.json` records them. Validation checks that every selected record appears in the analysis and rejects silent omission.

Then run, when ready:

```powershell
docker exec -w /home/TypeCare typecare-storage python -B replication/run_models.py --model TypeT5 --run-id typet5-yourname-001 --workers 1
```

TypeT5's original main table uses `return_arg_ret_top_k()` and the `Exact/Total` and `Base/Total` fields, counting labeled types. It does **not** use whole-function exact-signature accuracy for these six main-table columns. The wrapper extracts the same fields as the original `PrintTable.print_main_table()`.

## Outputs and limitations

Sources/workspaces are private under `/typecare-data/runs/<run-id>/<model>/workspace`. Prepared benchmarks remain unchanged. Outputs go to the Windows checkout under `output/replication/<run-id>/<model>/`: selected execution inputs, result pickle, original-evaluator metrics/raw returns, per-record predictions, audit, skipped-candidate records, diagnostic aliases, settings/provenance and log. Existing run directories are refused. `--resume` only accepts unchanged code/inputs/settings at a saved preprocessing boundary or an already completed run; failed partial runs need a new ID.

The audit checks normalized whole-record correctness flags for all records. Its generated-type string crosscheck is limited to single-slot records; a generated slot alone cannot be compared with an entire multi-slot TypeT5 signature. This audit does not prove all predictions are correct or that no other implementation issues exist. Findings remain disclosed, and the original evaluator is used without repair. A finished run with findings is labeled `completed_with_audit_findings`.

Publish small summary tables and frozen manifests through Git after committing/pushing; datasets and large ignored outputs need separate sharing. These subset runs do not establish exact agreement with full-paper aggregate percentages, and TypeT5 uses a different dataset and unit grouping from the paired Tiger/TypeGen sample.
