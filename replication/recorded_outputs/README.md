# Frozen outputs for exact-table verification

These three gzip-compressed JSON snapshots were exported from the completed local `result.pkl` files and checked against their original `metrics.csv` outputs. They total about 44 KB compressed. `checksums.csv` records each file's SHA-256, byte count, record count and labeled-type count.

| Snapshot | Run | Records | Labeled types |
| --- | --- | ---: | ---: |
| `tiger.json.gz` | `tiger-100-run-001` | 100 | 100 |
| `typegen.json.gz` | `typegen-100-run-001` | 100 | 100 |
| `typet5.json.gz` | `typet5-100-run-001` | 100 functions | 217 |

Run `python -B replication/recorded_results.py verify` in the documented Docker environment to recalculate all six before/after metrics and relative gains using the original evaluator and real normalizer. In the combined checkout, the verifier also permits exactly the two Type4Py zero-baseline guards only when removing them reconstructs the original pinned evaluator source. See `../README.md` for full build and offline verification commands.

The snapshots retain prediction strings, ranked candidate indices, correctness flags, reference labels and audit findings. They are data-only; the verification route does not load pickles. It reconstructs stored result state without invoking the original constructor's correctness-flag recalculation, preserving the exact recorded implementation behavior. Known inconsistencies are not repaired or concealed.

This verifies the reported tables from frozen outputs. It is not an independent rerun of the experiment, confirmation that the inherited implementation is error-free, or a claim that our subset numbers exactly match the full paper. For computational reproduction, use the separate dataset/setup instructions and new run IDs.

The original local output pickles, detailed logs, model/source assets and diagnostics remain preserved outside Git. New experiment outputs must not overwrite this submitted snapshot package. Export is a maintainer operation (`recorded_results.py export`), refuses an existing destination and checks all three models before creating a bundle. Professors should use `verify`.
