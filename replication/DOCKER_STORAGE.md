# Persistent Linux storage for replication

The 100-target selection contains projects with original filenames Windows cannot store. Keep those files in a Docker named volume, without renaming files, dropping project context or substituting targets. This setup prepares data only; it does not launch an experiment or change the authors' code.

## Local layout

| Item | Location |
| --- | --- |
| Windows checkout | `C:\Users\ncarl\Coding\CS520\TypeCare` |
| Same checkout inside the storage container | `/home/TypeCare` |
| Persistent Docker volume | `typecare-replication-data` |
| Volume mount in the storage container | `/typecare-data` |
| Prepared 100-target benchmark root | `/typecare-data/benchmarks/tiger-100-001/ManyTypes4Py/repos` |
| Storage helper container | `typecare-storage` |
| Frozen target selection | `replication/manifests/tiger-100-001/targets.csv` in the checkout |
| Preparation receipts | `output/replication/tiger-100-001/source-preparation-linux/` in the checkout |

The volume belongs to Docker's Linux filesystem, rather than a normal Windows project subfolder. Stopping or restarting the helper container retains its contents. The existing `typecare-dev` container has not been recreated or changed; it does not have this new volume mount. Use `typecare-storage` when accessing the volume. Its main process is idle (`sleep infinity`); starting it does not run TypeCare.

TypeGen and TypeT5 setup/run instructions now live in `OTHER_MODELS.md`; all three completed subset tables and limitations are summarized in `RESULTS.md`.

## Recreate on a teammate's machine

