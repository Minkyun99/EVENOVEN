# -*- coding: utf-8 -*-
import sqlite3
from pathlib import Path
from datetime import datetime


def get_conn(db_path: str):
    db_file = Path(__file__).resolve().parent.joinpath(db_path).resolve()
    db_file.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(str(db_file))


def init_registry(db_path: str):
    conn = get_conn(db_path)
    cur = conn.cursor()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS batch_state (
        source_name TEXT PRIMARY KEY,
        last_seen_batch_id TEXT,
        last_trained_batch_id TEXT,
        last_scored_batch_id TEXT,
        updated_at TEXT
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS model_registry (
        model_version TEXT PRIMARY KEY,
        dataset_version TEXT,
        train_snapshot_path TEXT,
        valid_metrics_json_path TEXT,
        test_metrics_json_path TEXT,
        status TEXT,
        created_at TEXT,
        promoted_at TEXT
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS pipeline_runs (
        run_id INTEGER PRIMARY KEY AUTOINCREMENT,
        pipeline_type TEXT,
        status TEXT,
        started_at TEXT,
        ended_at TEXT,
        message TEXT
    )
    """)

    conn.commit()
    conn.close()


def get_batch_state(db_path: str, source_name: str) -> dict | None:
    conn = get_conn(db_path)
    cur = conn.cursor()
    cur.execute(
        "SELECT source_name, last_seen_batch_id, last_trained_batch_id, last_scored_batch_id, updated_at "
        "FROM batch_state WHERE source_name=?",
        (source_name,)
    )
    row = cur.fetchone()
    conn.close()

    if not row:
        return None

    return {
        "source_name": row[0],
        "last_seen_batch_id": row[1],
        "last_trained_batch_id": row[2],
        "last_scored_batch_id": row[3],
        "updated_at": row[4],
    }


def upsert_batch_state(
    db_path: str,
    source_name: str,
    last_seen_batch_id: str | None = None,
    last_trained_batch_id: str | None = None,
    last_scored_batch_id: str | None = None,
):
    conn = get_conn(db_path)
    cur = conn.cursor()

    existing = get_batch_state(db_path, source_name)
    now = datetime.utcnow().isoformat()

    if existing is None:
        cur.execute("""
        INSERT INTO batch_state (
            source_name, last_seen_batch_id, last_trained_batch_id, last_scored_batch_id, updated_at
        ) VALUES (?, ?, ?, ?, ?)
        """, (source_name, last_seen_batch_id, last_trained_batch_id, last_scored_batch_id, now))
    else:
        cur.execute("""
        UPDATE batch_state
        SET last_seen_batch_id = COALESCE(?, last_seen_batch_id),
            last_trained_batch_id = COALESCE(?, last_trained_batch_id),
            last_scored_batch_id = COALESCE(?, last_scored_batch_id),
            updated_at = ?
        WHERE source_name = ?
        """, (last_seen_batch_id, last_trained_batch_id, last_scored_batch_id, now, source_name))

    conn.commit()
    conn.close()


def register_model(
    db_path: str,
    model_version: str,
    dataset_version: str,
    train_snapshot_path: str,
    valid_metrics_json_path: str,
    test_metrics_json_path: str,
    status: str = "candidate",
):
    conn = get_conn(db_path)
    cur = conn.cursor()
    now = datetime.utcnow().isoformat()

    cur.execute("""
    INSERT OR REPLACE INTO model_registry (
        model_version, dataset_version, train_snapshot_path,
        valid_metrics_json_path, test_metrics_json_path,
        status, created_at, promoted_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL)
    """, (
        model_version,
        dataset_version,
        train_snapshot_path,
        valid_metrics_json_path,
        test_metrics_json_path,
        status,
        now,
    ))

    conn.commit()
    conn.close()


def promote_model(db_path: str, model_version: str):
    conn = get_conn(db_path)
    cur = conn.cursor()
    now = datetime.utcnow().isoformat()

    cur.execute("UPDATE model_registry SET status='archived' WHERE status='production'")
    cur.execute(
        "UPDATE model_registry SET status='production', promoted_at=? WHERE model_version=?",
        (now, model_version)
    )

    conn.commit()
    conn.close()


def get_production_model(db_path: str) -> dict | None:
    conn = get_conn(db_path)
    cur = conn.cursor()
    cur.execute("""
    SELECT model_version, dataset_version, train_snapshot_path,
           valid_metrics_json_path, test_metrics_json_path,
           status, created_at, promoted_at
    FROM model_registry
    WHERE status='production'
    LIMIT 1
    """)
    row = cur.fetchone()
    conn.close()

    if not row:
        return None

    return {
        "model_version": row[0],
        "dataset_version": row[1],
        "train_snapshot_path": row[2],
        "valid_metrics_json_path": row[3],
        "test_metrics_json_path": row[4],
        "status": row[5],
        "created_at": row[6],
        "promoted_at": row[7],
    }

def register_model(
    db_path: str,
    model_version: str,
    dataset_version: str,
    train_snapshot_path: str,
    valid_metrics_json_path: str,
    test_metrics_json_path: str,
    status: str = "candidate",
):
    conn = get_conn(db_path)
    cur = conn.cursor()
    from datetime import datetime
    now = datetime.utcnow().isoformat()

    cur.execute("""
    INSERT OR REPLACE INTO model_registry (
        model_version, dataset_version, train_snapshot_path,
        valid_metrics_json_path, test_metrics_json_path,
        status, created_at, promoted_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL)
    """, (
        model_version,
        dataset_version,
        train_snapshot_path,
        valid_metrics_json_path,
        test_metrics_json_path,
        status,
        now,
    ))

    conn.commit()
    conn.close()