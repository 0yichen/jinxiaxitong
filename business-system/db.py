"""数据库模块：SQLite 初始化、连接管理、Schema 维护。

设计目标：
- 直接使用标准库 sqlite3，不引入 SQLAlchemy。
- 数据库文件路径由环境变量 DATABASE 控制，缺省 business.db。
- 首次启动自动 init_db()：建表 + 创建默认 admin 账号。
- 提供 @contextmanager 装饰的 get_db()，自动关闭连接。
- 默认开启外键约束、Row 工厂，使结果可按字段名访问。
"""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from typing import Iterator

from werkzeug.security import generate_password_hash

# 数据库文件路径：环境变量 DATABASE 优先，缺省 business.db（相对工作目录）
DATABASE_PATH = os.environ.get("DATABASE", "business.db")

# 状态枚举
AFTERSALES_STATUSES = ("pending", "processing", "closed")
AFTERSALES_STATUS_LABELS = {
    "pending": "待处理",
    "processing": "处理中",
    "closed": "已完成",
}

# 用户角色
USER_ROLES = ("admin", "user")
USER_ROLE_LABELS = {"admin": "管理员", "user": "普通用户"}


def _connect() -> sqlite3.Connection:
    """创建一条新的 SQLite 连接。"""
    conn = sqlite3.connect(DATABASE_PATH, detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    # 外键约束默认关闭，需要手动开启
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def get_db() -> Iterator[sqlite3.Connection]:
    """数据库连接的上下文管理器。退出时自动 commit/rollback + close。"""
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,
    role          TEXT    NOT NULL DEFAULT 'user' CHECK (role IN ('admin','user')),
    created_at    TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS purchase_orders (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    model          TEXT    NOT NULL,
    quantity       INTEGER NOT NULL CHECK (quantity > 0),
    unit_price     REAL    NOT NULL CHECK (unit_price >= 0),
    supplier       TEXT    NOT NULL,
    purchase_date  TEXT    NOT NULL,                 -- YYYY-MM-DD
    operator_id    INTEGER NOT NULL,
    remark         TEXT    NOT NULL DEFAULT '',
    created_at     TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    FOREIGN KEY (operator_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS sales_orders (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    model          TEXT    NOT NULL,
    quantity       INTEGER NOT NULL CHECK (quantity > 0),
    unit_price     REAL    NOT NULL CHECK (unit_price >= 0),
    customer       TEXT    NOT NULL,
    sale_date      TEXT    NOT NULL,                 -- YYYY-MM-DD
    operator_id    INTEGER NOT NULL,
    remark         TEXT    NOT NULL DEFAULT '',
    created_at     TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    FOREIGN KEY (operator_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS aftersales (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    model        TEXT    NOT NULL,
    customer     TEXT    NOT NULL,
    issue        TEXT    NOT NULL,
    status       TEXT    NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending','processing','closed')),
    handler_id   INTEGER,                            -- 处理人，可空
    cost         REAL    NOT NULL DEFAULT 0 CHECK (cost >= 0),
    opened_at    TEXT    NOT NULL,                   -- YYYY-MM-DD
    closed_at    TEXT,                               -- YYYY-MM-DD
    remark       TEXT    NOT NULL DEFAULT '',
    created_at   TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    FOREIGN KEY (handler_id) REFERENCES users(id)
);

CREATE INDEX IF NOT EXISTS idx_purchase_date   ON purchase_orders(purchase_date);
CREATE INDEX IF NOT EXISTS idx_purchase_supplier ON purchase_orders(supplier);
CREATE INDEX IF NOT EXISTS idx_sales_date      ON sales_orders(sale_date);
CREATE INDEX IF NOT EXISTS idx_sales_customer  ON sales_orders(customer);
CREATE INDEX IF NOT EXISTS idx_aftersales_status ON aftersales(status);
"""


def init_db() -> None:
    """初始化数据库：建表 + 创建默认 admin 账号。

    幂等：重复执行不会破坏现有数据。
    """
    with get_db() as conn:
        conn.executescript(SCHEMA)
        # 默认管理员账号
        row = conn.execute(
            "SELECT id FROM users WHERE username = ?", ("admin",)
        ).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                ("admin", generate_password_hash("admin123"), "admin"),
            )
            print(
                "[init_db] 已创建默认管理员账号：admin / admin123 "
                "（请尽快登录后修改密码！）"
            )
