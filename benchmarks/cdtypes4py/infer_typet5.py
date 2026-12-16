"""TypeT5 double-traversal inference and joint beam export."""

import asyncio
from collections import defaultdict
from functools import partial
from pathlib import Path

from extract_targets import RETURN, source_files


def project_with_masked_targets(cst, project, targets):
    from typet5.static_analysis import ProjectPath, PythonModule, PythonProject

    by_module = defaultdict(dict)
    for target in targets:
        file = Path(target["file"])
        module = PythonProject.rel_path_to_module_name(file)
        if project.module2src_file.get(module) != file:
            raise ValueError(f"TypeT5 could not uniquely resolve {file}")
        by_module[module][target["target"]] = target

    class MaskSelectedSignatures(cst.CSTTransformer):
        def __init__(self, target_map):
            self.target_map = target_map
            self.classes = []
            self.masked = set()

        def visit_ClassDef(self, node):
            self.classes.append(node.name.value)

        def leave_ClassDef(self, original_node, updated_node):
            self.classes.pop()
            return updated_node

        def visit_FunctionDef(self, node):
            return False

        def leave_FunctionDef(self, original_node, updated_node):
            name = ".".join([*self.classes, original_node.name.value])
            if name not in self.target_map:
                return updated_node
            if name in self.masked:
                raise ValueError(f"TypeT5 found duplicate definitions for {name}")
            slots = self.target_map[name]["labels"].keys()
            params = updated_node.params
            masked = {param.name.value for param in params.params if param.name.value in slots}
            if RETURN in slots and updated_node.returns is not None:
                masked.add(RETURN)
            if masked != set(slots):
                raise ValueError(f"TypeT5 signature does not match the recorded slots of {name}")
            self.masked.add(name)
            params = params.with_changes(params=[
                param.with_changes(annotation=None) if param.name.value in slots else param
                for param in params.params
            ])
            return updated_node.with_changes(
                params=params, returns=None if RETURN in slots else updated_node.returns,
            )

    paths = {}
    slot_order = {}
    for module_name, target_map in by_module.items():
        transformer = MaskSelectedSignatures(target_map)
        module = project.modules[module_name].tree.visit(transformer)
        if transformer.masked != target_map.keys():
            raise ValueError(f"TypeT5 could not mask {target_map.keys() - transformer.masked}")
        masked = PythonModule.from_cst(module, module_name)
        project.modules[module_name] = masked
        functions = {elem.path: elem for elem in masked.all_funcs()}
        for name, target in target_map.items():
            path = ProjectPath(module_name, name)
            signature = functions[path].get_signature()
            missing = [name for name, annotation in signature.params.items() if annotation is None]
            if signature.returns is None:
                missing.append(RETURN)
            if not target["labels"].keys() <= set(missing):
                raise ValueError(f"TypeT5 excludes a recorded slot of {path}")
            paths[target["id"]] = path
            slot_order[target["id"]] = missing
    return paths, slot_order


def select_slots(decoded, missing, labels):
    if any(len(vector) != len(missing) for vector in decoded):
        raise ValueError("TypeT5 candidate width does not match the model masks")
    params = [*[name for name in labels if name != RETURN], RETURN]
    return [
        [str(vector[missing.index(name)]) if name in labels else None for name in params]
        for vector in decoded
    ]


def generation_options(args, count, ranked):
    return {
        "do_sample": False if ranked else args.do_sample,
        "num_beams": max(10, count) if ranked else args.num_beams or 1,
        "num_beam_groups": 1 if ranked else args.num_beam_groups or 1,
        "diversity_penalty": 0.0 if ranked else args.diversity_penalty or 0.0,
        "num_return_sequences": count,
        "length_penalty": args.length_penalty,
        "renormalize_logits": True,
        **({"top_p": args.top_p} if args.do_sample and not ranked else {}),
    }


