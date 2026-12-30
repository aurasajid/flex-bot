"""
Unified Bot Operations Service.

Shared transactional business logic used by BOTH Telegram commands and the
Web Admin Panel so every action executes identical validation, Decimal math,
database transactions, and audit logging.
"""

from __future__ import annotations

import csv
import io
import logging
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple, Union

from config.settings import get_settings, reload_settings
from database.sqlite_db import (
    _get_current_timestamp,
    add_product_codes_detailed,
    clear_all_user_product_prices,
    create_product,
    create_user,
    delete_codes_by_ids,
    delete_product,
    delete_user,
    ensure_unique_active_code_index,
    execute_query,
    get_all_products,
    get_connection,
    get_product,
    get_setting,
    get_user,
    normalize_voucher_code,
    product_exists,
    record_activity,
    remove_user_product_price,
    set_setting,
    set_user_product_price,
    update_product,
    update_user,
    user_exists,
)
from session import update_env_file

logger = logging.getLogger("UCBot.ops")

UC_PRODUCTS = [
    "20UC", "36UC", "80UC", "160UC", "161UC",
    "405UC", "800UC", "810UC", "1625UC", "2000UC",
]

SHELL_PRODUCTS = [
    "50Sgshell", "100Sgshell", "250Sgshell", "320Sgshell", "1000Sgshell",
    "33Indonesiashell", "66Indonesiashell", "165Indonesiashell", "330Indonesiashell",
    "65Myshell", "130Myshell", "260Myshell", "390Myshell", "650Myshell", "1300Myshell", "2600Myshell",
]

UC_CODE_PATTERNS = {
    r"^BDMB-T-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "20UC",
    r"^UPBD-Q-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "20UC",
    r"^BDMB-U-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "36UC",
    r"^UPBD-R-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "36UC",
    r"^BDMB-J-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "80UC",
    r"^UPBD-G-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "80UC",
    r"^BDMB-I-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "160UC",
    r"^UPBD-F-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "160UC",
    r"^BDMB-Q-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "161UC",
    r"^UPBD-N-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "161UC",
    r"^BDMB-K-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "405UC",
    r"^UPBD-H-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "405UC",
    r"^BDMB-S-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "800UC",
    r"^UPBD-P-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "800UC",
    r"^BDMB-L-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "810UC",
    r"^UPBD-I-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "810UC",
    r"^BDMB-M-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "1625UC",
    r"^UPBD-J-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "1625UC",
    r"^UPBD-7-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$": "2000UC",
}


def _dec(val: Any) -> Decimal:
    try:
        return Decimal(str(val or 0)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"Invalid numeric amount: {val!r}") from exc


def categorize_product(product_name: str) -> str:
    if product_name in UC_PRODUCTS or product_name.endswith("UC"):
        return "unipin_uc"
    if "shell" in product_name.lower():
        return "shell"
    if "diamond" in product_name.lower():
        return "diamond"
    return "package"


# ═══════════════════════════════════════════════════════════
#             SIGNUP / SIGNOUT / GROUP / STATUS
# ═══════════════════════════════════════════════════════════

def signup_user(
    user_id: Union[int, str],
    name: str,
    group_id: str = "",
    *,
    username: str = "",
    status: str = "Regular",
    balance: float = 0.0,
    due_limit: float = 0.0,
    operator: str = "admin",
) -> Dict[str, Any]:
    uid = str(user_id).strip()
    if not uid:
        return {"ok": False, "error": "User ID is required"}
    if user_exists(uid):
        return {"ok": False, "exists": True, "error": f"User {uid} is already registered"}

    ok = create_user(
        user_id=uid,
        name=name.strip() or "User",
        username=username.strip().lstrip("@"),
        group_id=str(group_id or "").strip(),
        balance=balance,
        status=status or "Regular",
        due_limit=due_limit,
        due_balance=0.0,
    )
    if not ok:
        return {"ok": False, "error": "Failed to create user in database"}

    ts = _get_current_timestamp()
    execute_query(
        """
        INSERT INTO signup_history (user_id, name, group_id, action, operator, details, created_at)
        VALUES (?, ?, ?, 'signup', ?, ?, ?)
        """,
        (uid, name, str(group_id or ""), operator, f"Status={status}", ts),
    )
    record_activity(operator, "signup", uid, f"Signed up {name} (group={group_id or 'none'})")
    return {"ok": True, "user": get_user(uid)}


