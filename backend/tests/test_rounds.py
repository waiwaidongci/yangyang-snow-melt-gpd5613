"""Round-series flow: persisted plans stay fixed, later rounds continue them."""
from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4

import pytest

from src.services import exports


def make_release(run_id, dataset_id, records):
    return {
        "release_id": run_id, "dataset_id": dataset_id, "dataset_sha256": "sha-" + run_id,
        "metrics": {"holdout_tail_calibration_gap": 0.1},
        "diagnostics": {"threshold_minutes": 60.0, "tail_shape": 0.2, "tail_scale_minutes": 30.0},
        "handoff": {"action": "release_ramp_melt_recheck_windows"},
        "artifact": {"columns": [], "records": records},
        "review": {"verdict": "approve", "reviewer": "reviewer", "created_at": "now"},
    }


def tail_record(index, sector, elapsed, probability):
    return {
        "id": f"obs-{index}", "ramp_sector": sector, "exposure": "open",
        "elapsed_minutes": elapsed, "starting_snow_cm": 5.0, "melt_complete": True,
        "tail_excess_minutes": elapsed - 60, "tail_exceedance_probability": probability,
        "review": True,
    }


class FakeWindows:
    """In-memory stand-in for the remeasurement_windows table."""

    def __init__(self):
        self.rows = []

    def for_plan(self, conn, run_id, capacity):
        return [row for row in self.rows if row["run_id"] == run_id and row["capacity"] == capacity]

    def for_dataset(self, conn, dataset_id, exclude_run=None, limit=None, offset=0):
        rows = [row for row in self.rows if row["dataset_id"] == dataset_id and row["run_id"] != exclude_run]
        rows.sort(key=lambda row: (row["created_at"], row["id"]))
        return rows[offset:] if limit is None else rows[offset:offset + limit]

    def insert(self, conn, dataset_id, run_id, capacity, items):
        for item in items:
            if any(row["run_id"] == run_id and row["capacity"] == capacity and row["observation_id"] == item["id"]
                   for row in self.rows):
                continue
            self.rows.append({
                "id": item["window_id"], "dataset_id": dataset_id, "run_id": run_id, "capacity": capacity,
                "observation_id": item["id"], "ramp_sector": item["ramp_sector"], "exposure": item["exposure"],
                "reference_snow_depth_cm": item["reference_snow_depth_cm"],
                "observe_from_minute": item["observe_from_minute"],
                "observe_through_minute": item["observe_through_minute"],
                "tail_exceedance_probability": item["tail_exceedance_probability"],
                "continues": item["continues"], "created_at": len(self.rows) + 1,
            })


@contextmanager
def fake_pool():
    yield object()


def run_allocation(releases, store, run_id, capacity):
    with patch.object(exports, "publication", side_effect=lambda rid: releases[rid]), \
            patch.object(exports, "pool") as pool, \
            patch.object(exports, "windows", store):
        pool.connection.return_value = fake_pool()
        return exports.allocation(run_id, capacity)


@pytest.fixture()
def scenario():
    store = FakeWindows()
    releases = {
        "run-1": make_release("run-1", "ds-1", [
            tail_record(1, "A", 100, 0.01), tail_record(2, "B", 200, 0.02),
        ]),
        # After supplements: obs-1 measured at 130, obs-3 newly flagged in sector A.
        "run-2": make_release("run-2", "ds-1", [
            tail_record(1, "A", 130, 0.015), tail_record(3, "A", 118, 0.012),
        ]),
    }
    return releases, store


def test_first_round_persists_and_reads_back_identically(scenario):
    releases, store = scenario
    first = run_allocation(releases, store, "run-1", 2)
    assert len(first["items"]) == 2
    assert first["basis"]["release_id"] == "run-1"
    assert first["basis"]["diagnostics"]["threshold_minutes"] == 60.0
    again = run_allocation(releases, store, "run-1", 2)
    assert again["items"] == first["items"]
    assert again["remaining_capacity"] == first["remaining_capacity"] == 0


def test_second_round_continues_prior_session(scenario):
    releases, store = scenario
    run_allocation(releases, store, "run-1", 2)
    second = run_allocation(releases, store, "run-2", 2)
    by_id = {item["id"]: item for item in second["items"]}
    # obs-3 window [106,130] connects to the persisted obs-1 session [88,112] -> free continuation.
    assert by_id["obs-3"]["continues"] is not None
    assert (by_id["obs-3"]["observe_from_minute"], by_id["obs-3"]["observe_through_minute"]) == (88, 130)
    # obs-1's own window [118,142] also connects to the same session.
    assert by_id["obs-1"]["continues"] is not None
    assert second["continued_tail_trials"] == 2
    # Both prior slots stay consumed: nothing left for disjoint windows.
    assert second["prior_round_windows"] == 2
    assert second["remaining_capacity"] == 0
    # First round's plan is untouched by the continuation.
    first = run_allocation(releases, store, "run-1", 2)
    assert [item["observe_through_minute"] for item in first["items"]] == [112, 212]
    assert first["prior_round_windows"] == 0


def test_capacity_zero_is_empty_and_unpersisted(scenario):
    releases, store = scenario
    plan = run_allocation(releases, store, "run-1", 0)
    assert plan["items"] == []
    assert plan["eligible_tail_trials"] == 2
    assert store.rows == []
