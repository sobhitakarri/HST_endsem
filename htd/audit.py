"""Confound audit: how much of the detection score is not about trojan logic?

1. Provenance  a rule that only knows which repository a file came from.
2. Sibling leakage  plain vs family-grouped cross-validation.
3. Matched families  only families with both clean and trojan versions, repeated at
   every sanitisation level, with a code-length-only control. With few clean files
   the score depends on the fold assignment, so it is averaged over several seeds.
4. Residual tokens  words that survive sanitisation and occur only in trojans.
"""

import collections
import re
from functools import partial
from typing import Dict

import numpy as np
import pandas as pd
from sklearn.ensemble import AdaBoostClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import matthews_corrcoef

from htd import config
from htd.dataset import load_dataset, matched_mask, summary
from htd.ml import oof_predict, splits
from htd.sanitizer import LEVELS, PLACEHOLDER_RE
from htd.stats import cluster_bootstrap, metrics, save_json

CONTROL_SEEDS = tuple(range(10))
_LITERAL_OR_NAME_RE = re.compile(r"(\d+'[bodhBODH]\w+)|([A-Za-z_]\w*)")


def _adaboost():
    return AdaBoostClassifier(n_estimators=100, random_state=config.SEED)


def provenance_baseline(df: pd.DataFrame, n_splits: int = 5) -> dict:
    """Predicts each file as the majority label of its source repository.

    Majorities come from the training folds only; code content is never read.
    """
    y = df["label"].to_numpy()
    pred = np.zeros(len(df), dtype=int)
    for train, test in splits(df, "grouped", n_splits):
        majority = df.iloc[train].groupby("source")["label"].mean().ge(0.5).astype(int)
        overall = int(y[train].mean() >= 0.5)
        pred[test] = df.iloc[test]["source"].map(majority).fillna(overall).astype(int)
    return metrics(y, pred)


def sibling_leakage(df: pd.DataFrame, seeds=(0, 1, 2)) -> dict:
    out: Dict[str, dict] = {}
    for protocol in ("stratified", "grouped"):
        runs = [
            metrics(df["label"], oof_predict(df, _adaboost, protocol=protocol, seed=s))
            for s in seeds
        ]
        out[protocol] = {
            "accuracy": round(float(np.mean([r["accuracy"] for r in runs])), 2),
            "mcc": round(float(np.mean([r["mcc"] for r in runs])), 4),
            "accuracy_per_seed": [r["accuracy"] for r in runs],
        }
    out["accuracy_gap"] = round(out["stratified"]["accuracy"] - out["grouped"]["accuracy"], 2)
    return out


def _length_only(df: pd.DataFrame, seed: int) -> np.ndarray:
    features = np.array(
        [[len(c), len(c.splitlines())] for c in df["code"]], dtype=float
    )
    y = df["label"].to_numpy()
    pred = np.zeros(len(df), dtype=int)
    for train, test in splits(df, "grouped", 5, seed):
        model = LogisticRegression(class_weight="balanced", max_iter=2000)
        scale = features[train].std(axis=0) + 1e-9
        model.fit(features[train] / scale, y[train])
        pred[test] = model.predict(features[test] / scale)
    return pred


def _average_metrics(y: np.ndarray, predictions: list) -> dict:
    runs = [metrics(y, p) for p in predictions]
    keys = ("accuracy", "balanced_acc", "trojan_recall", "clean_recall", "precision", "f1", "mcc")
    out = {k: round(float(np.mean([r[k] for r in runs])), 4 if k == "mcc" else 2) for k in keys}
    out["mcc_seed_range"] = [min(r["mcc"] for r in runs), max(r["mcc"] for r in runs)]
    return out