def signout_user(user_id: Union[int, str], *, operator: str = "admin") -> Dict[str, Any]:
    uid = str(user_id).strip()
    user = get_user(uid)
    if not user:
        return {"ok": False, "not_found": True, "error": f"User {uid} not found"}

    custom_prices = dict(user.get("product_prices", {}))
    if user.get("status") == "Special" or custom_prices:
        clear_all_user_product_prices(uid)

    ok = delete_user(uid)
    if not ok:
        return {"ok": False, "error": "Failed to delete user"}

    ts = _get_current_timestamp()
    execute_query(
        """
        INSERT INTO signup_history (user_id, name, group_id, action, operator, details, created_at)
        VALUES (?, ?, ?, 'signout', ?, ?, ?)
        """,
        (
            uid,
            user.get("name", ""),
            user.get("group_id", ""),
            operator,
            f"Final bal={user.get('balance', 0)}, due={user.get('due_balance', 0)}, cleared_rates={len(custom_prices)}",
            ts,
        ),
    )
    record_activity(operator, "signout", uid, f"Signed out {user.get('name', uid)}")
    return {"ok": True, "removed_user": user, "cleared_custom_prices": custom_prices}


def change_user_group(
    user_id: Union[int, str],
    new_group_id: str,
    *,
    operator: str = "admin",
) -> Dict[str, Any]:
    uid = str(user_id).strip()
    user = get_user(uid)
    if not user:
        return {"ok": False, "error": f"User {uid} not found"}
    old_group = str(user.get("group_id", ""))
    new_gid = str(new_group_id).strip()
    if old_group == new_gid:
        return {"ok": False, "unchanged": True, "error": f"User is already in group {new_gid}"}
    update_user(uid, group_id=new_gid)
    execute_query(
        """
        INSERT INTO signup_history (user_id, name, group_id, action, operator, details, created_at)
        VALUES (?, ?, ?, 'groupchange', ?, ?, ?)
        """,
        (uid, user.get("name", ""), new_gid, operator, f"{old_group} -> {new_gid}", _get_current_timestamp()),
    )
    record_activity(operator, "group_change", uid, f"{old_group} -> {new_gid}")
    return {"ok": True, "previous_group": old_group, "new_group": new_gid, "user": get_user(uid)}


def set_special_status(
    user_id: Union[int, str],
    special: bool,
    *,
    operator: str = "admin",
) -> Dict[str, Any]:
    uid = str(user_id).strip()
    user = get_user(uid)
    if not user:
        return {"ok": False, "error": f"User {uid} not found"}
    old_status = user.get("status", "Regular")
    new_status = "Special" if special else "Regular"
    cleared: Dict[str, float] = {}
    if not special:
        cleared = dict(user.get("product_prices", {}))
        clear_all_user_product_prices(uid)
    update_user(uid, status=new_status)
    execute_query(
        """
        INSERT INTO signup_history (user_id, name, group_id, action, operator, details, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            uid,
            user.get("name", ""),
            user.get("group_id", ""),
            "special_on" if special else "special_off",
            operator,
            f"{old_status} -> {new_status}",
            _get_current_timestamp(),
        ),
    )
    record_activity(operator, "user_status", uid, f"{old_status} -> {new_status}")
    return {"ok": True, "previous_status": old_status, "new_status": new_status, "cleared_rates": cleared}


def get_signup_history(limit: int = 100) -> List[Dict[str, Any]]:
    return execute_query(
        "SELECT * FROM signup_history ORDER BY id DESC LIMIT ?",
        (int(limit),),
        fetch_all=True,
    )


# ═══════════════════════════════════════════════════════════
#                BALANCE & BAKI MANAGEMENT
# ═══════════════════════════════════════════════════════════

def adjust_user_balance(
    user_id: Union[int, str],
    mode: str,
    amount: Union[int, float, str, Decimal],
    *,
    operator: str = "admin",
    reason: str = "",
    allow_negative: bool = False,
    order_id: str = "",
) -> Dict[str, Any]:
    """
    Atomically add, deduct, or set a user's balance using Decimal arithmetic,
    recording an immutable row in balance_history.
    """
    uid = str(user_id).strip()
    amt = _dec(amount)
    if mode not in {"add", "deduct", "set"}:
        return {"ok": False, "error": f"Invalid balance mode: {mode}"}
    if mode in {"add", "deduct"} and amt == Decimal("0"):
        return {"ok": False, "error": "Amount cannot be zero"}
    if mode == "deduct" and amt < Decimal("0"):
        amt = -amt
    if mode == "set" and amt < Decimal("0") and not allow_negative:
        return {"ok": False, "error": "Balance cannot be negative"}

    conn = get_connection()
    cursor = conn.cursor()
    ts = _get_current_timestamp()
    try:
        conn.execute("BEGIN IMMEDIATE")
        cursor.execute(
            "SELECT name, balance, due_balance FROM users WHERE user_id = ?",
            (uid,),
        )
        row = cursor.fetchone()
        if not row:
            conn.rollback()
            return {"ok": False, "error": f"User {uid} not found"}

        user_name = row[0]
        prev_bal = _dec(row[1])
        prev_due = _dec(row[2])

        if mode == "add":
            new_bal = prev_bal + amt
            change_type = "add" if amt > 0 else "deduct"
            delta = amt
        elif mode == "deduct":
            new_bal = prev_bal - amt
            change_type = "deduct"
            delta = -amt
        else:
            new_bal = amt
            change_type = "set"
            delta = new_bal - prev_bal

        if new_bal < Decimal("0") and not allow_negative:
            conn.rollback()
            return {
                "ok": False,
                "error": f"Insufficient balance (current {prev_bal:.2f}, requested change {delta:.2f})",
            }

        new_bal = new_bal.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        cursor.execute(
            "UPDATE users SET balance = ?, updated_at = ? WHERE user_id = ?",
            (float(new_bal), ts, uid),
        )
        cursor.execute(
            """
            INSERT INTO balance_history
            (user_id, user_name, change_type, amount, previous_balance, new_balance,
             previous_due, new_due, operator, reason, order_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uid,
                user_name,
                change_type,
                float(abs(delta)),
                float(prev_bal),
                float(new_bal),
                float(prev_due),
                float(prev_due),
                operator,
                reason or f"Balance {mode}",
                order_id,
                ts,
            ),
        )
        conn.commit()
        record_activity(
            operator,
            f"balance_{change_type}",
            uid,
            f"{prev_bal:.2f} -> {new_bal:.2f} ({reason or mode})",
        )
        return {
            "ok": True,
            "user_id": uid,
            "user_name": user_name,
            "change_type": change_type,
            "amount": float(abs(delta)),
            "delta": float(delta),
            "previous_balance": float(prev_bal),
            "new_balance": float(new_bal),
            "user": get_user(uid),
        }
    except Exception as exc:
        conn.rollback()
        logger.error("Balance adjustment error for %s: %s", uid, exc)
        return {"ok": False, "error": str(exc)}
    finally:
        cursor.close()


