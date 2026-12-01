# TypeCare repository audit

Reviewed November 30, 2026. The review fetched all branches advertised by the configured `origin` remote, inspected their commits and code, inspected local outputs and input availability, parsed the extension code for syntax, validated dataset manifests, and examined the saved Type4Py result through a restricted data-only loader. No experiment, inference, download, merge or code fix was performed. Other computers, unpublished branches and uncommitted teammate work are outside this audit.

## Branch coverage

Remote: `https://github.com/nishiladina/TypeCare.git`.

| Branch | Reviewed head | Work relative to original main |
| --- | --- | --- |
| main / origin/main | 22199f804566cacd346e7289334bd7f211a3e1e4 | Original artifact code |
| ncarl/setup | 22199f804566cacd346e7289334bd7f211a3e1e4 | No additional commits |
| cdtypes-dataset / origin/cdtypes-dataset | ecd047a2c443a6a8e2f2f15008cbde66c1b80720 | Downloader and two CrossDomain manifests |
| origin/type4py-extension | 221f9842fe0f752805cb6ce4695e6bdba81e4d6f | New-model scripts, TypeCare integration, predictions and saved result |

The dataset and model changes are on separate branches. Neither is merged into origin/main. The audit left the working checkout on cdtypes-dataset.

## Replication

Confirmed local evidence includes `output/example_run.log`, `output/example_result.pkl` and `output/precomputed_evaluation.log`. The log shows the provided example and saved-output table evaluation previously completed. Local `data/` contains Example only; no local Tiger, TypeGen or TypeT5 diagnostic directory was present. The original-model `.pkl` outputs were obtained from the authors' precomputed package during the recorded setup, not demonstrated fresh reruns.

No committed original-model subset manifest, fresh replication report or fresh original-model benchmark outputs were found on any reviewed branch. The model branch adds `--limit` to preprocessing, but this alone is not a completed reproduction or a full paired subset runner.

Local source availability: 48 of the 2,687 targets in the supplied Tiger manifest had their expected source file available at the direct path or the script's `src/` fallback. The target list spans 841 repositories. This does not establish complete archive extraction; it indicates only partial usable local coverage at review time. BetterTypes4Py source preparation was not found in this checkout.

**Assessment:** setup and preliminary artifact checks complete; fresh original-model subset replication not evidenced as complete.

## New-model extension

### What Blair and AJ implemented

The branch log explicitly says PYInfer was replaced by Type4Py because source code was unavailable to them. This is a recorded team rationale, not an independent determination of PYInfer's availability.

- `f88a0a2` (November 17, bjh26): weights downloader and inference script.
- `af5cc85` (November 18, bjh26): Type4Py preprocessing and TypeCare handling.
- `221f984` (November 19, AJ Young): committed predictions, saved refined result and a table viewer.

Evidence files at commit 221f984:

- `extension/README.md`: dated run log and metric summaries.
- `extension/download_type4py_weights.py`: fetches pretrained assets.
- `extension/generate_type4py_predictions.py`: generates ranked candidates, accepts a target limit, supports checkpoints/resume and takes configurable paths.
- `pre_analysis/run.py`: Type4PyPreAnalysis and CLI support.
- `analysis/run.py`: Type4PyAnalysis, analysis and evaluation entry points.
- `prediction/Type4Py/transformed_result.json`: 2,687 unique targets.
- `output/type4py_result.pkl`: 2,687 unique target result objects with nonempty refined-order lists.
- `extension/print_type4py_results.py`: standalone result viewer.

The prediction target IDs and reference answers match the locally supplied Tiger target manifest. Counts are 1,847 parameter targets and 840 return targets. Candidate lists vary from one to ten predictions; 65 targets contain only the `typing.Any` fallback. Those entries need failure/fallback provenance because the generator uses that same fallback for missing files, extraction failures and unavailable target slots.

The saved correctness-index fields reproduce these reported overall Exact Match counts:

| Metric | Before count / 2687 | After count / 2687 | Displayed before | Displayed after |
| --- | --- | --- | --- | --- |
| Top-1 | 1049 | 1698 | 39.0% | 63.2% |
| Top-3 | 1322 | 1869 | 49.2% | 69.6% |
| Top-5 | 1407 | 1928 | 52.4% | 71.8% |

