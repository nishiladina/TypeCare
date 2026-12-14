"""Download a separate pinned benchmark archive and verify it before use.

The damaged original archive is never overwritten. Uses only Python's standard
library plus the zstd command for the archive integrity check. Stops on any error.
"""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time
import urllib.request


ROOT = Path(__file__).resolve().parent.parent
REVISION = "668e5bd16897b0211305872b3802488a7a64291a"
EXPECTED_BYTES = 7192943683
EXPECTED_SHA256 = "2fe621b4ad4fbfd0e79df644b17317b07a168335cb862be819b5bbfc42e99b87"
URL = ("https://huggingface.co/datasets/marinelay/TypeCare-Datasets/resolve/"
       + REVISION + "/ManyTypes4Py.tar.zst?download=true")
DESTINATION = ROOT / "ManyTypes4Py.verified.tar.zst"
PARTIAL = ROOT / "ManyTypes4Py.verified.tar.zst.part"
RECEIPT_PATH = ROOT / "output/replication/download_verification.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resume", action="store_true",
                        help="Explicitly resume the separate partial copy; always verify the full checksum")
    args = parser.parse_args()
    if DESTINATION.exists():
        raise FileExistsError("Verified destination already exists; refusing overwrite")
    if PARTIAL.exists() and not args.resume:
        raise FileExistsError("Partial file exists; use --resume explicitly")
    if not shutil.which("zstd"):
        raise RuntimeError("zstd is required for verification")
    if shutil.disk_usage(ROOT).free < EXPECTED_BYTES + 2 * 1024 ** 3:
        raise RuntimeError("Insufficient free space for this fresh download")

    digest = hashlib.sha256()
    count = 0
    started = last = time.monotonic()
    if PARTIAL.exists():
        print("Hashing existing partial copy before resuming...", flush=True)
        with PARTIAL.open("rb") as existing:
            while chunk := existing.read(1024 * 1024):
                digest.update(chunk)
                count += len(chunk)
    if count > EXPECTED_BYTES:
        raise RuntimeError("Partial file is larger than the expected archive")
    if count < EXPECTED_BYTES:
        headers = {"User-Agent": "TypeCare-replication/1.0"}
        offset = count
        if offset:
            headers["Range"] = f"bytes={offset}-"
        request = urllib.request.Request(URL, headers=headers)
        print(f"Downloading over HTTPS from byte {offset}. Original archive remains untouched.", flush=True)
        with urllib.request.urlopen(request, timeout=120) as response:
            if offset:
                expected_range = f"bytes {offset}-{EXPECTED_BYTES - 1}/{EXPECTED_BYTES}"
                if response.status != 206 or response.headers.get("Content-Range") != expected_range:
                    raise RuntimeError("Server did not confirm the exact requested byte range; refusing append")
            elif response.status != 200:
                raise RuntimeError(f"Unexpected HTTP status: {response.status}")
            with PARTIAL.open("ab" if offset else "xb") as target:
                while chunk := response.read(1024 * 1024):
                    target.write(chunk)
                    digest.update(chunk)
                    count += len(chunk)
                    if count > EXPECTED_BYTES:
                        raise RuntimeError("Downloaded more bytes than expected")
                    now = time.monotonic()
                    if now - last >= 15:
                        print(f"Downloaded {count / 1e9:.2f} / {EXPECTED_BYTES / 1e9:.2f} GB "
                              f"({count / EXPECTED_BYTES:.1%}), elapsed {now - started:.0f}s", flush=True)
                        last = now

    actual_hash = digest.hexdigest()
    if count != EXPECTED_BYTES or actual_hash != EXPECTED_SHA256:
        raise RuntimeError(f"Verification failed: bytes={count}, SHA256={actual_hash}")
    print("SHA-256 matches the dataset publisher. Checking zstd integrity...", flush=True)
    subprocess.run(["zstd", "-t", "--", str(PARTIAL)], check=True)
    PARTIAL.rename(DESTINATION)
    receipt = {
        "dataset": "marinelay/TypeCare-Datasets", "revision": REVISION,
        "archive": DESTINATION.name, "bytes": count, "sha256": actual_hash,
        "zstd_integrity": "passed", "seconds": round(time.monotonic() - started, 1),
    }
    receipt_path = RECEIPT_PATH
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    with receipt_path.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2)
    print(json.dumps(receipt, indent=2), flush=True)


if __name__ == "__main__":
    main()
