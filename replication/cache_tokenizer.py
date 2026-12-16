"""Cache only the pinned tokenizer resources needed when TypeT5 imports its parser."""

from pathlib import Path
from huggingface_hub import snapshot_download
from huggingface_hub.constants import HF_HUB_CACHE

REVISION = "02cd2d31bb7c6d0e4d91156167b2de044989c733"
FILES = ["tokenizer_config.json", "added_tokens.json", "vocab.json", "merges.txt", "special_tokens_map.json"]


def main():
    snapshot = Path(snapshot_download("Salesforce/codet5-base", revision=REVISION, allow_patterns=FILES))
    if snapshot.name != REVISION or not all((snapshot / name).is_file() for name in FILES):
        raise ValueError("Pinned tokenizer resources are incomplete")
    # The unmodified TypeT5 import requests the default revision. Bind that local
    # cache alias to this pinned snapshot so offline startup is deterministic.
    refs = Path(HF_HUB_CACHE) / "models--Salesforce--codet5-base/refs"
    refs.mkdir(parents=True, exist_ok=True)
    (refs / "main").write_text(REVISION)
    print(f"Cached tokenizer resources at {REVISION}; no model weights downloaded.")


if __name__ == "__main__":
    main()
