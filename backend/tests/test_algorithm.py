"""Domain tests for the censored-aware tail fit. Run: python3 -m pytest tests/"""
import numpy as np
import pytest
from scipy.stats import genpareto

from src.domain import algorithm
from src.domain.algorithm import _fit_pareto, _kaplan_meier, _km_quantile, _survival_at, holdout_split
from src.domain.contract import Parameters
from src.domain.fixture import sample_rows


def test_baseline_unchanged_without_censoring():
    result = algorithm.evaluate(sample_rows(), Parameters())
    metrics, diagnostics = result["metrics"], result["diagnostics"]
    assert metrics["holdout_tail_calibration_gap"] == 0.083333
    assert metrics["holdout_exceedance_frequency_gap"] == 0.0625
    assert metrics["fitting_tail_rows"] == 45 and metrics["holdout_tail_rows"] == 9
    assert metrics["censored_rows"] == 0
    assert diagnostics["threshold_minutes"] == 68.19209
    assert diagnostics["tail_shape"] == 0.163436
    assert diagnostics["tail_scale_minutes"] == 34.7003
    assert diagnostics["estimator"] == "empirical"
    assert sum(1 for row in result["records"] if row["review"]) == 10
    assert all(row["melt_complete"] is True for row in result["records"])


def test_kaplan_meier_known_example():
    times = np.array([2.0, 3.0, 4.0, 5.0, 6.0, 8.0])
    censored = np.array([False, False, True, False, True, False])
    distinct, survival = _kaplan_meier(times, censored)
    assert list(np.round(survival, 4)) == [0.8333, 0.6667, 0.6667, 0.4444, 0.4444, 0.0]
    assert _survival_at(distinct, survival, 3.5) == survival[1]
    assert _survival_at(distinct, survival, 1.0) == 1.0
    assert _km_quantile(distinct, survival, 0.5) == 5.0
    assert _km_quantile(distinct, survival, 0.9) == 8.0


def test_kaplan_meier_quantile_hidden_by_censoring():
    distinct, survival = _kaplan_meier(
        np.array([2.0, 3.0, 4.0, 5.0]), np.array([False, True, True, True]),
    )
    assert _km_quantile(distinct, survival, 0.5) is None
    assert _km_quantile(distinct, survival, 0.2) == 2.0


def test_censored_pareto_fit_recovers_parameters():
    rng = np.random.default_rng(7)
    true_shape, true_scale = 0.25, 30.0
    sample = genpareto.rvs(true_shape, scale=true_scale, size=4000, random_state=rng)
    stops = rng.uniform(5, 120, size=4000)
    complete, censored = sample[sample <= stops], stops[sample > stops]
    shape, scale = _fit_pareto(complete, censored)
    naive_shape, _, _ = genpareto.fit(complete, floc=0.0)
    assert abs(shape - true_shape) < 0.1
    assert abs(scale - true_scale) < 5
    assert abs(shape - true_shape) <= abs(naive_shape - true_shape) + 1e-9


def test_holdout_split_depends_only_on_ids():
    rows_a = [{"id": f"r-{i:03d}", "elapsed_minutes": float(i)} for i in range(50)]
    rows_b = [{"id": f"r-{i:03d}", "elapsed_minutes": float(1000 - i)} for i in range(50)]
    fitting_a, holdout_a = holdout_split(rows_a)
    fitting_b, holdout_b = holdout_split(rows_b)
    assert list(fitting_a) == list(fitting_b)
    assert list(holdout_a) == list(holdout_b)


def _censored_fixture(count=20):
    rows = sample_rows()
    for row in sorted(rows, key=lambda row: -row["elapsed_minutes"])[:count]:
        row["melt_complete"] = False
    return rows


def test_evaluate_with_censored_rows():
    result = algorithm.evaluate(_censored_fixture(), Parameters())
    metrics, diagnostics = result["metrics"], result["diagnostics"]
    assert metrics["censored_rows"] == 20
    assert metrics["fitting_censored_tail_rows"] > 0
    assert diagnostics["estimator"] == "kaplan-meier"
    assert 0 <= metrics["holdout_tail_calibration_gap"] <= 1
    censored_records = [row for row in result["records"] if not row["melt_complete"]]
    assert len(censored_records) == 20
    assert all(
        row["tail_exceedance_probability"] is None or row["tail_excess_minutes"] is not None
        for row in censored_records
    )
    key_set = set(result["records"][0])
    assert all(set(row) == key_set for row in result["records"])


def test_supplemented_rows_refit_with_same_split():
    rows = _censored_fixture()
    rng = np.random.default_rng(11)
    for row in rows:
        if not row.get("melt_complete", True):
            row["melt_complete"] = True
            row["elapsed_minutes"] = round(row["elapsed_minutes"] + float(rng.uniform(5, 60)), 3)
    result = algorithm.evaluate(rows, Parameters())
    assert result["metrics"]["censored_rows"] == 0
    assert result["diagnostics"]["estimator"] == "empirical"
    assert result["diagnostics"]["fitting_rows"] == 144
    assert result["diagnostics"]["holdout_rows"] == 36


def test_fully_censored_tail_raises_for_more_data():
    rows = sample_rows()
    for row in rows:
        if row["elapsed_minutes"] > 60:
            row["melt_complete"] = False
    with pytest.raises(ValueError, match="[Cc]ollect more|[Cc]ensoring"):
        algorithm.evaluate(rows, Parameters())
