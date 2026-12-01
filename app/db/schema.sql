-- Pulse 数据库结构
-- 约定 1：所有时间列一律存 UTC 的 ISO8601 字符串，格式 2026-11-30T20:47:00Z
-- 约定 2：唯一约束统一用「命名唯一索引」实现，便于报错定位与单独维护
-- 约定 3：本文件只放 DDL；PRAGMA（WAL / foreign_keys）由 app/db/init_db.py 负责
-- 表清单：v0.9 九张 + v1.0 两张（events / checkpoints）

-- 元信息
-- 记“这库是什么版本、上次同步到哪”
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,  -- key 主键，一条设置一行
    value TEXT NOT NULL
);

INSERT OR IGNORE INTO meta (key, value) VALUES ('schema_version', '1');

-- 仓库
-- 监控清单，一行一个仓库
CREATE TABLE IF NOT EXISTS repos (
    id             INTEGER PRIMARY KEY,
    full_name      TEXT NOT NULL UNIQUE,  -- full_name 唯一，同一个仓库不会录两遍
    language       TEXT,
    archived       INTEGER NOT NULL DEFAULT 0,
    is_fork        INTEGER NOT NULL DEFAULT 0,
    stars          INTEGER NOT NULL DEFAULT 0,
    default_branch TEXT,
    etag           TEXT,
    created_at     TEXT,  -- 可空：GitHub 对空仓库可能不返回值
    pushed_at      TEXT,  -- 可空：零提交的仓库没有 pushed_at
    last_synced_at TEXT   -- 可空：首次同步正在进行时还没写回
);

-- 提交
-- 提交摘要
CREATE TABLE IF NOT EXISTS commits (
    id           INTEGER PRIMARY KEY,
    repo_id      INTEGER NOT NULL REFERENCES repos(id),  -- (repo_id, sha) 唯一，重复同步一万次也只有一行
    sha          TEXT    NOT NULL,
    author       TEXT,
    message      TEXT,
    committed_at TEXT    NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_commits_repo_sha
    ON commits(repo_id, sha);
CREATE INDEX IF NOT EXISTS idx_commits_repo_time
    ON commits(repo_id, committed_at DESC);

-- 规则配置
-- R1–R5 的权重与参数
CREATE TABLE IF NOT EXISTS rules (
    code    TEXT PRIMARY KEY,  -- code 主键，一条规则只有一份配置
    name    TEXT    NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    weight  REAL    NOT NULL,
    params  TEXT    NOT NULL
);

-- 周快照
-- 某仓库某周的健康分
CREATE TABLE IF NOT EXISTS snapshots (
    id          INTEGER PRIMARY KEY,
    repo_id     INTEGER NOT NULL REFERENCES repos(id),  -- (repo_id, week) 唯一，一周只算一次，重跑覆盖不新增
    week        TEXT    NOT NULL,
    score       INTEGER NOT NULL,
    level       TEXT    NOT NULL,
    hits        TEXT    NOT NULL,
    computed_at TEXT    NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_snapshots_repo_week
    ON snapshots(repo_id, week);
CREATE INDEX IF NOT EXISTS idx_snap_week
    ON snapshots(week, level);

-- 周报
CREATE TABLE IF NOT EXISTS reports (
    id         INTEGER PRIMARY KEY,
    week       TEXT    NOT NULL,
    version    INTEGER NOT NULL DEFAULT 1,
    markdown   TEXT    NOT NULL,
    html       TEXT,
    model      TEXT,
    tokens_in  INTEGER DEFAULT 0,
    tokens_out INTEGER DEFAULT 0,
    cost_usd   REAL    DEFAULT 0,
    generator  TEXT    NOT NULL,
    created_at TEXT    NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_reports_week_version
    ON reports(week, version);

-- 运行记录
CREATE TABLE IF NOT EXISTS runs (
    id          INTEGER PRIMARY KEY,
    week        TEXT,
    trigger     TEXT NOT NULL,
    status      TEXT NOT NULL,
    steps       INTEGER DEFAULT 0,
    cost_usd    REAL    DEFAULT 0,
    tokens      INTEGER DEFAULT 0,
    error       TEXT,
    started_at  TEXT    NOT NULL,
    finished_at TEXT
);

-- 通知去重
-- 已推送过的通知
CREATE TABLE IF NOT EXISTS notifications (
    id         INTEGER PRIMARY KEY,
    channel    TEXT NOT NULL,
    dedupe_key TEXT NOT NULL,
    payload    TEXT NOT NULL,
    sent_at    TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_notifications_dedupe
    ON notifications(dedupe_key);

-- 分享链接
CREATE TABLE IF NOT EXISTS share_tokens (
    token      TEXT PRIMARY KEY,
    report_id  INTEGER NOT NULL REFERENCES reports(id),
    expires_at TEXT NOT NULL,
    views      INTEGER NOT NULL DEFAULT 0
);

-- v1.0 事件流
-- agent 每一步的结构化记录
CREATE TABLE IF NOT EXISTS events (
    id       INTEGER PRIMARY KEY,
    run_id   INTEGER NOT NULL REFERENCES runs(id),  -- (run_id, seq) 唯一，断点恢复时不会写重复事件
    seq      INTEGER NOT NULL,
    type     TEXT    NOT NULL,
    payload  TEXT    NOT NULL,
    ts       TEXT    NOT NULL,
    cost_usd REAL    DEFAULT 0
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_events_run_seq
    ON events(run_id, seq);

-- v1.0 断点
-- 每步之后的存档
CREATE TABLE IF NOT EXISTS checkpoints (
    id         INTEGER PRIMARY KEY,
    run_id     INTEGER NOT NULL REFERENCES runs(id),
    seq        INTEGER NOT NULL,
    state      TEXT    NOT NULL,
    created_at TEXT    NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_checkpoints_run_seq
    ON checkpoints(run_id, seq);
