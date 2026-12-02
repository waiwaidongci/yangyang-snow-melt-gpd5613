"""Supplement flow: late measurements replace censored records in confirmation order."""
from contextlib import contextmanager
from unittest.mock import patch

import pytest

from src.errors import Problem
from src.schemas.datasets import SupplementInput
from src.services import datasets as service

DATASET_ROWS = [
    {"id": "obs-1", "ramp_sector": "JH-1", "exposure": "open",
     "elapsed_minutes": 95.0, "starting_snow_cm": 4.0, "melt_complete": False},
    {"id": "obs-2", "ramp_sector": "JH-2", "exposure": "shade",
     "elapsed_minutes": 120.0, "starting_snow_cm": 6.0, "melt_complete": True},
    {"id": "obs-3", "ramp_sector": "JH-3", "exposure": "open",
     "elapsed_minutes": 40.0, "starting_snow_cm": 3.0},  # legacy row without the flag
]

MEASURED = {
    "id": "obs-1", "ramp_sector": "JH-1", "exposure": "open",
    "elapsed_minutes": 131.5, "starting_snow_cm": 4.0, "melt_complete": True,
}


class FakeConn:
    def __init__(self, dataset):
        self.dataset = dataset
        self.updated = None
        self.audited = None


@contextmanager
def fake_pool(conn):
    yield conn


def run_supplement(rows, dataset_rows=DATASET_ROWS, dataset_id="ds-1"):
    conn = FakeConn(dataset_rows)
    dataset = {"id": "ds-1", "rows": [dict(row) for row in dataset_rows], "row_count": len(dataset_rows)}
    updated = {}

    def retrieve(_conn, requested_id, lock=False):
        assert lock is True, "supplements must serialize on the dataset row"
        return dataset if requested_id == dataset["id"] else None

    def update_rows(_conn, requested_id, merged, checksum):
        updated["rows"], updated["checksum"] = merged, checksum
        return {"id": requested_id, "name": "batch", "checksum": checksum,
                "row_count": len(merged), "created_at": "now"}

    with patch.object(service, "pool") as pool, \
            patch.object(service.datasets, "retrieve", side_effect=retrieve), \
            patch.object(service.datasets, "update_rows", side_effect=update_rows), \
            patch.object(service.audit, "record"):
        pool.connection.return_value = fake_pool(conn)
        result = service.supplement(dataset_id, SupplementInput(rows=rows), actor_id="u-1")
    return result, updated


def test_late_measurement_replaces_censored_record():
    result, updated = run_supplement([MEASURED])
    assert result["replaced_observation_ids"] == ["obs-1"]
    merged = {row["id"]: row for row in updated["rows"]}
    assert merged["obs-1"]["melt_complete"] is True
    assert merged["obs-1"]["elapsed_minutes"] == 131.5
    assert merged["obs-2"]["elapsed_minutes"] == 120.0  # untouched
    assert len(updated["rows"]) == 3  # grouping and count unchanged


def test_supplement_rejects_unknown_id():
    with pytest.raises(Problem) as error:
        run_supplement([{**MEASURED, "id": "obs-9"}])
    assert error.value.status == 422 and error.value.code == "supplement_unknown_id"


def test_supplement_rejects_completed_record():
    with pytest.raises(Problem) as error:
        run_supplement([{**MEASURED, "id": "obs-2"}])
    assert error.value.status == 409 and error.value.code == "supplement_not_censored"


def test_supplement_rejects_legacy_completed_record():
    with pytest.raises(Problem) as error:
        run_supplement([{**MEASURED, "id": "obs-3", "ramp_sector": "JH-3"}])
    assert error.value.status == 409 and error.value.code == "supplement_not_censored"


def test_supplement_rejects_context_mismatch():
    with pytest.raises(Problem) as error:
        run_supplement([{**MEASURED, "exposure": "shade"}])
    assert error.value.status == 422 and error.value.code == "supplement_context_mismatch"


def test_supplement_requires_completed_measurement():
    with pytest.raises(Problem) as error:
        run_supplement([{**MEASURED, "melt_complete": False}])
    assert error.value.status == 422 and error.value.code == "supplement_not_measured"


def test_supplement_rejects_duplicate_ids():
    with pytest.raises(Problem) as error:
        run_supplement([MEASURED, dict(MEASURED)])
    assert error.value.status == 422 and error.value.code == "invalid_observations"


def test_supplement_missing_dataset():
    with pytest.raises(Problem) as error:
        run_supplement([MEASURED], dataset_id="ds-missing")
    assert error.value.status == 404 and error.value.code == "dataset_missing"
