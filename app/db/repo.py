"""仓储层：repos / commits 的读写。

约定：
- 只在这里写 SQL；
- 写函数不 commit，事务由调用方控制；
- 时间字符串必须是 UTC ISO8601（2026-11-30T20:47:00Z）。
"""

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class CommitRecord:
    """一条待写入的提交摘要；字段与 commits 表对应。"""

    sha: str
    committed_at: str
    author: str | None = None
    message: str | None = None


def upsert_repo(
    conn: sqlite3.Connection,
    full_name: str,
    *,
    language: str | None = None,
    archived: bool = False,
    is_fork: bool = False,
    stars: int = 0,
    default_branch: str | None = None,
    etag: str | None = None,
    created_at: str | None = None,
    pushed_at: str | None = None,
    last_synced_at: str | None = None,
) -> int:
    """按 full_name 插入或更新仓库，返回 repos.id。"""
    conn.execute(
        """
        INSERT INTO repos (
            full_name, language, archived, is_fork, stars,
            default_branch, etag, created_at, pushed_at, last_synced_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(full_name) DO UPDATE SET
            language = excluded.language,
            archived = excluded.archived,
            is_fork = excluded.is_fork,
            stars = excluded.stars,
            default_branch = excluded.default_branch,
            etag = COALESCE(excluded.etag, repos.etag),
            created_at = COALESCE(excluded.created_at, repos.created_at),
            pushed_at = COALESCE(excluded.pushed_at, repos.pushed_at),
            last_synced_at = COALESCE(excluded.last_synced_at, repos.last_synced_at)
        """,
        (
            full_name,
            language,
            int(archived),
            int(is_fork),
            stars,
            default_branch,
            etag,
            created_at,
            pushed_at,
            last_synced_at,
        ),
    )
    row = conn.execute(
        "SELECT id FROM repos WHERE full_name = ?", (full_name,)
    ).fetchone()
    if row is None:
        raise RuntimeError(f"upsert 后找不到仓库：{full_name}")
    return int(row["id"])


def get_repo_by_full_name(
    conn: sqlite3.Connection, full_name: str
) -> sqlite3.Row | None:
    """按 owner/name 查仓库；不存在返回 None。"""
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM repos WHERE full_name = ?", (full_name,)
    ).fetchone()
    return row


def upsert_commits(
    conn: sqlite3.Connection,
    repo_id: int,
    commits: Iterable[CommitRecord],
) -> int:
    """批量写入提交；已存在的 (repo_id, sha) 跳过，返回新增行数。"""
    before = conn.total_changes
    conn.executemany(
        """
        INSERT INTO commits (repo_id, sha, author, message, committed_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(repo_id, sha) DO NOTHING
        """,
        ((repo_id, c.sha, c.author, c.message, c.committed_at) for c in commits),
    )
    return conn.total_changes - before
