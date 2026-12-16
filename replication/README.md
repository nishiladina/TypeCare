# Replication work

This directory contains the original-model replication work. The `replication` branch starts from `main` at commit `22199f804566cacd346e7289334bd7f211a3e1e4`. The project still uses manageable original-dataset subsets, as agreed following the TA meeting. See `../docs/PROJECT_PLAN.md` for the full project scope.

Current results: Tiger and TypeGen completed on the same 100 individual type targets; TypeT5 completed on 100 whole functions containing 217 labeled types. All use original evaluator methods with audit findings retained. See `RESULTS.md` for the combined six-metric table, same-target reference comparisons and limitations. See `OTHER_MODELS.md` for TypeGen/TypeT5 setup and repeat-run instructions. The recorded runs did not edit the researchers' algorithm/evaluator files. The integrated checkout also includes Type4Py additions from main; see `INTEGRATION.md` for the checked shared-file changes.

## Verify the exact reported tables

This route evaluates our **recorded outputs**, not a fresh experiment. It proves that the supplied prediction states reproduce our reported CSV table values under the original evaluator. It does not prove that the predictions are scientifically correct, resolve the audit findings, or establish exact agreement with the paper. The snapshots deliberately retain the original saved prediction strings and correctness flags, including the documented inconsistencies.

Use the submitted `replication` branch/commit. The small portable snapshots are in `recorded_outputs/*.json.gz`, with `checksums.csv`. They contain the complete before/after candidate states needed for the six metrics, recorded references, frozen target IDs, expected CSV entries, audit findings and hashes of their source run files. They are plain JSON compressed with gzip; verification does not unpickle files, train models, generate predictions, run Pyright on projects or run TypeCare refinement. The real original type normalizer is used; there is no approximate parser.

From a **fresh clone**, with Docker available in Linux-container mode, build the environment before downloading any benchmark archives. Image construction needs internet and disk space for the authors' base environment. If the base image already exists, only rebuild the second image to pick up the pinned tokenizer-cache setup:

```powershell
git clone --branch replication https://github.com/nishiladina/TypeCare.git
cd TypeCare
docker build --platform=linux/amd64 -t typecare .
docker build -f replication/Dockerfile -t typecare-replication replication
$repoPath = (Get-Location).Path
docker run --rm --network none -e HF_HUB_OFFLINE=1 -e TRANSFORMERS_OFFLINE=1 --mount "type=bind,source=$repoPath,target=/home/TypeCare,readonly" --workdir /home/TypeCare typecare-replication python -B replication/recorded_results.py verify
```

For an existing clone, start at the appropriate build step. On a Linux shell, use `source="$(pwd)"` for the bind-mount source instead of the PowerShell `$repoPath` variable. The verification container needs no persistent data volume or GPU. Its checkout is mounted read-only and networking is disabled. A successful command exits with code zero and prints:

```text
PASS Tiger: 100 records, 100 labeled types; exact table match
PASS TypeGen: 100 records, 100 labeled types; exact table match
PASS TypeT5: 100 records, 217 labeled types; exact table match
...
All three saved-output tables reproduced exactly. No experiment was rerun.
```

The command prints the complete table as CSV between the PASS messages and final line, including relative improvements. It checks archive checksums, record/type counts, selection-manifest content and target ordering, original evaluator/normalizer source content, and exact equality with every recorded table entry. Source checks tolerate Git's LF/CRLF line endings and precisely the two added Type4Py zero-baseline guards: removing those additions must reconstruct the snapshot's pinned original evaluator. No other evaluator or normalizer changes are accepted. All recorded table entries must still match exactly. Unexpected differences cause a nonzero exit.

The added Docker layer caches only the small CodeT5 tokenizer resources required when the unmodified TypeT5 parser imports. Their pinned revision is `02cd2d31bb7c6d0e4d91156167b2de044989c733`; no model weights are downloaded by that added layer. The real normalizer remains unchanged; the integrated evaluator has only the two explicitly validated zero-baseline guards described above.

## Rerun the computational experiment

