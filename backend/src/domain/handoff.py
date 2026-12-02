"""Schedule completion rechecks on several ramp sectors before adding repeats."""
from collections import Counter
from uuid import uuid4


def _window(row):
    anchor = int(round(row["elapsed_minutes"]))
    return max(0, anchor - 12), anchor + 12


def _sessions(prior):
    """Group persisted windows into observation sessions keyed by their root window."""
    sessions = {}
    for window in prior:
        root = str(window["continues"] or window["id"])
        session = sessions.setdefault(root, {
            "root": root, "ramp_sector": window["ramp_sector"],
            "from": window["observe_from_minute"], "through": window["observe_through_minute"],
        })
        session["from"] = min(session["from"], window["observe_from_minute"])
        session["through"] = max(session["through"], window["observe_through_minute"])
    by_sector = {}
    for session in sessions.values():
        by_sector.setdefault(session["ramp_sector"], []).append(session)
    return by_sector


def plan(records, capacity, prior=()):
    """Place tail recheck windows; same-sector candidates continue a connectable session.

    Prior windows (already handed off) keep their spans and consumed capacity. A
    candidate whose window overlaps or abuts a session in its sector continues that
    session for free; a disjoint candidate consumes one unit of remaining capacity.
    """
    candidates = sorted(
        (row for row in records if row["review"]),
        key=lambda row: (row["tail_exceedance_probability"], -row["elapsed_minutes"], row["id"]),
    )
    eligible = len(candidates)
    if capacity <= 0:
        return {
            "items": [], "capacity_unit": "melt_test_recheck_windows",
            "eligible_tail_trials": eligible, "deferred_tail_trials": eligible,
            "continued_tail_trials": 0, "prior_round_windows": 0, "remaining_capacity": 0,
            "covered_sectors": 0, "covered_exposures": [],
        }
    by_sector = _sessions(prior)
    roots = [window for window in prior if window["continues"] is None]
    sector_counts = Counter(window["ramp_sector"] for window in roots)
    exposures = Counter(window["exposure"] for window in roots)
    remaining = max(0, capacity - len(roots))
    selected = []

    def continuable(row):
        start, end = _window(row)
        return any(start <= s["through"] and end >= s["from"] for s in by_sector.get(row["ramp_sector"], []))

    while candidates:
        if remaining > 0:
            index = min(range(len(candidates)), key=lambda i: (
                sector_counts[candidates[i]["ramp_sector"]],
                exposures[candidates[i]["exposure"]],
            ))
        else:
            index = next((i for i, row in enumerate(candidates) if continuable(row)), None)
            if index is None:
                break
        row = candidates.pop(index)
        start, end = _window(row)
        item = {
            "window_id": str(uuid4()),
            "id": row["id"], "ramp_sector": row["ramp_sector"], "exposure": row["exposure"],
            "reference_snow_depth_cm": row["starting_snow_cm"],
            "tail_exceedance_probability": row["tail_exceedance_probability"],
        }
        options = [s for s in by_sector.get(row["ramp_sector"], []) if start <= s["through"] and end >= s["from"]]
        if options:
            session = max(options, key=lambda s: min(end, s["through"]) - max(start, s["from"]))
            session["from"] = min(session["from"], start)
            session["through"] = max(session["through"], end)
            item.update(
                observe_from_minute=session["from"], observe_through_minute=session["through"],
                continues=session["root"],
            )
        else:
            remaining -= 1
            sector_counts[row["ramp_sector"]] += 1
            exposures[row["exposure"]] += 1
            by_sector.setdefault(row["ramp_sector"], []).append({
                "root": item["window_id"], "ramp_sector": row["ramp_sector"], "from": start, "through": end,
            })
            item.update(observe_from_minute=start, observe_through_minute=end, continues=None)
        selected.append(item)
    return {
        "items": selected, "capacity_unit": "melt_test_recheck_windows",
        "eligible_tail_trials": eligible, "deferred_tail_trials": len(candidates),
        "continued_tail_trials": sum(1 for item in selected if item["continues"] is not None),
        "prior_round_windows": len(roots), "remaining_capacity": remaining,
        "covered_sectors": len(sector_counts), "covered_exposures": sorted(exposures),
    }
