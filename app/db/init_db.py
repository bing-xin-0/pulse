"""数据库初始化：建库、建表、开 WAL。

重复执行安全：schema.sql 里全部是 IF NOT EXISTS / INSERT OR IGNORE。
"""

import sqlite3
from pathlib import Path

from app.config import BASE_DIR

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
DEFAULT_DB_PATH = BASE_DIR / "data" / "pulse.db"


def resolve_db_path(db_path: str | Path | None = None) -> Path:
    """把相对路径锚定到项目根目录，避免受当前工作目录影响。"""
    if db_path is None:
        return DEFAULT_DB_PATH

    if str(db_path) == ":memory:":
        raise ValueError("init_db 需要真实文件路径，WAL 对内存库无效")

    path = Path(db_path)
    if not path.is_absolute():
        path = BASE_DIR / path
    return path


def connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    """打开数据库连接：Row 工厂 + 每条连接都要开的 foreign_keys。"""
    conn = sqlite3.connect(resolve_db_path(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(db_path: str | Path | None = None) -> Path:
    """创建数据库文件并应用 schema；重复调用不会报错。"""
    path = resolve_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    # isolation_level=None：关掉 Python 的隐式事务，
    # PRAGMA 和显式的 BEGIN/COMMIT 才好控制。
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")

        script = SCHEMA_PATH.read_text(encoding="utf-8")
        try:
            conn.executescript(f"BEGIN;\n{script}\nCOMMIT;")
        except sqlite3.Error:
            if conn.in_transaction:
                conn.rollback()
            raise

        version = conn.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'"
        ).fetchone()
        if version is None:
            raise RuntimeError("schema.sql 没有写入 schema_version")
    finally:
        conn.close()

    return path


if __name__ == "__main__":
    print(init_db())