def predict_batch(wrapper, batch, num_return_sequences=None, *, ranked=False):
    from typet5.data import output_ids_as_types

    count = num_return_sequences or 1
    labels = batch["n_labels"].tolist()
    options = generation_options(wrapper.args, count, ranked)
    limit = wrapper.args.tokens_per_type * max(labels) + wrapper.args.slack_tokens
    token_ids = wrapper.model.generate(
        inputs=batch["input_ids"].to(wrapper.model.device), max_length=limit, **options,
    ).cpu()
    if len(token_ids) != len(labels) * count:
        raise ValueError("TypeT5 returned an unexpected number of beams")
    return [
        output_ids_as_types(tokens, labels[index // count])
        for index, tokens in enumerate(token_ids)
    ], token_ids


def target_file_inputs(cst, project, paths, targets, pre_args, ctx_args):
    from typet5.function_dataset import ctx_modules_for_elem, mk_preamble, reformat_elems
    from typet5.function_decoding import construct_model_inputs
    from typet5.static_analysis import UsageAnalysis
    from typet5.utils import SpecialNames

    analysis = UsageAnalysis(project, pre_args.add_override_usages, pre_args.add_implicit_rel_imports)
    mask = cst.Annotation(cst.Name(SpecialNames.TypeMask))
    chunks = {}
    orders = {}
    preambles = {}
    for target in targets:
        path = paths[target["id"]]
        elem = analysis.get_func(path)
        signature = elem.get_signature()
        names = [name for name in signature.params if name in target["labels"]]
        for name in names:
            signature.params[name] = mask
        if RETURN in target["labels"]:
            signature.returns = mask
            names.append(RETURN)
        if path.module not in preambles:
            preambles[path.module] = mk_preamble(project.modules[path.module].tree, pre_args)
        preamble, tokens = preambles[path.module]
        left, right = ctx_modules_for_elem(elem, analysis, pre_args, {})
        main = cst.Module(reformat_elems(
            [elem], analysis.path2class, {path: signature}, keep_body_types=True,
        ))
        model_inputs = construct_model_inputs(main, left, right, preamble, tokens, ctx_args)
        if len(model_inputs) == 1:
            chunks[path] = model_inputs[0]
        orders[target["id"]] = names
    return chunks, orders


def build_backend(args):
    import libcst
    import torch
    from typet5.function_decoding import DecodingOrders, PreprocessArgs, RolloutCtx
    from typet5.model import ModelWrapper
    from typet5.static_analysis import PythonProject

    device = args.device
    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    local = Path(args.checkpoint)
    wrapper = ModelWrapper.load(local.resolve()) if local.is_dir() else ModelWrapper.load_from_hub(args.checkpoint)
    wrapper.to(torch.device(device))
    wrapper.model.eval()
    wrapper.predict_on_batch = partial(predict_batch, wrapper)
    rollout_context = RolloutCtx(model=wrapper)

    def generate(repo, targets):
        root = repo.resolve()
        print(f"TypeT5: preparing {repo.name} ({args.context} context)", flush=True)
        tracked = ({target["file"] for target in targets} if args.context == "target-file"
                   else set(source_files(root)))
        project = PythonProject.parse_from_root(
            root, discard_bad_files=True,
            file_filter=lambda path: path.relative_to(root).as_posix() in tracked,
        )
        paths, slot_order = project_with_masked_targets(libcst, project, targets)
        pre_args = PreprocessArgs()
        if args.context == "target-file":
            chunks, slot_order = target_file_inputs(
                libcst, project, paths, targets, pre_args, wrapper.args.ctx_args,
            )
        else:
            rollout = asyncio.run(rollout_context.run_on_project(
                project, pre_args, DecodingOrders.DoubleTraversal(), concurrency=args.workers,
            ))
            chunks = rollout.elem2inputs
        results = {}
        details = {}
        for target in targets:
            target_id = target["id"]
            path = paths[target_id]
            slots = slot_order[target_id]
            chunk = chunks.get(path)
            if chunk is None or chunk["n_labels"] != len(slots):
                details[target_id] = {"error": "TypeT5 did not retain one input chunk covering the full signature"}
                continue
            batch = {
                key: torch.tensor([chunk[key]]) for key in ("input_ids", "labels", "n_labels")
            }
            with torch.inference_mode():
                decoded, _ = predict_batch(wrapper, batch, num_return_sequences=10, ranked=True)
            results[target_id] = {None: select_slots(decoded, slots, target["labels"])}
            details[target_id] = {"model_slot_order": slots,
                                  "joint_beams": [[str(typ) for typ in beam] for beam in decoded]}
        return results, details

    return generate