def matched_controls(seeds=CONTROL_SEEDS) -> dict:
    """AdaBoost restricted to matched families, at each sanitisation level.

    Every figure is the mean over `seeds` fold assignments. The interval resamples
    design families and recomputes that mean.
    """
    frames = {level: load_dataset(level) for level in LEVELS}
    mask = matched_mask(frames["paper"]).to_numpy()
    matched = {level: frame[mask].reset_index(drop=True) for level, frame in frames.items()}
    base = matched["paper"]
    y, groups = base["label"].to_numpy(), base["group"].to_numpy()

    predictions = {
        "always_trojan": [np.ones(len(y), dtype=int)],
        "length_only": [_length_only(base, s) for s in seeds],
    }
    for level in LEVELS:
        predictions[level] = [oof_predict(matched[level], _adaboost, seed=s) for s in seeds]

    def mean_mcc(name, idx):
        return np.mean([matthews_corrcoef(y[idx], p[idx]) for p in predictions[name]])

    def interval(statistic):
        return cluster_bootstrap(
            groups, lambda idx: statistic(idx) if len(np.unique(y[idx])) > 1 else None
        )

    results = {
        name: {**_average_metrics(y, preds), "mcc_95ci": interval(partial(mean_mcc, name))}
        for name, preds in predictions.items()
    }

    def mcc_drop(idx):
        return mean_mcc("paper", idx) - mean_mcc("masked", idx)

    return {
        "n": int(len(y)),
        "clean": int((y == 0).sum()),
        "trojan": int((y == 1).sum()),
        "families": int(base["group"].nunique()),
        "seeds": len(seeds),
        "controls": results,
        "mcc_drop_paper_to_masked": {
            "estimate": round(results["paper"]["mcc"] - results["masked"]["mcc"], 4),
            "ci95": interval(mcc_drop),
        },
    }


def residual_tokens(min_trojan_files: int = 8, top: int = 15) -> dict:
    """Constants and name fragments that occur only in trojan files, per level."""
    out = {}
    for level in ("paper", "scrubbed"):
        df = load_dataset(level)
        counts = {0: collections.Counter(), 1: collections.Counter()}
        for code, label in zip(df["code"], df["label"]):
            parts = set()
            for literal, identifier in set(_LITERAL_OR_NAME_RE.findall(code)):
                if literal:
                    parts.add(literal.lower())
                else:
                    parts.update(p.lower() for p in identifier.split("_") if len(p) >= 3)
            counts[label].update(parts)
        exclusive = [
            (token, n) for token, n in counts[1].items()
            if counts[0][token] == 0 and n >= min_trojan_files
        ]
        exclusive.sort(key=lambda item: (-item[1], item[0]))
        out[level] = [{"token": t, "trojan_files": n} for t, n in exclusive[:top]]
    scrubbed = load_dataset("scrubbed")
    marked = scrubbed["code"].apply(lambda code: bool(PLACEHOLDER_RE.search(code)))
    out["placeholder_markers_after_scrubbing"] = {
        "trojan_files_with_marker": int((marked & (scrubbed["label"] == 1)).sum()),
        "trojan_files": int((scrubbed["label"] == 1).sum()),
        "clean_files_with_marker": int((marked & (scrubbed["label"] == 0)).sum()),
        "clean_files": int((scrubbed["label"] == 0).sum()),
    }
    return out


def run() -> dict:
    df = load_dataset("paper")
    print("  provenance baseline ...", flush=True)
    result = {"dataset": summary(df), "provenance_baseline": provenance_baseline(df)}
    full = {}
    for level in ("paper", "masked"):
        frame = load_dataset(level)
        full[level] = metrics(frame["label"], oof_predict(frame, _adaboost))
    result["full_dataset_adaboost_grouped"] = full
    print("  sibling leakage ...", flush=True)
    result["sibling_leakage"] = sibling_leakage(df)
    print("  matched-family controls ...", flush=True)
    result["matched_controls"] = matched_controls()
    print("  residual tokens ...", flush=True)
    result["residual_tokens"] = residual_tokens()
    save_json(result, config.RESULTS_DIR / "audit.json")
    return result
