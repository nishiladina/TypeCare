# CrossDomainTypes4Py benchmark

This benchmark runs Python type inference on pinned web and scientific
repositories. It uses one frozen selection for paired comparisons, measures
Exact and Base Top-1, Top-3, and Top-5 accuracy, and can apply TypeCare to
baseline candidates.

For RQ3 and Table 3, follow [the TIGER reproduction guide](rq3/README.md) to
regenerate predictions and re-rank the same 500-repository-per-domain cohort.
It includes the scripts and commands for the recorded coverage top-up and
TypeCare run. The TypeT5 example below is a separate pipeline smoke test.

## Verify the recorded TIGER + TypeCare results

The [recorded snapshot](recorded_outputs/tiger-typecare-coverage-500.tar.gz)
contains the frozen input (`input.json`), the run report, ranked predictions,
and metrics for both domains. The input records repository commits, annotation
targets, reference types, and TIGER candidates. See the
[snapshot notes](recorded_outputs/README.md) for the sampling scope and checksum.

From the TypeCare root, build and enter the TypeCare environment in
[the repository setup](../../README.md#installation-and-setup), or use the
[tokenizer-cached replication image](../../replication/README.md#verify-the-exact-reported-tables).
Run these commands with the checkout available inside that environment. This
recalculates the tables from saved rankings. It needs the TypeT5 normalizer and
its tokenizer, with no GPU, source dataset downloads, or model inference.

```sh
mkdir -p data/cdtypes/recorded-tiger
tar -xzf benchmarks/cdtypes4py/recorded_outputs/tiger-typecare-coverage-500.tar.gz -C data/cdtypes/recorded-tiger
python -m analysis.run --evaluatecd data/cdtypes/recorded-tiger
```

The evaluator checks the Exact and Base hit counts against the run report
and prints one set of tables per domain. Expect 1,218 scored slots
out of 1,219 ranked slots for web and 1,192 out of 1,192 for scientific.
Exact Top-1 goes from 59.7% to 70.4% on web and from 56.1% to 67.3% on
scientific.

## Smoke test the pipeline

Run from the TypeCare root on Linux or WSL. The download and target selection
steps require Python 3.10+, Git, and access to GitHub. The unit tests use local
fixtures and require no network or model weights.

```sh
python -B -m unittest discover -s benchmarks/cdtypes4py -p 'test_*.py'
```

Use a fresh directory for the live pilot. The following path tests source
acquisition, selection, CPU TypeT5 inference, TypeCare re-ranking, and table
generation on two functions per domain.

1. Download pinned sources and freeze the selection.

   ```sh
   python benchmarks/cdtypes4py/download_crossdomaintypes4py.py --domain all --limit 5 --workers 2 --output-dir data/cdtypes/sources
   python benchmarks/cdtypes4py/extract_targets.py --dataset data/cdtypes/sources --functions-per-domain 2 --seed 520 --output data/cdtypes/pilot-targets.json
   ```

   The downloader writes `download_report.json` per domain and exits nonzero
   if any checkout fails. During validation, `1999AZZAR/freqtrade` was
   inaccessible and the other nine checkouts were enough to freeze the pilot.
   Continue with extraction if each domain has usable checkouts. If extraction
   reports too few eligible functions, increase `--limit` and retry before
   freezing the selection.

2. [Run TypeT5 in CPU target-file mode](#typet5), using the command that writes
   `data/cdtypes/pilot-typet5-target-file`. Check its `run_report.json` for
   `"status": "complete"` and matching expected and exported record counts.
3. [Apply TypeCare to the smoke test](#apply-typecare-to-the-typet5-smoke-test)
   and run the evaluator shown there. Expect a main table for each domain and
   two ranked functions per domain.

## Freeze evaluation targets

The extractor reads each download report, verifies commit hashes against the
Zenodo manifests and selects functions uniformly within each domain from the
eligible functions in those checkouts. It records the commit, repository-relative
file, qualified function name, line and original annotations. It uses tracked
Python source from clean checkouts. It accepts unambiguous top-level functions
and methods of top-level classes. Eligible labels are regular parameters
(excluding `self` and `cls`) and return annotations. It records files it could
not parse and reasons for skipped signatures.

For the measured experiment, freeze a larger selection with a new output path.
Use `--disjoint-domains` to exclude repositories listed in both Zenodo domains.
Pass `--exclude-repos FILE` for each available training or evaluation overlap
list. Each file contains one `owner/repository` per line. Sampling uses the
successful downloads in the current reports, so keep the reports with the target
manifest. The limit on the downloader selects the first repositories in manifest
order and is intended for a smoke test.

## Generate candidates

Each invocation takes the same target manifest and writes to a new output
directory. Use `--domain web` or `--domain scientific` before the model subcommand
to run one domain. Source preparation masks the recorded annotations before
inference and keeps reference labels in the manifest for evaluation.

### Run in batches and resume

`--batch-size` limits how many repositories are attempted in one invocation.
The runner checkpoints each repository in `checkpoints.sqlite3` under
`--output`. Rerun with `--resume` and the same manifest, output directory, domain
and inference settings. You can change the batch size or omit it to finish all
remaining repositories.

```sh
python -u benchmarks/cdtypes4py/generate_candidates.py --dataset data/cdtypes/sources --targets data/cdtypes/targets.json --output data/cdtypes/typet5-project --batch-size 20 typet5 --context project --device cuda
python -u benchmarks/cdtypes4py/generate_candidates.py --dataset data/cdtypes/sources --targets data/cdtypes/targets.json --output data/cdtypes/typet5-project --batch-size 20 --resume typet5 --context project --device cuda
```

Use `--device cpu` in both commands for a CPU run. After Ctrl+C or a container
restart, `--resume` skips saved repositories and restarts an interrupted
repository from its beginning. Keep the output directory on persistent storage
if you plan to remove and recreate the container. The final TypeCare prediction
JSON is written once the selected repositories have all been attempted.
If any repository failed, fix the cause and run with `--resume --retry-failed`.
Runs created before checkpointing require a new output directory.

### TypeT5

Install TypeT5 in its documented environment. The runner uses the pretrained
`MrVPlusOne/TypeT5-v7` checkpoint by default. You can use `--checkpoint` with a
local checkpoint directory. It runs double traversal over the source project,
then requests ten joint beams from the retained final-pass input for each target.
The export retains selected slots in TypeCare order. A function without a
labeled return gets a null return slot, which TypeCare excludes from scoring.

```sh
python benchmarks/cdtypes4py/generate_candidates.py --dataset data/cdtypes/sources --targets data/cdtypes/pilot-targets.json --output data/cdtypes/pilot-typet5 typet5 --device auto
```

For a CPU smoke test, use a new output directory and add `--context target-file`.
This limits static context to the files containing selected functions and runs
beam search directly on the selected signatures. Full-project double traversal
remains the default. The run report records which context was used.

```sh
python -u benchmarks/cdtypes4py/generate_candidates.py --dataset data/cdtypes/sources --targets data/cdtypes/pilot-targets.json --output data/cdtypes/pilot-typet5-target-file typet5 --device cpu --context target-file
```

A signature spanning multiple TypeT5 input chunks is reported as incomplete.
The saved rollout input only exposes one chunk per function, so those chunks
cannot be combined into a verified joint ranking by this adapter.

[TypeT5 installation and pretrained model](https://github.com/utopia-group/TypeT5#using-the-trained-model)

### TIGER

Reuse the exact source directory and frozen manifest from TypeT5 for a paired
comparison. For a fresh smoke test, the commands under [Smoke test the pipeline](#smoke-test-the-pipeline) create a small manifest. Run TIGER in a separate Python environment
and use the two pretrained checkpoints from the `models.zip` release asset.
The first start also fetches `Salesforce/codet5-base` from Hugging Face unless
it is already cached. For an offline run, pass `--base-model` with a local
CodeT5 directory containing the configuration, tokenizer and model weights.
The generation and similarity checkpoints are then loaded for their respective
stages.

In Linux or WSL, from the TypeCare root:

```sh
mkdir -p data/cdtypes
git clone --depth 1 https://github.com/cs-wangchong/TypeInfer-Replication.git data/cdtypes/tiger-upstream
curl -fL https://github.com/cs-wangchong/TypeInfer-Replication/releases/download/v1.0/models.zip -o data/cdtypes/models.zip
unzip data/cdtypes/models.zip -d data/cdtypes/tiger-upstream
python3 -m venv ~/venv-cdtypes-tiger
source ~/venv-cdtypes-tiger/bin/activate
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.8.0
python -m pip install 'transformers==4.48.3' hityper

python -u benchmarks/cdtypes4py/generate_candidates.py \
  --dataset data/cdtypes/sources --targets data/cdtypes/pilot-targets.json \
  --output data/cdtypes/pilot-tiger --batch-size 1 tiger \
  --upstream data/cdtypes/tiger-upstream \
  --generation-checkpoint data/cdtypes/tiger-upstream/models/generation-model/model-best.ckpt \
  --similarity-checkpoint data/cdtypes/tiger-upstream/models/similarity-model/model-best.ckpt \
  --model-version v1.0 --device cpu
```

The first invocation attempts one repository. Repeat it with `--resume` before
`tiger` and omit `--batch-size` to finish the pilot. Check `run_report.json` for
`"status": "complete"` and verify that `records_with_candidates` equals
`expected_records` in each selected domain.

TIGER generates a ranking per labeled annotation slot. TypeT5 generates a joint
ranking per function. Compare them with per-domain slot-level Exact and Base
Top-k accuracy. Run the scorer from the TypeCare environment, which includes the
TypeT5 type normalizer. Supply the same frozen manifest for both runs.

```sh
python benchmarks/cdtypes4py/evaluate.py --baseline data/cdtypes/pilot-tiger --targets data/cdtypes/pilot-targets.json
python benchmarks/cdtypes4py/evaluate.py --baseline data/cdtypes/pilot-typet5 --targets data/cdtypes/pilot-targets.json
```

The CrossDomain TypeCare re-ranking wrapper below currently supports TypeT5.

[TIGER source and setup](https://github.com/cs-wangchong/TypeInfer-Replication#full-reproduction) · [Pretrained checkpoints](https://github.com/cs-wangchong/TypeInfer-Replication/releases/tag/v1.0)

### TypeGen

Clone TypeGen and install its dependencies, including HiTyper, Jieba,
`fastbm25`, and `timeout-decorator`. Use a current OpenAI Python SDK with
`from openai import OpenAI`. Set `OPENAI_API_KEY` in the model environment.
The command submits test code slices and training demonstrations to the chosen
Chat Completions model, which must support multiple response choices and the
sampling parameters. Requests incur API usage. Use a small pilot before
requesting the default 50 samples per slot at scale.

Prepare a training-only artifact directory with the four files below. Use the
published TypeGen training data or rebuild the files following its guide. Audit
the training repositories for overlap with the selected CrossDomain sources.

- `trainset_staticsliced_hop3.json`
- `trainset_transformed.json`
- `trainset_usertypes.json`
- `trainset_cots_hop3.json`

This adapter calls TypeGen's static slicer and prompt builder, retrieves five
training demonstrations by BM25, and ranks the valid final backtick-delimited
types by vote count. The receipt identifies the API model you selected and the
raw results include the model returned by the API. Treat a run with a different
underlying model as a TypeGen configuration for this dataset.

```sh
python benchmarks/cdtypes4py/generate_candidates.py --dataset data/cdtypes/sources --targets data/cdtypes/pilot-targets.json --output data/cdtypes/pilot-typegen typegen --upstream /path/to/TypeGen --training-dir /path/to/typegen-training-data --chat-model YOUR_MODEL_ID
```

[TypeGen new-dataset preparation](https://github.com/JohnnyPeng18/TypeGen#new-dataset)

## Outputs for TypeCare

Each complete domain export is
`<output>/<domain>/prediction/<Model>/transformed_result.json`. Its
`repo_name` is `owner/repository`, relative to that domain's `repos/`
directory. TypeT5 writes one record per function. TIGER and TypeGen write
one record per labeled slot. The single-slot type categories use a syntactic
heuristic. The main-table Exact and Base metrics do not require these categories.

Keep `run_report.json`, the target manifest, and `raw_predictions.json` with
each run. A domain with missing or invalid candidates has a nonzero exit status
and uses `partial_result.json` if there are any valid records. Resolve the
failures before comparing rankings on the frozen sample. This stage produces
baseline candidates.

## Apply TypeCare to the TypeT5 smoke test

Run this from the TypeCare container with Pyright installed and the two TypeT5
similarity models extracted under `prediction/typesim_model/`.

```sh
python -u benchmarks/cdtypes4py/run_typecare.py --dataset data/cdtypes/sources --targets data/cdtypes/pilot-targets.json --predictions data/cdtypes/pilot-typet5-target-file --output data/cdtypes/pilot-typecare
```

Use a fresh output path for another run. The script stages private copies of
the selected projects, runs the original TypeT5 pre-analysis and re-ranker,
and verifies that each function has ten candidate reports and a completed
ranking. Pass `--domain web` or `--domain scientific` to run one domain.

Under each domain in the output directory, `data/TypeT5/` holds the Pyright
diagnostics. `ranked_predictions.json` contains the before and after rankings,
and `metrics.json` reports the number of matching annotation slots at
Exact and Base Top-1, Top-3, and Top-5. The target-file baseline is intended
for checking the pipeline and its results should be labeled with that scope.

Print the original evaluator's tables for the completed CrossDomain results:

```sh
python benchmarks/cdtypes4py/evaluate.py --results data/cdtypes/pilot-typecare
```

Pass `--domain web` or `--domain scientific` to print one domain. The evaluator
reads saved rankings and uses the same layout and relative-improvement rounding
as the original tables. Relative improvement is shown as `N/A` when the
baseline is zero. The categorized table in the original evaluator uses TIGER
and TypeGen, so it has no rows in this TypeT5-only run.
