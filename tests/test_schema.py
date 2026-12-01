import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

SCHEMA = Path(__file__).resolve().parent.parent / "app" / "db" / "schema.sql"

TABLES = {
    "meta",
    "repos",
    "commits",
    "rules",
    "snapshots",
    "reports",
    "runs",
    "notifications",
    "share_tokens",
    "events",
    "checkpoints",
}


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    c = sqlite3.connect(":memory:")
    c.executescript(SCHEMA.read_text(encoding="utf-8"))
    yield c
    c.close()


def test_all_tables_exist(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        "select name from sqlite_master where type='table' and name not like 'sqlite_%'"
    )
    assert {name for (name,) in rows} == TABLES


def test_time_columns_are_text(conn: sqlite3.Connection) -> None:
    expected = {
        "repos": ["created_at", "pushed_at", "last_synced_at"],
        "commits": ["committed_at"],
        "snapshots": ["computed_at"],
        "reports": ["created_at"],
        "runs": ["started_at", "finished_at"],
        "notifications": ["sent_at"],
        "share_tokens": ["expires_at"],
        "events": ["ts"],
        "checkpoints": ["created_at"],
    }
    for table, cols in expected.items():
        info = {row[1]: row[2] for row in conn.execute(f"pragma table_info({table})")}
        for col in cols:
            assert info[col] == "TEXT", f"{table}.{col} 必须是 TEXT"


def _insert_twice(
    conn: sqlite3.Connection, table: str, cols: str, values: tuple[object, ...]
) -> None:
    placeholders = ",".join("?" * len(values))
    conn.execute(f"insert into {table} ({cols}) values ({placeholders})", values)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(f"insert into {table} ({cols}) values ({placeholders})", values)


def test_commit_sync_is_idempotent(conn: sqlite3.Connection) -> None:
    conn.execute("insert into repos (id, full_name) values (1, 'owner/name')")
    _insert_twice(
        conn,
        "commits",
        "repo_id, sha, committed_at",
        (1, "abc123", "2026-11-01T00:00:00Z"),
    )


def test_snapshot_unique_per_week(conn: sqlite3.Connection) -> None:
    conn.execute("insert into repos (id, full_name) values (1, 'owner/name')")
    _insert_twice(
        conn,
        "snapshots",
        "repo_id, week, score, level, hits, computed_at",
        (1, "2026-W49", 80, "healthy", "[]", "2026-11-01T00:00:00Z"),
    )


def test_report_version_unique(conn: sqlite3.Connection) -> None:
    _insert_twice(
        conn,
        "reports",
        "week, version, markdown, generator, created_at",
        ("2026-W49", 1, "# x", "script", "2026-11-01T00:00:00Z"),
    )


def test_notification_not_resent(conn: sqlite3.Connection) -> None:
    _insert_twice(
        conn,
        "notifications",
        "channel, dedupe_key, payload, sent_at",
        ("feishu", "feishu:report:2026-W49", "{}", "2026-11-01T00:00:00Z"),
    )


def test_event_and_checkpoint_seq_unique(conn: sqlite3.Connection) -> None:
    conn.execute(
        "insert into runs (id, trigger, status, started_at) "
        "values (1, 'cli', 'running', '2026-11-01T00:00:00Z')"
    )
    _insert_twice(
        conn,
        "events",
        "run_id, seq, type, payload, ts",
        (1, 1, "run_started", "{}", "2026-11-01T00:00:00Z"),
    )
    _insert_twice(
        conn,
        "checkpoints",
        "run_id, seq, state, created_at",
        (1, 1, "{}", "2026-11-01T00:00:00Z"),
    )
