"""
Unified SQLite database layer for UCBOT.
Thread-safe connection pooling, clean shutdown, schema migrations,
and full support for users, products, voucher codes, KV store,
transactions, deliveries, app settings, and UID API metrics.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Union

from config.settings import get_settings

logger = logging.getLogger("UCBot.db")

_thread_local = threading.local()
_init_lock = threading.Lock()
_conn_lock = threading.Lock()
_tracked_connections: List[sqlite3.Connection] = []
_db_initialized = False
_initialized_path: Optional[str] = None


def get_db_path() -> str:
    """Resolve current database path from centralized settings."""
    return get_settings().db_path


def _get_current_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _dict_to_json(data: Optional[dict]) -> str:
    return json.dumps(data) if data else "{}"


def _json_to_dict(json_str: Optional[str]) -> dict:
    try:
        return json.loads(json_str) if json_str else {}
    except Exception:
        return {}


def get_connection() -> sqlite3.Connection:
    """Get thread-local SQLite connection, initializing schema if needed."""
    db_path = get_db_path()
    conn = getattr(_thread_local, "connection", None)
    conn_path = getattr(_thread_local, "db_path", None)

    if conn is None or conn_path != db_path:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        init_database()
        conn = sqlite3.connect(db_path, check_same_thread=False, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA cache_size=-32000")
        conn.execute("PRAGMA temp_store=MEMORY")

        _thread_local.connection = conn
        _thread_local.db_path = db_path
        with _conn_lock:
            _tracked_connections.append(conn)

    return conn


def close_all_connections() -> None:
    """Close all tracked SQLite connections cleanly during shutdown."""
    with _conn_lock:
        while _tracked_connections:
            conn = _tracked_connections.pop()
            try:
                conn.close()
            except Exception:
                pass
    _thread_local.connection = None
    _thread_local.db_path = None
    logger.info("All SQLite connections closed cleanly")


@contextmanager
def get_db():
    """Context manager yielding a thread-local SQLite connection."""
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def execute_query(
    query: str,
    params: tuple = (),
    fetch_one: bool = False,
    fetch_all: bool = False,
) -> Any:
    """Execute SQL query with automatic commit/rollback."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(query, params)
        if fetch_one:
            row = cursor.fetchone()
            return dict(row) if row else None
        if fetch_all:
            rows = cursor.fetchall()
            return [dict(r) for r in rows]
        conn.commit()
        return cursor.lastrowid
    except Exception as exc:
        conn.rollback()
        logger.error("Database query error: %s", exc)
        raise
    finally:
        cursor.close()


