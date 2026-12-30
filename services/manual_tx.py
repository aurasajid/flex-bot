"""
Manual MFS Transaction / Add Money Service.

Provides:
- Global normalized TRX ID uniqueness check & duplicate investigation.
- Atomic SQLite transaction crediting customer balance exactly once using Decimal arithmetic.
- Safe compensating reversal instead of deleting financial history.
- Receipt rendering using the configurable `manual_mfs_receipt` template.
- Optional Telegram notification to the customer via the live runtime client.
- Filtering, search, and CSV export.
"""

from __future__ import annotations

import csv
import io
import logging
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

from config.settings import get_settings
from database.sqlite_db import (
    _get_current_timestamp,
    execute_query,
    get_connection,
    record_activity,
)
from services.runtime import runtime
from services.templates import format_bd_time, format_decimal, render_transaction_message

logger = logging.getLogger("UCBot.manual_tx")

VALID_PROVIDERS = {"bKash", "Nagad", "Rocket", "Upay", "Other"}


def normalize_trx_id(trx_id: str) -> str:
    return re.sub(r"\s+", "", str(trx_id or "").strip()).upper()


def _to_dec(val: Any) -> Decimal:
    try:
        return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Amount must be a valid positive number.")


def find_duplicate_trx(trx_id: str) -> Optional[Dict[str, Any]]:
    norm = normalize_trx_id(trx_id)
    if not norm:
        return None
    row = execute_query(
        "SELECT * FROM manual_transactions WHERE normalized_trx_id = ?",
        (norm,),
        fetch_one=True,
    )
    return row


def render_manual_receipt(record: Dict[str, Any]) -> str:
    settings = get_settings()
    prev_b = format_decimal(record.get("previous_balance", 0), 2)
    new_b = format_decimal(record.get("new_balance", 0), 2)
    amt_b = format_decimal(record.get("amount", 0), 2)
    ctx = {
        "customer_name": record.get("customer_name") or "Customer",
        "ordered_by": record.get("customer_name") or "Customer",
        "user_id": str(record.get("user_id") or ""),
        "customer_number": record.get("customer_number") or "",
        "provider": record.get("provider") or "",
        "payment_method": record.get("provider") or "",
        "trx_id": record.get("trx_id") or "",
        "transaction_id": record.get("trx_id") or "",
        "amount": amt_b,
        "previous_balance": prev_b,
        "new_balance": new_b,
        "remaining_balance": new_b,
        "time": format_bd_time(),
        "developer_credit": settings.developer_credit,
    }
    return render_transaction_message("manual_mfs_receipt", ctx)


async def send_telegram_notification(user_id: str, message: str) -> tuple[bool, str]:
    client = runtime.telegram_client
    if client is None or not runtime.bot_connected:
        return False, "Telegram client is not connected"
    try:
        target = int(user_id) if str(user_id).lstrip("-").isdigit() else user_id
        await client.send_message(target, message)
        return True, ""
    except Exception as exc:
        logger.warning("Failed sending Telegram notification to %s: %s", user_id, exc)
        return False, str(exc)[:180]