This is separate from exact-table verification. Follow `DOCKER_STORAGE.md` and `OTHER_MODELS.md` to obtain the pinned source archives, baseline candidate files and similarity weights, prepare Linux storage, validate inputs and run under a new ID. Keep the frozen selections unchanged. Original reference datasets and large local diagnostics are not included in the small snapshot package.

The recorded processing times were approximately 22 minutes for Tiger, 9 for TypeGen and 31 for TypeT5, excluding setup/source copying; another machine can take a different amount of time. A fresh run's accuracy may also differ. Preserve new outputs and compare them with the recorded results, disclosing differences rather than overwriting the frozen snapshots or claiming exact paper-number reproduction.

## First pilot selection

`select_subset.py` uses only the Python standard library. From the repository root:

```text
python replication/select_subset.py
```

The default selection is 20 targets sampled without replacement from the complete supplied Tiger target list, using seed 520. Selection ignores correctness and local file availability. The selector records target identities in a CSV, the original input hash, coverage, source availability and source-file hashes. It refuses to overwrite a selection directory. To create a separate selection, pass a new `--output-dir`; keep the agreed pilot fixed once selected.

The saved `manifests/tiger-pilot-001/targets.csv` contains 12 parameter targets and 8 return targets across 19 repositories. At selection time, only 2 of its 20 source files were locally available; the CSV preserves that historical availability snapshot. Those missing files were subsequently recovered without replacing targets, as described below. See `manifests/tiger-pilot-001/selection_report.md` for selection provenance.

Source recovery is complete. A separate `ManyTypes4Py.verified.tar.zst` matches the publisher checksum and passes `zstd -t`. The 19 selected projects were extracted under `data/replication/tiger-pilot-001/Tiger/benchmark/ManyTypes4Py/repos/`, and all 20 target files were verified. The original dataset folder and frozen target list remain unchanged. See `manifests/tiger-pilot-001/source_preparation_status.md` and the local receipts under `output/replication/`. The runner explicitly uses this isolated benchmark root.

`download_verified_manytypes.py` records the pinned archive checksum and downloads a separate copy. It refuses overwrite and requires explicit `--resume` for its own partial file. `prepare_sources.py` requires Python 3.11+ on Linux (3.13+ on Windows) and zstd, verifies the archive, inventories the selected projects before extraction, refuses an existing destination, and saves source-file verification receipts. These steps prepare inputs only; they do not run TypeCare.

## Keep integration manageable

- Add experiment-specific helpers here rather than mixing them into `extension/` or the CrossDomain downloader.
- Reuse the existing TypeCare implementation. Keep necessary edits to shared files small and in focused commits.
- Before editing `pre_analysis/run.py`, `analysis/run.py`, `config.py`, `evaluation/eval.py` or `.gitignore`, review the corresponding changes on `origin/type4py-extension`.
- Coordinate shared scoring fixes so replication and extensions use the same validated matching rules. Do not silently substitute a simplified parser.
- Test the combined pipeline after merging. A conflict-free Git merge does not establish correct behavior.

## Preserve inputs and experiment outputs

Treat the supplied full prediction files, benchmark source and author-provided result files as reference inputs. Do not replace them with smaller versions or overwrite the supplied result pickles.

Use a unique run ID for each experiment and separate each model's files:

```text
data/replication/<run-id>/<model>/       private sources, selected inputs and diagnostics
output/replication/<run-id>/<model>/     results, metrics, audit and logs
```

For each run, record selected target IDs, seed/selection policy, model and dataset, code commit and local modifications, dependency versions, settings, commands and counts of completed/failed/excluded targets.

`run_subset.py` now implements these protections:

1. Refuse an existing run directory unless the user explicitly requests resume.
2. Validate saved input/settings metadata before resuming.
3. Route all generated diagnostics, result objects and logs into the run's own paths, including any intermediate files used by TypeCare.
4. Keep replication outputs separate from the example, supplied results and Type4Py/CrossDomain experiments.

The original commands still use their original paths. Use the isolated runner for this pilot.

## Run the Tiger pilot

