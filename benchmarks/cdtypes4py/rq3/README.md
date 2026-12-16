# RQ3 · Reproduce the TIGER + TypeCare experiment

Table 3 compares TIGER with TIGER + TypeCare on CrossDomainTypes4Py. The
recorded run covers 500 web and 500 scientific repository entries, 1,140
functions, and 2,411 annotation slots. One web reference could not be
normalized, leaving 1,218 web and 1,192 scientific slots for scoring. A
repository present in both domains counts once per domain.

For exact replay from saved rankings, use the
[table verification commands](../README.md#verify-the-recorded-tiger--typecare-results).
Use the workflow below to generate new candidates, Pyright diagnostics, and
rankings for the same pinned cohort.

## Prepare the environment

Use Linux or WSL with Docker in Linux-container mode. From the repository root,
build the [TypeCare and replication images](../../../replication/README.md#verify-the-exact-reported-tables).
The replication image pins the TypeT5 normalizer and Pyright 1.1.414 and caches
the normalization tokenizer. The original TIGER run used PyTorch 2.8.0 on CPU,
Transformers 4.48.3, and HiTyper 1.0.3. The commands below use a separate
Transformers installation for TIGER so TypeCare keeps the image's dependencies.

Start a shell with persistent storage for the downloads and checkpoints.

```sh
docker run --rm -it \
  --mount type=volume,source=typecare-rq3-data,target=/home/TypeCare/data/cdtypes \
  --workdir /home/TypeCare typecare-replication bash
```

Run the following inside the container from `/home/TypeCare`. The pinned TIGER
commit's `typeinfer` source matches the copy used by the recorded run.

```sh
set -e
assets=data/cdtypes/rq3-assets
mkdir -p "$assets"
git clone https://github.com/cs-wangchong/TypeInfer-Replication.git "$assets/tiger-upstream"
git -C "$assets/tiger-upstream" checkout --detach e99c766f9ed95c62905473fafd5cee0bf416a562
python -m pip install --target "$assets/tiger-python" --no-deps transformers==4.48.3

curl -fL --retry 3 https://github.com/cs-wangchong/TypeInfer-Replication/releases/download/v1.0/models.zip -o "$assets/models.zip"
unzip -q "$assets/models.zip" -d "$assets/tiger-weights"
weights="$assets/tiger-weights/models"
generation="$weights/generation-model/model-best.ckpt"
similarity="$weights/similarity-model/model-best.ckpt"
printf '%s  %s\n' \
  28482856f53f04c6f2d0757b0eb9ea23006f6aaaadd98d35b6418cf8a7109439 "$generation" \
  3b3702c5bc69bcbc8505579d3fa9136c9d1dcbfe3f020ab3716c21b7a3eaec2b "$similarity" \
  | sha256sum -c -

hf download Salesforce/codet5-base config.json added_tokens.json merges.txt special_tokens_map.json tokenizer_config.json vocab.json \
  --revision 02cd2d31bb7c6d0e4d91156167b2de044989c733 --local-dir "$assets/codet5-pilot"
ln -s "$(realpath "$generation")" "$assets/codet5-pilot/pytorch_model.bin"
```

The recorded CodeT5 directory used the published configuration and tokenizer
files and a symlink to the TIGER generation checkpoint. For TypeCare, obtain
the [original pre-computed archive](../../../README.md#pre-computed-outputs)
and extract the two ManyTypes4Py similarity models. For example, with the
download in `$assets`. The archive extraction uses GNU tar and the `zstd` executable:

```sh
command -v zstd >/dev/null || (apt-get update && apt-get install -y zstd)
wget -O "$assets/pre_computed.tar.zst" https://github.com/kupl/TypeCare/releases/download/v1.0.2/pre_computed.tar.zst
tar -xf "$assets/pre_computed.tar.zst" --wildcards --no-anchored \
  'prediction/typesim_model/many_random_forest_model.pkl' \
  'prediction/typesim_model/many_ret_random_forest_model.pkl'
mkdir -p "$assets/typecare-models"
cp prediction/typesim_model/many{,_ret}_random_forest_model.pkl "$assets/typecare-models/"
printf '%s  %s\n' \
  2f678ef161c46618e58d174614ee4bc261619a60e0684f4fd4039cd7647f2640 "$assets/typecare-models/many_random_forest_model.pkl" \
  cfaf8653ea1078388394d64af8d5f3da273767f25c9376497244bcc6f9b6d0c2 "$assets/typecare-models/many_ret_random_forest_model.pkl" \
  | sha256sum -c -
```

## Run from the frozen cohort

Run these commands from the same shell. For a quick check, set
`work=data/cdtypes/rq3-pilot` and add `--pilot` to the first command. It
runs the same TIGER and TypeCare programs on four recorded slots, one checkout
per domain. The full workflow requires 1,000 pinned checkouts and substantial
CPU time and disk space.

```sh
rq3=benchmarks/cdtypes4py/rq3
work=data/cdtypes/rq3-full
python -u "$rq3/prepare.py" --dataset "$work/sources" --targets "$work/targets.json"

PYTHONPATH="$assets/tiger-python" HF_HUB_OFFLINE=1 OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 \
  python -u benchmarks/cdtypes4py/generate_candidates.py \
  --dataset "$work/sources" --targets "$work/targets.json" --output "$work/tiger" \
  tiger --upstream "$assets/tiger-upstream" \
  --generation-checkpoint "$generation" --similarity-checkpoint "$similarity" \
  --base-model "$assets/codet5-pilot" --model-version v1.0 --device cpu --target-progress

HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  python -u "$rq3/typecare-tiger-coverage.py" \
  --dataset "$work/sources" --targets "$work/targets.json" --baseline "$work/tiger" \
  --models "$assets/typecare-models" --output "$work/typecare"

HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  python -m analysis.run --evaluatecd "$work/typecare"
```

- **Source acquisition.** [`prepare.py`](prepare.py) matches the recorded slots
  to their original target manifests and fetches the same pinned commits. It
  writes diagnostics to each domain's `download_report.json`. If a fetch fails,
  retry the same command. If a pinned commit is permanently inaccessible, the
  full cohort cannot be regenerated from those available sources.
- **TIGER.** The generator loads released weights and produces new candidates
  for the original annotation masks. Resume with `--resume` before the
  `tiger` subcommand. Add `--retry-failed` to retry failed projects. The
  re-ranker checks that the manifest and every candidate row match the frozen
  cohort before it uses the candidates.
- **TypeCare.** The re-ranker runs Pyright in private copies and checkpoints
  each repository. Rerunning the same command resumes an interrupted run.
  If the report lists failures, inspect the diagnostics and use a fresh
  output directory after addressing the cause. The evaluator checks the new
  report against the new rankings. The reported values remain available via
  saved-table replay.

## Commands behind the recorded run

The [original selection archive](recorded-selection.tar.gz) contains the
smoke and seed-520 batch target manifests, `round-001.json` through
`round-003.json`, and the final coverage report. The five historical batch
names in the report and the scripts identify the corresponding manifests.

The original workflow first ran the TIGER smoke test and 100-function
batches, then used one eligible function per new repository in subsequent
batches of 200, 400, and 100 repositories. The last acquisition batch was
named `to-500`. The final top-up started from 383 web and 377 scientific
repositories with successful predictions. It reused existing verified
checkouts where possible and scheduled three additional TIGER rounds until
coverage reached 500 in each domain.

These are the commands for the final two stages, using the tracked locations
of the recovered scripts. They take the original historical layout under
`data/cdtypes`, including source pools and the earlier TIGER exports.
The original run launched these two stages inside the TypeCare container
with the TIGER-only Transformers overlay on the first command. The
[frozen-cohort workflow](#run-from-the-frozen-cohort) above starts from
a fresh checkout and uses the already recorded selection.

```sh
export TYPECARE_RQ3_DATA="$PWD/data/cdtypes"
rq3=benchmarks/cdtypes4py/rq3
PYTHONPATH="$TYPECARE_RQ3_DATA/tools/tiger-runtime/python" \
  HF_HUB_OFFLINE=1 OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 \
  python -u -B "$rq3/tiger-reach-500.py"

HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  python -u -B "$rq3/typecare-tiger-coverage.py"

python -m analysis.run --evaluatecd "$TYPECARE_RQ3_DATA/runs/typecare-tiger-coverage-500"
```

[`tiger-reach-500.py`](tiger-reach-500.py) uses the pinned checkout acquisition
and selection helpers in [`cdtypes_top_up.py`](cdtypes_top_up.py) and
[`tiger_repository_selection.py`](tiger_repository_selection.py).
[`typecare-tiger-coverage.py`](typecare-tiger-coverage.py) checks each
historical export against its original manifest before assembly. Use
`--check-inputs` on the second command to validate the assembled cohort
without starting Pyright. The assembled original `input.json` has SHA-256
`3079d1a42957f04f22356d5ce6119b41723da2497cbae7fe103c67e945e46b82`.
