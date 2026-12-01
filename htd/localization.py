"""Line-level localisation: rank the lines of a trojan design by suspiciousness.

A line's score is the summed Random Forest importance of its tokens. The forest is
trained with the file's whole design family held out. Ground truth is the diff
between a trojan file and the golden file it was derived from.
"""

import difflib
from typing import List, Sequence, Set

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

from htd import config
from htd.dataset import golden_pairs, load_dataset
from htd.ml import make_vectorizer, splits
from htd.stats import cluster_bootstrap, save_json

TOP_K = (1, 3, 5, 10)


def changed_lines(golden: str, trojan: str) -> Set[int]:
    """1-based numbers of lines inserted or modified in `trojan`."""
    matcher = difflib.SequenceMatcher(
        None, golden.split("\n"), trojan.split("\n"), autojunk=False
    )
    changed: Set[int] = set()
    for tag, _, _, start, end in matcher.get_opcodes():
        if tag in ("insert", "replace"):
            changed.update(range(start + 1, end + 1))
    return changed


class LineScorer:
    def __init__(self, texts: Sequence[str], labels: Sequence[int]):
        self.vectorizer = make_vectorizer("tfidf")
        features = self.vectorizer.fit_transform(texts)
        self.model = RandomForestClassifier(
            n_estimators=100, class_weight="balanced", random_state=config.SEED
        ).fit(features, labels)
        self.weights = dict(
            zip(self.vectorizer.get_feature_names_out(), self.model.feature_importances_)
        )
        self._tokenize = self.vectorizer.build_analyzer()

    def score(self, lines: Sequence[str]) -> np.ndarray:
        return np.array(
            [sum(self.weights.get(t, 0.0) for t in self._tokenize(line)) for line in lines]
        )


def hit_rates(scores: np.ndarray, truth: np.ndarray, rng, n_shuffles: int = 100) -> dict:
    """Probability that a changed line is in the top k, averaged over random tie-breaks."""
    hits = dict.fromkeys(TOP_K, 0)
    for _ in range(n_shuffles):
        order = np.lexsort((rng.random_sample(len(scores)), -scores))
        for k in TOP_K:
            hits[k] += bool(truth[order[:k]].any())
    return {k: hits[k] / n_shuffles for k in TOP_K}


def random_hit_probability(n_lines: int, n_changed: int, k: int) -> float:
    """Chance that k uniformly chosen lines include at least one changed line."""
    miss = 1.0
    for i in range(min(k, n_lines)):
        miss *= max(n_lines - n_changed - i, 0) / (n_lines - i)
    return 1.0 - miss


def evaluate(df: pd.DataFrame, n_splits: int = 5) -> pd.DataFrame:
    pairs = golden_pairs(df)
    rng = np.random.RandomState(config.SEED)
    rows: List[dict] = []
    for train, test in splits(df, "grouped", n_splits):
        scorer = LineScorer(df["code"].iloc[train], df["label"].iloc[train])
        for index in test:
            if index not in pairs:
                continue
            code = df["code"].iloc[index]
            lines = code.split("\n")
            changed = changed_lines(df["code"].iloc[pairs[index]], code)
            if not changed:
                continue
            truth = np.zeros(len(lines), dtype=bool)
            truth[[n - 1 for n in changed]] = True
            # Control: simply rank the longest (most token-rich) lines first.
            lengths = np.array([len(scorer._tokenize(line)) for line in lines], dtype=float)
            model = hit_rates(scorer.score(lines), truth, rng)
            length = hit_rates(lengths, truth, rng)
            row = {
                "filename": df["filename"].iloc[index],
                "group": df["group"].iloc[index],
                "lines": len(lines),
                "changed_lines": len(changed),
            }
            for k in TOP_K:
                row[f"model_top{k}"] = model[k]
                row[f"length_top{k}"] = length[k]
                row[f"random_top{k}"] = random_hit_probability(len(lines), len(changed), k)
            rows.append(row)
    return pd.DataFrame(rows).sort_values("filename").reset_index(drop=True)


def summarise(per_file: pd.DataFrame) -> dict:
    out = {"files": int(len(per_file)), "families": int(per_file["group"].nunique()), "top_k": {}}
    for k in TOP_K:
        entry = {
            name: round(float(per_file[f"{name}_top{k}"].mean()) * 100, 2)
            for name in ("model", "length", "random")
        }
        for baseline in ("random", "length"):
            lift = (per_file[f"model_top{k}"] - per_file[f"{baseline}_top{k}"]).to_numpy() * 100
            entry[f"lift_over_{baseline}_ci95"] = cluster_bootstrap(
                per_file["group"], lambda idx: lift[idx].mean()
            )
        out["top_k"][str(k)] = entry
    return out


def run(level: str = "paper", subtle_threshold: float = 0.30) -> dict:
    per_file = evaluate(load_dataset(level))
    per_file.to_csv(config.RESULTS_DIR / "localization_per_file.csv", index=False)
    subtle = per_file[per_file["changed_lines"] / per_file["lines"] <= subtle_threshold]
    result = {
        "sanitization": level,
        "all": summarise(per_file),
        "subtle": {"max_changed_fraction": subtle_threshold, **summarise(subtle.reset_index(drop=True))},
    }
    save_json(result, config.RESULTS_DIR / "localization.json")
    return result