These are verified counts from stored correctness flags, not independently revalidated type matches. No new inference or static-analysis run was executed in this audit.

### Issues before final reporting

1. **Model and dataset scope differs from the stated plan.** This is Type4Py on ManyTypes4Py. No PYInfer code or Type4Py/BetterTypes4Py experiment was found. Confirm whether this fulfills the agreed new-model scope.

2. **The README contains conflicting metrics.** Its Base Match summary gives Top-1 44.5% to 64.4%, while the raw Base Top K output gives 41.6% to 65.1%. Its parameter/return summary also conflicts with the later raw output. Do not copy its summary into a final table until regenerated with the real evaluator and reconciled.

3. **Saved correctness flags need revalidation against candidate strings.** For example, the saved result for `Bigfootjon/lowerpines`, `DirectMessageCreateRequest.parse`, parameter `response`, has expected `JsonType` but a top refined candidate `Response` at index 10, which is included in the stored correct-index list. Sixty-six stored-correct Top-1 cases differ in raw spelling; some differences can legitimately normalize, but examples such as these distinct names need explanation. Inspection of inherited `run/rerank.py` found that `check_var_change` computes `preds` in its first loop and reuses that variable when constructing all augmented candidate objects in its second loop, without rebuilding it for each candidate. This can separate a candidate's correctness index from its saved prediction string. The code is inherited from upstream, not introduced by Blair and AJ. Resolve this consistency issue before accepting Exact Match totals as final.

4. **The viewer can use an approximation instead of the paper's normalizer.** `extension/print_type4py_results.py` supplies a MockTypeNode when TypeT5 is absent. Its normalization does nothing and its base-type extraction is simplified. This path is useful only as a limited inspection aid and does not validate paper-equivalent scoring. Use the real TypeT5 parser for final metrics. This audit did not execute that viewer or accept its fallback scoring.

5. **A clean rerun needs dependency/path documentation.** The branch does not add Type4Py, ONNX Runtime, Annoy or libsa4py to requirements.txt. The generator defaults to a Mac external-drive model path, although `--model_dir` / TYPE4PY_MODEL_DIR can override it. The downloader has a different default-path resolution. Preserve environment versions and a runnable command sequence. Baseline generation reads source through the extractor without an explicit target-removal operation; verify that target labels cannot enter the extracted inference features before asserting parity with the original masking setup. This audit does not establish actual label leakage.

6. **Full rerun intermediates are not committed.** Pyright diagnostics and trained assets are omitted. The saved artifact strongly supports an existing processed run, but fresh end-to-end reproducibility on another machine remains unverified.

**Assessment:** substantial implemented and executed Type4Py extension with committed results; not a completed PYInfer extension, and final accuracy validation/report cleanup remains.

## CrossDomainTypes4Py extension

Commit ecd047a adds only the downloader and two manifests. Validation passes for 3,129 unique web repositories and 4,783 scientific repositories. The downloader pins commits, supports `--domain`, `--limit`, `--workers` and timeouts, stages downloads, refuses conflicting existing checkouts and writes per-domain download reports.

Repository-name screening finds 843 web and 1,107 scientific names also in the bundled ManyTypes4Py manifest, plus 1,413 shared between the new domains. These counts are not full duplicate-code detection and do not establish overlap with every model's training split.

No overlap-filtering implementation, target-label extraction, original-model prediction generation on CrossDomain inputs, TypeCare adapters or measured CrossDomain results were found on the reviewed branches. No local CrossDomain output directory/report was found. The script's default ten workers and full-history clones make a small limited run preferable before broad downloads. The first-N limit is not a representative sampling policy by itself.

**Assessment:** data acquisition implemented and statically checked; end-to-end dataset extension not evidenced.

## Suggested order of remaining work

1. Confirm PYInfer versus Type4Py and the intended original-dataset coverage with Blair and AJ.
2. Reconcile new-model scoring and documentation using the real normalizer; retain original artifacts and regenerate corrected tables under separate names.
3. Create a fixed original-data subset manifest and complete fresh original-model processing on it. Save separate outputs and counts.
4. Test a small CrossDomain download, implement overlap policy and annotated-target extraction, then prove each original model can generate new candidates before expanding.
5. Assemble one consistently scored six-column table for each workstream, with relative gains, target counts, provenance and limitations.
