"""Single-slot inference using the upstream TIGER and TypeGen implementations."""

import ast
from collections import Counter, defaultdict
from copy import deepcopy
import importlib.util
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from extract_targets import RETURN, direct_functions, load_json, read_tree
from generate_candidates import type_text


MASK = "<extra_id_0>"
HOP = 3
DEMO_COUNT = 5


def project_files(repo, targets):
    by_file = defaultdict(list)
    for target in targets:
        by_file[target["file"]].append(target)
    for file, selected in by_file.items():
        source = repo / file
        if not source.resolve().is_relative_to(repo.resolve()) or source.is_symlink():
            raise ValueError(f"Invalid target file: {source}")
        tree = read_tree(source)
        functions = {(qualified, node.lineno): node for qualified, node in direct_functions(tree)}
        items = []
        for target in selected:
            node = functions[(target["target"], target["line"])]
            for parameter in node.args.args:
                if parameter.arg in target["labels"]:
                    parameter.annotation = None
            if RETURN in target["labels"]:
                node.returns = None
            items.append((target, node))
        yield source, tree, items


def visible_types(repo, source, tree):
    from hityper.usertype_finder import UsertypeFinder

    finder = UsertypeFinder(source.resolve().as_posix(), repo.resolve().as_posix(), True)
    types, _ = finder.run(tree)
    names = {item[0] for item in types["init"]}
    names.update(item[2] for section in ("direct", "indirect") for item in types[section])
    return sorted(name for name in names if name)


class CleanTIGERInput(ast.NodeTransformer):
    def visit_arg(self, node):
        node.annotation = None
        return node

    def visit_FunctionDef(self, node):
        node.returns = None
        if ast.get_docstring(node, clean=False) is not None:
            node.body = node.body[1:] or [ast.Pass()]
        return self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_AnnAssign(self, node):
        if node.value is None:
            return ast.Pass()
        return ast.Assign(targets=[node.target], value=self.visit(node.value))


def tiger_input(node, slot):
    masked = ast.fix_missing_locations(CleanTIGERInput().visit(deepcopy(node)))
    sentinel = ast.Name(id=MASK, ctx=ast.Load())
    if slot == RETURN:
        masked.returns = sentinel
    else:
        parameter = next(item for item in masked.args.args if item.arg == slot)
        parameter.annotation = sentinel
    code = ast.unparse(masked)
    if code.count(MASK) != 1:
        raise ValueError("TIGER input must contain exactly one model mask")
    return code


