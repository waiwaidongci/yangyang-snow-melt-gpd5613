from uuid import uuid4

from psycopg.types.json import Jsonb


SUMMARY = "id, name, checksum, row_count, created_at"


def insert(conn, name, checksum, rows, actor_id):
    created = conn.execute(
        f"INSERT INTO datasets(id,name,checksum,rows,row_count,created_by) "
        f"VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(name) DO NOTHING RETURNING {SUMMARY}",
        (uuid4(), name, checksum, Jsonb(rows), len(rows), actor_id),
    ).fetchone()
    if created:
        return created, True
    return conn.execute(f"SELECT {SUMMARY} FROM datasets WHERE name=%s", (name,)).fetchone(), False


def retrieve(conn, dataset_id, lock=False):
    statement = "SELECT * FROM datasets WHERE id=%s"
    if lock == "share":
        statement += " FOR SHARE"
    elif lock:
        statement += " FOR UPDATE"
    return conn.execute(statement, (dataset_id,)).fetchone()


def update_rows(conn, dataset_id, rows, checksum):
    return conn.execute(
        f"UPDATE datasets SET rows=%s, checksum=%s WHERE id=%s RETURNING {SUMMARY}",
        (Jsonb(rows), checksum, dataset_id),
    ).fetchone()


def latest(conn, limit, offset):
    return conn.execute(
        f"SELECT {SUMMARY} FROM datasets ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
        (limit, offset),
    ).fetchall()
