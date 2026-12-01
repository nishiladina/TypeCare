# Fixed 100-target Tiger sample

The fixed selection and source preparation are complete. The original project files are stored in persistent Docker Linux storage, including the filenames Windows could not store. The 100-target experiment subsequently finished as `tiger-100-run-001`, with all 100 targets processed and audit findings retained. See `results.md` for the table, checks and limitations. The original 20-target pilot and its results are preserved.

## Selection

- Manifest: `targets.csv`; seed: 520; sampled without replacement from the complete 2,687-target supplied Tiger prediction list.
- 100 targets across 92 projects: 62 parameter types and 38 return types.
- All 20 targets from the earlier pilot are included. Selection does not use correctness or local file availability.
- Candidate/reference format checks passed for all 100 targets. Candidate counts range from 5 to 10; all targets have a single reference type.
- Manifest SHA-256: `b0034ea23d648ab77f06e217408c936483f6f471261d93c6d2bdc7443ad06d9a`.

## Source preparation

The already-downloaded `ManyTypes4Py.verified.tar.zst` passed the publisher SHA-256 check again. Archive preflight found all 100 target files and inventoried the complete 92 projects: 52,003 files totaling 2,192,025,444 bytes (about 2.19 GB).

The selected projects contain five filenames unsupported by Windows, in `piccolo-orm/piccolo` and `rebase-helper/rebase-helper`. They include timestamp filenames such as `2020-03-31T20:38:22.py` and names such as `Data::GUID`. These are surrounding project files; all selected target files themselves were located in the archive.

The first Windows extraction attempt stopped before creating its destination. No files were renamed or excluded and no targets were substituted. That original inventory and the exact problematic paths are preserved locally in `output/replication/tiger-100-001/source-preparation/inventory.json`.

`prepare_sources.py` now accepts `--report-dir` and refuses existing receipt directories, keeping each sample's preparation evidence separate. The 20-target pilot receipts were not overwritten.

## Completed Linux storage setup

Nicholas authorized persistent Docker Linux storage and explicitly requested that the experiment not be run. The named volume `typecare-replication-data` is mounted at `/typecare-data` in a separate idle helper container, `typecare-storage`. The existing `typecare-dev` container was not recreated or changed.

The verified archive was checked and the complete 92 selected projects were extracted to `/typecare-data/benchmarks/tiger-100-001/ManyTypes4Py/repos`. All 52,003 inventoried files were extracted (2,192,025,444 bytes). All 100 selected target files were hashed and verified. All five Windows-incompatible filenames were retained unchanged.

After extraction, the helper container was restarted. A fresh check confirmed all 100 target hashes, the total 52,003-file count, the frozen manifest hash and all five problematic filenames. This demonstrates that the dataset survives a container restart. The source trees are in a named volume, not the container's disposable writable layer.

Linux preparation receipts are in `output/replication/tiger-100-001/source-preparation-linux/`: `inventory.json`, `verification.json`, and `storage_verification.json`. Scripts, the manifest and these receipts stay in the Windows checkout. Large datasets remain outside Git. No shared authors' source code was modified. See `replication/DOCKER_STORAGE.md` for layout and teammate setup commands.

## Runner configuration

At the end of setup, no experiment had been launched. Nicholas later authorized the run, which completed with the original evaluator and the known audit limitation. `run_subset.py` is configured through `--selection tiger-100-001 --evaluation author` to use this frozen manifest, Linux receipt and benchmark, and private copies under `/typecare-data/runs/<run-id>/Tiger/workspace`. Results go to the Windows checkout at `output/replication/<run-id>/Tiger/`. The default selection remains the old pilot; specify the 100-target selection explicitly.

The `typecare-storage` execution container now has LibCST 0.4.2 and Pyright 1.1.414, matching the pilot. `replication/Dockerfile` supplies a reusable setup image with those pins and the TypeT5 parser revision pinned to `d8ff8638f4d00f03042db5780a8d4fa09a72916d`. It was built locally as `typecare-replication`. Dependency, model and prediction checks refuse different versions/inputs. Eight runner unit tests passed on Windows and Linux, including a no-experiment dry-check test and extraction of the original evaluator's metric fields.

The 100-target dry check passed against the prepared sources and pinned dependencies. The subsequent full subset execution processed all 100 targets in about 22.1 minutes and finished with 13 audit findings affecting 7 targets. Teammates can follow `replication/DOCKER_STORAGE.md` after obtaining the shared branch and their own verified inputs, using a new run ID. The existing pilot results and audit remain unchanged, and no shared authors' algorithm/evaluator files were changed. These local scripts/docs still need committing and pushing for GitHub access.
