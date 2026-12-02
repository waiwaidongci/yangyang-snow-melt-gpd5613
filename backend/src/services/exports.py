import csv
import io

from src.database import pool
from src.domain import handoff
from src.domain.contract import RESOURCE
from src.enums import Verdict
from src.errors import Problem
from src.models import reviews, runs, windows


def publication(run_id):
    with pool.connection() as conn:
        run = runs.retrieve(conn, run_id)
        if run is None:
            raise Problem(404, "run_missing", "Run was not found.")
        review = reviews.retrieve(conn, run_id)
    if review is None or review["verdict"] != Verdict.APPROVE:
        raise Problem(409, "release_not_approved", "Publication requires reviewer approval.")
    return {
        "release_id": run_id,
        "resource": RESOURCE,
        "dataset_id": run["dataset_id"],
        "dataset_sha256": run["report"]["dataset_sha256"],
        "metrics": run["report"]["metrics"],
        "diagnostics": run["report"]["diagnostics"],
        "handoff": run["report"]["handoff"],
        "artifact": run["report"]["artifact"],
        "review": review,
    }


def render_csv(release):
    artifact = release["artifact"]
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=artifact["columns"])
    writer.writeheader()
    for row in artifact["records"]:
        # Untrusted sample IDs and categories must not become spreadsheet formulas.
        safe = {
            key: "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value
            for key, value in row.items()
        }
        writer.writerow(safe)
    return buffer.getvalue()


def _stored_plan(records, stored, prior, capacity):
    items = [{
        "window_id": str(row["id"]),
        "id": row["observation_id"], "ramp_sector": row["ramp_sector"], "exposure": row["exposure"],
        "reference_snow_depth_cm": row["reference_snow_depth_cm"],
        "observe_from_minute": row["observe_from_minute"],
        "observe_through_minute": row["observe_through_minute"],
        "tail_exceedance_probability": row["tail_exceedance_probability"],
        "continues": str(row["continues"]) if row["continues"] else None,
    } for row in stored]
    plan_roots = [item for item in items if item["continues"] is None]
    prior_roots = [row for row in prior if row["continues"] is None]
    sectors = {row["ramp_sector"] for row in prior_roots} | {item["ramp_sector"] for item in plan_roots}
    exposures = {row["exposure"] for row in prior_roots} | {item["exposure"] for item in plan_roots}
    eligible = sum(1 for row in records if row["review"])
    return {
        "items": items, "capacity_unit": "melt_test_recheck_windows",
        "eligible_tail_trials": eligible, "deferred_tail_trials": eligible - len(items),
        "continued_tail_trials": len(items) - len(plan_roots),
        "prior_round_windows": len(prior_roots),
        "remaining_capacity": max(0, capacity - len(prior_roots) - len(plan_roots)),
        "covered_sectors": len(sectors), "covered_exposures": sorted(exposures),
    }


def allocation(run_id, capacity):
    released = publication(run_id)
    records = released["artifact"]["records"]
    if capacity == 0:
        plan = handoff.plan(records, 0)
    else:
        with pool.connection() as conn:
            stored = windows.for_plan(conn, run_id, capacity)
            if not stored:
                prior = windows.for_dataset(conn, released["dataset_id"], exclude_run=run_id)
                windows.insert(conn, released["dataset_id"], run_id, capacity,
                               handoff.plan(records, capacity, prior)["items"])
                stored = windows.for_plan(conn, run_id, capacity)
            prior = windows.for_dataset(conn, released["dataset_id"], exclude_run=run_id)
            # A persisted plan is read back as first generated: only windows handed
            # off earlier count as prior, so later rounds never rewrite its summary.
            if stored:
                cutoff = min((row["created_at"], row["id"]) for row in stored)
                prior = [row for row in prior if (row["created_at"], row["id"]) < cutoff]
        plan = _stored_plan(records, stored, prior, capacity)
    return {
        **plan,
        "capacity": capacity,
        "release_id": released["release_id"],
        "dataset_sha256": released["dataset_sha256"],
        "action": released["handoff"]["action"],
        # Basis for starting the round and the actual covered windows, for handoff read-back.
        "basis": {
            "release_id": released["release_id"],
            "dataset_sha256": released["dataset_sha256"],
            "review": released["review"],
            "metrics": released["metrics"],
            "diagnostics": released["diagnostics"],
        },
    }
