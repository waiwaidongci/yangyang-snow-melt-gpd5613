"""Handoff criterion for 人行缓坡积雪消退延迟补测."""


RULE = {"metric": 'holdout_tail_calibration_gap', "operator": '<=', "threshold": 0.36,
        "success_action": 'release_ramp_melt_recheck_windows', "fallback_action": 'collect_more_slow_melt_trials'}


def handoff(result):
    value = result["metrics"][RULE["metric"]]
    eligible = value <= RULE["threshold"]
    return {
        **RULE, "observed": value, "eligible": eligible,
        "action": RULE["success_action"] if eligible else RULE["fallback_action"],
        "review_ids": [row["id"] for row in result["records"] if row["review"]],
    }