def create_manual_transaction(
    *,
    customer_number: str,
    provider: str,
    trx_id: str,
    amount: Any,
    note: str = "",
    operator: str = "admin",
    user_id: str = "",
) -> Dict[str, Any]:
    """
    Add a manual MFS transaction to the global pool with NO customer binding.
    Any registered Telegram customer can claim each normalized TRX ID exactly once.
    """
    phone = str(customer_number or "").strip()
    prov = str(provider or "").strip()
    raw_trx = str(trx_id or "").strip()
    norm_trx = normalize_trx_id(raw_trx)
    note_clean = str(note or "").strip()[:300]

    if not phone:
        return {"ok": False, "error": "Customer number is required."}
    if prov not in VALID_PROVIDERS:
        prov = "Other"
    if not norm_trx or len(norm_trx) < 3:
        return {"ok": False, "error": "A valid Transaction ID (TRX ID) is required."}

    try:
        amt_dec = _to_dec(amount)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    if amt_dec <= Decimal("0.00"):
        return {"ok": False, "error": "Amount must be greater than 0."}

    ts = _get_current_timestamp()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("BEGIN IMMEDIATE")
        cursor.execute(
            "SELECT * FROM manual_transactions WHERE normalized_trx_id = ?",
            (norm_trx,),
        )
        dup_row = cursor.fetchone()
        if dup_row:
            conn.rollback()
            existing = dict(dup_row)
            status_txt = existing.get("status", "available")
            used_by = existing.get("user_id") or "unclaimed"
            return {
                "ok": False,
                "duplicate": True,
                "error": f"Duplicate TRX ID '{raw_trx}' (status: {status_txt}, user: {used_by}).",
                "existing": existing,
            }

        cursor.execute(
            """
            INSERT INTO manual_transactions (
                trx_id, normalized_trx_id, user_id, customer_name, customer_number,
                provider, amount, previous_balance, new_balance, note, status,
                operator, created_at
            ) VALUES (?, ?, '', '', ?, ?, ?, 0.0, 0.0, ?, 'available', ?, ?)
            """,
            (raw_trx, norm_trx, phone, prov, float(amt_dec), note_clean, operator, ts),
        )
        tx_id = cursor.lastrowid
        conn.commit()
    except Exception as exc:
        conn.rollback()
        logger.error("Manual transaction pool insert failed: %s", exc, exc_info=True)
        return {"ok": False, "error": f"Database error: {exc}"}
    finally:
        cursor.close()

    record = execute_query("SELECT * FROM manual_transactions WHERE id = ?", (tx_id,), fetch_one=True) or {}
    record_activity(
        operator,
        "manual_tx_added",
        raw_trx,
        f"{prov} {phone} +{amt_dec} BDT (available for any registered customer)",
    )
    return {"ok": True, "transaction": record, "receipt": render_manual_receipt(record)}


