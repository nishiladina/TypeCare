# Tiger pilot selection

Selected 100 targets across 92 repositories from the complete
2687-target supplied Tiger list. This is a workflow pilot, not a full-test
reproduction or a statistically representative guarantee.

## Selection policy

- Algorithm: Python random.Random(seed).sample over original input indices, without replacement.
- Seed: 520
- Count: 100
- Saved row order: original input order.
- Correctness, predictions and ground-truth labels do not influence selection.
- Local file availability does not influence selection. No targets are substituted.
- Coverage: 62 parameter targets, 38 return targets.

## Provenance

- Created UTC: 2026-12-01T01:35:18.356413+00:00
- Python: 3.13.4
- Git branch: replication
- Git commit: 22199f804566cacd346e7289334bd7f211a3e1e4
- Selector SHA-256: 988ab8988278c761d8a4f2091203811be1ec3c9a1b12c446b185b68ce855d94a
- Input path: C:/Users/ncarl/Coding/CS520/TypeCare/prediction/Tiger/transformed_result.json
- Input SHA-256: 670c9fc30f4f9477a175b007bfb3ef60eed867ed28bef36656247fe847d689e1
- Source repository root: C:/Users/ncarl/Coding/CS520/TypeCare/data/replication/tiger-pilot-001/Tiger/benchmark/ManyTypes4Py/repos
- Manifest SHA-256: b0034ea23d648ab77f06e217408c936483f6f471261d93c6d2bdc7443ad06d9a

## Source availability at selection time

The selected sample has **23/100** available source files and
**77** missing source files. The full target inventory has
164/2687 available source files. The source check tries
the original file path and the existing pipeline's src/ fallback. A file being
present does not verify its repository commit or all surrounding context.

The CSV records availability, resolved paths and hashes for available selected files.
Obtain or locate the missing pinned repositories before running this selected pilot.
Do not quietly replace missing targets or report this pilot as ready to run.

No predictions were generated, no TypeCare processing ran, and original input files
were not changed. Reference answers and candidates remain in the original prediction
file, retrievable by original_index after verifying its hash and target identity.
