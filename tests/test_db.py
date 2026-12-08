import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.db.init_db import connect, init_db
from app.db.repo import (
    CommitRecord,
    get_repo_by_full_name,
    upsert_commits,
    upsert_repo,
)


@pytest.fixture()
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    db_path = init_db(tmp_path / "test.db")
    connection = connect(db_path)
    yield connection
    connection.close()


def test_init_db_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "pulse.db"

    assert init_db(db_path) == db_path
    assert init_db(db_path) == db_path

    connection = connect(db_path)
    try:
        row = connection.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'"
        ).fetchone()
        assert row is not None
        assert row["value"] == "1"

        tables = {
            r["name"]
            for r in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        assert {"repos", "commits"} <= tables
    finally:
        connection.close()


def test_wal_mode_and_foreign_keys(tmp_path: Path) -> None:
    db_path = init_db(tmp_path / "pulse.db")
    connection = connect(db_path)
    try:
        journal_mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
        assert journal_mode.lower() == "wal"

        foreign_keys = connection.execute("PRAGMA foreign_keys").fetchone()[0]
        assert foreign_keys == 1
    finally:
        connection.close()


def test_required_indexes_exist(tmp_path: Path) -> None:
    connection = connect(init_db(tmp_path / "pulse.db"))
    try:
        commit_indexes = {
            row["name"] for row in connection.execute("PRAGMA index_list('commits')")
        }
        assert "idx_commits_repo_time" in commit_indexes

        repo_indexes = list(connection.execute("PRAGMA index_list('repos')"))
        has_full_name_unique = False
        for row in repo_indexes:
            if row["unique"] != 1:
                continue
            columns = [
                info["name"]
                for info in connection.execute(f"PRAGMA index_info('{row['name']}')")
            ]
            if columns == ["full_name"]:
                has_full_name_unique = True
                break
        assert has_full_name_unique
    finally:
        connection.close()


def test_upsert_repo_inserts_then_updates(conn: sqlite3.Connection) -> None:
    repo_id = upsert_repo(conn, "octocat/hello", stars=1)
    conn.commit()

    same_id = upsert_repo(conn, "octocat/hello", stars=99, language="Python")
    conn.commit()

    assert same_id == repo_id
    row = get_repo_by_full_name(conn, "octocat/hello")
    assert row is not None
    assert row["stars"] == 99
    assert row["language"] == "Python"
    assert conn.execute("SELECT COUNT(*) FROM repos").fetchone()[0] == 1

    assert get_repo_by_full_name(conn, "missing/repo") is None


def test_upsert_commits_is_idempotent(conn: sqlite3.Connection) -> None:
    repo_id = upsert_repo(conn, "octocat/hello")
    first = upsert_commits(
        conn,
        repo_id,
        [
            CommitRecord(sha="a", committed_at="2026-11-01T00:00:00Z"),
            CommitRecord(sha="b", committed_at="2026-11-02T00:00:00Z"),
        ],
    )
    conn.commit()
    assert first == 2

    second = upsert_commits(
        conn,
        repo_id,
        [
            CommitRecord(sha="b", committed_at="2026-11-02T00:00:00Z"),
            CommitRecord(sha="c", committed_at="2026-11-03T00:00:00Z"),
        ],
    )
    conn.commit()
    assert second == 1
    assert conn.execute("SELECT COUNT(*) FROM commits").fetchone()[0] == 3


def test_upsert_commits_requires_existing_repo(
    conn: sqlite3.Connection,
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        upsert_commits(
            conn,
            999,
            [CommitRecord(sha="a", committed_at="2026-11-01T00:00:00Z")],
        )
