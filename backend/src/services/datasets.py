import hashlib
import json

from src.database import pool
from src.domain.contract import MIN_ROWS, normalize
from src.errors import Problem
from src.models import audit, datasets, windows


def prepare(data):
    try:
        rows = normalize([row.model_dump() for row in data.rows])
    except ValueError as error:
        raise Problem(422, "invalid_observations", str(error)) from None
    if len(rows) < MIN_ROWS:
        raise Problem(422, "insufficient_rows", f"This project requires at least {MIN_ROWS} observations.")
    checksum = hashlib.sha256(
        json.dumps(rows, sort_keys=True, separators=(",", ":"), allow_nan=False).encode(),
    ).hexdigest()
    return rows, checksum


def ingest(data, actor_id):
    rows, checksum = prepare(data)
    with pool.connection() as conn:
        item, created = datasets.insert(conn, data.name, checksum, rows, actor_id)
        if item["checksum"] != checksum:
            raise Problem(409, "dataset_name_conflict", "That name already identifies different observations.")
        if created:
            audit.record(conn, actor_id, "dataset.ingested", item["id"], {"rows": len(rows), "checksum": checksum})
    return item


def detail(dataset_id):
    with pool.connection() as conn:
        record = datasets.retrieve(conn, dataset_id)
    if record is None:
        raise Problem(404, "dataset_missing", "Observation batch was not found.")
    return {**record, "preview": record["rows"][:5]}


def supplement(dataset_id, data, actor_id):
    """Replace censored records with their late measurements, keeping IDs and grouping.

    The dataset row is locked so concurrent supplements and run claims apply in
    confirmation order; queued runs then refit on the supplemented rows.
    """
    rows = [row.model_dump() for row in data.rows]
    if len({row["id"] for row in rows}) != len(rows):
        raise Problem(422, "invalid_observations", "Observation IDs must be unique within a supplement.")
    for row in rows:
        if not row["melt_complete"]:
            raise Problem(422, "supplement_not_measured", "A supplement must record a completed melt observation.")
    with pool.connection() as conn:
        dataset = datasets.retrieve(conn, dataset_id, lock=True)
        if dataset is None:
            raise Problem(404, "dataset_missing", "Observation batch was not found.")
        current = {row["id"]: row for row in dataset["rows"]}
        for row in rows:
            original = current.get(row["id"])
            if original is None:
                raise Problem(422, "supplement_unknown_id", f"Observation '{row['id']}' is not part of this batch.")
            if original.get("melt_complete", True):
                raise Problem(409, "supplement_not_censored", f"Observation '{row['id']}' is already a completed measurement.")
            if (original["ramp_sector"], original["exposure"]) != (row["ramp_sector"], row["exposure"]):
                raise Problem(422, "supplement_context_mismatch", f"Observation '{row['id']}' keeps its original sector and exposure.")
        replacements = {row["id"]: row for row in rows}
        merged = [replacements.get(row["id"], row) for row in dataset["rows"]]
        checksum = hashlib.sha256(
            json.dumps(merged, sort_keys=True, separators=(",", ":"), allow_nan=False).encode(),
        ).hexdigest()
        item = datasets.update_rows(conn, dataset_id, merged, checksum)
        audit.record(conn, actor_id, "dataset.supplemented", dataset_id,
                     {"replaced": sorted(replacements), "checksum": checksum})
    return {**item, "replaced_observation_ids": sorted(replacements)}


def remeasurement_windows(dataset_id, limit, offset):
    with pool.connection() as conn:
        if datasets.retrieve(conn, dataset_id) is None:
            raise Problem(404, "dataset_missing", "Observation batch was not found.")
        return windows.for_dataset(conn, dataset_id, limit=limit, offset=offset)


def list_batches(limit, offset):
    with pool.connection() as conn:
        return datasets.latest(conn, limit, offset)
