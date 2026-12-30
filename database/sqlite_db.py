"""
Unified SQLite database layer for UCBOT.
Thread-safe connection pooling, clean shutdown, schema migrations,
auditable financial/stock/pricing/signup histories, command configs,
message templates, payment providers, and duplicate-safe voucher storage.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple, Union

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


def normalize_voucher_code(code: str) -> str:
    """Normalize voucher/shell code for case-insensitive duplicate detection."""
    return re.sub(r"\s+", " ", str(code or "").strip()).upper()


def _to_decimal_float(value: Union[int, float, str, Decimal]) -> float:
    d = Decimal(str(value or 0)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return float(d)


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
    """Initialize SQLite database tables, migrations, and indexes idempotently."""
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
                    username TEXT DEFAULT '',
                    group_id TEXT DEFAULT '',
                    balance REAL DEFAULT 0.0,
                    status TEXT DEFAULT 'Regular',
                    due_limit REAL DEFAULT 0.0,
                    due_balance REAL DEFAULT 0.0,
                    baki_enabled INTEGER DEFAULT 1,
                    extra_data TEXT DEFAULT '{}',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)
            _ensure_column(cursor, "users", "username", "TEXT DEFAULT ''")
            _ensure_column(cursor, "users", "baki_enabled", "INTEGER DEFAULT 1")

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
            _ensure_column(cursor, "user_product_prices", "usdt_price", "REAL DEFAULT NULL")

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
            _ensure_column(cursor, "products", "usdt_price", "REAL DEFAULT 0.0")

            # Product codes (available, reserved, delivered, used)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS product_codes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_name TEXT NOT NULL,
                    code TEXT NOT NULL,
                    normalized_code TEXT DEFAULT '',
                    status TEXT DEFAULT 'available',
                    order_id TEXT DEFAULT '',
                    delivered_to TEXT DEFAULT '',
                    delivered_at TEXT DEFAULT '',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (product_name) REFERENCES products(product_name) ON DELETE CASCADE
                )
            """)
            _ensure_column(cursor, "product_codes", "normalized_code", "TEXT DEFAULT ''")
            _ensure_column(cursor, "product_codes", "status", "TEXT DEFAULT 'available'")
            _ensure_column(cursor, "product_codes", "order_id", "TEXT DEFAULT ''")
            _ensure_column(cursor, "product_codes", "delivered_to", "TEXT DEFAULT ''")
            _ensure_column(cursor, "product_codes", "delivered_at", "TEXT DEFAULT ''")

            # Backfill normalized_code for legacy rows
            cursor.execute(
                "SELECT id, code FROM product_codes WHERE normalized_code IS NULL OR normalized_code = ''"
            )
            for row_id, raw_code in cursor.fetchall():
                cursor.execute(
                    "UPDATE product_codes SET normalized_code = ? WHERE id = ?",
                    (normalize_voucher_code(raw_code), row_id),
                )

            # Create unique index on active stock if no legacy duplicates prevent it
            cursor.execute("""
                SELECT COUNT(*) FROM (
                    SELECT product_name, normalized_code
                    FROM product_codes
                    WHERE status = 'available' AND normalized_code != ''
                    GROUP BY product_name, normalized_code
                    HAVING COUNT(*) > 1
                )
            """)
            dup_groups = cursor.fetchone()[0]
            if dup_groups == 0:
                cursor.execute("""
                    CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_active_code
                    ON product_codes(product_name, normalized_code)
                    WHERE status = 'available'
                """)

            # Stock / Voucher audit history
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS stock_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_name TEXT NOT NULL,
                    code_preview TEXT DEFAULT '',
                    action TEXT NOT NULL,
                    quantity INTEGER DEFAULT 1,
                    operator TEXT DEFAULT 'system',
                    order_id TEXT DEFAULT '',
                    details TEXT DEFAULT '',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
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

            # Key-Value Store
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS kv_store (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Transactions & Deliveries
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS transactions (
                    trxid TEXT PRIMARY KEY,
                    amount REAL DEFAULT 0.0,
                    gateway TEXT DEFAULT '',
                    subtype TEXT DEFAULT '',
                    user_id TEXT DEFAULT '',
                    username TEXT DEFAULT '',
                    operator TEXT DEFAULT '',
                    status TEXT DEFAULT 'pending',
                    from_balance REAL DEFAULT 0.0,
                    from_due REAL DEFAULT 0.0,
                    currency TEXT DEFAULT 'bdt',
                    player_id TEXT DEFAULT '',
                    player TEXT DEFAULT '',
                    package_name TEXT DEFAULT '',
                    quantity INTEGER DEFAULT 1,
                    unit_price REAL DEFAULT 0.0,
                    previous_balance REAL DEFAULT 0.0,
                    remaining_balance REAL DEFAULT 0.0,
                    voucher_code TEXT DEFAULT '',
                    failure_reason TEXT DEFAULT '',
                    duration TEXT DEFAULT '',
                    charged REAL DEFAULT 0.0,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)
            for col, defn in [
                ("username", "TEXT DEFAULT ''"),
                ("operator", "TEXT DEFAULT ''"),
                ("package_name", "TEXT DEFAULT ''"),
                ("quantity", "INTEGER DEFAULT 1"),
                ("unit_price", "REAL DEFAULT 0.0"),
                ("previous_balance", "REAL DEFAULT 0.0"),
                ("remaining_balance", "REAL DEFAULT 0.0"),
                ("voucher_code", "TEXT DEFAULT ''"),
                ("failure_reason", "TEXT DEFAULT ''"),
                ("duration", "TEXT DEFAULT ''"),
            ]:
                _ensure_column(cursor, "transactions", col, defn)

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

            # Auditable financial & administrative histories
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS balance_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    user_name TEXT DEFAULT '',
                    change_type TEXT NOT NULL,
                    amount REAL NOT NULL,
                    previous_balance REAL DEFAULT 0.0,
                    new_balance REAL DEFAULT 0.0,
                    previous_due REAL DEFAULT 0.0,
                    new_due REAL DEFAULT 0.0,
                    operator TEXT DEFAULT 'system',
                    reason TEXT DEFAULT '',
                    order_id TEXT DEFAULT '',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS baki_limit_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    user_name TEXT DEFAULT '',
                    previous_limit REAL DEFAULT 0.0,
                    new_limit REAL DEFAULT 0.0,
                    operator TEXT DEFAULT 'system',
                    reason TEXT DEFAULT '',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS pricing_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scope TEXT NOT NULL,
                    user_id TEXT DEFAULT '',
                    product_name TEXT NOT NULL,
                    currency TEXT DEFAULT 'bdt',
                    old_price REAL,
                    new_price REAL,
                    operator TEXT DEFAULT 'system',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS signup_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    name TEXT DEFAULT '',
                    group_id TEXT DEFAULT '',
                    action TEXT NOT NULL,
                    operator TEXT DEFAULT 'system',
                    details TEXT DEFAULT '',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS payment_providers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    provider TEXT NOT NULL,
                    label TEXT NOT NULL,
                    account_value TEXT NOT NULL,
                    is_default INTEGER DEFAULT 0,
                    is_enabled INTEGER DEFAULT 1,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS command_configs (
                    command_name TEXT PRIMARY KEY,
                    module_name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    enabled INTEGER DEFAULT 1,
                    required_permission TEXT DEFAULT 'user',
                    response_mode TEXT DEFAULT 'everyone',
                    visibility TEXT DEFAULT 'public',
                    use_custom_response INTEGER DEFAULT 0,
                    custom_response TEXT DEFAULT '',
                    default_response TEXT DEFAULT '',
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS message_templates (
                    template_key TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    enabled INTEGER DEFAULT 1,
                    decimal_precision INTEGER DEFAULT 2,
                    audience TEXT DEFAULT 'everyone',
                    category TEXT DEFAULT 'general',
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)
            _ensure_column(cursor, "message_templates", "audience", "TEXT DEFAULT 'everyone'")
            _ensure_column(cursor, "message_templates", "category", "TEXT DEFAULT 'general'")

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS activity_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor TEXT DEFAULT 'system',
                    action TEXT NOT NULL,
                    target TEXT DEFAULT '',
                    details TEXT DEFAULT '',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # App Settings & UID API Metrics
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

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

            # Manual MFS transactions (unclaimed pool; any registered customer can claim each TRX ID once)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS manual_transactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trx_id TEXT NOT NULL,
                    normalized_trx_id TEXT NOT NULL UNIQUE,
                    user_id TEXT DEFAULT '',
                    customer_name TEXT DEFAULT '',
                    customer_number TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    amount REAL NOT NULL,
                    previous_balance REAL DEFAULT 0.0,
                    new_balance REAL DEFAULT 0.0,
                    note TEXT DEFAULT '',
                    status TEXT DEFAULT 'available',
                    operator TEXT DEFAULT 'admin',
                    telegram_sent INTEGER DEFAULT 0,
                    telegram_error TEXT DEFAULT '',
                    claimed_at TEXT DEFAULT '',
                    reversal_reason TEXT DEFAULT '',
                    reversed_by TEXT DEFAULT '',
                    reversed_at TEXT DEFAULT '',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)
            _ensure_column(cursor, "manual_transactions", "claimed_at", "TEXT DEFAULT ''")

            # Custom product categories
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS product_categories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    description TEXT DEFAULT '',
                    icon TEXT DEFAULT '',
                    heading TEXT DEFAULT '',
                    display_order INTEGER DEFAULT 0,
                    is_active INTEGER DEFAULT 1,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Extended product metadata, permanent editable product_id, voucher prefix mappings & command mappings
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS product_catalog_meta (
                    product_name TEXT PRIMARY KEY,
                    product_id TEXT DEFAULT '',
                    display_name TEXT DEFAULT '',
                    category_id INTEGER DEFAULT NULL,
                    product_type TEXT DEFAULT 'voucher',
                    code_alias TEXT DEFAULT '',
                    voucher_prefixes TEXT DEFAULT '',
                    normal_price REAL DEFAULT 0.0,
                    special_price REAL DEFAULT NULL,
                    delivery_prefix TEXT DEFAULT 'uc',
                    delivery_package TEXT DEFAULT '',
                    topup_prefix TEXT DEFAULT 'tp',
                    topup_package TEXT DEFAULT '',
                    is_active INTEGER DEFAULT 1,
                    display_order INTEGER DEFAULT 0,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)
            _ensure_column(cursor, "product_catalog_meta", "product_id", "TEXT DEFAULT ''")

            # Ready-to-use customer reply templates (Normal / Special / All)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS reply_templates (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    audience TEXT DEFAULT 'normal',
                    category TEXT DEFAULT 'general',
                    content TEXT NOT NULL,
                    is_enabled INTEGER DEFAULT 1,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_manual_tx_user ON manual_transactions(user_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_manual_tx_provider ON manual_transactions(provider)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_manual_tx_created ON manual_transactions(created_at)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_manual_tx_num ON manual_transactions(customer_number)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_catalog_cat ON product_catalog_meta(category_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_reply_tpl_aud ON reply_templates(audience)")

            # Indexes
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_status ON users(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_due_balance ON users(due_balance)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_group_id ON users(group_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_product_codes_product ON product_codes(product_name)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_product_codes_code ON product_codes(code)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_product_codes_status ON product_codes(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_product_codes_norm ON product_codes(normalized_code)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_prices_user ON user_product_prices(user_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_prices_product ON user_product_prices(product_name)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_latest_invoice_user ON user_latest_invoice(user_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_transactions_user ON transactions(user_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_transactions_status ON transactions(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_deliveries_user ON deliveries(user_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_balance_history_user ON balance_history(user_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_activity_logs_created ON activity_logs(created_at)")

            conn.commit()
            conn.close()

            _db_initialized = True
            _initialized_path = db_path
            logger.info("Database initialized: %s", db_path)
            return True
        except Exception as exc:
            logger.error("Database initialization failed: %s", exc, exc_info=True)
            return False


def ensure_unique_active_code_index() -> bool:
    """Create the unique active-code index once existing duplicates are cleaned."""
    try:
        execute_query(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_active_code
            ON product_codes(product_name, normalized_code)
            WHERE status = 'available'
            """
        )
        return True
    except Exception:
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
            "balance_history",
            "command_configs",
            "message_templates",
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
    username: str = "",
    baki_enabled: bool = True,
    **extra_fields,
) -> bool:
    try:
        uid = str(user_id)
        extra_data = _dict_to_json(extra_fields)
        ts = _get_current_timestamp()
        execute_query(
            """
            INSERT INTO users (user_id, name, username, group_id, balance, status, due_limit,
                             due_balance, baki_enabled, extra_data, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uid,
                name,
                str(username or ""),
                str(group_id or ""),
                _to_decimal_float(balance),
                status,
                _to_decimal_float(due_limit),
                _to_decimal_float(due_balance),
                1 if baki_enabled else 0,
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
        user_dict["baki_enabled"] = bool(user_dict.get("baki_enabled", 1))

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
        known_fields = {
            "name",
            "username",
            "group_id",
            "balance",
            "status",
            "due_limit",
            "due_balance",
            "baki_enabled",
        }
        update_parts = []
        params: List[Any] = []
        for key, value in updates.items():
            if key in known_fields:
                if key == "baki_enabled":
                    value = 1 if value else 0
                elif key in {"balance", "due_limit", "due_balance"}:
                    value = _to_decimal_float(value)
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

def add_balance(user_id: Union[int, str], amount: Union[int, float, Decimal]) -> bool:
    try:
        uid = str(user_id)
        conn = get_connection()
        cursor = conn.cursor()
        conn.execute("BEGIN IMMEDIATE")
        try:
            cursor.execute("SELECT balance FROM users WHERE user_id = ?", (uid,))
            row = cursor.fetchone()
            if not row:
                conn.rollback()
                return False
            new_bal = (Decimal(str(row[0] or 0)) + Decimal(str(amount))).quantize(
                Decimal("0.0001"), rounding=ROUND_HALF_UP
            )
            cursor.execute(
                "UPDATE users SET balance = ?, updated_at = ? WHERE user_id = ?",
                (float(new_bal), _get_current_timestamp(), uid),
            )
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
    except Exception as exc:
        logger.error("Error updating balance for %s: %s", user_id, exc)
        return False


def set_balance(user_id: Union[int, str], amount: Union[int, float, Decimal]) -> bool:
    try:
        execute_query(
            "UPDATE users SET balance = ?, updated_at = ? WHERE user_id = ?",
            (_to_decimal_float(amount), _get_current_timestamp(), str(user_id)),
        )
        return True
    except Exception as exc:
        logger.error("Error setting balance for %s: %s", user_id, exc)
        return False


def get_balance(user_id: Union[int, str]) -> Optional[float]:
    user = get_user(user_id)
    return user.get("balance", 0.0) if user else None


def add_due(user_id: Union[int, str], amount: Union[int, float, Decimal]) -> bool:
    try:
        uid = str(user_id)
        conn = get_connection()
        cursor = conn.cursor()
        conn.execute("BEGIN IMMEDIATE")
        try:
            cursor.execute("SELECT due_balance FROM users WHERE user_id = ?", (uid,))
            row = cursor.fetchone()
            if not row:
                conn.rollback()
                return False
            new_due = (Decimal(str(row[0] or 0)) + Decimal(str(amount))).quantize(
                Decimal("0.0001"), rounding=ROUND_HALF_UP
            )
            cursor.execute(
                "UPDATE users SET due_balance = ?, updated_at = ? WHERE user_id = ?",
                (float(new_due), _get_current_timestamp(), uid),
            )
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
    except Exception as exc:
        logger.error("Error updating due for %s: %s", user_id, exc)
        return False


def set_due(user_id: Union[int, str], amount: Union[int, float, Decimal]) -> bool:
    try:
        execute_query(
            "UPDATE users SET due_balance = ?, updated_at = ? WHERE user_id = ?",
            (_to_decimal_float(amount), _get_current_timestamp(), str(user_id)),
        )
        return True
    except Exception as exc:
        logger.error("Error setting due for %s: %s", user_id, exc)
        return False


def get_due(user_id: Union[int, str]) -> Optional[float]:
    user = get_user(user_id)
    return user.get("due_balance", 0.0) if user else None


def set_due_limit(user_id: Union[int, str], amount: Union[int, float, Decimal]) -> bool:
    try:
        execute_query(
            "UPDATE users SET due_limit = ?, updated_at = ? WHERE user_id = ?",
            (_to_decimal_float(amount), _get_current_timestamp(), str(user_id)),
        )
        return True
    except Exception as exc:
        logger.error("Error setting due limit for %s: %s", user_id, exc)
        return False


def get_due_limit(user_id: Union[int, str]) -> Optional[float]:
    user = get_user(user_id)
    return user.get("due_limit", 0.0) if user else None


def add_due_limit(user_id: Union[int, str], amount: Union[int, float, Decimal]) -> bool:
    try:
        uid = str(user_id)
        conn = get_connection()
        cursor = conn.cursor()
        conn.execute("BEGIN IMMEDIATE")
        try:
            cursor.execute("SELECT due_limit FROM users WHERE user_id = ?", (uid,))
            row = cursor.fetchone()
            if not row:
                conn.rollback()
                return False
            new_lim = (Decimal(str(row[0] or 0)) + Decimal(str(amount))).quantize(
                Decimal("0.0001"), rounding=ROUND_HALF_UP
            )
            cursor.execute(
                "UPDATE users SET due_limit = ?, updated_at = ? WHERE user_id = ?",
                (float(new_lim), _get_current_timestamp(), uid),
            )
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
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
    if bool(get_setting("special_pricing_enabled", True)):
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
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """Search users for Admin Panel by user_id, name, username, group_id, or status."""
    try:
        clauses: List[str] = []
        params: List[Any] = []
        if query_str.strip():
            like = f"%{query_str.strip()}%"
            clauses.append("(user_id LIKE ? OR name LIKE ? OR username LIKE ? OR group_id LIKE ?)")
            params.extend([like, like, like, like])
        if status.strip() and status.lower() != "all":
            clauses.append("LOWER(status) = LOWER(?)")
            params.append(status.strip())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT user_id FROM users {where} ORDER BY updated_at DESC LIMIT ? OFFSET ?"
        params.extend([int(limit), int(offset)])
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
                username = user_data.pop("username", "")
                group_id = user_data.pop("group_id", "")
                balance = _to_decimal_float(user_data.pop("balance", 0.0))
                status = user_data.pop("status", "Regular")
                due_limit = _to_decimal_float(user_data.pop("due_limit", 0.0))
                due_balance = _to_decimal_float(user_data.pop("due_balance", 0.0))
                product_prices = user_data.pop("product_prices", {})
                extra_data = _dict_to_json(user_data)

                cursor.execute(
                    """
                    INSERT INTO users (user_id, name, username, group_id, balance, status, due_limit,
                                     due_balance, extra_data, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (uid, name, username, group_id, balance, status, due_limit, due_balance, extra_data, ts, ts),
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
            "SELECT code FROM product_codes WHERE product_name = ? AND status = 'available' ORDER BY id ASC",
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

def add_product_codes_detailed(
    product_name: str,
    codes: Union[str, List[str]],
    *,
    deduplicate: bool = True,
    operator: str = "system",
) -> Dict[str, Any]:
    """
    Insert voucher/shell codes atomically with duplicate detection against active stock
    and full stock_history logging.
    """
    if isinstance(codes, str):
        code_list = [c.strip() for c in codes.split(",") if c.strip()]
    else:
        code_list = [str(c).strip() for c in codes if str(c).strip()]

    if not code_list or not product_exists(product_name):
        return {"ok": False, "added": 0, "duplicates_skipped": 0, "duplicate_codes": []}

    conn = get_connection()
    cursor = conn.cursor()
    ts = _get_current_timestamp()
    added = 0
    skipped: List[str] = []

    try:
        conn.execute("BEGIN IMMEDIATE")
        existing_norm: set[str] = set()
        if deduplicate:
            cursor.execute(
                "SELECT normalized_code FROM product_codes WHERE product_name = ? AND status IN ('available', 'reserved', 'delivered', 'used')",
                (product_name,),
            )
            existing_norm = {r[0] for r in cursor.fetchall() if r[0]}

        for raw in code_list:
            norm = normalize_voucher_code(raw)
            if not norm:
                continue
            if deduplicate and norm in existing_norm:
                skipped.append(raw)
                continue
            cursor.execute(
                """
                INSERT INTO product_codes (product_name, code, normalized_code, status, created_at)
                VALUES (?, ?, ?, 'available', ?)
                """,
                (product_name, raw, norm, ts),
            )
            existing_norm.add(norm)
            added += 1

        if added > 0:
            cursor.execute(
                """
                INSERT INTO stock_history (product_name, code_preview, action, quantity, operator, details, created_at)
                VALUES (?, ?, 'import', ?, ?, ?, ?)
                """,
                (
                    product_name,
                    f"{added} code(s)",
                    added,
                    operator,
                    f"Imported {added}, skipped {len(skipped)} duplicate(s)",
                    ts,
                ),
            )
        conn.commit()
        return {
            "ok": True,
            "added": added,
            "duplicates_skipped": len(skipped),
            "duplicate_codes": skipped,
        }
    except Exception as exc:
        conn.rollback()
        logger.error("Error adding codes to %s: %s", product_name, exc)
        return {"ok": False, "added": 0, "duplicates_skipped": 0, "duplicate_codes": [], "error": str(exc)}
    finally:
        cursor.close()


def add_product_codes(product_name: str, codes: Union[str, List[str]]) -> bool:
    """Backwards-compatible helper: adds codes while preventing active duplicates."""
    res = add_product_codes_detailed(product_name, codes, deduplicate=True)
    return bool(res.get("ok"))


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
                WHERE product_name = ? AND code = ? AND status = 'available'
                ORDER BY id DESC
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
        execute_query(
            "DELETE FROM product_codes WHERE product_name = ? AND status = 'available'",
            (product_name,),
        )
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
            f"DELETE FROM product_codes WHERE product_name = ? AND status = 'available' AND code IN ({placeholders})",
            (product_name, *codes),
        )
        return True
    except Exception as exc:
        logger.error("Error deleting multiple codes: %s", exc)
        return False


def delete_codes_by_ids(code_ids: List[int], operator: str = "admin") -> int:
    """Delete specific product_codes rows by ID safely."""
    if not code_ids:
        return 0
    clean_ids = [int(i) for i in code_ids]
    placeholders = ",".join("?" * len(clean_ids))
    conn = get_connection()
    cursor = conn.cursor()
    try:
        conn.execute("BEGIN IMMEDIATE")
        cursor.execute(f"SELECT id, product_name FROM product_codes WHERE id IN ({placeholders})", tuple(clean_ids))
        rows = cursor.fetchall()
        if not rows:
            conn.rollback()
            return 0
        cursor.execute(f"DELETE FROM product_codes WHERE id IN ({placeholders})", tuple(clean_ids))
        deleted = cursor.rowcount
        cursor.execute(
            """
            INSERT INTO stock_history (product_name, code_preview, action, quantity, operator, details, created_at)
            VALUES (?, ?, 'delete', ?, ?, ?, ?)
            """,
            (rows[0][1], f"{deleted} item(s)", deleted, operator, "Deleted selected stock IDs", _get_current_timestamp()),
        )
        conn.commit()
        return deleted
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()


def reserve_and_deliver_codes(
    product_name: str,
    quantity: int,
    order_id: str,
    user_id: Union[int, str],
    *,
    mark_delivered: bool = True,
) -> Tuple[bool, List[str], str]:
    """
    Atomically allocate `quantity` available codes inside BEGIN IMMEDIATE.
    When mark_delivered=True, marks rows as 'delivered' immediately after allocation;
    when mark_delivered=False, marks 'reserved' pending external API completion.
    """
    if quantity < 1:
        return False, [], "Quantity must be >= 1"
    conn = get_connection()
    cursor = conn.cursor()
    ts = _get_current_timestamp()
    target_status = "delivered" if mark_delivered else "reserved"
    try:
        conn.execute("BEGIN IMMEDIATE")
        cursor.execute(
            """
            SELECT id, code FROM product_codes
            WHERE product_name = ? AND status = 'available'
            ORDER BY id ASC
            LIMIT ?
            """,
            (product_name, int(quantity)),
        )
        rows = cursor.fetchall()
        if len(rows) < quantity:
            conn.rollback()
            return False, [], f"Insufficient stock (need {quantity}, have {len(rows)})"

        ids = [r[0] for r in rows]
        codes = [r[1] for r in rows]
        placeholders = ",".join("?" * len(ids))
        cursor.execute(
            f"""
            UPDATE product_codes
            SET status = ?, order_id = ?, delivered_to = ?, delivered_at = ?
            WHERE id IN ({placeholders})
            """,
            (target_status, order_id, str(user_id), ts if mark_delivered else "", *ids),
        )
        if mark_delivered:
            cursor.execute(
                """
                INSERT INTO stock_history (product_name, code_preview, action, quantity, operator, order_id, details, created_at)
                VALUES (?, ?, 'deliver', ?, ?, ?, ?, ?)
                """,
                (product_name, f"{len(codes)} code(s)", len(codes), str(user_id), order_id, "Delivered", ts),
            )
        conn.commit()
        return True, codes, ""
    except Exception as exc:
        conn.rollback()
        logger.error("Atomic code allocation failed for %s: %s", product_name, exc)
        return False, [], f"Database error: {exc}"
    finally:
        cursor.close()


def finalize_reserved_codes(order_id: str, user_id: Union[int, str], final_status: str = "delivered") -> bool:
    """Mark reserved codes for order_id as delivered/used after external top-up succeeds."""
    try:
        ts = _get_current_timestamp()
        execute_query(
            """
            UPDATE product_codes
            SET status = ?, delivered_to = ?, delivered_at = ?
            WHERE order_id = ? AND status = 'reserved'
            """,
            (final_status, str(user_id), ts, order_id),
        )
        return True
    except Exception as exc:
        logger.error("Failed finalizing codes for order %s: %s", order_id, exc)
        return False


def release_reserved_codes(order_id: str) -> int:
    """Return reserved (unconsumed) codes for order_id back to available stock."""
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE product_codes
            SET status = 'available', order_id = '', delivered_to = '', delivered_at = ''
            WHERE order_id = ? AND status = 'reserved'
            """,
            (order_id,),
        )
        released = cursor.rowcount
        conn.commit()
        cursor.close()
        return released
    except Exception as exc:
        logger.error("Failed releasing reserved codes for %s: %s", order_id, exc)
        return 0


def get_code_count(product_name: str) -> Optional[int]:
    try:
        if not product_exists(product_name):
            return None
        res = execute_query(
            "SELECT COUNT(*) AS c FROM product_codes WHERE product_name = ? AND status = 'available'",
            (product_name,),
            fetch_one=True,
        )
        return int(res["c"]) if res else 0
    except Exception:
        return None


def pop_product_code(product_name: str) -> Optional[str]:
    ok, codes, _ = reserve_and_deliver_codes(product_name, 1, f"pop_{_get_current_timestamp()}", "system", mark_delivered=True)
    return codes[0] if ok and codes else None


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
                    norm = normalize_voucher_code(code)
                    cursor.execute(
                        "INSERT INTO product_codes (product_name, code, normalized_code, status, created_at) VALUES (?, ?, ?, 'available', ?)",
                        (pname, code, norm, ts),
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
#       KV STORE, TRANSACTIONS, SETTINGS & AUDIT LOGS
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


def record_activity(actor: str, action: str, target: str = "", details: str = "") -> None:
    try:
        execute_query(
            "INSERT INTO activity_logs (actor, action, target, details, created_at) VALUES (?, ?, ?, ?, ?)",
            (str(actor), str(action), str(target), str(details)[:500], _get_current_timestamp()),
        )
    except Exception:
        pass


def get_activity_logs(limit: int = 100, q: str = "") -> List[Dict[str, Any]]:
    try:
        if q.strip():
            like = f"%{q.strip()}%"
            return execute_query(
                """
                SELECT * FROM activity_logs
                WHERE actor LIKE ? OR action LIKE ? OR target LIKE ? OR details LIKE ?
                ORDER BY id DESC LIMIT ?
                """,
                (like, like, like, like, int(limit)),
                fetch_all=True,
            )
        return execute_query(
            "SELECT * FROM activity_logs ORDER BY id DESC LIMIT ?",
            (int(limit),),
            fetch_all=True,
        )
    except Exception:
        return []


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
    **extra,
) -> bool:
    try:
        ts = _get_current_timestamp()
        execute_query(
            """
            INSERT OR REPLACE INTO transactions
            (trxid, amount, gateway, subtype, user_id, username, operator, status,
             from_balance, from_due, currency, player_id, player, package_name,
             quantity, unit_price, previous_balance, remaining_balance,
             voucher_code, failure_reason, duration, charged, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trxid,
                _to_decimal_float(amount),
                gateway,
                subtype,
                str(user_id),
                str(extra.get("username", "")),
                str(extra.get("operator", "")),
                status,
                _to_decimal_float(from_balance),
                _to_decimal_float(from_due),
                currency,
                str(player_id),
                str(extra.get("player", "")),
                str(extra.get("package_name", subtype)),
                int(extra.get("quantity", 1) or 1),
                _to_decimal_float(extra.get("unit_price", amount)),
                _to_decimal_float(extra.get("previous_balance", 0.0)),
                _to_decimal_float(extra.get("remaining_balance", 0.0)),
                str(extra.get("voucher_code", "")),
                str(extra.get("failure_reason", "")),
                str(extra.get("duration", "")),
                _to_decimal_float(extra.get("charged", amount if status == "success" else 0.0)),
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
        allowed = {
            "status",
            "player",
            "charged",
            "from_balance",
            "from_due",
            "previous_balance",
            "remaining_balance",
            "voucher_code",
            "failure_reason",
            "duration",
        }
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


def search_transactions(
    q: str = "",
    status: str = "all",
    user_id: str = "",
    date_from: str = "",
    date_to: str = "",
    limit: int = 100,
    offset: int = 0,
) -> Dict[str, Any]:
    """Query transactions with search and filters for the Transaction History panel."""
    try:
        clauses: List[str] = []
        params: List[Any] = []
        if q.strip():
            like = f"%{q.strip()}%"
            clauses.append(
                "(trxid LIKE ? OR user_id LIKE ? OR username LIKE ? OR player_id LIKE ? OR player LIKE ? OR package_name LIKE ?)"
            )
            params.extend([like, like, like, like, like, like])
        if status.strip() and status.lower() != "all":
            clauses.append("LOWER(status) = LOWER(?)")
            params.append(status.strip())
        if user_id.strip():
            clauses.append("user_id = ?")
            params.append(user_id.strip())
        if date_from.strip():
            clauses.append("created_at >= ?")
            params.append(date_from.strip())
        if date_to.strip():
            clauses.append("created_at <= ?")
            params.append(date_to.strip() + "Z")

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        total_row = execute_query(f"SELECT COUNT(*) AS c FROM transactions {where}", tuple(params), fetch_one=True)
        rows = execute_query(
            f"SELECT * FROM transactions {where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
            tuple([*params, int(limit), int(offset)]),
            fetch_all=True,
        )
        return {"total": int(total_row["c"]) if total_row else 0, "items": rows}
    except Exception as exc:
        logger.error("Error searching transactions: %s", exc)
        return {"total": 0, "items": []}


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
        code_avail = execute_query("SELECT COUNT(*) AS c FROM product_codes WHERE status = 'available'", (), fetch_one=True) or {}
        code_deliv = execute_query("SELECT COUNT(*) AS c FROM product_codes WHERE status IN ('delivered', 'used')", (), fetch_one=True) or {}
        cookie_row = execute_query("SELECT COUNT(*) AS c FROM invoice_ids", (), fetch_one=True) or {}
        group_row = execute_query("SELECT COUNT(*) AS c FROM regular_users", (), fetch_one=True) or {}
        tx_row = execute_query("SELECT COUNT(*) AS c FROM transactions", (), fetch_one=True) or {}
        tx_succ = execute_query("SELECT COUNT(*) AS c FROM transactions WHERE LOWER(status) IN ('success', 'delivered', 'completed')", (), fetch_one=True) or {}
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
            "total_stock_codes": int(code_avail.get("c") or 0),
            "total_delivered_codes": int(code_deliv.get("c") or 0),
            "cookie_pool_count": int(cookie_row.get("c") or 0),
            "authorized_groups": int(group_row.get("c") or 0),
            "total_transactions": int(tx_row.get("c") or 0),
            "successful_transactions": int(tx_succ.get("c") or 0),
            "total_deliveries": int(del_row.get("c") or 0),
            "active_api_keys": active_api_keys,
        }
    except Exception as exc:
        logger.error("Error computing dashboard stats: %s", exc)
        return {}
