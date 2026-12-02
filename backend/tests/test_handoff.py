"""Domain tests for recheck window planning with continuations."""
from src.domain import handoff


def rec(index, sector, elapsed, probability, exposure="open"):
    return {
        "id": f"obs-{index}", "ramp_sector": sector, "exposure": exposure,
        "elapsed_minutes": elapsed, "starting_snow_cm": 5.0,
        "tail_exceedance_probability": probability, "review": True,
    }


def test_capacity_zero_keeps_demand_summary():
    plan = handoff.plan([rec(1, "A", 100, 0.01)], 0)
    assert plan["items"] == []
    assert plan["eligible_tail_trials"] == 1
    assert plan["deferred_tail_trials"] == 1


def test_fresh_plan_prefers_distinct_sectors():
    records = [rec(i, f"S{i}", 100 + i * 30, 0.01 * i) for i in range(1, 7)]
    plan = handoff.plan(records, 3)
    assert [item["ramp_sector"] for item in plan["items"]] == ["S1", "S2", "S3"]
    assert plan["items"][0]["observe_from_minute"] == 118
    assert plan["items"][0]["observe_through_minute"] == 142
    assert plan["remaining_capacity"] == 0
    assert plan["deferred_tail_trials"] == 3
    assert all(item["continues"] is None for item in plan["items"])


def test_overlapping_same_sector_window_continues_for_free():
    records = [rec(1, "A", 100, 0.01), rec(2, "A", 110, 0.02), rec(3, "B", 300, 0.03)]
    plan = handoff.plan(records, 1)
    root, continuation = plan["items"]
    assert root["continues"] is None
    assert (root["observe_from_minute"], root["observe_through_minute"]) == (88, 112)
    assert continuation["continues"] == root["window_id"]
    assert (continuation["observe_from_minute"], continuation["observe_through_minute"]) == (88, 122)
    assert plan["continued_tail_trials"] == 1
    assert plan["remaining_capacity"] == 0
    assert plan["deferred_tail_trials"] == 1


def test_disjoint_same_sector_window_uses_remaining_capacity():
    plan = handoff.plan([rec(1, "A", 100, 0.01), rec(2, "A", 400, 0.02)], 2)
    assert len(plan["items"]) == 2
    assert plan["continued_tail_trials"] == 0
    assert plan["remaining_capacity"] == 0


PRIOR = [
    {"id": "root-1", "continues": None, "ramp_sector": "A", "exposure": "open",
     "observe_from_minute": 88, "observe_through_minute": 112},
    {"id": "cont-1", "continues": "root-1", "ramp_sector": "A", "exposure": "open",
     "observe_from_minute": 88, "observe_through_minute": 122},
]


def test_prior_windows_keep_span_and_capacity():
    plan = handoff.plan([rec(1, "A", 130, 0.01), rec(2, "B", 200, 0.02)], 2, PRIOR)
    assert plan["prior_round_windows"] == 1
    assert plan["remaining_capacity"] == 0
    by_id = {item["id"]: item for item in plan["items"]}
    assert by_id["obs-1"]["continues"] == "root-1"
    assert (by_id["obs-1"]["observe_from_minute"], by_id["obs-1"]["observe_through_minute"]) == (88, 142)
    assert by_id["obs-2"]["continues"] is None
    assert plan["deferred_tail_trials"] == 0


def test_capacity_consumed_by_prior_allows_only_continuations():
    plan = handoff.plan([rec(1, "A", 130, 0.01), rec(2, "B", 200, 0.02)], 1, PRIOR)
    assert len(plan["items"]) == 1
    assert plan["items"][0]["continues"] == "root-1"
    assert plan["deferred_tail_trials"] == 1