def claim_manual_transaction(trx_id: str, user_id: Any, *, operator: str = "telegram_verify") -> Dict[str, Any]:
    """
    Atomically claim an available manual MFS TRX ID for ANY registered customer.
    Each TRX ID can be redeemed strictly once across the entire system.
    """
    norm_trx = normalize_trx_id(trx_id)
    uid = str(user_id or "").strip()
    if not norm_trx:
        return {"ok": False, "not_found": True, "error": "Invalid TRX ID."}
    if not uid:
        return {"ok": False, "error": "Customer Telegram ID is required."}

    ts = _get_current_timestamp()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("BEGIN IMMEDIATE")
        cursor.execute(
            "SELECT * FROM manual_transactions WHERE normalized_trx_id = ?",
            (norm_trx,),
        )
        tx_row = cursor.fetchone()
        if not tx_row:
            conn.rollback()
            return {"ok": False, "not_found": True, "error": "TRX ID not found in manual pool."}

        tx = dict(tx_row)
        status = str(tx.get("status") or "").lower()
        if status == "completed":
            conn.rollback()
            return {
                "ok": False,
                "already_used": True,
                "error": f"Transaction ID '{tx['trx_id']}' has already been used.",
                "existing": tx,
            }
        if status == "reversed":
            conn.rollback()
            return {
                "ok": False,
                "reversed": True,
                "error": f"Transaction ID '{tx['trx_id']}' has been cancelled/reversed.",
                "existing": tx,
            }

        cursor.execute("SELECT user_id, name, username, balance, due_balance FROM users WHERE user_id = ?", (uid,))
        user_row = cursor.fetchone()
        if not user_row:
            conn.rollback()
            return {"ok": False, "error": "User is not registered."}

        user_name = str(user_row["name"] or "Customer")
        username = str(user_row["username"] or "")
        amt_dec = Decimal(str(tx["amount"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        prev_bal = Decimal(str(user_row["balance"] or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        new_bal = (prev_bal + amt_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        due_bal = float(user_row["due_balance"] or 0.0)

        cursor.execute(
            "UPDATE users SET balance = ?, updated_at = ? WHERE user_id = ?",
            (float(new_bal), ts, uid),
        )
        cursor.execute(
            """
            UPDATE manual_transactions
            SET user_id = ?, customer_name = ?, previous_balance = ?, new_balance = ?,
                status = 'completed', claimed_at = ?, telegram_sent = 1
            WHERE id = ? AND status = 'available'
            """,
            (uid, user_name, float(prev_bal), float(new_bal), ts, int(tx["id"])),
        )
        if cursor.rowcount != 1:
            conn.rollback()
            return {
                "ok": False,
                "already_used": True,
                "error": f"Transaction ID '{tx['trx_id']}' has already been claimed.",
            }

        cursor.execute(
            """
            INSERT INTO balance_history (
                user_id, user_name, change_type, amount, previous_balance, new_balance,
                previous_due, new_due, operator, reason, order_id, created_at
            ) VALUES (?, ?, 'manual_mfs_claim', ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uid, user_name, float(amt_dec), float(prev_bal), float(new_bal),
                due_bal, due_bal, operator, f"{tx['provider']} TRX {tx['trx_id']}",
                f"MANUAL-{tx['id']}", ts,
            ),
        )
        cursor.execute(
            """
            INSERT OR IGNORE INTO transactions (
                trxid, amount, gateway, subtype, user_id, username, operator,
                status, from_balance, previous_balance, remaining_balance, created_at, updated_at
            ) VALUES (?, ?, ?, 'manual_add_money', ?, ?, ?, 'success', ?, ?, ?, ?, ?)
            """,
            (
                norm_trx, float(amt_dec), tx["provider"], uid, username, operator,
                float(amt_dec), float(prev_bal), float(new_bal), ts, ts,
            ),
        )
        conn.commit()
    except Exception as exc:
        conn.rollback()
        logger.error("Manual transaction claim failed: %s", exc, exc_info=True)
        return {"ok": False, "error": f"Database error: {exc}"}
    finally:
        cursor.close()

    updated = execute_query("SELECT * FROM manual_transactions WHERE id = ?", (int(tx["id"]),), fetch_one=True) or {}
    receipt = render_manual_receipt(updated)
    record_activity(
        operator,
        "manual_tx_claimed",
        uid,
        f"{updated.get('provider')} {updated.get('trx_id')} +{amt_dec} BDT ({prev_bal} -> {new_bal})",
    )
    return {"ok": True, "transaction": updated, "receipt": receipt}


def reverse_manual_transaction(tx_id: int, reason: str, operator: str = "admin") -> Dict[str, Any]:
    """Safely reverse/cancel a manual transaction (debiting balance if already claimed)."""
    reason_clean = str(reason or "").strip()[:300] or "Manual reversal"
    ts = _get_current_timestamp()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("BEGIN IMMEDIATE")
        cursor.execute("SELECT * FROM manual_transactions WHERE id = ?", (int(tx_id),))
        row = cursor.fetchone()
        if not row:
            conn.rollback()
            return {"ok": False, "error": "Transaction not found."}
        tx = dict(row)
        if tx.get("status") == "reversed":
            conn.rollback()
            return {"ok": False, "error": "Transaction has already been reversed."}

        uid = str(tx.get("user_id") or "").strip()
        amt = Decimal(str(tx["amount"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        # If unclaimed ('available'), simply mark reversed without touching any user balance
        if tx.get("status") == "available" or not uid:
            cursor.execute(
                """
                UPDATE manual_transactions
                SET status = 'reversed', reversal_reason = ?, reversed_by = ?, reversed_at = ?
                WHERE id = ?
                """,
                (reason_clean, operator, ts, int(tx_id)),
            )
            conn.commit()
            updated = execute_query("SELECT * FROM manual_transactions WHERE id = ?", (int(tx_id),), fetch_one=True)
            record_activity(operator, "manual_tx_cancelled", tx["trx_id"], reason_clean)
            return {"ok": True, "transaction": updated}

        cursor.execute("SELECT name, balance, due_balance FROM users WHERE user_id = ?", (uid,))
        u_row = cursor.fetchone()
        if not u_row:
            conn.rollback()
            return {"ok": False, "error": "Associated customer no longer exists."}

        prev_bal = Decimal(str(u_row["balance"] or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        new_bal = (prev_bal - amt).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        due_bal = float(u_row["due_balance"] or 0.0)

        cursor.execute("UPDATE users SET balance = ?, updated_at = ? WHERE user_id = ?", (float(new_bal), ts, uid))
        cursor.execute(
            """
            UPDATE manual_transactions
            SET status = 'reversed', reversal_reason = ?, reversed_by = ?, reversed_at = ?
            WHERE id = ?
            """,
            (reason_clean, operator, ts, int(tx_id)),
        )
        cursor.execute(
            """
            INSERT INTO balance_history (
                user_id, user_name, change_type, amount, previous_balance, new_balance,
                previous_due, new_due, operator, reason, order_id, created_at
            ) VALUES (?, ?, 'manual_mfs_reversal', ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uid, str(u_row["name"] or ""), float(-amt), float(prev_bal), float(new_bal),
                due_bal, due_bal, operator, f"Reversal of TRX {tx['trx_id']}: {reason_clean}",
                f"REV-MANUAL-{tx_id}", ts,
            ),
        )
        cursor.execute(
            "UPDATE transactions SET status = 'refunded', failure_reason = ?, updated_at = ? WHERE trxid = ?",
            (f"Reversed by {operator}: {reason_clean}", ts, tx["normalized_trx_id"]),
        )
        conn.commit()
    except Exception as exc:
        conn.rollback()
        logger.error("Manual transaction reversal failed: %s", exc, exc_info=True)
        return {"ok": False, "error": f"Reversal failed: {exc}"}
    finally:
        cursor.close()

    updated = execute_query("SELECT * FROM manual_transactions WHERE id = ?", (int(tx_id),), fetch_one=True)
    record_activity(operator, "manual_tx_reversed", uid, f"TRX {tx['trx_id']} -{amt} BDT ({reason_clean})")
    return {"ok": True, "transaction": updated}


def mark_telegram_delivery(tx_id: int, sent: bool, error: str = "") -> None:
    execute_query(
        "UPDATE manual_transactions SET telegram_sent = ?, telegram_error = ? WHERE id = ?",
        (1 if sent else 0, str(error or "")[:180], int(tx_id)),
    )


def list_manual_transactions(
    *,
    q: str = "",
    provider: str = "all",
    operator: str = "",
    status: str = "all",
    date_from: str = "",
    date_to: str = "",
    limit: int = 100,
    offset: int = 0,
) -> Dict[str, Any]:
    clauses: List[str] = []
    params: List[Any] = []

    if q.strip():
        like = f"%{q.strip()}%"
        clauses.append("(trx_id LIKE ? OR normalized_trx_id LIKE ? OR customer_number LIKE ? OR user_id LIKE ? OR customer_name LIKE ?)")
        params.extend([like, like.upper(), like, like, like])
    if provider and provider.lower() != "all":
        clauses.append("provider = ?")
        params.append(provider)
    if operator.strip():
        clauses.append("operator = ?")
        params.append(operator.strip())
    if status and status.lower() != "all":
        clauses.append("status = ?")
        params.append(status.lower())
    if date_from.strip():
        clauses.append("date(created_at) >= date(?)")
        params.append(date_from.strip())
    if date_to.strip():
        clauses.append("date(created_at) <= date(?)")
        params.append(date_to.strip())

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    total_row = execute_query(f"SELECT COUNT(*) AS c FROM manual_transactions {where_sql}", tuple(params), fetch_one=True)
    total = int(total_row["c"]) if total_row else 0

    rows = execute_query(
        f"SELECT * FROM manual_transactions {where_sql} ORDER BY id DESC LIMIT ? OFFSET ?",
        tuple([*params, max(1, min(limit, 500)), max(0, offset)]),
        fetch_all=True,
    )
    return {"items": rows, "total": total, "limit": limit, "offset": offset}


def export_manual_transactions_csv(**filters: Any) -> str:
    data = list_manual_transactions(limit=5000, offset=0, **filters)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([
        "ID", "TRX ID", "User ID", "Customer Name", "Customer Number", "Provider",
        "Amount (BDT)", "Previous Balance", "New Balance", "Status", "Operator",
        "Note", "Telegram Sent", "Created At", "Reversed By", "Reversed At", "Reversal Reason",
    ])
    for r in data["items"]:
        w.writerow([
            r.get("id"), r.get("trx_id"), r.get("user_id"), r.get("customer_name"),
            r.get("customer_number"), r.get("provider"), r.get("amount"),
            r.get("previous_balance"), r.get("new_balance"), r.get("status"),
            r.get("operator"), r.get("note"), "Yes" if r.get("telegram_sent") else "No",
            r.get("created_at"), r.get("reversed_by"), r.get("reversed_at"), r.get("reversal_reason"),
        ])
    return buf.getvalue()