def adjust_user_due(
    user_id: Union[int, str],
    mode: str,
    amount: Union[int, float, str, Decimal] = 0,
    *,
    operator: str = "admin",
    reason: str = "",
) -> Dict[str, Any]:
    """Atomically add, set, or clear due_balance with balance_history logging."""
    uid = str(user_id).strip()
    amt = _dec(amount)
    if mode not in {"add", "set", "clear"}:
        return {"ok": False, "error": f"Invalid due mode: {mode}"}

    conn = get_connection()
    cursor = conn.cursor()
    ts = _get_current_timestamp()
    try:
        conn.execute("BEGIN IMMEDIATE")
        cursor.execute(
            "SELECT name, balance, due_balance, due_limit FROM users WHERE user_id = ?",
            (uid,),
        )
        row = cursor.fetchone()
        if not row:
            conn.rollback()
            return {"ok": False, "error": f"User {uid} not found"}

        user_name = row[0]
        cur_bal = _dec(row[1])
        prev_due = _dec(row[2])

        if mode == "add":
            if amt == Decimal("0"):
                conn.rollback()
                return {"ok": False, "error": "Amount cannot be zero"}
            new_due = max(Decimal("0"), prev_due + amt)
            change_type = "due_add"
            delta = new_due - prev_due
        elif mode == "set":
            if amt < Decimal("0"):
                conn.rollback()
                return {"ok": False, "error": "Due balance cannot be negative"}
            new_due = amt
            change_type = "due_set"
            delta = new_due - prev_due
        else:
            new_due = Decimal("0")
            change_type = "due_clear"
            delta = -prev_due

        cursor.execute(
            "UPDATE users SET due_balance = ?, updated_at = ? WHERE user_id = ?",
            (float(new_due), ts, uid),
        )
        cursor.execute(
            """
            INSERT INTO balance_history
            (user_id, user_name, change_type, amount, previous_balance, new_balance,
             previous_due, new_due, operator, reason, order_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?)
            """,
            (
                uid,
                user_name,
                change_type,
                float(abs(delta)),
                float(cur_bal),
                float(cur_bal),
                float(prev_due),
                float(new_due),
                operator,
                reason or f"Due {mode}",
                ts,
            ),
        )
        conn.commit()
        record_activity(operator, change_type, uid, f"Due {prev_due:.2f} -> {new_due:.2f}")
        return {
            "ok": True,
            "user_id": uid,
            "user_name": user_name,
            "previous_due": float(prev_due),
            "new_due": float(new_due),
            "cleared_amount": float(prev_due - new_due),
            "user": get_user(uid),
        }
    except Exception as exc:
        conn.rollback()
        logger.error("Due adjustment error for %s: %s", uid, exc)
        return {"ok": False, "error": str(exc)}
    finally:
        cursor.close()


