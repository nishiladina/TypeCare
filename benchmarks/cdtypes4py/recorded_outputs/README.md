# Recorded CrossDomain TIGER + TypeCare run

[`tiger-typecare-coverage-500.tar.gz`](tiger-typecare-coverage-500.tar.gz)
contains the exact input and saved rankings used to recalculate the tables.
Follow [the verification commands](../README.md#verify-the-recorded-tiger--typecare-results)
to replay Table 3, or [the RQ3 reproduction guide](../rq3/README.md) to
regenerate TIGER and TypeCare outputs for the same frozen cohort.

- `input.json` pairs the pinned repository commits and annotation targets with
  the baseline candidates and the TIGER run that supplied them. Its SHA-256
  matches `input_sha256` in the run report.
- `run_report.json` records the completion status, counts, and Exact and Base
  Top-1, Top-3, and Top-5 hits per domain. Each domain has its own
  `ranked_predictions.json` and `metrics.json`.
- The recorded set covers 500 repositories per domain with TIGER rankings.
  It reflects coverage from the completed TIGER runs. The results describe this
  frozen set. One web annotation could not be normalized and was excluded from
  scoring.

The archive contains evaluation data. Source checkouts, model weights, Pyright
diagnostics, and resumable checkpoints are needed separately for a fresh run.

SHA-256 of the archive

```text
4faeabc167b44fd31c06b32ffe0c45756d072efd319c609a9683fe4ae8a54a61
```
