"""Fit a peaks-over-threshold model to completed duration observations."""
import numpy as np
from scipy.stats import genpareto

from src.domain.numeric import matrix, number


SEED = 71321
CALIBRATION_GRID = (0.25, 0.50, 0.75)
RECHECK_TAIL_PROBABILITY = 0.065
MIN_FITTING_EXCESS = 16
MIN_HOLDOUT_EXCESS = 5


def evaluate(rows, params):
    elapsed = matrix(rows, ("elapsed_minutes",)).ravel()
    ordered = np.array(sorted(range(len(rows)), key=lambda i: rows[i]["id"]))
    shuffled = np.random.default_rng(SEED).permutation(ordered)
    holdout = shuffled[::5]
    fitting = np.delete(shuffled, np.s_[::5])
    threshold = float(np.quantile(elapsed[fitting], params.tail_quantile))
    excess = elapsed - threshold
    fit_excess = excess[fitting][excess[fitting] > 0.0]
    hold_excess = excess[holdout][excess[holdout] > 0.0]
    if len(fit_excess) < MIN_FITTING_EXCESS or len(hold_excess) < MIN_HOLDOUT_EXCESS:
        raise ValueError("Collect more tail observations or lower the threshold quantile.")
    if len(np.unique(fit_excess)) < 6:
        raise ValueError("There are too few distinct excess durations to fit a tail model.")

    shape, _, scale = genpareto.fit(fit_excess, floc=0.0)
    if not np.isfinite(shape) or not np.isfinite(scale) or scale <= 0 or not -0.5 < shape < 1.2:
        raise ValueError("The Pareto fit is unstable for these excess durations; revise the tail sample.")
    holdout_cdf = genpareto.cdf(hold_excess, shape, scale=scale)
    calibration = [
        {"conditional_cdf": quantile, "heldout_share": number(np.mean(holdout_cdf <= quantile))}
        for quantile in CALIBRATION_GRID
    ]
    fit_exceedance_share = len(fit_excess) / len(fitting)
    exceedance_gap = abs(len(hold_excess) / len(holdout) - fit_exceedance_share)
    maximum_gap = max(abs(entry["conditional_cdf"] - entry["heldout_share"]) for entry in calibration)
    probabilities = fit_exceedance_share * genpareto.sf(np.maximum(excess, 0.0), shape, scale=scale)
    records = []
    for i, row in enumerate(rows):
        tail = excess[i] > 0
        records.append({
            "id": row["id"], "ramp_sector": row["ramp_sector"], "exposure": row["exposure"],
            "elapsed_minutes": row["elapsed_minutes"], "starting_snow_cm": row["starting_snow_cm"],
            "tail_excess_minutes": number(excess[i]) if tail else None,
            "tail_exceedance_probability": number(probabilities[i]) if tail else None,
            "review": bool(tail and probabilities[i] <= RECHECK_TAIL_PROBABILITY),
        })
    return {
        "metrics": {
            "holdout_tail_calibration_gap": number(max(maximum_gap, exceedance_gap)),
            "holdout_exceedance_frequency_gap": number(exceedance_gap),
            "fitting_tail_rows": len(fit_excess), "holdout_tail_rows": len(hold_excess),
        },
        "diagnostics": {
            "fitting_rows": len(fitting), "holdout_rows": len(holdout), "seed": SEED,
            "threshold_minutes": number(threshold), "tail_shape": number(shape), "tail_scale_minutes": number(scale),
            "fitting_exceedance_share": number(fit_exceedance_share), "calibration": calibration,
            "recheck_probability": RECHECK_TAIL_PROBABILITY,
        },
        "records": records,
    }