def set_user_baki_limit(
    user_id: Union[int, str],
    new_limit: Union[int, float, str, Decimal],
    *,
    baki_enabled: Optional[bool] = None,
    operator: str = "admin",
    reason: str = "",
) -> Dict[str, Any]:
    uid = str(user_id).strip()
    lim = _dec(new_limit)
    if lim < Decimal("0"):
        return {"ok": False, "error": "Baki limit cannot be negative"}

    user = get_user(uid)
    if not user:
        return {"ok": False, "error": f"User {uid} not found"}

    prev_limit = _dec(user.get("due_limit", 0))
    updates: Dict[str, Any] = {"due_limit": float(lim)}
    if baki_enabled is not None:
        updates["baki_enabled"] = bool(baki_enabled)
    update_user(uid, **updates)

    ts = _get_current_timestamp()
    execute_query(
        """
        INSERT INTO baki_limit_history (user_id, user_name, previous_limit, new_limit, operator, reason, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (uid, user.get("name", ""), float(prev_limit), float(lim), operator, reason or "Updated limit", ts),
    )
    record_activity(operator, "baki_limit", uid, f"Limit {prev_limit:.2f} -> {lim:.2f}")
    return {
        "ok": True,
        "previous_limit": float(prev_limit),
        "new_limit": float(lim),
        "user": get_user(uid),
    }


def reset_user_baki_from_balance(user_id: Union[int, str], *, operator: str = "user") -> Dict[str, Any]:
    """Pay off due_balance using available balance atomically."""
    uid = str(user_id).strip()
    conn = get_connection()
    cursor = conn.cursor()
    ts = _get_current_timestamp()
    try:
        conn.execute("BEGIN IMMEDIATE")
        cursor.execute("SELECT name, balance, due_balance FROM users WHERE user_id = ?", (uid,))
        row = cursor.fetchone()
        if not row:
            conn.rollback()
            return {"ok": False, "error": "User not found"}

        name = row[0]
        bal = _dec(row[1])
        due = _dec(row[2])
        if bal <= 0:
            conn.rollback()
            return {"ok": False, "error": "Insufficient balance", "balance": float(bal), "due": float(due)}
        if due <= 0:
            conn.rollback()
            return {"ok": False, "error": "No due balance to pay off", "balance": float(bal), "due": float(due)}

        pay_amt = min(bal, due)
        new_bal = bal - pay_amt
        new_due = due - pay_amt

        cursor.execute(
            "UPDATE users SET balance = ?, due_balance = ?, updated_at = ? WHERE user_id = ?",
            (float(new_bal), float(new_due), ts, uid),
        )
        cursor.execute(
            """
            INSERT INTO balance_history
            (user_id, user_name, change_type, amount, previous_balance, new_balance,
             previous_due, new_due, operator, reason, order_id, created_at)
            VALUES (?, ?, 'reset_baki', ?, ?, ?, ?, ?, ?, 'Paid due from balance', '', ?)
            """,
            (uid, name, float(pay_amt), float(bal), float(new_bal), float(due), float(new_due), operator, ts),
        )
        conn.commit()
        record_activity(operator, "reset_baki", uid, f"Paid {pay_amt:.2f} BDT due from balance")
        return {
            "ok": True,
            "name": name,
            "payment_amount": float(pay_amt),
            "previous_balance": float(bal),
            "new_balance": float(new_bal),
            "previous_due": float(due),
            "new_due": float(new_due),
        }
    except Exception as exc:
        conn.rollback()
        return {"ok": False, "error": str(exc)}
    finally:
        cursor.close()


def get_balance_history(user_id: str = "", limit: int = 100) -> List[Dict[str, Any]]:
    if user_id.strip():
        return execute_query(
            "SELECT * FROM balance_history WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id.strip(), int(limit)),
            fetch_all=True,
        )
    return execute_query(
        "SELECT * FROM balance_history ORDER BY id DESC LIMIT ?",
        (int(limit),),
        fetch_all=True,
    )


def get_baki_limit_history(limit: int = 100) -> List[Dict[str, Any]]:
    return execute_query(
        "SELECT * FROM baki_limit_history ORDER BY id DESC LIMIT ?",
        (int(limit),),
        fetch_all=True,
    )


# ═══════════════════════════════════════════════════════════
#                   PRICING MANAGEMENT
# ═══════════════════════════════════════════════════════════

def set_global_product_price(
    product_name: str,
    price: float,
    *,
    currency: str = "bdt",
    operator: str = "admin",
) -> Dict[str, Any]:
    val = _dec(price)
    if val < 0:
        return {"ok": False, "error": "Price cannot be negative"}
    prod = get_product(product_name)
    if not prod:
        return {"ok": False, "error": f"Product {product_name} not found"}

    if currency == "usdt":
        old = prod.get("usdt_price", 0.0)
        update_product(product_name, usdt_price=float(val))
    else:
        old = prod.get("price", 0.0)
        update_product(product_name, bdt_price=float(val))

    execute_query(
        """
        INSERT INTO pricing_history (scope, user_id, product_name, currency, old_price, new_price, operator, created_at)
        VALUES ('global', '', ?, ?, ?, ?, ?, ?)
        """,
        (product_name, currency, old, float(val), operator, _get_current_timestamp()),
    )
    record_activity(operator, "set_rate", product_name, f"{currency.upper()} {old} -> {val}")
    return {"ok": True, "old_price": old, "new_price": float(val)}


def set_special_product_price(
    user_id: Union[int, str],
    product_name: str,
    price: float,
    *,
    currency: str = "bdt",
    operator: str = "admin",
) -> Dict[str, Any]:
    uid = str(user_id).strip()
    val = _dec(price)
    if val < 0:
        return {"ok": False, "error": "Price cannot be negative"}
    user = get_user(uid)
    if not user:
        return {"ok": False, "error": f"User {uid} not found"}
    if not product_exists(product_name):
        return {"ok": False, "error": f"Product {product_name} not found"}

    detail = user.get("product_prices_detail", {}).get(product_name, {})
    old = detail.get("usdt_price" if currency == "usdt" else "bdt_price")
    if currency == "usdt":
        set_user_product_price(uid, product_name, usdt_price=float(val))
    else:
        set_user_product_price(uid, product_name, bdt_price=float(val))

    execute_query(
        """
        INSERT INTO pricing_history (scope, user_id, product_name, currency, old_price, new_price, operator, created_at)
        VALUES ('special', ?, ?, ?, ?, ?, ?, ?)
        """,
        (uid, product_name, currency, old, float(val), operator, _get_current_timestamp()),
    )
    record_activity(operator, "set_special_rate", f"{uid}:{product_name}", f"{currency.upper()} {old} -> {val}")
    return {"ok": True, "old_price": old, "new_price": float(val)}


def remove_special_product_price(
    user_id: Union[int, str],
    product_name: str,
    *,
    operator: str = "admin",
) -> Dict[str, Any]:
    uid = str(user_id).strip()
    user = get_user(uid)
    if not user:
        return {"ok": False, "error": f"User {uid} not found"}
    old = user.get("product_prices", {}).get(product_name)
    remove_user_product_price(uid, product_name)
    execute_query(
        """
        INSERT INTO pricing_history (scope, user_id, product_name, currency, old_price, new_price, operator, created_at)
        VALUES ('special', ?, ?, 'bdt', ?, NULL, ?, ?)
        """,
        (uid, product_name, old, operator, _get_current_timestamp()),
    )
    record_activity(operator, "remove_special_rate", f"{uid}:{product_name}", f"Removed custom rate {old}")
    return {"ok": True}


def get_pricing_history(limit: int = 100) -> List[Dict[str, Any]]:
    return execute_query(
        "SELECT * FROM pricing_history ORDER BY id DESC LIMIT ?",
        (int(limit),),
        fetch_all=True,
    )


# ═══════════════════════════════════════════════════════════
#         STOCK, UNIPIN VOUCHERS & DUPLICATE CLEANUP
# ═══════════════════════════════════════════════════════════

def parse_unipin_text(raw_text: str) -> Dict[str, Any]:
    """Parse Unipin voucher codes using the exact patterns from commands/autoload.py."""
    from commands.text_utils import normalize_text

    text = normalize_text(raw_text or "")
    grouped: Dict[str, List[str]] = {}
    unrecognized: List[str] = []
    looks_like = re.compile(r"^[A-Z0-9-]+ \d{4}-\d{4}-\d{4}-\d{4}$")

    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        matched_prod: Optional[str] = None
        for pat, pname in UC_CODE_PATTERNS.items():
            if re.match(pat, line, re.I):
                matched_prod = pname
                break
        if matched_prod:
            grouped.setdefault(matched_prod, []).append(line.upper())
        elif looks_like.match(line.upper()):
            unrecognized.append(line)

    return {"grouped": grouped, "unrecognized": unrecognized}


def import_stock_codes(
    codes_text: str,
    product_name: str = "",
    *,
    auto_detect: bool = False,
    operator: str = "admin",
) -> Dict[str, Any]:
    """Import stock codes (auto-detected Unipin vouchers or specific product codes) with duplicate prevention."""
    if auto_detect:
        parsed = parse_unipin_text(codes_text)
        grouped = parsed["grouped"]
        if not grouped:
            return {
                "ok": False,
                "error": "No valid Unipin voucher patterns found.",
                "unrecognized": parsed["unrecognized"],
            }
        results: Dict[str, Any] = {}
        total_added = 0
        total_dups = 0
        for pname, codes in grouped.items():
            if not product_exists(pname):
                create_product(pname, 0.0)
            res = add_product_codes_detailed(pname, codes, deduplicate=True, operator=operator)
            results[pname] = res
            total_added += res.get("added", 0)
            total_dups += res.get("duplicates_skipped", 0)
        record_activity(
            operator,
            "voucher_import",
            "auto_unipin",
            f"Added {total_added}, skipped {total_dups} duplicate(s)",
        )
        return {
            "ok": True,
            "added": total_added,
            "total_added": total_added,
            "duplicates_skipped": total_dups,
            "unrecognized": parsed["unrecognized"],
            "details": results,
        }

    if not product_name or not product_exists(product_name):
        return {"ok": False, "error": f"Product {product_name!r} does not exist"}

    lines = [
        line.strip()
        for line in re.split(r"[\r\n,]+", codes_text or "")
        if line.strip()
    ]
    if not lines:
        return {"ok": False, "error": "No codes provided"}

    res = add_product_codes_detailed(product_name, lines, deduplicate=True, operator=operator)
    record_activity(
        operator,
        "stock_import",
        product_name,
        f"Added {res.get('added', 0)}, skipped {res.get('duplicates_skipped', 0)} duplicate(s)",
    )
    return {
        "ok": res["ok"],
        "added": res["added"],
        "total_added": res["added"],
        "duplicates_skipped": res["duplicates_skipped"],
        "details": res,
    }


def list_stock_entries(
    *,
    product_name: str = "",
    category: str = "all",
    status: str = "all",
    q: str = "",
    limit: int = 100,
    offset: int = 0,
) -> Dict[str, Any]:
    """Query stock codes with category, status, product, and search filters."""
    clauses: List[str] = []
    params: List[Any] = []
    if product_name.strip() and product_name != "all":
        clauses.append("product_name = ?")
        params.append(product_name.strip())
    if status.strip() and status != "all":
        clauses.append("status = ?")
        params.append(status.strip())
    if q.strip():
        like = f"%{q.strip()}%"
        clauses.append("(code LIKE ? OR product_name LIKE ? OR order_id LIKE ?)")
        params.extend([like, like, like])
    if category in ("unipin_uc", "uc"):
        placeholders = ",".join("?" * len(UC_PRODUCTS))
        clauses.append(f"product_name IN ({placeholders})")
        params.extend(UC_PRODUCTS)
    elif category == "shell":
        clauses.append("LOWER(product_name) LIKE '%shell%'")
    elif category == "diamond":
        clauses.append("LOWER(product_name) LIKE '%diamond%'")

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    total_row = execute_query(f"SELECT COUNT(*) AS c FROM product_codes {where}", tuple(params), fetch_one=True)
    items = execute_query(
        f"SELECT * FROM product_codes {where} ORDER BY id DESC LIMIT ? OFFSET ?",
        tuple([*params, int(limit), int(offset)]),
        fetch_all=True,
    )
    return {"total": int(total_row["c"]) if total_row else 0, "items": items}


def scan_duplicate_codes(
    *,
    product_name: str = "",
    category: str = "all",
) -> Dict[str, Any]:
    """Find active (case-insensitive) duplicate codes currently in the database."""
    clauses = ["status = 'available'"]
    params: List[Any] = []
    if product_name.strip() and product_name != "all":
        clauses.append("product_name = ?")
        params.append(product_name.strip())
    if category in ("unipin_uc", "uc"):
        placeholders = ",".join("?" * len(UC_PRODUCTS))
        clauses.append(f"product_name IN ({placeholders})")
        params.extend(UC_PRODUCTS)
    elif category == "shell":
        clauses.append("LOWER(product_name) LIKE '%shell%'")
    elif category == "diamond":
        clauses.append("LOWER(product_name) LIKE '%diamond%'")

    where = "WHERE " + " AND ".join(clauses)
    rows = execute_query(
        f"SELECT id, product_name, code, normalized_code, created_at FROM product_codes {where} ORDER BY id ASC",
        tuple(params),
        fetch_all=True,
    )

    groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for row in rows:
        norm = row["normalized_code"] or normalize_voucher_code(row["code"])
        groups.setdefault((row["product_name"], norm), []).append(row)

    duplicates: List[Dict[str, Any]] = []
    total_extra = 0
    for (pname, norm), occs in groups.items():
        if len(occs) > 1:
            extra = len(occs) - 1
            total_extra += extra
            duplicates.append(
                {
                    "product_name": pname,
                    "normalized_code": norm,
                    "code": occs[0]["code"],
                    "sample_code": occs[0]["code"],
                    "count": len(occs),
                    "extra_copies": extra,
                    "keep_id": occs[0]["id"],
                    "remove_ids": [o["id"] for o in occs[1:]],
                    "duplicate_ids": [o["id"] for o in occs[1:]],
                }
            )
    return {
        "total_scanned": len(rows),
        "duplicate_groups": len(duplicates),
        "total_duplicate_rows": total_extra,
        "items": duplicates,
    }


def cleanup_duplicate_codes(
    *,
    product_name: str = "",
    category: str = "all",
    operator: str = "admin",
) -> Dict[str, Any]:
    """
    Safely delete duplicate active codes, keeping the earliest inserted row (lowest id)
    for each (product_name, normalized_code) group.
    """
    scan = scan_duplicate_codes(product_name=product_name, category=category)
    ids_to_remove: List[int] = []
    affected_products: Dict[str, int] = {}
    for item in scan["items"]:
        rem = item["remove_ids"]
        ids_to_remove.extend(rem)
        affected_products[item["product_name"]] = affected_products.get(item["product_name"], 0) + len(rem)

    removed = delete_codes_by_ids(ids_to_remove, operator=operator) if ids_to_remove else 0
    if removed > 0:
        execute_query(
            """
            INSERT INTO stock_history (product_name, code_preview, action, quantity, operator, details, created_at)
            VALUES (?, ?, 'dedup', ?, ?, ?, ?)
            """,
            (
                product_name or category,
                f"{removed} duplicate(s)",
                removed,
                operator,
                f"Cleaned {removed} duplicate rows across {len(affected_products)} product(s)",
                _get_current_timestamp(),
            ),
        )
        record_activity(operator, "dedup_cleanup", product_name or category, f"Removed {removed} duplicate code(s)")
    ensure_unique_active_code_index()
    return {
        "ok": True,
        "removed_count": removed,
        "affected_products": affected_products,
        "details": scan["items"],
    }


def get_stock_history(limit: int = 100) -> List[Dict[str, Any]]:
    return execute_query(
        "SELECT * FROM stock_history ORDER BY id DESC LIMIT ?",
        (int(limit),),
        fetch_all=True,
    )


def export_stock_csv(category: str = "all", status: str = "all") -> str:
    data = list_stock_entries(category=category, status=status, limit=10000, offset=0)["items"]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "product_name", "code", "status", "order_id", "delivered_to", "delivered_at", "created_at"])
    for r in data:
        writer.writerow([
            r.get("id"),
            r.get("product_name"),
            r.get("code"),
            r.get("status"),
            r.get("order_id"),
            r.get("delivered_to"),
            r.get("delivered_at"),
            r.get("created_at"),
        ])
    return buf.getvalue()


# ═══════════════════════════════════════════════════════════
#                PAYMENT NUMBER MANAGEMENT
# ═══════════════════════════════════════════════════════════

def seed_payment_providers_from_env() -> None:
    """Seed payment_providers table from .env once if empty."""
    existing = execute_query("SELECT COUNT(*) AS c FROM payment_providers", (), fetch_one=True)
    if existing and int(existing["c"]) > 0:
        return

    s = get_settings()
    defaults = [
        ("bkash", "bKash Personal/Agent", s.bkash, 1),
        ("nagad", "Nagad", s.nagad, 1),
        ("rocket", "Rocket", s.rocket, 0),
        ("upay", "Upay", s.upay, 0),
        ("binance", "Binance Pay ID", s.binance_id, 0),
        ("bank", "Bank Transfer", s.bank_details, 0),
    ]
    ts = _get_current_timestamp()
    for prov, label, val, is_def in defaults:
        if val and val not in {"Not Available", "Not Set"}:
            execute_query(
                """
                INSERT INTO payment_providers (provider, label, account_value, is_default, is_enabled, updated_at)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                (prov, label, val, is_def, ts),
            )


