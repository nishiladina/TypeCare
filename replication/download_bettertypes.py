"""Download the pinned BetterTypes4Py archive without touching existing data."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import download_verified_manytypes as downloader

downloader.EXPECTED_BYTES = 1227034764
downloader.EXPECTED_SHA256 = "aacafb23f350618de547050547e387ee5c301ee3a71a2be2347ea766731c6412"
downloader.URL = ("https://huggingface.co/datasets/marinelay/TypeCare-Datasets/resolve/"
                  + downloader.REVISION + "/BetterTypes4Py.tar.zst?download=true")
downloader.DESTINATION = downloader.ROOT / "BetterTypes4Py.verified.tar.zst"
downloader.PARTIAL = downloader.ROOT / "BetterTypes4Py.verified.tar.zst.part"
downloader.RECEIPT_PATH = downloader.ROOT / "output/replication/bettertypes-download-verification.json"

if __name__ == "__main__":
    downloader.main()