First obtain the shared `replication` branch (or main after PR #2 is merged), scripts and frozen manifests. These scripts and recorded results are already committed and pushed. Run the commands below from the root of each teammate's own checkout, using Docker Desktop in Linux-container mode. Each teammate gets their own local volume; GitHub does not distribute its dataset contents. The recipes use Linux/amd64 and the authors' base Dockerfile; the added Dockerfile pins the missing dependencies and the TypeT5 parser revision without editing the authors' files.

For a fresh machine/checkout, build the base image and replication image, then create the volume and idle helper. Nicholas already has a configured `typecare-storage` container and should not recreate it.

```powershell
docker build --platform=linux/amd64 -t typecare .
docker build -f replication/Dockerfile -t typecare-replication replication
docker volume create --label project=TypeCare --label purpose=replication-data typecare-replication-data
$repoPath = (Get-Location).Path
docker run -d --name typecare-storage --mount "type=bind,source=$repoPath,target=/home/TypeCare" --mount type=volume,source=typecare-replication-data,target=/typecare-data --workdir /home/TypeCare typecare-replication
```

Obtain the original reference inputs on the fresh checkout. The following archive commands extract only the supplied Tiger predictions and two trained similarity models, with refusal to overwrite existing files. If those inputs already exist, skip extraction and let the dry check validate their hashes. The archive URL is the v1.0.2 artifact documented in the original README.

```powershell
docker exec -w /home/TypeCare typecare-storage wget -nc https://github.com/kupl/TypeCare/releases/download/v1.0.2/pre_computed.tar.zst
docker exec -w /home/TypeCare typecare-storage tar --keep-old-files -xf pre_computed.tar.zst prediction/Tiger/transformed_result.json prediction/typesim_model/many_random_forest_model.pkl prediction/typesim_model/many_ret_random_forest_model.pkl
docker exec -w /home/TypeCare typecare-storage python -B replication/download_verified_manytypes.py
```

The last command uses Python and zstd inside the Linux container to download the source archive and verify the pinned publisher checksum. If `ManyTypes4Py.verified.tar.zst` already exists and has been verified, skip that download. It refuses overwrite; use its documented `--resume` only for its own interrupted partial download.

Extract the 92 selected projects directly into Linux storage (no experiment):

```powershell
docker exec -w /home/TypeCare typecare-storage python -B replication/prepare_sources.py --manifest /home/TypeCare/replication/manifests/tiger-100-001/targets.csv --archive /home/TypeCare/ManyTypes4Py.verified.tar.zst --destination /typecare-data/benchmarks/tiger-100-001 --report-dir /home/TypeCare/output/replication/tiger-100-001/source-preparation-linux
```

These are first-time setup commands. For an existing stopped helper, use `docker start typecare-storage`; do not create another container with the same name or repeat extraction over an existing destination. The preparation script refuses existing destinations/receipt directories, checks the archive's publisher checksum, checks all selected project paths before extraction, and verifies all selected target files afterward. Python 3.11+ works in Linux; Windows preparation uses Python 3.13+. `zstd` is required and was verified in the local image.

## When running experiments later

Keep prepared benchmark files as reference inputs. Make private working copies under a unique directory such as `/typecare-data/runs/<run-id>/Tiger/workspace` before TypeCare temporarily edits source annotations. Export result tables, logs and receipts to the checkout's `output/replication/<run-id>/Tiger/` so the team can share them through the established process. Small summaries and manifests can go in Git; the large source trees and diagnostics remain outside Git.

`run_subset.py` now accepts `--selection tiger-100-001`. That selection automatically uses the 100-target manifest, Linux preparation receipt, prepared source root and private Linux working directory. Its default selection remains the original 20-target pilot for compatibility; always specify the larger selection explicitly.

Run the following dry check before any experiment. It validates all selected target identities/hashes, the original prediction file and two trained models, pinned dependency versions and the real TypeT5 parser, without making a working copy or running preprocessing/refinement:

```powershell
docker start typecare-storage
docker exec -w /home/TypeCare typecare-storage python -B replication/run_subset.py --selection tiger-100-001 --evaluation author --run-id tiger-100-run-001 --workers 1 --check --check-environment
```

The pinned additions are LibCST 0.4.2 and Pyright 1.1.414. Other checked versions are scikit-learn 1.6.1, NumPy 1.26.4 and Transformers 4.55.2; TypeT5 uses revision `d8ff8638f4d00f03042db5780a8d4fa09a72916d`. The checks refuse mismatched inputs/dependencies instead of silently substituting them.

## Experiment execution

The first actual run, `tiger-100-run-001`, completed after Nicholas separately authorized it, with all 100 targets processed and audit findings retained. See `manifests/tiger-100-001/results.md`. It was not launched as part of storage setup. For another experiment, use the same arguments without `--check --check-environment` and choose a new run ID:

```powershell
docker exec -w /home/TypeCare typecare-storage python -B replication/run_subset.py --selection tiger-100-001 --evaluation author --run-id tiger-100-yourname-001 --workers 1
```

Use a new run ID for each independent run, for example `tiger-100-blair-001`. Existing run folders are refused. `--resume` is allowed only at validated prepared/preprocessed boundaries or after completion, with matching code, targets, models and settings; it is not a general retry after arbitrary failure. Do not switch branches or edit the shared checkout while its experiment is running.

`--evaluation author` uses the authors' original evaluator methods and preserves the correctness flags/prediction strings unchanged. Audit findings remain in `scoring_audit.json`, `author_evaluation.json` and the run metadata. A finished experiment with findings is labeled `completed_with_audit_findings`, rather than silently presenting it as audit-clean. Structural failures such as missing targets still stop the run. `metrics.csv` contains the authors' six metrics and their relative percentage improvements. `independent_counts` in run metadata are separately labeled diagnostic counts, not the published author-evaluator table. The known candidate-recording issue is not repaired.

Outputs will be in the checkout at `output/replication/<run-id>/Tiger/`, including `metrics.csv`, `result.pkl`, `target_results.json`, `scoring_audit.json`, `author_evaluation.json`, `run_info.json` and `run.log`. Source copies/diagnostics stay in `/typecare-data/runs/<run-id>/Tiger/workspace`. Share small tables and summaries through Git; share large artifacts separately if needed. Each teammate uses the same frozen targets and reference inputs, but records their own environment and run ID. This supports rerunning the experiment; it does not guarantee identical percentages across machines or establish a match to the full-paper dataset.