def list_payment_providers() -> List[Dict[str, Any]]:
    seed_payment_providers_from_env()
    rows = execute_query(
        "SELECT * FROM payment_providers ORDER BY provider, is_default DESC, id ASC",
        (),
        fetch_all=True,
    )
    for r in rows:
        r["is_default"] = bool(r.get("is_default"))
        r["is_enabled"] = bool(r.get("is_enabled"))
    return rows


def sync_payment_providers_to_env() -> None:
    """Sync default active payment provider values back to .env & Settings."""
    rows = list_payment_providers()
    env_map = {"BKASH": "Not Available", "NAGAD": "Not Available", "ROCKET": "Not Available", "UPAY": "Not Available", "BINANCE_ID": "Not Set", "BANK_DETAILS": "Not Set"}
    key_lookup = {"bkash": "BKASH", "nagad": "NAGAD", "rocket": "ROCKET", "upay": "UPAY", "binance": "BINANCE_ID", "bank": "BANK_DETAILS"}

    for prov, env_key in key_lookup.items():
        enabled = [r for r in rows if r["provider"] == prov and r["is_enabled"]]
        if not enabled:
            continue
        chosen = next((r for r in enabled if r["is_default"]), enabled[0])
        env_map[env_key] = chosen["account_value"]

    update_env_file(env_map)
    reload_settings()


