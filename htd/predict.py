"""End-to-end inference: train a final detector and scan new Verilog files.

The detector is trained on the whole dataset. Its quality estimate comes from
family-grouped cross-validation and is stored with the model, so every scan can
show how far the score should be trusted.
"""

import hashlib
from pathlib import Path
from typing import List

import joblib
import numpy as np
from sklearn import __version__ as sklearn_version
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import AdaBoostClassifier

from htd import config
from htd.cascade import calibrated_oof_probabilities
from htd.dataset import load_dataset, matched_mask
from htd.localization import LineScorer
from htd.ml import make_pipeline, splits
from htd.sanitizer import sanitize, sanitize_lines
from htd.stats import metrics

# The paper's own filter. "scrubbed" scores partly on its renaming placeholder, which
# an unseen design would not contain, and "masked" flags most clean designs.
DEFAULT_LEVEL = "paper"


def model_path(level: str) -> Path:
    return config.MODELS_DIR / f"detector_{level}.joblib"


def train(level: str = DEFAULT_LEVEL) -> Path:
    df = load_dataset(level)
    y = df["label"].to_numpy()
    held_out = (calibrated_oof_probabilities(df) >= 0.5).astype(int)
    matched = matched_mask(df).to_numpy()

    classifier = CalibratedClassifierCV(
        AdaBoostClassifier(n_estimators=100, random_state=config.SEED),
        method="sigmoid", cv=splits(df, "grouped", 5),
    )
    pipe = make_pipeline(classifier, oversample=False).fit(df["code"], y)

    bundle = {
        "level": level,
        "pipeline": pipe,
        "scorer": LineScorer(df["code"], y),
        "held_out_all": metrics(y, held_out),
        "held_out_matched": metrics(y[matched], held_out[matched]),
        "trojan_fraction": float(y.mean()),
        "training_hashes": frozenset(df["code_sha256"]),
        "sklearn_version": sklearn_version,
    }
    path = model_path(level)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, path)
    return path


def load_model(level: str = DEFAULT_LEVEL, retrain: bool = False) -> dict:
    """Loads the locally trained model, training it first if needed.

    Only files this project wrote to models/ are loaded: joblib files can execute
    code, so never point this at a model from someone else.
    """
    path = model_path(level)
    if not retrain and path.exists():
        bundle = joblib.load(path)
        if bundle.get("sklearn_version") == sklearn_version and "training_hashes" in bundle:
            return bundle
    return joblib.load(train(level))


def scan_code(code: str, bundle: dict, top_k: int = 5) -> dict:
    lines = sanitize_lines(code, bundle["level"])
    if not lines:
        raise ValueError("No Verilog code left after removing comments and blank lines")
    texts = [text for _, text in lines]
    probability = float(bundle["pipeline"].predict_proba(["\n".join(texts)])[0, 1])
    scores = bundle["scorer"].score(texts)
    original = code.split("\n")
    suspicious = [
        {"line": lines[i][0], "score": round(float(scores[i]), 4),
         "text": original[lines[i][0] - 1].strip()}
        for i in np.argsort(-scores, kind="stable")[:top_k] if scores[i] > 0
    ]
    key = hashlib.sha256(sanitize(code, "paper").encode()).hexdigest()[:16]
    return {
        "in_training_data": key in bundle["training_hashes"],
        "trojan_probability": round(probability, 4),
        "verdict": "SUSPICIOUS" if probability >= 0.5 else "not flagged",
        "suspicious_lines": suspicious,
    }


def scan_paths(paths: List[Path], level: str = DEFAULT_LEVEL, top_k: int = 5,
               retrain: bool = False) -> dict:
    files: List[Path] = []
    for path in paths:
        path = Path(path)
        if path.is_dir():
            files.extend(sorted(p for p in path.rglob("*") if p.suffix in (".v", ".sv")))
        elif path.is_file():
            files.append(path)
        else:
            raise FileNotFoundError(f"No such file or directory: {path}")
    if not files:
        raise FileNotFoundError("No .v or .sv files found")
    bundle = load_model(level, retrain)
    results = []
    for file in files:
        code = file.read_text(encoding="utf-8", errors="ignore")
        try:
            results.append({"file": str(file), **scan_code(code, bundle, top_k)})
        except ValueError as exc:
            results.append({"file": str(file), "error": str(exc)})
    return {
        "level": bundle["level"],
        "held_out_all": bundle["held_out_all"],
        "held_out_matched": bundle["held_out_matched"],
        "trojan_fraction_in_training_data": round(bundle["trojan_fraction"], 3),
        "files": results,
    }
