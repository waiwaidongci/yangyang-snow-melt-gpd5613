"""Summary math for plans rebuilt from persisted windows."""
from src.services.exports import _stored_plan


STORED = [
    {"id": "w-1", "observation_id": "obs-1", "ramp_sector": "A", "exposure": "open",
     "reference_snow_depth_cm": 5.0, "observe_from_minute": 88, "observe_through_minute": 112,
     "tail_exceedance_probability": 0.01, "continues": None},
    {"id": "w-2", "observation_id": "obs-2", "ramp_sector": "A", "exposure": "open",
     "reference_snow_depth_cm": 5.0, "observe_from_minute": 88, "observe_through_minute": 122,
     "tail_exceedance_probability": 0.02, "continues": "w-1"},
    {"id": "w-3", "observation_id": "obs-3", "ramp_sector": "B", "exposure": "shade",
     "reference_snow_depth_cm": 5.0, "observe_from_minute": 188, "observe_through_minute": 212,
     "tail_exceedance_probability": 0.03, "continues": None},
]

PRIOR = [
    {"id": "p-1", "continues": None, "ramp_sector": "C", "exposure": "open",
     "observe_from_minute": 0, "observe_through_minute": 24},
]


def test_stored_plan_summary():
    records = [{"review": True}] * 5 + [{"review": False}]
    plan = _stored_plan(records, STORED, PRIOR, capacity=5)
    assert plan["eligible_tail_trials"] == 5
    assert plan["deferred_tail_trials"] == 2
    assert plan["continued_tail_trials"] == 1
    assert plan["prior_round_windows"] == 1
    assert plan["remaining_capacity"] == 5 - 1 - 2
    assert plan["covered_sectors"] == 3
    assert plan["covered_exposures"] == ["open", "shade"]
    assert plan["items"][1]["continues"] == "w-1"
    assert plan["items"][0]["window_id"] == "w-1"


def test_stored_plan_empty_when_capacity_consumed():
    records = [{"review": True}] * 2
    plan = _stored_plan(records, [], PRIOR, capacity=1)
    assert plan["items"] == []
    assert plan["deferred_tail_trials"] == 2
    assert plan["remaining_capacity"] == 0