def _ensure_column(cursor: sqlite3.Cursor, table: str, column: str, definition: str) -> None:
    cursor.execute(f"PRAGMA table_info({table})")
    existing = {row[1] for row in cursor.fetchall()}
    if column not in existing:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_database(force: bool = False) -> bool:
    """Initialize SQLite database tables and indexes idempotently."""
    global _db_initialized, _initialized_path
    db_path = get_db_path()

    if _db_initialized and _initialized_path == db_path and not force:
        return True

    with _init_lock:
        if _db_initialized and _initialized_path == db_path and not force:
            return True
        try:
            db_dir = os.path.dirname(db_path)
            if db_dir and not os.path.exists(db_dir):
                os.makedirs(db_dir, exist_ok=True)
                logger.info("Created database directory: %s", db_dir)

            conn = sqlite3.connect(db_path, timeout=15.0)
            cursor = conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")

            # Users
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    group_id TEXT DEFAULT '',
                    balance REAL DEFAULT 0.0,
                    status TEXT DEFAULT 'Regular',
                    due_limit REAL DEFAULT 0.0,
                    due_balance REAL DEFAULT 0.0,
                    extra_data TEXT DEFAULT '{}',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # User custom product prices
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS user_product_prices (
                    user_id TEXT NOT NULL,
                    product_name TEXT NOT NULL,
                    price REAL NOT NULL DEFAULT 0.0,
                    usdt_price REAL DEFAULT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (user_id, product_name),
                    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
                )
            """)

            # Products
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS products (
                    product_name TEXT PRIMARY KEY,
                    price REAL NOT NULL DEFAULT 0.0,
                    usdt_price REAL DEFAULT 0.0,
                    extra_data TEXT DEFAULT '{}',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Migrate existing schema if needed
            _ensure_column(cursor, "user_product_prices", "usdt_price", "REAL DEFAULT NULL")
            _ensure_column(cursor, "products", "usdt_price", "REAL DEFAULT 0.0")

            # Product codes
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS product_codes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_name TEXT NOT NULL,
                    code TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (product_name) REFERENCES products(product_name) ON DELETE CASCADE
                )
            """)

            # DataDome / Invoice cookie pool
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS invoice_ids (
                    invoice_id TEXT PRIMARY KEY,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Due users & Regular users
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS due_users (
                    user_id TEXT PRIMARY KEY,
                    added_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS regular_users (
                    user_id TEXT PRIMARY KEY,
                    added_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Latest payment invoice tracking
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS user_latest_invoice (
                    user_id TEXT PRIMARY KEY,
                    invoice_id TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Key-Value Store (for API keys, feature toggles, etc.)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS kv_store (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Transactions & Deliveries (for API endpoints & Admin telemetry)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS transactions (
                    trxid TEXT PRIMARY KEY,
                    amount REAL DEFAULT 0.0,
                    gateway TEXT DEFAULT '',
                    subtype TEXT DEFAULT '',
                    user_id TEXT DEFAULT '',
                    status TEXT DEFAULT 'pending',
                    from_balance REAL DEFAULT 0.0,
                    from_due REAL DEFAULT 0.0,
                    currency TEXT DEFAULT 'bdt',
                    player_id TEXT DEFAULT '',
                    player TEXT DEFAULT '',
                    charged REAL DEFAULT 0.0,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS deliveries (
                    order_id TEXT PRIMARY KEY,
                    user_id TEXT DEFAULT '',
                    user_name TEXT DEFAULT '',
                    command TEXT DEFAULT '',
                    product_type TEXT DEFAULT '',
                    currency TEXT DEFAULT 'bdt',
                    payment TEXT DEFAULT '',
                    status TEXT DEFAULT '',
                    products TEXT DEFAULT '[]',
                    total_price REAL DEFAULT 0.0,
                    base_price REAL DEFAULT 0.0,
                    fee_amount REAL DEFAULT 0.0,
                    is_admin INTEGER DEFAULT 0,
                    balance_before REAL DEFAULT 0.0,
                    balance_after REAL DEFAULT 0.0,
                    balance_used REAL DEFAULT 0.0,
                    due_before REAL DEFAULT 0.0,
                    due_after REAL DEFAULT 0.0,
                    due_used REAL DEFAULT 0.0,
                    due_limit REAL DEFAULT 0.0,
                    player_id TEXT DEFAULT '',
                    chat_id INTEGER DEFAULT 0,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS due_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    product_name TEXT NOT NULL,
                    qty INTEGER DEFAULT 1,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # App Settings (Admin Panel configuration & module toggles)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # UID API Metrics
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS api_metrics (
                    api_id TEXT PRIMARY KEY,
                    total_requests INTEGER DEFAULT 0,
                    success_count INTEGER DEFAULT 0,
                    failure_count INTEGER DEFAULT 0,
                    total_latency_ms REAL DEFAULT 0.0,
                    last_error TEXT DEFAULT '',
                    last_checked_at TEXT DEFAULT ''
                )
            """)

            # Indexes
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_status ON users(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_due_balance ON users(due_balance)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_group_id ON users(group_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_product_codes_product ON product_codes(product_name)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_product_codes_code ON product_codes(code)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_prices_user ON user_product_prices(user_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_prices_product ON user_product_prices(product_name)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_latest_invoice_user ON user_latest_invoice(user_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_transactions_user ON transactions(user_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_deliveries_user ON deliveries(user_id)")

            conn.commit()
            conn.close()

            _db_initialized = True
            _initialized_path = db_path
            logger.info("Database initialized: %s", db_path)
            return True
        except Exception as exc:
            logger.error("Database initialization failed: %s", exc, exc_info=True)
            return False


def check_health() -> Dict[str, Any]:
    """Verify SQLite connectivity and return table row counts and file size."""
    db_path = get_db_path()
    try:
        row = execute_query("SELECT 1 AS ok", (), fetch_one=True)
        tables = [
            "users",
            "products",
            "product_codes",
            "invoice_ids",
            "regular_users",
            "transactions",
            "deliveries",
            "kv_store",
        ]
        counts: Dict[str, int] = {}
        for tbl in tables:
            res = execute_query(f"SELECT COUNT(*) AS c FROM {tbl}", (), fetch_one=True)
            counts[tbl] = int(res["c"]) if res else 0
        size_bytes = os.path.getsize(db_path) if os.path.exists(db_path) else 0
        return {
            "connected": bool(row and row.get("ok") == 1),
            "db_path": db_path,
            "size_bytes": size_bytes,
            "tables": counts,
        }
    except Exception as exc:
        return {
            "connected": False,
            "db_path": db_path,
            "error": str(exc),
            "tables": {},
        }


# ═══════════════════════════════════════════════════════════
#                    USER OPERATIONS
# ═══════════════════════════════════════════════════════════

def create_user(
    user_id: Union[int, str],
    name: str,
    group_id: str = "",
    balance: float = 0.0,
    status: str = "Regular",
    due_limit: float = 0.0,
    due_balance: float = 0.0,
    product_prices: Optional[Dict[str, float]] = None,
    **extra_fields,
) -> bool:
    try:
        uid = str(user_id)
        extra_data = _dict_to_json(extra_fields)
        ts = _get_current_timestamp()
        execute_query(
            """
            INSERT INTO users (user_id, name, group_id, balance, status, due_limit,
                             due_balance, extra_data, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uid,
                name,
                str(group_id or ""),
                float(balance),
                status,
                float(due_limit),
                float(due_balance),
                extra_data,
                ts,
                ts,
            ),
        )
        if product_prices:
            batch_set_user_product_prices(uid, product_prices)
        return True
    except Exception as exc:
        logger.error("Error creating user %s: %s", user_id, exc)
        return False


def get_user(user_id: Union[int, str]) -> Optional[Dict[str, Any]]:
    try:
        uid = str(user_id)
        user = execute_query("SELECT * FROM users WHERE user_id = ?", (uid,), fetch_one=True)
        if not user:
            return None
        extra = _json_to_dict(user.get("extra_data", "{}"))
        user_dict = dict(user)
        user_dict.pop("extra_data", None)
        user_dict.update(extra)

        prices = execute_query(
            "SELECT product_name, price, usdt_price FROM user_product_prices WHERE user_id = ?",
            (uid,),
            fetch_all=True,
        )
        user_dict["product_prices"] = {p["product_name"]: p["price"] for p in prices}
        user_dict["product_prices_detail"] = {
            p["product_name"]: {"bdt_price": p["price"], "usdt_price": p["usdt_price"]}
            for p in prices
        }
        return user_dict
    except Exception as exc:
        logger.error("Error getting user %s: %s", user_id, exc)
        return None


def update_user(user_id: Union[int, str], **updates) -> bool:
    try:
        if not updates:
            return False
        uid = str(user_id)
        known_fields = {"name", "group_id", "balance", "status", "due_limit", "due_balance"}
        update_parts = []
        params: List[Any] = []
        for key, value in updates.items():
            if key in known_fields:
                update_parts.append(f"{key} = ?")
                params.append(value)

        update_parts.append("updated_at = ?")
        params.append(_get_current_timestamp())
        params.append(uid)

        execute_query(
            f"UPDATE users SET {', '.join(update_parts)} WHERE user_id = ?",
            tuple(params),
        )

        extra_fields = {k: v for k, v in updates.items() if k not in known_fields}
        if extra_fields:
            user = get_user(uid)
            if user:
                current_extra = {
                    k: v
                    for k, v in user.items()
                    if k not in known_fields
                    and k
                    not in {
                        "user_id",
                        "created_at",
                        "updated_at",
                        "product_prices",
                        "product_prices_detail",
                    }
                }
                current_extra.update(extra_fields)
                execute_query(
                    "UPDATE users SET extra_data = ?, updated_at = ? WHERE user_id = ?",
                    (_dict_to_json(current_extra), _get_current_timestamp(), uid),
                )
        return True
    except Exception as exc:
        logger.error("Error updating user %s: %s", user_id, exc)
        return False


def delete_user(user_id: Union[int, str]) -> bool:
    try:
        execute_query("DELETE FROM users WHERE user_id = ?", (str(user_id),))
        return True
    except Exception as exc:
        logger.error("Error deleting user %s: %s", user_id, exc)
        return False


def user_exists(user_id: Union[int, str]) -> bool:
    return get_user(user_id) is not None


# ═══════════════════════════════════════════════════════════
#                BALANCE & DUE OPERATIONS
# ═══════════════════════════════════════════════════════════

def add_balance(user_id: Union[int, str], amount: float) -> bool:
    try:
        execute_query(
            "UPDATE users SET balance = balance + ?, updated_at = ? WHERE user_id = ?",
            (float(amount), _get_current_timestamp(), str(user_id)),
        )
        return True
    except Exception as exc:
        logger.error("Error updating balance for %s: %s", user_id, exc)
        return False


def set_balance(user_id: Union[int, str], amount: float) -> bool:
    try:
        execute_query(
            "UPDATE users SET balance = ?, updated_at = ? WHERE user_id = ?",
            (float(amount), _get_current_timestamp(), str(user_id)),
        )
        return True
    except Exception as exc:
        logger.error("Error setting balance for %s: %s", user_id, exc)
        return False


def get_balance(user_id: Union[int, str]) -> Optional[float]:
    user = get_user(user_id)
    return user.get("balance", 0.0) if user else None


def add_due(user_id: Union[int, str], amount: float) -> bool:
    try:
        execute_query(
            "UPDATE users SET due_balance = due_balance + ?, updated_at = ? WHERE user_id = ?",
            (float(amount), _get_current_timestamp(), str(user_id)),
        )
        return True
    except Exception as exc:
        logger.error("Error updating due for %s: %s", user_id, exc)
        return False


def set_due(user_id: Union[int, str], amount: float) -> bool:
    try:
        execute_query(
            "UPDATE users SET due_balance = ?, updated_at = ? WHERE user_id = ?",
            (float(amount), _get_current_timestamp(), str(user_id)),
        )
        return True
    except Exception as exc:
        logger.error("Error setting due for %s: %s", user_id, exc)
        return False


def get_due(user_id: Union[int, str]) -> Optional[float]:
    user = get_user(user_id)
    return user.get("due_balance", 0.0) if user else None


def set_due_limit(user_id: Union[int, str], amount: float) -> bool:
    try:
        execute_query(
            "UPDATE users SET due_limit = ?, updated_at = ? WHERE user_id = ?",
            (float(amount), _get_current_timestamp(), str(user_id)),
        )
        return True
    except Exception as exc:
        logger.error("Error setting due limit for %s: %s", user_id, exc)
        return False


def get_due_limit(user_id: Union[int, str]) -> Optional[float]:
    user = get_user(user_id)
    return user.get("due_limit", 0.0) if user else None


def add_due_limit(user_id: Union[int, str], amount: float) -> bool:
    try:
        execute_query(
            "UPDATE users SET due_limit = due_limit + ?, updated_at = ? WHERE user_id = ?",
            (float(amount), _get_current_timestamp(), str(user_id)),
        )
        return True
    except Exception as exc:
        logger.error("Error adding due limit for %s: %s", user_id, exc)
        return False


# ═══════════════════════════════════════════════════════════
#             USER CUSTOM PRODUCT PRICING
# ═══════════════════════════════════════════════════════════

def set_user_product_price(
    user_id: Union[int, str],
    product_name: str,
    price: Optional[float] = None,
    *,
    bdt_price: Optional[float] = None,
    usdt_price: Optional[float] = None,
) -> bool:
    try:
        uid = str(user_id)
        if not user_exists(uid):
            return False
        effective_bdt = bdt_price if bdt_price is not None else price
        ts = _get_current_timestamp()

        existing = execute_query(
            "SELECT price, usdt_price FROM user_product_prices WHERE user_id = ? AND product_name = ?",
            (uid, product_name),
            fetch_one=True,
        )
        if existing:
            new_bdt = float(effective_bdt) if effective_bdt is not None else existing["price"]
            new_usdt = float(usdt_price) if usdt_price is not None else existing["usdt_price"]
            execute_query(
                """
                UPDATE user_product_prices
                SET price = ?, usdt_price = ?, updated_at = ?
                WHERE user_id = ? AND product_name = ?
                """,
                (new_bdt, new_usdt, ts, uid, product_name),
            )
        else:
            if effective_bdt is None:
                prod = get_product(product_name)
                effective_bdt = prod.get("price", 0.0) if prod else 0.0
            execute_query(
                """
                INSERT INTO user_product_prices (user_id, product_name, price, usdt_price, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    uid,
                    product_name,
                    float(effective_bdt),
                    float(usdt_price) if usdt_price is not None else None,
                    ts,
                    ts,
                ),
            )
        return True
    except Exception as exc:
        logger.error("Error setting custom price for %s/%s: %s", user_id, product_name, exc)
        return False


def get_user_product_price(user_id: Union[int, str], product_name: str) -> Optional[float]:
    try:
        row = execute_query(
            "SELECT price FROM user_product_prices WHERE user_id = ? AND product_name = ?",
            (str(user_id), product_name),
            fetch_one=True,
        )
        return row["price"] if row else None
    except Exception as exc:
        logger.error("Error getting custom price: %s", exc)
        return None


def get_effective_price(user_id: Union[int, str], product_name: str) -> Optional[float]:
    custom = get_user_product_price(user_id, product_name)
    if custom is not None:
        return custom
    prod = get_product(product_name)
    return prod.get("price") if prod else None


def get_all_user_product_prices(user_id: Union[int, str]) -> Dict[str, float]:
    try:
        rows = execute_query(
            "SELECT product_name, price FROM user_product_prices WHERE user_id = ?",
            (str(user_id),),
            fetch_all=True,
        )
        return {r["product_name"]: r["price"] for r in rows}
    except Exception as exc:
        logger.error("Error getting user prices: %s", exc)
        return {}


def remove_user_product_price(user_id: Union[int, str], product_name: str) -> bool:
    try:
        uid = str(user_id)
        if not user_exists(uid):
            return False
        execute_query(
            "DELETE FROM user_product_prices WHERE user_id = ? AND product_name = ?",
            (uid, product_name),
        )
        return True
    except Exception as exc:
        logger.error("Error removing custom price: %s", exc)
        return False


def batch_set_user_product_prices(user_id: Union[int, str], prices_dict: Dict[str, float]) -> bool:
    try:
        uid = str(user_id)
        if not user_exists(uid) or not prices_dict:
            return False
        conn = get_connection()
        cursor = conn.cursor()
        ts = _get_current_timestamp()
        try:
            for pname, pval in prices_dict.items():
                cursor.execute(
                    """
                    INSERT INTO user_product_prices (user_id, product_name, price, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(user_id, product_name)
                    DO UPDATE SET price = ?, updated_at = ?
                    """,
                    (uid, pname, float(pval), ts, ts, float(pval), ts),
                )
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
    except Exception as exc:
        logger.error("Error batch setting prices: %s", exc)
        return False


def remove_multiple_user_product_prices(user_id: Union[int, str], product_names: List[str]) -> bool:
    try:
        uid = str(user_id)
        if not user_exists(uid) or not product_names:
            return False
        placeholders = ",".join("?" * len(product_names))
        execute_query(
            f"DELETE FROM user_product_prices WHERE user_id = ? AND product_name IN ({placeholders})",
            (uid, *product_names),
        )
        return True
    except Exception as exc:
        logger.error("Error removing custom prices: %s", exc)
        return False


def clear_all_user_product_prices(user_id: Union[int, str]) -> bool:
    try:
        uid = str(user_id)
        if not user_exists(uid):
            return False
        execute_query("DELETE FROM user_product_prices WHERE user_id = ?", (uid,))
        return True
    except Exception as exc:
        logger.error("Error clearing custom prices: %s", exc)
        return False


def count_user_custom_prices(user_id: Union[int, str]) -> int:
    return len(get_all_user_product_prices(user_id))


def has_custom_price(user_id: Union[int, str], product_name: str) -> bool:
    return get_user_product_price(user_id, product_name) is not None


def get_users_with_custom_pricing(product_name: Optional[str] = None) -> List[Dict[str, Any]]:
    try:
        if product_name:
            rows = execute_query(
                "SELECT DISTINCT user_id FROM user_product_prices WHERE product_name = ?",
                (product_name,),
                fetch_all=True,
            )
        else:
            rows = execute_query(
                "SELECT DISTINCT user_id FROM user_product_prices",
                (),
                fetch_all=True,
            )
        return [u for r in rows if (u := get_user(r["user_id"])) is not None]
    except Exception as exc:
        logger.error("Error getting users with custom pricing: %s", exc)
        return []


# ═══════════════════════════════════════════════════════════
#                    USER QUERIES
# ═══════════════════════════════════════════════════════════

def get_all_users(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    try:
        q = "SELECT user_id FROM users ORDER BY created_at DESC"
        if limit:
            q += f" LIMIT {int(limit)}"
        rows = execute_query(q, (), fetch_all=True)
        return [u for r in rows if (u := get_user(r["user_id"])) is not None]
    except Exception as exc:
        logger.error("Error getting users: %s", exc)
        return []


def search_users(
    query_str: str = "",
    status: str = "",
    limit: int = 100,
) -> List[Dict[str, Any]]:
    """Search users for Admin Panel by user_id, name, group_id, or status."""
    try:
        clauses: List[str] = []
        params: List[Any] = []
        if query_str.strip():
            like = f"%{query_str.strip()}%"
            clauses.append("(user_id LIKE ? OR name LIKE ? OR group_id LIKE ?)")
            params.extend([like, like, like])
        if status.strip() and status.lower() != "all":
            clauses.append("LOWER(status) = LOWER(?)")
            params.append(status.strip())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT user_id FROM users {where} ORDER BY updated_at DESC LIMIT ?"
        params.append(int(limit))
        rows = execute_query(sql, tuple(params), fetch_all=True)
        return [u for r in rows if (u := get_user(r["user_id"])) is not None]
    except Exception as exc:
        logger.error("Error searching users: %s", exc)
        return []


def get_users_by_status(status: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    try:
        q = "SELECT user_id FROM users WHERE status = ?"
        if limit:
            q += f" LIMIT {int(limit)}"
        rows = execute_query(q, (status,), fetch_all=True)
        return [u for r in rows if (u := get_user(r["user_id"])) is not None]
    except Exception as exc:
        logger.error("Error querying users by status: %s", exc)
        return []


def get_users_with_due(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    try:
        q = "SELECT user_id FROM users WHERE due_balance > 0"
        if limit:
            q += f" LIMIT {int(limit)}"
        rows = execute_query(q, (), fetch_all=True)
        return [u for r in rows if (u := get_user(r["user_id"])) is not None]
    except Exception as exc:
        logger.error("Error querying due users: %s", exc)
        return []


def count_users() -> int:
    try:
        res = execute_query("SELECT COUNT(*) AS count FROM users", (), fetch_one=True)
        return int(res["count"]) if res else 0
    except Exception as exc:
        logger.error("Error counting users: %s", exc)
        return 0


def batch_create_users(users_list: List[Dict[str, Any]]) -> bool:
    try:
        conn = get_connection()
        cursor = conn.cursor()
        ts = _get_current_timestamp()
        try:
            for raw in users_list:
                user_data = dict(raw)
                uid = str(user_data.pop("user_id"))
                name = user_data.pop("name", "Unknown")
                group_id = user_data.pop("group_id", "")
                balance = float(user_data.pop("balance", 0.0))
                status = user_data.pop("status", "Regular")
                due_limit = float(user_data.pop("due_limit", 0.0))
                due_balance = float(user_data.pop("due_balance", 0.0))
                product_prices = user_data.pop("product_prices", {})
                extra_data = _dict_to_json(user_data)

                cursor.execute(
                    """
                    INSERT INTO users (user_id, name, group_id, balance, status, due_limit,
                                     due_balance, extra_data, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (uid, name, group_id, balance, status, due_limit, due_balance, extra_data, ts, ts),
                )
                for pname, pval in product_prices.items():
                    cursor.execute(
                        """
                        INSERT INTO user_product_prices (user_id, product_name, price, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (uid, pname, float(pval), ts, ts),
                    )
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
    except Exception as exc:
        logger.error("Batch create users failed: %s", exc)
        return False


def batch_delete_users(user_ids: List[Union[int, str]]) -> bool:
    try:
        ids = [str(uid) for uid in user_ids]
        if not ids:
            return False
        placeholders = ",".join("?" * len(ids))
        execute_query(f"DELETE FROM users WHERE user_id IN ({placeholders})", tuple(ids))
        return True
    except Exception as exc:
        logger.error("Batch delete users failed: %s", exc)
        return False


# ═══════════════════════════════════════════════════════════
#                PRODUCT MANAGEMENT
# ═══════════════════════════════════════════════════════════

def create_product(
    product_name: str,
    price: float,
    usdt_price: float = 0.0,
    **extra_fields,
) -> bool:
    try:
        extra_data = _dict_to_json(extra_fields)
        ts = _get_current_timestamp()
        execute_query(
            """
            INSERT INTO products (product_name, price, usdt_price, extra_data, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (product_name, float(price), float(usdt_price), extra_data, ts, ts),
        )
        return True
    except Exception as exc:
        logger.error("Error creating product %s: %s", product_name, exc)
        return False


def get_product(product_name: str) -> Optional[Dict[str, Any]]:
    try:
        product = execute_query(
            "SELECT * FROM products WHERE product_name = ?",
            (product_name,),
            fetch_one=True,
        )
        if not product:
            return None
        extra = _json_to_dict(product.get("extra_data", "{}"))
        product_dict = dict(product)
        product_dict.pop("extra_data", None)
        product_dict.update(extra)
        product_dict.setdefault("bdt_price", product_dict.get("price", 0.0))
        product_dict.setdefault("usdt_price", 0.0)

        codes = execute_query(
            "SELECT code FROM product_codes WHERE product_name = ?",
            (product_name,),
            fetch_all=True,
        )
        product_dict["codes"] = [row["code"] for row in codes]
        return product_dict
    except Exception as exc:
        logger.error("Error getting product %s: %s", product_name, exc)
        return None


def update_product(
    product_name: str,
    price: Optional[float] = None,
    *,
    bdt_price: Optional[float] = None,
    usdt_price: Optional[float] = None,
    **updates,
) -> bool:
    try:
        update_parts = []
        params: List[Any] = []
        effective_bdt = bdt_price if bdt_price is not None else price
        if effective_bdt is not None:
            update_parts.append("price = ?")
            params.append(float(effective_bdt))
        if usdt_price is not None:
            update_parts.append("usdt_price = ?")
            params.append(float(usdt_price))

        update_parts.append("updated_at = ?")
        params.append(_get_current_timestamp())

        if updates:
            product = get_product(product_name)
            if product:
                current_extra = {
                    k: v
                    for k, v in product.items()
                    if k
                    not in {
                        "product_name",
                        "price",
                        "bdt_price",
                        "usdt_price",
                        "codes",
                        "created_at",
                        "updated_at",
                    }
                }
                current_extra.update(updates)
                update_parts.append("extra_data = ?")
                params.append(_dict_to_json(current_extra))

        params.append(product_name)
        execute_query(
            f"UPDATE products SET {', '.join(update_parts)} WHERE product_name = ?",
            tuple(params),
        )
        return True
    except Exception as exc:
        logger.error("Error updating product %s: %s", product_name, exc)
        return False


def delete_product(product_name: str) -> bool:
    try:
        execute_query("DELETE FROM products WHERE product_name = ?", (product_name,))
        return True
    except Exception as exc:
        logger.error("Error deleting product %s: %s", product_name, exc)
        return False


def get_all_products(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    try:
        q = "SELECT product_name FROM products ORDER BY product_name"
        if limit:
            q += f" LIMIT {int(limit)}"
        rows = execute_query(q, (), fetch_all=True)
        return [p for r in rows if (p := get_product(r["product_name"])) is not None]
    except Exception as exc:
        logger.error("Error getting all products: %s", exc)
        return []


def product_exists(product_name: str) -> bool:
    return get_product(product_name) is not None


def count_products() -> int:
    try:
        res = execute_query("SELECT COUNT(*) AS count FROM products", (), fetch_one=True)
        return int(res["count"]) if res else 0
    except Exception as exc:
        logger.error("Error counting products: %s", exc)
        return 0


# ═══════════════════════════════════════════════════════════
#             PRODUCT CODE MANAGEMENT
# ═══════════════════════════════════════════════════════════

def add_product_codes(product_name: str, codes: Union[str, List[str]]) -> bool:
    try:
        if isinstance(codes, str):
            codes = [c.strip() for c in codes.split(",") if c.strip()]
        if not codes or not product_exists(product_name):
            return False
        conn = get_connection()
        cursor = conn.cursor()
        ts = _get_current_timestamp()
        try:
            for code in codes:
                cursor.execute(
                    "INSERT INTO product_codes (product_name, code, created_at) VALUES (?, ?, ?)",
                    (product_name, code, ts),
                )
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
    except Exception as exc:
        logger.error("Error adding codes to %s: %s", product_name, exc)
        return False


def get_product_codes(product_name: str) -> Optional[List[str]]:
    product = get_product(product_name)
    return product.get("codes", []) if product else None


def delete_product_code(product_name: str, code: str) -> bool:
    try:
        if not product_exists(product_name):
            return False
        execute_query(
            """
            DELETE FROM product_codes
            WHERE id = (
                SELECT id FROM product_codes
                WHERE product_name = ? AND code = ?
                LIMIT 1
            )
            """,
            (product_name, code),
        )
        return True
    except Exception as exc:
        logger.error("Error deleting code from %s: %s", product_name, exc)
        return False


def delete_all_codes(product_name: str) -> bool:
    try:
        if not product_exists(product_name):
            return False
        execute_query("DELETE FROM product_codes WHERE product_name = ?", (product_name,))
        return True
    except Exception as exc:
        logger.error("Error clearing codes for %s: %s", product_name, exc)
        return False


def delete_multiple_codes(product_name: str, codes: Union[str, List[str]]) -> bool:
    try:
        if isinstance(codes, str):
            codes = [c.strip() for c in codes.split(",") if c.strip()]
        if not codes or not product_exists(product_name):
            return False
        placeholders = ",".join("?" * len(codes))
        execute_query(
            f"DELETE FROM product_codes WHERE product_name = ? AND code IN ({placeholders})",
            (product_name, *codes),
        )
        return True
    except Exception as exc:
        logger.error("Error deleting multiple codes: %s", exc)
        return False


def get_code_count(product_name: str) -> Optional[int]:
    codes = get_product_codes(product_name)
    return len(codes) if codes is not None else None


def pop_product_code(product_name: str) -> Optional[str]:
    try:
        conn = get_connection()
        cursor = conn.cursor()
        conn.execute("BEGIN IMMEDIATE")
        try:
            cursor.execute(
                "SELECT id, code FROM product_codes WHERE product_name = ? LIMIT 1",
                (product_name,),
            )
            result = cursor.fetchone()
            if not result:
                conn.rollback()
                return None
            code_id, code = result[0], result[1]
            cursor.execute("DELETE FROM product_codes WHERE id = ?", (code_id,))
            conn.commit()
            return code
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
    except Exception as exc:
        logger.error("Error popping code for %s: %s", product_name, exc)
        return None


def get_products_with_codes() -> List[Dict[str, Any]]:
    return [p for p in get_all_products() if len(p.get("codes", [])) > 0]


def get_products_out_of_stock() -> List[Dict[str, Any]]:
    return [p for p in get_all_products() if len(p.get("codes", [])) == 0]


def batch_create_products(products_list: List[Dict[str, Any]]) -> bool:
    try:
        conn = get_connection()
        cursor = conn.cursor()
        ts = _get_current_timestamp()
        try:
            for raw in products_list:
                pdata = dict(raw)
                pname = pdata.get("product_name")
                price = pdata.get("price")
                if not pname or price is None:
                    continue
                codes = pdata.pop("codes", [])
                extra_fields = {
                    k: v for k, v in pdata.items() if k not in {"product_name", "price", "usdt_price"}
                }
                cursor.execute(
                    """
                    INSERT INTO products (product_name, price, usdt_price, extra_data, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pname,
                        float(price),
                        float(pdata.get("usdt_price", 0.0)),
                        _dict_to_json(extra_fields),
                        ts,
                        ts,
                    ),
                )
                for code in codes:
                    cursor.execute(
                        "INSERT INTO product_codes (product_name, code, created_at) VALUES (?, ?, ?)",
                        (pname, code, ts),
                    )
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
    except Exception as exc:
        logger.error("Batch create products failed: %s", exc)
        return False


def batch_delete_products(product_names: List[str]) -> bool:
    try:
        if not product_names:
            return False
        placeholders = ",".join("?" * len(product_names))
        execute_query(f"DELETE FROM products WHERE product_name IN ({placeholders})", tuple(product_names))
        return True
    except Exception as exc:
        logger.error("Batch delete products failed: %s", exc)
        return False


# ═══════════════════════════════════════════════════════════
#             INVOICE / COOKIE POOL MANAGEMENT
# ═══════════════════════════════════════════════════════════

def add_invoice_ids(invoice_ids: Union[str, List[str]]) -> bool:
    try:
        if isinstance(invoice_ids, str):
            invoice_ids = [i.strip() for i in invoice_ids.split(",") if i.strip()]
        if not invoice_ids:
            return False
        conn = get_connection()
        cursor = conn.cursor()
        ts = _get_current_timestamp()
        try:
            for inv in invoice_ids:
                cursor.execute(
                    "INSERT OR IGNORE INTO invoice_ids (invoice_id, created_at) VALUES (?, ?)",
                    (inv, ts),
                )
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
    except Exception as exc:
        logger.error("Error adding invoice IDs: %s", exc)
        return False


def get_invoice_ids() -> List[str]:
    try:
        rows = execute_query("SELECT invoice_id FROM invoice_ids ORDER BY created_at", (), fetch_all=True)
        return [r["invoice_id"] for r in rows]
    except Exception as exc:
        logger.error("Error getting invoice IDs: %s", exc)
        return []


def delete_invoice_id(invoice_id: str) -> bool:
    try:
        execute_query("DELETE FROM invoice_ids WHERE invoice_id = ?", (invoice_id,))
        return True
    except Exception as exc:
        logger.error("Error deleting invoice ID: %s", exc)
        return False


def delete_multiple_invoice_ids(invoice_ids: Union[str, List[str]]) -> bool:
    try:
        if isinstance(invoice_ids, str):
            invoice_ids = [i.strip() for i in invoice_ids.split(",") if i.strip()]
        if not invoice_ids:
            return False
        placeholders = ",".join("?" * len(invoice_ids))
        execute_query(f"DELETE FROM invoice_ids WHERE invoice_id IN ({placeholders})", tuple(invoice_ids))
        return True
    except Exception as exc:
        logger.error("Error deleting invoice IDs: %s", exc)
        return False


def delete_all_invoice_ids() -> bool:
    try:
        execute_query("DELETE FROM invoice_ids", ())
        return True
    except Exception as exc:
        logger.error("Error clearing invoice IDs: %s", exc)
        return False


def count_invoice_ids() -> int:
    try:
        res = execute_query("SELECT COUNT(*) AS count FROM invoice_ids", (), fetch_one=True)
        return int(res["count"]) if res else 0
    except Exception as exc:
        logger.error("Error counting invoice IDs: %s", exc)
        return 0


def invoice_id_exists(invoice_id: str) -> bool:
    try:
        res = execute_query(
            "SELECT 1 FROM invoice_ids WHERE invoice_id = ? LIMIT 1",
            (invoice_id,),
            fetch_one=True,
        )
        return res is not None
    except Exception as exc:
        logger.error("Error checking invoice ID: %s", exc)
        return False


# ═══════════════════════════════════════════════════════════
#                DUE & REGULAR USERS LISTS
# ═══════════════════════════════════════════════════════════

def _normalize_id_list(user_ids: Union[int, str, List[Union[int, str]]]) -> List[str]:
    if isinstance(user_ids, (int, str)) and "," not in str(user_ids):
        return [str(user_ids)]
    if isinstance(user_ids, str):
        return [u.strip() for u in user_ids.split(",") if u.strip()]
    return [str(u) for u in user_ids]


def add_due_users(user_ids: Union[int, str, List[Union[int, str]]]) -> bool:
    try:
        ids = _normalize_id_list(user_ids)
        if not ids:
            return False
        conn = get_connection()
        cursor = conn.cursor()
        ts = _get_current_timestamp()
        try:
            for uid in ids:
                cursor.execute("INSERT OR IGNORE INTO due_users (user_id, added_at) VALUES (?, ?)", (uid, ts))
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
    except Exception as exc:
        logger.error("Error adding due users: %s", exc)
        return False


def get_due_users() -> List[str]:
    try:
        rows = execute_query("SELECT user_id FROM due_users ORDER BY added_at", (), fetch_all=True)
        return [r["user_id"] for r in rows]
    except Exception:
        return []


def remove_due_user(user_id: Union[int, str]) -> bool:
    try:
        execute_query("DELETE FROM due_users WHERE user_id = ?", (str(user_id),))
        return True
    except Exception:
        return False


def remove_multiple_due_users(user_ids: Union[str, List[Union[int, str]]]) -> bool:
    try:
        ids = _normalize_id_list(user_ids)
        if not ids:
            return False
        placeholders = ",".join("?" * len(ids))
        execute_query(f"DELETE FROM due_users WHERE user_id IN ({placeholders})", tuple(ids))
        return True
    except Exception:
        return False


def clear_all_due_users() -> bool:
    try:
        execute_query("DELETE FROM due_users", ())
        return True
    except Exception:
        return False


def count_due_users() -> int:
    try:
        res = execute_query("SELECT COUNT(*) AS count FROM due_users", (), fetch_one=True)
        return int(res["count"]) if res else 0
    except Exception:
        return 0


def is_due_user(user_id: Union[int, str]) -> bool:
    try:
        res = execute_query(
            "SELECT 1 FROM due_users WHERE user_id = ? LIMIT 1",
            (str(user_id),),
            fetch_one=True,
        )
        return res is not None
    except Exception:
        return False


def add_regular_users(user_ids: Union[int, str, List[Union[int, str]]]) -> bool:
    try:
        ids = _normalize_id_list(user_ids)
        if not ids:
            return False
        conn = get_connection()
        cursor = conn.cursor()
        ts = _get_current_timestamp()
        try:
            for uid in ids:
                cursor.execute("INSERT OR IGNORE INTO regular_users (user_id, added_at) VALUES (?, ?)", (uid, ts))
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
    except Exception as exc:
        logger.error("Error adding regular users: %s", exc)
        return False


def get_regular_users() -> List[str]:
    try:
        rows = execute_query("SELECT user_id FROM regular_users ORDER BY added_at", (), fetch_all=True)
        return [r["user_id"] for r in rows]
    except Exception:
        return []


def remove_regular_user(user_id: Union[int, str]) -> bool:
    try:
        execute_query("DELETE FROM regular_users WHERE user_id = ?", (str(user_id),))
        return True
    except Exception:
        return False


def remove_multiple_regular_users(user_ids: Union[str, List[Union[int, str]]]) -> bool:
    try:
        ids = _normalize_id_list(user_ids)
        if not ids:
            return False
        placeholders = ",".join("?" * len(ids))
        execute_query(f"DELETE FROM regular_users WHERE user_id IN ({placeholders})", tuple(ids))
        return True
    except Exception:
        return False


def clear_all_regular_users() -> bool:
    try:
        execute_query("DELETE FROM regular_users", ())
        return True
    except Exception:
        return False


def count_regular_users() -> int:
    try:
        res = execute_query("SELECT COUNT(*) AS count FROM regular_users", (), fetch_one=True)
        return int(res["count"]) if res else 0
    except Exception:
        return 0


def is_regular_user(user_id: Union[int, str]) -> bool:
    try:
        res = execute_query(
            "SELECT 1 FROM regular_users WHERE user_id = ? LIMIT 1",
            (str(user_id),),
            fetch_one=True,
        )
        return res is not None
    except Exception:
        return False


# ═══════════════════════════════════════════════════════════
#             USER LATEST INVOICE TRACKING
# ═══════════════════════════════════════════════════════════

def set_user_latest_invoice(user_id: Union[int, str], invoice_id: str) -> bool:
    try:
        execute_query(
            """
            INSERT INTO user_latest_invoice (user_id, invoice_id, created_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id)
            DO UPDATE SET invoice_id = excluded.invoice_id, created_at = CURRENT_TIMESTAMP
            """,
            (str(user_id), invoice_id),
        )
        return True
    except Exception as exc:
        logger.error("Error setting latest invoice: %s", exc)
        return False


def get_user_latest_invoice(user_id: Union[int, str]) -> Optional[str]:
    try:
        res = execute_query(
            "SELECT invoice_id FROM user_latest_invoice WHERE user_id = ?",
            (str(user_id),),
            fetch_one=True,
        )
        return res["invoice_id"] if res else None
    except Exception:
        return None


def delete_user_latest_invoice(user_id: Union[int, str]) -> bool:
    try:
        execute_query("DELETE FROM user_latest_invoice WHERE user_id = ?", (str(user_id),))
        return True
    except Exception:
        return False


# ═══════════════════════════════════════════════════════════
#       KV STORE, TRANSACTIONS, SETTINGS & API METRICS
# ═══════════════════════════════════════════════════════════

def kv_get_sync(key: str, default: Any = None) -> Any:
    try:
        row = execute_query("SELECT value FROM kv_store WHERE key = ?", (key,), fetch_one=True)
        if not row:
            return default
        return json.loads(row["value"])
    except Exception:
        return default


def kv_set_sync(key: str, value: Any) -> bool:
    try:
        execute_query(
            """
            INSERT INTO kv_store (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, json.dumps(value), _get_current_timestamp()),
        )
        return True
    except Exception as exc:
        logger.error("Error setting kv %s: %s", key, exc)
        return False


def kv_delete_sync(key: str) -> bool:
    try:
        execute_query("DELETE FROM kv_store WHERE key = ?", (key,))
        return True
    except Exception:
        return False


def kv_scan_sync(prefix: str) -> Dict[str, Any]:
    try:
        rows = execute_query(
            "SELECT key, value FROM kv_store WHERE key LIKE ?",
            (f"{prefix}%",),
            fetch_all=True,
        )
        out: Dict[str, Any] = {}
        for row in rows:
            try:
                out[row["key"]] = json.loads(row["value"])
            except Exception:
                out[row["key"]] = row["value"]
        return out
    except Exception:
        return {}


def get_setting(key: str, default: Any = None) -> Any:
    try:
        row = execute_query("SELECT value FROM app_settings WHERE key = ?", (key,), fetch_one=True)
        if not row:
            return default
        return json.loads(row["value"])
    except Exception:
        return default


def set_setting(key: str, value: Any) -> bool:
    try:
        execute_query(
            """
            INSERT INTO app_settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, json.dumps(value), _get_current_timestamp()),
        )
        return True
    except Exception as exc:
        logger.error("Error saving setting %s: %s", key, exc)
        return False


def get_all_settings() -> Dict[str, Any]:
    try:
        rows = execute_query("SELECT key, value FROM app_settings", (), fetch_all=True)
        out: Dict[str, Any] = {}
        for r in rows:
            try:
                out[r["key"]] = json.loads(r["value"])
            except Exception:
                out[r["key"]] = r["value"]
        return out
    except Exception:
        return {}


def record_api_metric(
    api_id: str,
    success: bool,
    latency_ms: float,
    error_message: str = "",
) -> None:
    try:
        ts = _get_current_timestamp()
        execute_query(
            """
            INSERT INTO api_metrics (api_id, total_requests, success_count, failure_count, total_latency_ms, last_error, last_checked_at)
            VALUES (?, 1, ?, ?, ?, ?, ?)
            ON CONFLICT(api_id) DO UPDATE SET
                total_requests = total_requests + 1,
                success_count = success_count + excluded.success_count,
                failure_count = failure_count + excluded.failure_count,
                total_latency_ms = total_latency_ms + excluded.total_latency_ms,
                last_error = CASE WHEN excluded.failure_count > 0 THEN excluded.last_error ELSE api_metrics.last_error END,
                last_checked_at = excluded.last_checked_at
            """,
            (
                api_id,
                1 if success else 0,
                0 if success else 1,
                float(latency_ms),
                (error_message or "")[:300],
                ts,
            ),
        )
    except Exception as exc:
        logger.debug("Failed to record API metric for %s: %s", api_id, exc)


def get_api_metrics() -> Dict[str, Dict[str, Any]]:
    try:
        rows = execute_query("SELECT * FROM api_metrics", (), fetch_all=True)
        out: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            total = int(r["total_requests"] or 0)
            succ = int(r["success_count"] or 0)
            fail = int(r["failure_count"] or 0)
            avg_ms = round(float(r["total_latency_ms"] or 0.0) / total, 1) if total else 0.0
            out[r["api_id"]] = {
                "api_id": r["api_id"],
                "total_requests": total,
                "success_count": succ,
                "failure_count": fail,
                "success_rate": round((succ / total) * 100, 1) if total else 0.0,
                "avg_latency_ms": avg_ms,
                "last_error": r["last_error"] or "",
                "last_checked_at": r["last_checked_at"] or "",
            }
        return out
    except Exception:
        return {}


def reset_api_metrics(api_id: Optional[str] = None) -> bool:
    try:
        if api_id:
            execute_query("DELETE FROM api_metrics WHERE api_id = ?", (api_id,))
        else:
            execute_query("DELETE FROM api_metrics", ())
        return True
    except Exception:
        return False


def add_transaction_sync(
    trxid: str,
    amount: float,
    gateway: str,
    subtype: str,
    user_id: Union[int, str],
    status: str = "pending",
    from_balance: float = 0.0,
    from_due: float = 0.0,
    currency: str = "bdt",
    player_id: str = "",
) -> bool:
    try:
        ts = _get_current_timestamp()
        execute_query(
            """
            INSERT OR REPLACE INTO transactions
            (trxid, amount, gateway, subtype, user_id, status, from_balance, from_due,
             currency, player_id, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trxid,
                float(amount),
                gateway,
                subtype,
                str(user_id),
                status,
                float(from_balance),
                float(from_due),
                currency,
                str(player_id),
                ts,
                ts,
            ),
        )
        return True
    except Exception as exc:
        logger.error("Error adding transaction %s: %s", trxid, exc)
        return False


def get_transaction_sync(trxid: str) -> Optional[Dict[str, Any]]:
    return execute_query("SELECT * FROM transactions WHERE trxid = ?", (trxid,), fetch_one=True)


def update_transaction_sync(trxid: str, **updates) -> bool:
    try:
        allowed = {"status", "player", "charged", "from_balance", "from_due"}
        parts = []
        params: List[Any] = []
        for k, v in updates.items():
            if k in allowed:
                parts.append(f"{k} = ?")
                params.append(v)
        if not parts:
            return False
        parts.append("updated_at = ?")
        params.append(_get_current_timestamp())
        params.append(trxid)
        execute_query(f"UPDATE transactions SET {', '.join(parts)} WHERE trxid = ?", tuple(params))
        return True
    except Exception as exc:
        logger.error("Error updating transaction %s: %s", trxid, exc)
        return False


def add_delivery_sync(**kwargs) -> bool:
    try:
        execute_query(
            """
            INSERT OR REPLACE INTO deliveries (
                order_id, user_id, user_name, command, product_type, currency, payment,
                status, products, total_price, base_price, fee_amount, is_admin,
                balance_before, balance_after, balance_used, due_before, due_after,
                due_used, due_limit, player_id, chat_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(kwargs.get("order_id", "")),
                str(kwargs.get("user_id", "")),
                str(kwargs.get("user_name", "")),
                str(kwargs.get("command", "")),
                str(kwargs.get("product_type", "")),
                str(kwargs.get("currency", "bdt")),
                str(kwargs.get("payment", "")),
                str(kwargs.get("status", "")),
                json.dumps(kwargs.get("products", [])),
                float(kwargs.get("total_price", 0.0)),
                float(kwargs.get("base_price", 0.0)),
                float(kwargs.get("fee_amount", 0.0)),
                1 if kwargs.get("is_admin") else 0,
                float(kwargs.get("balance_before", 0.0)),
                float(kwargs.get("balance_after", 0.0)),
                float(kwargs.get("balance_used", 0.0)),
                float(kwargs.get("due_before", 0.0)),
                float(kwargs.get("due_after", 0.0)),
                float(kwargs.get("due_used", 0.0)),
                float(kwargs.get("due_limit", 0.0)),
                str(kwargs.get("player_id", "")),
                int(kwargs.get("chat_id", 0) or 0),
                _get_current_timestamp(),
            ),
        )
        return True
    except Exception as exc:
        logger.error("Error adding delivery: %s", exc)
        return False


def add_due_history_sync(user_id: Union[int, str], product_name: str, qty: int = 1) -> bool:
    try:
        execute_query(
            "INSERT INTO due_history (user_id, product_name, qty, created_at) VALUES (?, ?, ?, ?)",
            (str(user_id), product_name, int(qty), _get_current_timestamp()),
        )
        return True
    except Exception:
        return False


def get_dashboard_stats() -> Dict[str, Any]:
    """Aggregate summary statistics for the Admin Panel dashboard."""
    try:
        user_stats = execute_query(
            """
            SELECT
                COUNT(*) AS total_users,
                SUM(CASE WHEN LOWER(status) = 'special' THEN 1 ELSE 0 END) AS special_users,
                SUM(CASE WHEN due_balance > 0 THEN 1 ELSE 0 END) AS due_users_count,
                COALESCE(SUM(balance), 0.0) AS total_balance,
                COALESCE(SUM(due_balance), 0.0) AS total_due
            FROM users
            """,
            (),
            fetch_one=True,
        ) or {}
        prod_row = execute_query("SELECT COUNT(*) AS c FROM products", (), fetch_one=True) or {}
        code_row = execute_query("SELECT COUNT(*) AS c FROM product_codes", (), fetch_one=True) or {}
        cookie_row = execute_query("SELECT COUNT(*) AS c FROM invoice_ids", (), fetch_one=True) or {}
        group_row = execute_query("SELECT COUNT(*) AS c FROM regular_users", (), fetch_one=True) or {}
        tx_row = execute_query("SELECT COUNT(*) AS c FROM transactions", (), fetch_one=True) or {}
        del_row = execute_query("SELECT COUNT(*) AS c FROM deliveries", (), fetch_one=True) or {}

        api_keys_map = kv_scan_sync("apikey_")
        active_api_keys = sum(
            1
            for k, v in api_keys_map.items()
            if not k.startswith("apikey_user_") and isinstance(v, dict) and v.get("is_active")
        )

        return {
            "total_users": int(user_stats.get("total_users") or 0),
            "special_users": int(user_stats.get("special_users") or 0),
            "due_users": int(user_stats.get("due_users_count") or 0),
            "total_balance": round(float(user_stats.get("total_balance") or 0.0), 2),
            "total_due": round(float(user_stats.get("total_due") or 0.0), 2),
            "total_products": int(prod_row.get("c") or 0),
            "total_stock_codes": int(code_row.get("c") or 0),
            "cookie_pool_count": int(cookie_row.get("c") or 0),
            "authorized_groups": int(group_row.get("c") or 0),
            "total_transactions": int(tx_row.get("c") or 0),
            "total_deliveries": int(del_row.get("c") or 0),
            "active_api_keys": active_api_keys,
        }
    except Exception as exc:
        logger.error("Error computing dashboard stats: %s", exc)
        return {}