A larger, fixed 100-target selection is saved under `manifests/tiger-100-001/`. Its complete 92 projects are prepared in persistent Docker Linux storage, preserving five filenames Windows cannot store. The experiment has now completed with all 100 targets processed in about 22.1 minutes, retaining 13 audit findings affecting 7 targets. See `manifests/tiger-100-001/results.md` for the original-evaluator table and limitations, and `DOCKER_STORAGE.md` for teammate setup and run commands. The runner uses `--selection tiger-100-001 --evaluation author` for this experiment; commands below without `--selection` still use the original 20-target pilot.

Current status: the one-target setup test passed; the 20-target pilot finished processing but its independent audit found an inherited candidate-bookkeeping bug affecting two targets. Nicholas chose to preserve the authors' code and export its original evaluator's metrics with this limitation disclosed. See `manifests/tiger-pilot-001/pilot_status.md` for the table and evidence. The audit discrepancy remains unresolved.

Validate all selected inputs from Windows without running an experiment:

```powershell
python -B replication/run_subset.py --run-id YOUR_NEW_RUN_ID --check
```

Prepare private copies on Windows first, then run inside the existing container (from PowerShell). This avoids slow copying through Docker's Windows folder connection:

```powershell
python -B replication/run_subset.py --run-id YOUR_NEW_RUN_ID --workers 1 --prepare-only
docker exec -w /home/TypeCare typecare-dev python -B replication/run_subset.py --run-id YOUR_NEW_RUN_ID --workers 1 --resume
```

Add `--limit 1` to both commands for a single-target setup test. Each run requires a new ID. `--resume` is accepted only for unchanged prepared inputs, a completed run or a recorded preprocessing boundary; it is not a general retry after failure.

The Tiger runner uses the authors' supplied predictions and trained similarity models, then reruns preprocessing and TypeCare refinement on private source copies. It uses the real TypeT5 parser and the paper's Exact/Base Top-1/3/5 matching rules. It does not regenerate Tiger predictions or modify the shared TypeCare algorithm. It supports the two frozen Tiger selections (20 and 100 targets). `run_models.py` provides the separately validated TypeGen/TypeT5 profiles; those complete runs and model-specific grouping/path adjustments are documented in `OTHER_MODELS.md` and `RESULTS.md`. Runtime checks pin dependency versions and the TypeT5 revision; input checks verify frozen predictions and trained-model hashes.

Under `output/replication/<run-id>/Tiger/`, `run_info.json` records status, settings, source/model/code hashes and dependency versions. `run.log` records execution; `result.pkl` holds the analysis object; `target_results.json` records the actual ranked prediction strings. An independent check writes `scoring_audit.json`. In the default `independent` evaluation mode, discrepancies block table publication and a zero baseline gives undefined relative improvement. Explicit `--evaluation author` uses the unchanged original evaluator methods for `metrics.csv`, writes raw returns and limitations in `author_evaluation.json`, and labels any finished run with discrepancies `completed_with_audit_findings`. The historical experiment used the unmodified evaluator. The integrated checkout retains Type4Py's two zero-baseline guards; none of our recorded six-metric table entries changes. Missing/changed/omitted targets still stop either mode. Independent diagnostic counts are separately labeled in the metadata.

Twenty targets are a pipeline pilot, not a representative estimate of the full benchmark: one target changes accuracy by five percentage points. Compare the authors' saved results on the same selected targets before interpreting a difference from the full-paper table.

## Evaluate saved results using the authors' evaluator

To reproduce the original evaluator's behavior without changing the saved predictions or their correctness flags:

```powershell
docker exec -w /home/TypeCare typecare-dev python -B replication/evaluate_saved.py --run-id tiger-pilot-run-002
```

This command has already completed for this run. It refuses to overwrite an existing `author-evaluation/` directory. The exporter calls the exact same metric methods used by the original main-table printer for Tiger. It writes a separate CSV, Markdown table and metadata receipt under the run's `author-evaluation/` directory, preserving all original files and the independent audit. It checks input/code/dependency provenance first. It does not rerun the experiment or fix the authors' implementation. The original experiment's failed audit status remains in `run_info.json`; the separate export receipt records that evaluation succeeded with that limitation.

Ignored files persist across branch switches. Avoid simultaneous processes that mutate the same benchmark source files, and use separate workspaces or serialized execution if necessary. Track small manifests and summaries deliberately; keep large data and diagnostics out of Git.
