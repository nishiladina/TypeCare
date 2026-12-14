# Pilot source preparation status

The source files for all 20 selected Tiger targets are now prepared in an isolated
replication directory. No target was replaced and no replication experiment has
started. The original corrupt archive remains untouched.

## Successful recovery

A fresh copy from dataset revision `668e5bd16897b0211305872b3802488a7a64291a`
was downloaded as `ManyTypes4Py.verified.tar.zst`. It has 7,192,943,683 bytes and
matches the publisher's SHA-256:
`2fe621b4ad4fbfd0e79df644b17317b07a168335cb862be819b5bbfc42e99b87`.
It also passed a complete `zstd -t` integrity check. An interrupted fresh download
resumed only after the server confirmed its exact byte range; the final full-file
checksum passed.

A complete inventory located all selected target files and checked selected paths
and entry types before extraction. All 7,359 regular files belonging to the 19
selected projects, approximately 140 MB, were extracted into:

```text
data/replication/tiger-pilot-001/Tiger/benchmark/ManyTypes4Py/repos/
```

All 20 target files were subsequently checked against their extraction hashes.
The frozen selection CSV and supplied Tiger prediction file are unchanged.
The existing root-level `ManyTypes4Py/repos/` folder was not altered.

Detailed receipts are local ignored outputs:

- `output/replication/download_verification.json`
- `output/replication/tiger-pilot-001/source-preparation/inventory.json`
- `output/replication/tiger-pilot-001/source-preparation/verification.json`

The next runner must explicitly use the isolated benchmark root above. The
original scripts' default source paths still point to the old root-level dataset.

## Earlier failure diagnosis

- Archive: `ManyTypes4Py.tar.zst` in the repository root.
- File size: 7,192,943,683 bytes.
- SHA-256: `eed68829d4e3fa08832e5ee18cdf5b5a981e923475eb7371dec61907d500c535`.
- Zstandard CLI: v1.5.6.
- Both a streaming tar inventory and a separate `zstd -t` check failed with `Data corruption detected`. The inventory additionally reported `unexpected end of data`.
- The archive begins with the expected `ManyTypes4Py/repos/<owner>/<repository>/` layout, but cannot be read completely.
- At pilot selection, only 2 of the 20 selected source files were available in the existing dataset folder.

This establishes an unreadable archive, not the cause of its corruption. A completed download progress bar and a plausible file size do not establish archive integrity.

## Work preserved during the initial diagnosis

The archive, existing extracted files, original prediction data and frozen target
manifest remain unchanged. The inspection did not extract new files, download data,
or start TypeCare. The earlier plan to prepare isolated source repositories remains
pending.

## Next step

Build the isolated replication runner with limited workers and separate diagnostics
and result paths, pointing to the prepared source root. Source availability is now
resolved; fresh static analysis, TypeCare refinement and evaluation remain pending.
