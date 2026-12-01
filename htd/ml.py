"""Approach 1: BoW / TF-IDF features with classical classifiers (paper Tables 2 and 3).

Two cross-validation protocols are reported side by side:
  stratified  the paper's protocol; variants of one design can land in both train
              and test folds.
  grouped     all variants of a design family stay in the same fold.
Vectorising and oversampling happen inside each training fold only.
"""

import warnings
from typing import Callable, Dict, Optional

import numpy as np
import pandas as pd
from imblearn.over_sampling import RandomOverSampler
from imblearn.pipeline import Pipeline
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis, QuadraticDiscriminantAnalysis
from sklearn.ensemble import (
    AdaBoostClassifier, ExtraTreesClassifier, GradientBoostingClassifier, RandomForestClassifier,
)
from sklearn.feature_extraction.text import CountVectorizer, TfidfVectorizer
from sklearn.linear_model import LogisticRegression, RidgeClassifier
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.preprocessing import FunctionTransformer
from sklearn.svm import SVC
from sklearn.tree import DecisionTreeClassifier

from htd import config
from htd.stats import metrics

EMBEDDINGS = ("tfidf", "bow")
PROTOCOLS = ("stratified", "grouped")


def _qda() -> QuadraticDiscriminantAnalysis:
    """Regularised QDA: with ~1000 features the class covariances are singular."""
    if "shrinkage" in QuadraticDiscriminantAnalysis().get_params():
        # TF-IDF variances are tiny, so the default rank tolerance would reject them.
        return QuadraticDiscriminantAnalysis(solver="eigen", shrinkage=0.1, tol=1e-12)
    return QuadraticDiscriminantAnalysis(reg_param=0.1, tol=1e-12)  # scikit-learn < 1.7


def get_models() -> Dict[str, Callable]:
    """Name -> factory for the 14 classifiers in the paper's tables.

    XGBoost and LightGBM are skipped if their packages are not installed.
    """
    seed = config.SEED
    models: Dict[str, Callable] = {
        "Decision Tree": lambda: DecisionTreeClassifier(random_state=seed),
        "Extra Trees": lambda: ExtraTreesClassifier(random_state=seed),
        "Random Forest": lambda: RandomForestClassifier(random_state=seed),
        "Gradient Boosting": lambda: GradientBoostingClassifier(random_state=seed),
        "Ada Boost": lambda: AdaBoostClassifier(n_estimators=100, random_state=seed),
        "Logistic Regression": lambda: LogisticRegression(max_iter=1000, random_state=seed),
        "Ridge": lambda: RidgeClassifier(random_state=seed),
        "K Neighbors": lambda: KNeighborsClassifier(),
        "SVM (linear)": lambda: SVC(kernel="linear", random_state=seed),
        "Linear Discriminant Analysis": lambda: LinearDiscriminantAnalysis(),
        "Quadratic Discriminant Analysis": _qda,
        "Naive Bayes": lambda: GaussianNB(),
    }
    try:
        from xgboost import XGBClassifier
        models["XGBoost"] = lambda: XGBClassifier(eval_metric="logloss", random_state=seed, n_jobs=1)
    except ImportError:
        pass
    try:
        from lightgbm import LGBMClassifier
        models["LightGBM"] = lambda: LGBMClassifier(random_state=seed, n_jobs=1, verbose=-1)
    except ImportError:
        pass
    return models


def make_vectorizer(embedding: str = "tfidf"):
    if embedding not in EMBEDDINGS:
        raise ValueError(f"Unknown embedding {embedding!r}; choose from {EMBEDDINGS}")
    cls = TfidfVectorizer if embedding == "tfidf" else CountVectorizer
    return cls(max_features=config.MAX_FEATURES, token_pattern=config.TOKEN_PATTERN)


def make_pipeline(classifier, embedding: str = "tfidf", oversample: bool = True) -> Pipeline:
    steps = [
        ("vec", make_vectorizer(embedding)),
        ("dense", FunctionTransformer(_densify, accept_sparse=True)),
    ]
    if oversample:
        steps.append(("oversample", RandomOverSampler(random_state=config.SEED)))
    steps.append(("clf", classifier))
    return Pipeline(steps)


def _densify(matrix):
    return matrix.toarray().astype(np.float64)


def splits(df: pd.DataFrame, protocol: str, n_splits: int, seed: int = config.SEED):
    if protocol == "grouped":
        cv = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
        return list(cv.split(df, df["label"], groups=df["group"]))
    if protocol == "stratified":
        cv = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed)
        return list(cv.split(df, df["label"]))
    raise ValueError(f"Unknown protocol {protocol!r}; choose from {PROTOCOLS}")


def oof_predict(
    df: pd.DataFrame,
    factory: Callable,
    embedding: str = "tfidf",
    protocol: str = "grouped",
    n_splits: int = 5,
    seed: int = config.SEED,
    oversample: bool = False,
    texts: Optional[pd.Series] = None,
) -> np.ndarray:
    """Out-of-fold 0/1 prediction for every row of `df`."""
    texts = df["code"] if texts is None else texts
    y = df["label"].to_numpy()
    predictions = np.full(len(df), -1, dtype=int)
    for train, test in splits(df, protocol, n_splits, seed):
        pipe = make_pipeline(factory(), embedding, oversample)
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="X does not have valid feature names")
            pipe.fit(texts.iloc[train], y[train])
            predictions[test] = pipe.predict(texts.iloc[test])
    return predictions


def model_table(
    df: pd.DataFrame, embedding: str, protocol: str, n_splits: int = 10, verbose: bool = True
) -> pd.DataFrame:
    """Metrics for every classifier, computed on pooled out-of-fold predictions."""
    rows = []
    for name, factory in get_models().items():
        pred = oof_predict(df, factory, embedding, protocol, n_splits, oversample=True)
        row = {"model": name, **metrics(df["label"], pred)}
        rows.append(row)
        if verbose:
            print(f"  [{embedding:5s} | {protocol:10s}] {name:32s} "
                  f"acc={row['accuracy']:6.2f}  recall={row['trojan_recall']:6.2f}  "
                  f"mcc={row['mcc']:.3f}", flush=True)
    return pd.DataFrame(rows).sort_values("accuracy", ascending=False).reset_index(drop=True)


def run(df: pd.DataFrame, n_splits: int = 10, level: str = "paper") -> pd.DataFrame:
    """Both embeddings under both protocols; writes results/ml_tables.csv."""
    tables = []
    for embedding in EMBEDDINGS:
        for protocol in PROTOCOLS:
            table = model_table(df, embedding, protocol, n_splits)
            table.insert(0, "protocol", protocol)
            table.insert(0, "embedding", embedding)
            tables.append(table)
    result = pd.concat(tables, ignore_index=True)
    result.insert(0, "n_splits", n_splits)
    result.insert(0, "sanitization", level)
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    result.to_csv(config.RESULTS_DIR / "ml_tables.csv", index=False)
    return result