def fit_tiger_input(tokenizer, code):
    tokens = tokenizer.encode(code, add_special_tokens=False)
    limit = min(tokenizer.model_max_length, 512) - tokenizer.num_special_tokens_to_add(pair=False)
    sentinel = tokenizer.convert_tokens_to_ids(MASK)
    if tokens.count(sentinel) != 1:
        raise ValueError("TIGER tokenizer did not recognize the model mask")
    if len(tokens) <= limit:
        return code
    position = tokens.index(sentinel)
    start = max(0, position - limit // 2)
    window = tokenizer.decode(tokens[start:start + limit], skip_special_tokens=False)
    checked = tokenizer.encode(window, add_special_tokens=False, truncation=True, max_length=limit)
    if checked.count(sentinel) != 1:
        raise ValueError("TIGER mask was lost when truncating the input")
    return window


def build_tiger(args):
    import torch

    upstream = args.upstream.resolve()
    if not (upstream / "typeinfer" / "model.py").is_file():
        raise ValueError(f"Expected a TIGER source checkout at {upstream}")
    for checkpoint in (args.generation_checkpoint, args.similarity_checkpoint):
        if not checkpoint.is_file():
            raise ValueError(f"Missing TIGER checkpoint: {checkpoint}")
    sys.path.insert(0, str(upstream))
    from typeinfer.model import GenerationModel, InferenceModel, SimilarityModel

    device = args.device
    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    generator = GenerationModel(ckpt_path=str(args.generation_checkpoint.resolve()), device=device)
    similarity = SimilarityModel(
        ckpt_path=str(args.similarity_checkpoint.resolve()), embedding_mode="avg", device=device,
    )
    model = InferenceModel(generator, similarity)

    def generate(repo, targets):
        results = defaultdict(dict)
        details = defaultdict(dict)
        for source, tree, items in project_files(repo, targets):
            usertypes = visible_types(repo, source, tree)
            for target, node in items:
                for slot in target["labels"]:
                    try:
                        code = tiger_input(node, slot)
                        code = fit_tiger_input(generator.tokenizer, code)
                        with torch.inference_mode():
                            generation, rankings, _, _, _ = model.infer(
                                [code], [usertypes], alpha=0.5, gen_k=5, gen_max_len=30,
                                gen_batch_size=1, rank_batch_size=16,
                            )
                        ranking = sorted(rankings[0], key=lambda pair: (-pair[1], pair[0]))
                        results[target["id"]][slot] = [[name] for name, _ in ranking[:10]]
                        details[target["id"]][slot] = {
                            "generated": generation[0], "ranking": ranking, "visible_types": usertypes,
                        }
                    except Exception as error:
                        results[target["id"]][slot] = str(error)
                        details[target["id"]][slot] = {"error": str(error)}
        return results, details

    return generate


def load_typegen(upstream):
    package = upstream / "typegen"
    entry_point = package / "typegen.py"
    if not entry_point.is_file():
        raise ValueError(f"Expected a TypeGen source checkout at {upstream}")
    sys.path.insert(0, str(package))
    spec = importlib.util.spec_from_file_location("cdtypes_upstream_typegen", entry_point)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rank_typegen(completions):
    votes = Counter()
    for completion in completions:
        for candidate in reversed(re.findall(r"`([^`\n]+)`", completion)):
            parsed = type_text(candidate)
            if parsed is not None:
                votes[parsed] += 1
                break
    return votes.most_common(10)


def prepare_typegen_demos(training_dir):
    from fastbm25 import fastbm25
    import jieba

    source = load_json(training_dir / f"trainset_staticsliced_hop{HOP}.json")
    metadata = load_json(training_dir / "trainset_transformed.json")
    usertypes = load_json(training_dir / "trainset_usertypes.json")
    explanations = load_json(training_dir / f"trainset_cots_hop{HOP}.json")

    def tokenize_code(code, name):
        return tuple(token for token in jieba.cut(f"{code} {name}") if not token.isspace())

    demo_by_tokens = {}
    for key, code in source.items():
        if key not in metadata or key not in usertypes or key not in explanations:
            continue
        name, label, *_ = metadata[key]
        scope = key.rsplit("--", 1)[-1]
        if scope not in {"arg", "return", "local"} or not label:
            continue
        demo = {"scope": scope, "name": name, "processed_gttype": label, "cot": explanations[key]}
        demo_by_tokens.setdefault(tokenize_code(code, name), (key, demo, code, usertypes[key][1]))
    if len(demo_by_tokens) < DEMO_COUNT:
        raise ValueError(f"TypeGen needs at least {DEMO_COUNT} complete demonstrations")
    index = fastbm25([list(tokens) for tokens in demo_by_tokens])

    def retrieve(code, name):
        ranked = index.top_k_sentence(list(tokenize_code(code, name)), k=DEMO_COUNT)
        return [demo_by_tokens[tuple(row[0])] for row in reversed(ranked)]

    return retrieve


def build_typegen(args):
    from openai import OpenAI

    upstream = load_typegen(args.upstream.resolve())
    from ast_operation import StaticSlicer

    retrieve = prepare_typegen_demos(args.training_dir)
    client = OpenAI()

    def generate(repo, targets):
        results = defaultdict(dict)
        details = defaultdict(dict)
        with TemporaryDirectory(prefix="cdtypes-typegen-") as temporary:
            for source, tree, items in project_files(repo, targets):
                usertypes = visible_types(repo, source, tree)
                masked_file = Path(temporary) / source.name
                masked_source = ast.unparse(tree) + "\n"
                masked_file.write_text(masked_source, encoding="utf-8")
                for target, _ in items:
                    owner, _, method = target["target"].rpartition(".")
                    location = f"{method}@{owner or 'global'}"
                    for slot in target["labels"]:
                        name = method if slot == RETURN else slot
                        query = {"name": name, "scope": "return" if slot == RETURN else "arg"}
                        try:
                            code = StaticSlicer().run(str(masked_file), name, query["scope"], location,
                                                      forward_hop=HOP)
                            if not code or code == masked_source:
                                raise ValueError("TypeGen's slicer could not produce a target slice")
                            demos = retrieve(code, name)
                            if len(demos) != DEMO_COUNT:
                                raise ValueError(f"TypeGen retrieved {len(demos)} of {DEMO_COUNT} demonstrations")
                            prompt = "".join(upstream.construct_cot_prompt(
                                demo, demo_code, usertypes=demo_types, mode="Auto",
                            ) for _, demo, demo_code, demo_types in demos)
                            prompt += upstream.construct_cot_prompt(
                                query, code, omit_type=True, usertypes=usertypes, mode="Auto",
                            )
                            response = client.chat.completions.create(
                                model=args.chat_model, n=args.samples, temperature=1, max_tokens=128,
                                messages=[{"role": "user", "content": prompt}],
                            )
                            completions = [choice.message.content or "" for choice in response.choices]
                            ranks = rank_typegen(completions)
                            results[target["id"]][slot] = [[name] for name, _ in ranks]
                            details[target["id"]][slot] = {
                                "model": response.model, "demos": [demo[0] for demo in demos],
                                "completions": completions, "vote_ranking": ranks,
                            }
                        except Exception as error:
                            results[target["id"]][slot] = str(error)
                            details[target["id"]][slot] = {"error": str(error)}
        return results, details

    return generate
