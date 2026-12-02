"""Fit a peaks-over-threshold model to completed and right-censored duration observations."""
import numpy as np
from scipy.optimize import minimize
from scipy.stats import genpareto

from src.domain.numeric import matrix, number


SEED = 71321
CALIBRATION_GRID = (0.25, 0.50, 0.75)
RECHECK_TAIL_PROBABILITY = 0.065
MIN_FITTING_EXCESS = 16
MIN_HOLDOUT_EXCESS = 5


def holdout_split(rows):
    """Partition row indices into fitting and holdout groups keyed only on row IDs.

    Replacing a censored record with its late measurement keeps the same IDs, so
    the grouping is stable across supplements.
    """
    ordered = np.array(sorted(range(len(rows)), key=lambda i: rows[i]["id"]))
    shuffled = np.random.default_rng(SEED).permutation(ordered)
    return np.delete(shuffled, np.s_[::5]), shuffled[::5]


def _kaplan_meier(times, censored):
    """Right-censored Kaplan-Meier curve: distinct times and survival after each."""
    order = np.argsort(times, kind="stable")
    sorted_times = times[order]
    sorted_censored = censored[order]
    distinct, starts, counts = np.unique(sorted_times, return_index=True, return_counts=True)
    events = np.add.reduceat((~sorted_censored).astype(float), starts)
    at_risk = len(times) - np.concatenate(([0.0], np.cumsum(counts)[:-1]))
    survival = np.cumprod(1.0 - events / at_risk)
    return distinct, survival


def _survival_at(distinct, survival, point):
    index = int(np.searchsorted(distinct, point, side="right")) - 1
    return 1.0 if index < 0 else float(survival[index])


def _km_quantile(distinct, survival, quantile):
    hits = np.flatnonzero(survival <= 1.0 - quantile)
    return None if len(hits) == 0 else float(distinct[hits[0]])


def _fit_pareto(complete, censored):
    """GPD maximum likelihood where censored excesses contribute their survival term."""
    if len(censored) == 0:
        shape, _, scale = genpareto.fit(complete, floc=0.0)
        return shape, scale
    start_shape, _, start_scale = genpareto.fit(complete, floc=0.0)

    def nll(params):
        shape, log_scale = params
        with np.errstate(all="ignore"):
            total = -float(
                genpareto.logpdf(complete, shape, scale=np.exp(log_scale)).sum()
                + genpareto.logsf(censored, shape, scale=np.exp(log_scale)).sum()
            )
        return total if np.isfinite(total) else 1e30

    result = minimize(
        nll, [start_shape, np.log(start_scale)], method="L-BFGS-B",
        bounds=[(-0.49, 1.19), (np.log(1e-3), np.log(1e4))],
    )
    if not result.success:
        raise ValueError("The censored Pareto fit did not converge; collect more complete tail observations.")
    return float(result.x[0]), float(np.exp(result.x[1]))


def evaluate(rows, params):
    elapsed = matrix(rows, ("elapsed_minutes",)).ravel()
    censored = np.array([not row.get("melt_complete", True) for row in rows])
    fitting, holdout = holdout_split(rows)
    fit_censored = censored[fitting]
    hold_censored = censored[holdout]
    if fit_censored.any():
        fit_distinct, fit_survival = _kaplan_meier(elapsed[fitting], fit_censored)
        threshold = _km_quantile(fit_distinct, fit_survival, params.tail_quantile)
        if threshold is None:
            raise ValueError("Censoring hides the tail quantile; collect more complete melt observations.")
        fit_exceedance_share = _survival_at(fit_distinct, fit_survival, threshold)
    else:
        threshold = float(np.quantile(elapsed[fitting], params.tail_quantile))
        fit_exceedance_share = float(np.mean(elapsed[fitting] > threshold))
    excess = elapsed - threshold
    fit_excess = excess[fitting][(excess[fitting] > 0.0) & ~fit_censored]
    fit_excess_censored = excess[fitting][(excess[fitting] > 0.0) & fit_censored]
    hold_excess = excess[holdout][(excess[holdout] > 0.0) & ~hold_censored]
    hold_excess_censored = excess[holdout][(excess[holdout] > 0.0) & hold_censored]
    if len(fit_excess) < MIN_FITTING_EXCESS or len(hold_excess) < MIN_HOLDOUT_EXCESS:
        raise ValueError("Collect more tail observations or lower the threshold quantile.")
    if len(np.unique(fit_excess)) < 6:
        raise ValueError("There are too few distinct excess durations to fit a tail model.")

    shape, scale = _fit_pareto(fit_excess, fit_excess_censored)
    if not np.isfinite(shape) or not np.isfinite(scale) or scale <= 0 or not -0.5 < shape < 1.2:
        raise ValueError("The Pareto fit is unstable for these excess durations; revise the tail sample.")
    holdout_cdf = genpareto.cdf(hold_excess, shape, scale=scale)
    calibration = [
        {"conditional_cdf": quantile, "heldout_share": number(np.mean(holdout_cdf <= quantile))}
        for quantile in CALIBRATION_GRID
    ]
    if hold_censored.any():
        hold_distinct, hold_survival = _kaplan_meier(elapsed[holdout], hold_censored)
        hold_exceedance_share = _survival_at(hold_distinct, hold_survival, threshold)
    else:
        hold_exceedance_share = len(hold_excess) / len(holdout)
    exceedance_gap = abs(hold_exceedance_share - fit_exceedance_share)
    maximum_gap = max(abs(entry["conditional_cdf"] - entry["heldout_share"]) for entry in calibration)
    probabilities = fit_exceedance_share * genpareto.sf(np.maximum(excess, 0.0), shape, scale=scale)
    records = []
    for i, row in enumerate(rows):
        tail = excess[i] > 0
        records.append({
            "id": row["id"], "ramp_sector": row["ramp_sector"], "exposure": row["exposure"],
            "elapsed_minutes": row["elapsed_minutes"], "starting_snow_cm": row["starting_snow_cm"],
            "melt_complete": bool(not censored[i]),
            "tail_excess_minutes": number(excess[i]) if tail else None,
            # Censored rows are scored at their stop time, a conservative rarity bound.
            "tail_exceedance_probability": number(probabilities[i]) if tail else None,
            "review": bool(tail and probabilities[i] <= RECHECK_TAIL_PROBABILITY),
        })
    return {
        "metrics": {
            "holdout_tail_calibration_gap": number(max(maximum_gap, exceedance_gap)),
            "holdout_exceedance_frequency_gap": number(exceedance_gap),
            "fitting_tail_rows": len(fit_excess), "holdout_tail_rows": len(hold_excess),
            "fitting_censored_tail_rows": len(fit_excess_censored),
            "holdout_censored_tail_rows": len(hold_excess_censored),
            "censored_rows": int(censored.sum()),
        },
        "diagnostics": {
            "fitting_rows": len(fitting), "holdout_rows": len(holdout), "seed": SEED,
            "censored_rows": int(censored.sum()),
            "estimator": "kaplan-meier" if censored.any() else "empirical",
            "threshold_minutes": number(threshold), "tail_shape": number(shape), "tail_scale_minutes": number(scale),
            "fitting_exceedance_share": number(fit_exceedance_share), "calibration": calibration,
            "recheck_probability": RECHECK_TAIL_PROBABILITY,
        },
        "records": records,
    }