def save_payment_provider(
    *,
    provider_id: Optional[int] = None,
    provider: str,
    label: str,
    account_value: str,
    is_default: bool = False,
    is_enabled: bool = True,
    operator: str = "admin",
) -> Dict[str, Any]:
    prov = provider.strip().lower()
    if prov not in {"bkash", "nagad", "rocket", "upay", "binance", "bank"}:
        return {"ok": False, "error": f"Unsupported payment provider: {provider}"}
    val = account_value.strip()
    if not val:
        return {"ok": False, "error": "Payment number/details cannot be empty"}
    if prov in {"bkash", "nagad", "rocket", "upay"} and not re.fullmatch(r"[0-9+\-\s]{6,20}", val):
        return {"ok": False, "error": "Mobile banking number must be 6-20 digits"}

    ts = _get_current_timestamp()
    if is_default:
        execute_query("UPDATE payment_providers SET is_default = 0 WHERE provider = ?", (prov,))

    if provider_id:
        execute_query(
            """
            UPDATE payment_providers
            SET provider = ?, label = ?, account_value = ?, is_default = ?, is_enabled = ?, updated_at = ?
            WHERE id = ?
            """,
            (prov, label.strip() or prov.title(), val, 1 if is_default else 0, 1 if is_enabled else 0, ts, int(provider_id)),
        )
    else:
        execute_query(
            """
            INSERT INTO payment_providers (provider, label, account_value, is_default, is_enabled, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (prov, label.strip() or prov.title(), val, 1 if is_default else 0, 1 if is_enabled else 0, ts),
        )
    sync_payment_providers_to_env()
    record_activity(operator, "payment_provider_save", prov, f"{label}: {val}")
    return {"ok": True, "providers": list_payment_providers()}


def delete_payment_provider(provider_id: int, *, operator: str = "admin") -> Dict[str, Any]:
    execute_query("DELETE FROM payment_providers WHERE id = ?", (int(provider_id),))
    sync_payment_providers_to_env()
    record_activity(operator, "payment_provider_delete", str(provider_id), "Deleted payment number")
    return {"ok": True, "providers": list_payment_providers()}


def get_active_payment_numbers() -> Dict[str, str]:
    """Return active default payment numbers per provider for Telegram commands."""
    rows = list_payment_providers()
    s = get_settings()
    result = {
        "bkash": s.bkash,
        "nagad": s.nagad,
        "rocket": s.rocket,
        "upay": s.upay,
        "binance": s.binance_id,
        "bank": s.bank_details,
    }
    for prov in list(result.keys()):
        matches = [r for r in rows if r["provider"] == prov]
        if matches:
            enabled = [r for r in matches if r["is_enabled"]]
            if not enabled:
                result[prov] = "Disabled"
            else:
                chosen = next((r for r in enabled if r["is_default"]), enabled[0])
                result[prov] = chosen["account_value"]
    return result
