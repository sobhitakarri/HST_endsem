"""Metrics, family-clustered bootstrap and exact tests."""

import json
from pathlib import Path
from typing import Callable, Optional, Sequence

import numpy as np
from scipy.stats import beta, binomtest
from sklearn.metrics import (
    accuracy_score, balanced_accuracy_score, confusion_matrix, f1_score,
    matthews_corrcoef, precision_score, recall_score,
)

from htd import config


def metrics(y_true: Sequence[int], y_pred: Sequence[int]) -> dict:
    """Percentages (MCC on its native -1..1 scale) plus the confusion counts."""
    y_true, y_pred = np.asarray(y_true, int), np.asarray(y_pred, int)
    tn, fp, fn, tp = (int(v) for v in confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel())

    def pct(value: float) -> float:
        return round(float(value) * 100, 2)

    two_classes = len(np.unique(y_true)) > 1
    return {
        "n": int(len(y_true)),
        "accuracy": pct(accuracy_score(y_true, y_pred)),
        "balanced_acc": pct(balanced_accuracy_score(y_true, y_pred)) if two_classes else None,
        "trojan_recall": pct(recall_score(y_true, y_pred, zero_division=0)),
        "clean_recall": pct(recall_score(y_true, y_pred, pos_label=0, zero_division=0)),
        "precision": pct(precision_score(y_true, y_pred, zero_division=0)),
        "f1": pct(f1_score(y_true, y_pred, zero_division=0)),
        "mcc": round(float(matthews_corrcoef(y_true, y_pred)), 4),
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
    }


def cluster_bootstrap(
    groups: Sequence[str],
    statistic: Callable[[np.ndarray], Optional[float]],
    n_boot: int = 1000,
    seed: int = config.SEED,
) -> list:
    """95% percentile interval, resampling whole design families with replacement.

    `statistic(indices)` returns None for resamples where it is undefined.
    """
    groups = np.asarray(groups)
    members = [np.flatnonzero(groups == g) for g in np.unique(groups)]
    rng = np.random.RandomState(seed)
    values = []
    for _ in range(n_boot):
        pick = rng.randint(0, len(members), size=len(members))
        value = statistic(np.concatenate([members[i] for i in pick]))
        if value is not None:
            values.append(value)
    if not values:
        return [None, None]
    return [round(float(np.percentile(values, q)), 4) for q in (2.5, 97.5)]


def mcc_ci(y_true, y_pred, groups, n_boot: int = 1000) -> list:
    y_true, y_pred = np.asarray(y_true), np.asarray(y_pred)

    def stat(idx):
        if len(np.unique(y_true[idx])) < 2:
            return None
        return matthews_corrcoef(y_true[idx], y_pred[idx])

    return cluster_bootstrap(groups, stat, n_boot)


def clopper_pearson(successes: int, n: int) -> list:
    """Exact 95% binomial interval, in percent."""
    if n == 0:
        return [None, None]
    low = 0.0 if successes == 0 else beta.ppf(0.025, successes, n - successes + 1)
    high = 1.0 if successes == n else beta.ppf(0.975, successes + 1, n - successes)
    return [round(float(low) * 100, 2), round(float(high) * 100, 2)]


def mcnemar_exact(y_true, pred_a, pred_b) -> dict:
    y_true = np.asarray(y_true)
    a_ok = np.asarray(pred_a) == y_true
    b_ok = np.asarray(pred_b) == y_true
    only_a, only_b = int((a_ok & ~b_ok).sum()), int((~a_ok & b_ok).sum())
    n = only_a + only_b
    p = float(binomtest(min(only_a, only_b), n, 0.5).pvalue) if n else 1.0
    return {"only_a_correct": only_a, "only_b_correct": only_b, "p_value": round(p, 6)}


def save_json(data, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def load_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
