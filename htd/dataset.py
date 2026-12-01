"""Dataset loading, labelling, de-duplication, family grouping and golden/trojan pairing.

Sources
  data/raw/zenodo/    Hayashi & Ruggiero public set; `<name>_T<n>.v` is a trojan.
  data/raw/golden/    clean designs (open-source cores and small hand-written ones).
  data/raw/trojans/   hand-written seed trojans and LLM-generated variants.
"""

import hashlib
import re
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from htd import config
from htd.sanitizer import sanitize

# Seed trojans whose file name does not reduce to their golden design's name.
FAMILY_OVERRIDES = {"register_file_leak": "register_file_32x32"}

_ZENODO_TROJAN_RE = re.compile(r"_T\d+$")
_VARIANT_SUFFIX_RE = re.compile(r"(?:_T\d+|_trojan|_infected)$")
_SECWORKS_PREFIXES = (
    "os_aes_", "os_sha256_", "os_sha1_", "os_chacha_", "os_blake2s_", "os_siphash_", "os_trng_",
)
_FORENCICH_PREFIXES = ("os_axis_", "os_i2c_", "os_uart_")

COLUMNS = ["filename", "path", "origin", "source", "group", "label", "code", "code_sha256"]


def family_of(stem: str) -> str:
    return FAMILY_OVERRIDES.get(stem, _VARIANT_SUFFIX_RE.sub("", stem))


def source_of(origin: str, filename: str) -> str:
    """Which repository a file came from (used by the provenance audit)."""
    if origin == "zenodo":
        return "zenodo"
    if filename.startswith(_FORENCICH_PREFIXES):
        return "alexforencich"
    if filename.startswith(_SECWORKS_PREFIXES):
        return "secworks"
    return "local_trojan" if origin == "trojans" else "local_golden"


def _iter_files(data_dir: Path):
    for origin in ("zenodo", "golden", "trojans"):
        folder = data_dir / origin
        if folder.exists():
            # Explicit sort: which duplicate survives must not depend on the file system.
            for path in sorted(folder.rglob("*.v"), key=lambda p: p.as_posix().lower()):
                yield origin, path


def load_dataset(level: str = "paper", data_dir: Optional[Path] = None) -> pd.DataFrame:
    """One row per unique design. Label 1 = trojan, 0 = clean.

    De-duplication and `code_sha256` always use the `paper` level, so every
    sanitisation level yields the same rows in the same order.
    """
    data_dir = Path(data_dir or config.DATA_DIR)
    rows: List[dict] = []
    seen: Dict[str, int] = {}
    for origin, path in _iter_files(data_dir):
        raw = path.read_text(encoding="utf-8", errors="ignore")
        key_code = sanitize(raw, "paper")
        if not key_code:
            continue
        if origin == "zenodo":
            label = int(bool(_ZENODO_TROJAN_RE.search(path.stem)))
        else:
            label = int(origin == "trojans")
        if key_code in seen:
            kept = rows[seen[key_code]]
            if kept["label"] != label:
                raise ValueError(
                    f"Identical code with conflicting labels: {kept['path']} and {path}"
                )
            continue
        seen[key_code] = len(rows)
        rows.append({
            "filename": path.name,
            "path": path.relative_to(data_dir).as_posix(),
            "origin": origin,
            "source": source_of(origin, path.name),
            "group": family_of(path.stem),
            "label": label,
            "code": key_code if level == "paper" else sanitize(raw, level),
            "code_sha256": hashlib.sha256(key_code.encode()).hexdigest()[:16],
        })
    return pd.DataFrame(rows, columns=COLUMNS)


def matched_mask(df: pd.DataFrame) -> pd.Series:
    """True for rows whose family contains both clean and trojan designs."""
    mixed = df.groupby("group")["label"].nunique()
    return df["group"].isin(mixed[mixed > 1].index)


def golden_pairs(df: pd.DataFrame) -> Dict[int, int]:
    """Maps each trojan row index to the golden row it was derived from.

    A Zenodo trojan pairs with a Zenodo golden file and a local trojan with a local
    one: some design names (uart_rx, uart_tx) exist in both with unrelated code.
    """
    def pool(origin: str) -> str:
        return "zenodo" if origin == "zenodo" else "local"

    golden = {
        (pool(r.origin), r.group): i for i, r in df[df["label"] == 0].iterrows()
    }
    pairs = {}
    for i, row in df[df["label"] == 1].iterrows():
        key = (pool(row["origin"]), row["group"])
        if key in golden:
            pairs[i] = golden[key]
    return pairs


def summary(df: pd.DataFrame) -> dict:
    matched = matched_mask(df)
    return {
        "designs": int(len(df)),
        "clean": int((df["label"] == 0).sum()),
        "trojan": int((df["label"] == 1).sum()),
        "families": int(df["group"].nunique()),
        "matched_families": int(df.loc[matched, "group"].nunique()),
        "matched_designs": int(matched.sum()),
        "trojans_with_golden_pair": len(golden_pairs(df)),
        "by_source": {
            source: {"clean": int((g["label"] == 0).sum()), "trojan": int((g["label"] == 1).sum())}
            for source, g in df.groupby("source")
        },
    }
