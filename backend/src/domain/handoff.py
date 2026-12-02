"""Schedule completion rechecks on several ramp sectors before adding repeats."""
from collections import Counter


def plan(records, capacity):
    candidates = sorted(
        (row for row in records if row["review"]),
        key=lambda row: (row["tail_exceedance_probability"], -row["elapsed_minutes"], row["id"]),
    )
    eligible = len(candidates)
    selected = []
    sector_counts = Counter()
    exposures = Counter()
    while candidates and len(selected) < capacity:
        next_index = min(range(len(candidates)), key=lambda i: (
            sector_counts[candidates[i]["ramp_sector"]],
            exposures[candidates[i]["exposure"]],
        ))
        row = candidates.pop(next_index)
        sector_counts[row["ramp_sector"]] += 1
        exposures[row["exposure"]] += 1
        anchor = int(round(row["elapsed_minutes"]))
        selected.append({
            "id": row["id"], "ramp_sector": row["ramp_sector"], "exposure": row["exposure"],
            "reference_snow_depth_cm": row["starting_snow_cm"],
            "observe_from_minute": max(0, anchor - 12), "observe_through_minute": anchor + 12,
            "tail_exceedance_probability": row["tail_exceedance_probability"],
        })
    return {
        "items": selected, "capacity_unit": "melt_test_recheck_windows",
        "eligible_tail_trials": eligible, "deferred_tail_trials": len(candidates),
        "covered_sectors": len(sector_counts), "covered_exposures": sorted(exposures),
    }
