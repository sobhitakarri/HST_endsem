import numpy as np
import pytest

from htd.cascade import route
from htd.localization import changed_lines, hit_rates, random_hit_probability
from htd.ml import get_models, make_pipeline, splits
from htd.stats import clopper_pearson, mcnemar_exact, metrics


def test_metrics_confusion_counts():
    m = metrics([0, 0, 1, 1], [0, 1, 1, 1])
    assert (m["tn"], m["fp"], m["fn"], m["tp"]) == (1, 1, 0, 2)
    assert m["trojan_recall"] == 100.0 and m["clean_recall"] == 50.0


def test_exact_intervals_and_tests():
    assert clopper_pearson(0, 25) == [0.0, 13.72]
    assert mcnemar_exact([1, 1], [1, 1], [1, 1])["p_value"] == 1.0


def test_grouped_splits_never_share_a_family(dataset):
    for train, test in splits(dataset, "grouped", 5):
        assert not set(dataset["group"].iloc[train]) & set(dataset["group"].iloc[test])


def test_every_paper_classifier_is_listed():
    assert len(get_models()) >= 12


@pytest.mark.parametrize("name", sorted(get_models()))
def test_every_classifier_trains_with_more_features_than_samples(name, dataset):
    sample = dataset.groupby("label").sample(25, random_state=0)
    pipe = make_pipeline(get_models()[name]())
    predictions = pipe.fit(sample["code"], sample["label"]).predict(sample["code"])
    assert set(predictions) <= {0, 1}


def test_cascade_routing():
    pred, routed = route(np.array([0.1, 0.5, 0.9]), np.array([1, 0, 0]), 0.3, 0.7)
    assert pred.tolist() == [0, 0, 1]
    assert routed.tolist() == [False, True, False]


def test_cascade_extremes():
    p, llm = np.array([0.0, 0.4, 1.0]), np.array([1, 1, 0])
    ml_only, routed = route(p, llm, 0.5, 0.5)
    assert ml_only.tolist() == [0, 0, 1] and not routed.any()
    llm_only, routed = route(p, llm, 0.0, float("inf"))
    assert llm_only.tolist() == llm.tolist() and routed.all()


def test_changed_lines():
    assert changed_lines("a\nb\nc", "a\nX\nb\nc\nY") == {2, 5}


def test_hit_rates():
    scores = np.array([0.0, 3.0, 1.0])
    truth = np.array([False, True, False])
    assert hit_rates(scores, truth, np.random.RandomState(0))[1] == 1.0
    assert random_hit_probability(4, 1, 1) == pytest.approx(0.25)
    assert random_hit_probability(4, 1, 10) == pytest.approx(1.0)
