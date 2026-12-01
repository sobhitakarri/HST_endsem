"""Two-stage cascade: a calibrated classifier screens, uncertain files go to the LLM.

  p < low          -> clean   (no LLM call)
  p >= high        -> trojan  (no LLM call)
  low <= p < high  -> use the LLM verdict

Stage 2 uses only real cached responses. Designs without a cached answer are left
out of the evaluation. An unparsed answer counts as "trojan" (flag for review).
"""

import time

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import AdaBoostClassifier

from htd import config
from htd.dataset import load_dataset, matched_mask
from htd.llm import join_predictions
from htd.ml import make_pipeline, splits
from htd.stats import mcnemar_exact, metrics, save_json

WINDOWS = [
    ("ML only", 0.5, 0.5),
    ("Narrow", 0.4, 0.6),
    ("Balanced", 0.3, 0.7),
    ("Wide", 0.2, 0.8),
    ("Conservative", 0.1, 0.9),
    ("LLM only", 0.0, float("inf")),
]


def calibrated_oof_probabilities(df: pd.DataFrame, n_splits: int = 5) -> np.ndarray:
    """Family-grouped out-of-fold P(trojan) from sigmoid-calibrated AdaBoost."""
    y = df["label"].to_numpy()
    probabilities = np.zeros(len(df))
    for train, test in splits(df, "grouped", n_splits):
        classifier = CalibratedClassifierCV(
            AdaBoostClassifier(n_estimators=100, random_state=config.SEED),
            method="sigmoid",
            # Calibration folds must also keep families together.
            cv=splits(df.iloc[train].reset_index(drop=True), "grouped", 3),
        )
        pipe = make_pipeline(classifier, oversample=False)
        pipe.fit(df["code"].iloc[train], y[train])
        probabilities[test] = pipe.predict_proba(df["code"].iloc[test])[:, 1]
    return probabilities


def route(probability: np.ndarray, llm_pred: np.ndarray, low: float, high: float):
    """Returns (predictions, boolean mask of files sent to the LLM)."""
    probability = np.asarray(probability)
    routed = (probability >= low) & (probability < high)
    screened = (probability >= high).astype(int)
    return np.where(routed, np.asarray(llm_pred), screened), routed


def run(cache=config.DEFAULT_LLM_CACHE, level: str = "paper") -> dict:
    df = load_dataset(level)
    started = time.time()
    df["probability"] = calibrated_oof_probabilities(df)
    seconds_per_file = (time.time() - started) / len(df)
    df["matched"] = matched_mask(df)

    covered = join_predictions(df, cache)
    covered = covered[covered["matched"]].reset_index(drop=True)
    if covered.empty:
        raise RuntimeError(f"No cached LLM responses for matched designs in {cache}")
    y = covered["label"].to_numpy()
    llm_pred = covered["llm_pred"].fillna(1).astype(int).to_numpy()
    latency = covered["llm_latency_s"].to_numpy(dtype=float)

    rows, predictions = [], {}
    for name, low, high in WINDOWS:
        pred, routed = route(covered["probability"], llm_pred, low, high)
        predictions[name] = pred
        calls = int(routed.sum())
        rows.append({
            "window": name, "low": low, "high": min(high, 1.0), **metrics(y, pred),
            "llm_calls": calls,
            "llm_calls_saved_pct": round(100 * (1 - calls / len(y)), 1),
            "seconds": round(float(seconds_per_file * len(y) + latency[routed].sum()), 1),
        })

    table = pd.DataFrame(rows)
    table.to_csv(config.RESULTS_DIR / "cascade.csv", index=False)
    result = {
        "cache_file": cache.name,
        "designs_evaluated": int(len(y)),
        "matched_designs": int(df["matched"].sum()),
        "always_trojan": metrics(y, np.ones(len(y), dtype=int)),
        "windows": rows,
        "mcnemar_balanced_vs_llm_only": mcnemar_exact(
            y, predictions["Balanced"], predictions["LLM only"]
        ),
        "mcnemar_balanced_vs_ml_only": mcnemar_exact(
            y, predictions["Balanced"], predictions["ML only"]
        ),
        "note": "Thresholds are illustrative and were not tuned on a separate split.",
    }
    save_json(result, config.RESULTS_DIR / "cascade.json")
    return result
