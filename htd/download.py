"""Re-downloads the authors' public dataset (Zenodo, DOI 10.5281/zenodo.11035341).

The Verilog files are already committed under data/raw/zenodo; this is only needed
to rebuild that folder from the original record.
"""

import time
import zipfile
from pathlib import Path

import requests

from htd import config

RECORD_ID = "11035341"
API_URL = f"https://zenodo.org/api/records/{RECORD_ID}"


def _fetch(url: str, destination: Path, retries: int = 5) -> None:
    for attempt in range(1, retries + 1):
        try:
            partial = destination.with_suffix(destination.suffix + ".part")
            with requests.get(url, stream=True, timeout=(30, 300)) as response:
                response.raise_for_status()
                with open(partial, "wb") as handle:
                    for chunk in response.iter_content(chunk_size=1 << 16):
                        handle.write(chunk)
            partial.replace(destination)
            return
        except requests.RequestException as exc:
            if attempt == retries:
                raise RuntimeError(f"Could not download {url}: {exc}") from exc
            time.sleep(10 * attempt)


def download(output_dir: Path = None) -> int:
    """Downloads and extracts the archives. Returns the number of .v files present."""
    output_dir = Path(output_dir or config.DATA_DIR / "zenodo")
    output_dir.mkdir(parents=True, exist_ok=True)
    response = requests.get(API_URL, timeout=60)
    response.raise_for_status()
    for entry in response.json().get("files", []):
        name = Path(entry.get("key") or entry.get("filename")).name
        destination = output_dir / name
        if destination.suffix != ".zip":
            continue
        print(f"[Download] {name}")
        _fetch(entry["links"].get("self") or entry["links"]["download"], destination)
        with zipfile.ZipFile(destination) as archive:
            archive.extractall(output_dir / destination.stem)
        destination.unlink()
    return len(list(output_dir.rglob("*.v")))
