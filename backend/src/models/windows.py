"""Persisted recheck windows: the handed-off plan that later rounds continue."""


def for_plan(conn, run_id, capacity):
    return conn.execute(
        "SELECT * FROM remeasurement_windows WHERE run_id=%s AND capacity=%s ORDER BY created_at, id",
        (run_id, capacity),
    ).fetchall()


def for_dataset(conn, dataset_id, exclude_run=None, limit=None, offset=0):
    statement = "SELECT * FROM remeasurement_windows WHERE dataset_id=%s"
    args = [dataset_id]
    if exclude_run is not None:
        statement += " AND run_id<>%s"
        args.append(exclude_run)
    statement += " ORDER BY created_at, id"
    if limit is not None:
        statement += " LIMIT %s OFFSET %s"
        args += [limit, offset]
    return conn.execute(statement, args).fetchall()


def insert(conn, dataset_id, run_id, capacity, items):
    for item in items:
        conn.execute(
            """INSERT INTO remeasurement_windows(id,dataset_id,run_id,capacity,observation_id,
               ramp_sector,exposure,reference_snow_depth_cm,observe_from_minute,observe_through_minute,
               tail_exceedance_probability,continues)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (run_id,capacity,observation_id) DO NOTHING""",
            (
                item["window_id"], dataset_id, run_id, capacity, item["id"],
                item["ramp_sector"], item["exposure"], item["reference_snow_depth_cm"],
                item["observe_from_minute"], item["observe_through_minute"],
                item["tail_exceedance_probability"], item["continues"],
            ),
        )
