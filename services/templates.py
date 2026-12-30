"""
Transaction Message Template Engine & Unicode Decimal Formatter.

- Uses Decimal arithmetic strictly for all price/balance formatting.
- Converts ASCII digits into mathematical monospace Unicode digits (𝟶-𝟿).
- Formats timestamps in Asia/Dhaka (Bangladesh) timezone.
- Stores, validates, previews, and renders all 8 transaction message templates.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from config.settings import get_settings
from database.sqlite_db import _get_current_timestamp, execute_query

logger = logging.getLogger("UCBot.templates")

BD_TZ = ZoneInfo("Asia/Dhaka")

_UNICODE_DIGITS = str.maketrans("0123456789", "𝟶𝟷𝟸𝟹𝟺𝟻𝟼𝟽𝟾𝟿")

ALL_PLACEHOLDERS = {
    "ordered_by",
    "username",
    "user_id",
    "time",
    "player_name",
    "player_uid",
    "duration",
    "package_name",
    "voucher_code",
    "quantity",
    "unit_price",
    "total_price",
    "previous_balance",
    "remaining_balance",
    "balance_information",
    "failure_reason",
    "invoice_id",
    "transaction_id",
    "payment_method",
    "payment_instructions",
    "amount",
    "operator",
    "reason",
    "developer_credit",
    "bot_name",
    "customer_name",
    "customer_number",
    "provider",
    "trx_id",
    "new_balance",
    "rate_list",
    "stock_summary",
    "due_balance",
    "due_limit",
    "group_id",
    "help_text",
    "error_message",
    "maintenance_message",
    # Standardized Free Fire Player Profile placeholders
    "player_level",
    "player_exp",
    "level_progress",
    "player_region",
    "player_likes",
    "account_type",
    "release_version",
    "created_at",
    "last_login_at",
    "title_name",
    "elite_pass",
    "badge_count",
    "season_id",
    "prime_level",
    "player_guild",
    "guild_id",
    "guild_level",
    "guild_members",
    "br_rank",
    "br_rank_points",
    "br_max_rank",
    "cs_rank",
    "cs_rank_points",
    "cs_max_rank",
    "cs_peak_points",
    "pet_name",
    "pet_id",
    "pet_level",
    "pet_exp",
    "pet_skill",
    "avatar_name",
    "equipped_skills",
    "diamond_cost",
    "credit_score",
    "gender",
    "language",
    "signature",
    "profile_provider",
}

VALID_AUDIENCES = {
    "admin_only",
    "customers_only",
    "everyone",
    "private",
    "group",
}

DEFAULT_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "topup_success": {
        "title": "Top-up Success",
        "decimal_precision": 2,
        "content": (
            "💎 Dɪᴀᴍᴏɴᴅ Tᴏᴘ-Uᴘ Dᴏɴᴇ ! !\n"
            "--------------------------------\n"
            "• ᴏʀᴅᴇʀᴇᴅ ʙʏ : {ordered_by}\n"
            "• ᴜsᴇʀɴᴀᴍᴇ   : {username}\n"
            "• ᴜsᴇʀ ɪᴅ    : {user_id}\n"
            "• Tɪᴍᴇ       : {time}\n"
            "--------------------------------\n"
            "• ғғ ɴᴀᴍᴇ    : {player_name}\n"
            "• ᴜɪᴅ        : {player_uid}\n"
            "• ᴛᴏᴏᴋ       : {duration}\n"
            "--------------------------------\n"
            "Pᴀᴄᴋᴀɢᴇ : {package_name}\n"
            "--------------------------------\n"
            "Unipin Voucher: {voucher_code}\n"
            "--------------------------------\n"
            "• Pʀɪᴄᴇ    :  {quantity}x{unit_price} ʙᴅᴛ\n"
            "• Bᴀʟᴀɴᴄᴇ  : {previous_balance} - {total_price} = {remaining_balance} ʙᴅᴛ"
        ),
    },
    "topup_failure": {
        "title": "Top-up Failure",
        "decimal_precision": 2,
        "content": (
            "❌ Dɪᴀᴍᴏɴᴅ Tᴏᴘ-Uᴘ Fᴀɪʟᴇᴅ !!\n"
            "--------------------------------\n"
            "• ᴏʀᴅᴇʀᴇᴅ ʙʏ : {ordered_by}\n"
            "• ᴜsᴇʀɴᴀᴍᴇ   : {username}\n"
            "• ᴜsᴇʀ ɪᴅ    : {user_id}\n"
            "• Tɪᴍᴇ       : {time}\n"
            "--------------------------------\n"
            "• ғғ ɴᴀᴍᴇ    : {player_name}\n"
            "• ᴜɪᴅ        : {player_uid}\n"
            "--------------------------------\n"
            "Pᴀᴄᴋᴀɢᴇ : {package_name}\n"
            "--------------------------------\n"
            "• Sᴛᴀᴛᴜs     : Fᴀɪʟᴇᴅ\n"
            "• Rᴇᴀsᴏɴ    : {failure_reason}\n"
            "--------------------------------\n"
            "• Pʀɪᴄᴇ     : {total_price} ʙᴅᴛ\n"
            "• Bᴀʟᴀɴᴄᴇ   : {balance_information}"
        ),
    },
    "voucher_delivery": {
        "title": "Unipin Voucher Delivery",
        "decimal_precision": 2,
        "content": (
            "Uɴɪᴘɪɴ Vᴏᴜᴄʜᴇʀ Dᴇʟɪᴠᴇʀᴇᴅ !!\n"
            "--------------------------------\n"
            "• ᴏʀᴅᴇʀᴇᴅ ʙʏ : {ordered_by}\n"
            "• ᴜsᴇʀɴᴀᴍᴇ   : {username}\n"
            "• ᴜsᴇʀ ɪᴅ    : {user_id}\n"
            "• Tɪᴍᴇ       : {time}\n"
            "--------------------------------\n"
            "`{voucher_code}`\n"
            "--------------------------------\n"
            "• Pʀɪᴄᴇ    :  {quantity}x{unit_price} ʙᴅᴛ\n"
            "• Bᴀʟᴀɴᴄᴇ  : {previous_balance} - {total_price} = {remaining_balance} ʙᴅᴛ"
        ),
    },
    "payment_success": {
        "title": "Payment Success",
        "decimal_precision": 2,
        "content": (
            "✅ Pᴀʏᴍᴇɴᴛ Vᴇʀɪғɪᴇᴅ !!\n"
            "--------------------------------\n"
            "• ᴏʀᴅᴇʀᴇᴅ ʙʏ : {ordered_by}\n"
            "• ᴜsᴇʀɴᴀᴍᴇ   : {username}\n"
            "• ᴜsᴇʀ ɪᴅ    : {user_id}\n"
            "• Tɪᴍᴇ       : {time}\n"
            "--------------------------------\n"
            "• Mᴇᴛʜᴏᴅ     : {payment_method}\n"
            "• Iɴᴠᴏɪᴄᴇ ID : `{invoice_id}`\n"
            "• TʀxID      : `{transaction_id}`\n"
            "--------------------------------\n"
            "• Pᴀɪᴅ       : {amount} ʙᴅᴛ\n"
            "• Bᴀʟᴀɴᴄᴇ    : {previous_balance} + {amount} = {remaining_balance} ʙᴅᴛ\n"
            "• Pᴏᴡᴇʀᴇᴅ ʙʏ : {developer_credit}"
        ),
    },
    "payment_failure": {
        "title": "Payment Failure",
        "decimal_precision": 2,
        "content": (
            "❌ Pᴀʏᴍᴇɴᴛ Vᴇʀɪғɪᴄᴀᴛɪᴏɴ Fᴀɪʟᴇᴅ !!\n"
            "--------------------------------\n"
            "• ᴜsᴇʀɴᴀᴍᴇ   : {username}\n"
            "• ᴜsᴇʀ ɪᴅ    : {user_id}\n"
            "• Tɪᴍᴇ       : {time}\n"
            "--------------------------------\n"
            "• Iɴᴠᴏɪᴄᴇ ID : `{invoice_id}`\n"
            "• TʀxID      : `{transaction_id}`\n"
            "• Rᴇᴀsᴏɴ     : {failure_reason}\n"
            "--------------------------------\n"
            "• Pᴏᴡᴇʀᴇᴅ ʙʏ : {developer_credit}"
        ),
    },
    "balance_addition": {
        "title": "Balance Addition",
        "decimal_precision": 2,
        "content": (
            "✔ Bᴀʟᴀɴᴄᴇ Aᴅᴅᴇᴅ !!\n"
            "--------------------------------\n"
            "• ᴜsᴇʀ       : {ordered_by}\n"
            "• ᴜsᴇʀ ɪᴅ    : {user_id}\n"
            "• ᴏᴘᴇʀᴀᴛᴏʀ   : {operator}\n"
            "• Tɪᴍᴇ       : {time}\n"
            "--------------------------------\n"
            "• Aᴍᴏᴜɴᴛ     : +{amount} ʙᴅᴛ\n"
            "• Bᴀʟᴀɴᴄᴇ    : {previous_balance} + {amount} = {remaining_balance} ʙᴅᴛ\n"
            "• Nᴏᴛᴇ       : {reason}"
        ),
    },
    "balance_deduction": {
        "title": "Balance Deduction",
        "decimal_precision": 2,
        "content": (
            "⚠ Bᴀʟᴀɴᴄᴇ Dᴇᴅᴜᴄᴛᴇᴅ\n"
            "--------------------------------\n"
            "• ᴜsᴇʀ       : {ordered_by}\n"
            "• ᴜsᴇʀ ɪᴅ    : {user_id}\n"
            "• ᴏᴘᴇʀᴀᴛᴏʀ   : {operator}\n"
            "• Tɪᴍᴇ       : {time}\n"
            "--------------------------------\n"
            "• Aᴍᴏᴜɴᴛ     : -{amount} ʙᴅᴛ\n"
            "• Bᴀʟᴀɴᴄᴇ    : {previous_balance} - {amount} = {remaining_balance} ʙᴅᴛ\n"
            "• Nᴏᴛᴇ       : {reason}"
        ),
    },
    "due_cleared": {
        "title": "Due / Baki Cleared",
        "decimal_precision": 2,
        "audience": "everyone",
        "category": "transaction",
        "content": (
            "✓ Dᴜᴇ Cʟᴇᴀʀᴇᴅ !!\n"
            "--------------------------------\n"
            "• ᴜsᴇʀ       : {ordered_by}\n"
            "• ᴜsᴇʀ ɪᴅ    : {user_id}\n"
            "• ᴏᴘᴇʀᴀᴛᴏʀ   : {operator}\n"
            "• Tɪᴍᴇ       : {time}\n"
            "--------------------------------\n"
            "• Cʟᴇᴀʀᴇᴅ    : {amount} ʙᴅᴛ\n"
            "• Bᴀʟᴀɴᴄᴇ    : {balance_information}"
        ),
    },
    "manual_mfs_receipt": {
        "title": "Manual MFS Receipt",
        "decimal_precision": 2,
        "audience": "everyone",
        "category": "payment",
        "content": (
            "ᴀᴅᴅ ᴍᴏɴᴇʏ sᴜᴄᴄᴇssғᴜʟ !!\n"
            "--------------------------------\n"
            "• Usᴇʀ      : {customer_name}\n"
            "• Usᴇʀ Iᴅ  : {user_id}\n"
            "--------------------------------\n"
            "• ᴘʀᴏᴠɪᴅᴇʀ         : {provider}\n"
            "• ᴛʀx ɪᴅ              : {trx_id}\n"
            "• Aᴍᴏᴜɴᴛ           : **{amount} TK**\n"
            "--------------------------------\n"
            "• Pʀᴇᴠɪᴏᴜs Bᴀʟᴀɴᴄᴇ : {previous_balance} Tk\n"
            "• Nᴇᴡ Bᴀʟᴀɴᴄᴇ          : **{new_balance} Tk**\n"
            "--------------------------------\n"
            "Powered BY: {developer_credit}"
        ),
    },
    "player_profile": {
        "title": "Free Fire Player Profile",
        "decimal_precision": 0,
        "audience": "everyone",
        "category": "profile",
        "content": (
            "```\n"
            "Free Fire Player Profile\n"
            "────────────────────────────────\n"
            "• Name          : {player_name}\n"
            "• UID           : {player_uid}\n"
            "• Level         : {player_level}\n"
            "• EXP           : {player_exp}\n"
            "• Progress      : {level_progress}\n"
            "• Region        : {player_region}\n"
            "• Likes         : {player_likes}\n"
            "• Account Type  : {account_type}\n"
            "• Title         : {title_name}\n"
            "• Elite Pass    : {elite_pass}\n"
            "• Badges        : {badge_count}\n"
            "• Prime Level   : {prime_level}\n"
            "• Version       : {release_version}\n"
            "• Created       : {created_at}\n"
            "• Last Login    : {last_login_at}\n"
            "────────────────────────────────\n"
            "• BR Rank       : {br_rank}\n"
            "• BR Points     : {br_rank_points}\n"
            "• BR Max Rank   : {br_max_rank}\n"
            "• CS Rank       : {cs_rank}\n"
            "• CS Points     : {cs_rank_points}\n"
            "• CS Max Rank   : {cs_max_rank}\n"
            "• CS Peak       : {cs_peak_points}\n"
            "────────────────────────────────\n"
            "• Guild         : {player_guild}\n"
            "• Guild Level   : {guild_level}\n"
            "• Guild Members : {guild_members}\n"
            "────────────────────────────────\n"
            "• Pet           : {pet_name}\n"
            "• Pet Level     : {pet_level}\n"
            "• Pet Skill     : {pet_skill}\n"
            "• Avatar        : {avatar_name}\n"
            "• Skills        : {equipped_skills}\n"
            "────────────────────────────────\n"
            "• Credit Score  : {credit_score}\n"
            "• Diamond Cost  : {diamond_cost}\n"
            "• Gender        : {gender}\n"
            "• Language      : {language}\n"
            "• Signature     : {signature}\n"
            "────────────────────────────────\n"
            "Powered by {developer_credit}\n"
            "```"
        ),
    },
    "player_profile_not_found": {
        "title": "Player Profile Not Found",
        "decimal_precision": 0,
        "audience": "everyone",
        "category": "profile",
        "content": "```\nPlayer not found for UID: {player_uid}\n```",
    },
    "player_profile_error": {
        "title": "Player Profile API Error",
        "decimal_precision": 0,
        "audience": "everyone",
        "category": "profile",
        "content": "```\nUnable to fetch player data for UID {player_uid}. Please try again.\n```",
    },
    "rate_list": {
        "title": "Rate List Response",
        "decimal_precision": 2,
        "audience": "everyone",
        "category": "catalog",
        "content": "{rate_list}\n\nPowered by {developer_credit}",
    },
    "payment_instructions": {
        "title": "Payment Instructions",
        "decimal_precision": 2,
        "audience": "customers_only",
        "category": "payment",
        "content": "{payment_instructions}\n\nInvoice: `{invoice_id}`\nPowered by {developer_credit}",
    },
    "balance_info": {
        "title": "Balance Information",
        "decimal_precision": 2,
        "audience": "customers_only",
        "category": "account",
        "content": (
            "Balance Summary\n"
            "--------------------------------\n"
            "• User      : {ordered_by}\n"
            "• Balance   : {remaining_balance} BDT\n"
            "• Due       : {due_balance} / {due_limit} BDT\n"
            "• Time      : {time}"
        ),
    },
    "stock_notification": {
        "title": "Stock Notification",
        "decimal_precision": 0,
        "audience": "admin_only",
        "category": "inventory",
        "content": "Stock Update\n--------------------------------\n{stock_summary}",
    },
    "duplicate_voucher_warning": {
        "title": "Duplicate Voucher Warning",
        "decimal_precision": 0,
        "audience": "admin_only",
        "category": "warning",
        "content": "Duplicate voucher detected for {package_name}. Skipped to prevent duplicate stock.",
    },
    "duplicate_trx_warning": {
        "title": "Duplicate TrxID Warning",
        "decimal_precision": 2,
        "audience": "everyone",
        "category": "warning",
        "content": "Transaction ID `{transaction_id}` has already been verified and credited.",
    },
    "insufficient_balance": {
        "title": "Insufficient Balance",
        "decimal_precision": 2,
        "audience": "customers_only",
        "category": "warning",
        "content": "Insufficient balance. Required: {total_price} BDT, Available: {previous_balance} BDT.",
    },
    "baki_limit_warning": {
        "title": "Baki Limit Warning",
        "decimal_precision": 2,
        "audience": "customers_only",
        "category": "warning",
        "content": "Due limit exceeded. Current due: {due_balance} BDT, Limit: {due_limit} BDT.",
    },
    "signup_success": {
        "title": "Signup Success",
        "decimal_precision": 2,
        "audience": "everyone",
        "category": "account",
        "content": "User {ordered_by} (`{user_id}`) registered successfully in group `{group_id}`.",
    },
    "logout_success": {
        "title": "Signout / Logout Message",
        "decimal_precision": 2,
        "audience": "admin_only",
        "category": "account",
        "content": "User {ordered_by} (`{user_id}`) has been removed from the system.",
    },
    "help_message": {
        "title": "Help Message",
        "decimal_precision": 0,
        "audience": "everyone",
        "category": "system",
        "content": "{help_text}",
    },
    "error_message": {
        "title": "Generic Error Message",
        "decimal_precision": 0,
        "audience": "everyone",
        "category": "system",
        "content": "Request failed: {error_message}",
    },
    "maintenance_notification": {
        "title": "Maintenance Notification",
        "decimal_precision": 0,
        "audience": "everyone",
        "category": "system",
        "content": "{maintenance_message}",
    },
}


def to_decimal(value: Any, default: str = "0") -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(default)


def format_decimal(value: Any, precision: int = 2) -> str:
    precision = max(0, min(6, int(precision)))
    q = Decimal(10) ** -precision if precision > 0 else Decimal("1")
    d = to_decimal(value).quantize(q, rounding=ROUND_HALF_UP)
    return f"{d:.{precision}f}"


def to_unicode_digits(text: str) -> str:
    return str(text).translate(_UNICODE_DIGITS)


def format_unicode_money(value: Any, precision: int = 2) -> str:
    return to_unicode_digits(format_decimal(value, precision))


def format_bd_time(dt: Optional[datetime] = None) -> str:
    now_bd = (dt or datetime.now(BD_TZ)).astimezone(BD_TZ)
    return now_bd.strftime("%d %b %Y, %I:%M %p (BD)")


def seed_default_templates() -> None:
    """Ensure all default templates exist in message_templates table."""
    ts = _get_current_timestamp()
    for key, meta in DEFAULT_TEMPLATES.items():
        existing = execute_query(
            "SELECT template_key FROM message_templates WHERE template_key = ?",
            (key,),
            fetch_one=True,
        )
        if not existing:
            execute_query(
                """
                INSERT INTO message_templates (template_key, title, content, enabled, decimal_precision, audience, category, updated_at)
                VALUES (?, ?, ?, 1, ?, ?, ?, ?)
                """,
                (
                    key,
                    meta["title"],
                    meta["content"],
                    meta["decimal_precision"],
                    meta.get("audience", "everyone"),
                    meta.get("category", "transaction"),
                    ts,
                ),
            )


def get_all_templates() -> List[Dict[str, Any]]:
    seed_default_templates()
    rows = execute_query(
        "SELECT * FROM message_templates ORDER BY template_key",
        (),
        fetch_all=True,
    )
    rows.sort(key=lambda r: str(r.get("title") or r["template_key"]).lower())
    for r in rows:
        r["enabled"] = bool(r.get("enabled", 1))
        r["default_content"] = DEFAULT_TEMPLATES.get(r["template_key"], {}).get("content", "")
    return rows


def get_template(template_key: str) -> Dict[str, Any]:
    seed_default_templates()
    row = execute_query(
        "SELECT * FROM message_templates WHERE template_key = ?",
        (template_key,),
        fetch_one=True,
    )
    if not row:
        default = DEFAULT_TEMPLATES.get(template_key, {})
        return {
            "template_key": template_key,
            "title": default.get("title", template_key),
            "content": default.get("content", ""),
            "enabled": True,
            "decimal_precision": default.get("decimal_precision", 2),
        }
    row["enabled"] = bool(row.get("enabled", 1))
    return row


def validate_template(content: str) -> Dict[str, Any]:
    """Validate template placeholders and Telegram length limits."""
    errors: List[str] = []
    warnings: List[str] = []

    if not content or not content.strip():
        errors.append("Template content cannot be empty.")

    if len(content) > 3800:
        warnings.append(f"Template is {len(content)} chars; rendered message must stay <= 4096 chars for Telegram.")

    # Detect unbalanced braces
    stripped = content.replace("{{", "").replace("}}", "")
    open_count = stripped.count("{")
    close_count = stripped.count("}")
    if open_count != close_count:
        errors.append("Unbalanced curly braces '{' and '}' in template.")

    found = re.findall(r"\{([a-zA-Z0-9_]+)\}", content)
    unknown = sorted({p for p in found if p not in ALL_PLACEHOLDERS})
    if unknown:
        warnings.append(f"Unknown placeholder(s): {', '.join(unknown)}")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "placeholders": sorted(set(found)),
    }


def save_template(
    template_key: str,
    content: str,
    enabled: bool = True,
    decimal_precision: int = 2,
    audience: Optional[str] = None,
) -> Dict[str, Any]:
    if template_key not in DEFAULT_TEMPLATES:
        raise ValueError(f"Unknown template key: {template_key}")
    check = validate_template(content)
    if not check["valid"]:
        raise ValueError("; ".join(check["errors"]))
    precision = max(0, min(6, int(decimal_precision)))
    if audience is not None and audience not in VALID_AUDIENCES:
        raise ValueError(f"Invalid audience: {audience}")
    if audience is not None:
        execute_query(
            """
            UPDATE message_templates
            SET content = ?, enabled = ?, decimal_precision = ?, audience = ?, updated_at = ?
            WHERE template_key = ?
            """,
            (content, 1 if enabled else 0, precision, audience, _get_current_timestamp(), template_key),
        )
    else:
        execute_query(
            """
            UPDATE message_templates
            SET content = ?, enabled = ?, decimal_precision = ?, updated_at = ?
            WHERE template_key = ?
            """,
            (content, 1 if enabled else 0, precision, _get_current_timestamp(), template_key),
        )
    return {"ok": True, "validation": check, "template": get_template(template_key)}


def reset_template(template_key: str) -> Dict[str, Any]:
    if template_key not in DEFAULT_TEMPLATES:
        raise ValueError(f"Unknown template key: {template_key}")
    meta = DEFAULT_TEMPLATES[template_key]
    execute_query(
        """
        UPDATE message_templates
        SET content = ?, enabled = 1, decimal_precision = ?, updated_at = ?
        WHERE template_key = ?
        """,
        (meta["content"], meta["decimal_precision"], _get_current_timestamp(), template_key),
    )
    return get_template(template_key)


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def render_transaction_message(
    template_key: str,
    context: Dict[str, Any],
    *,
    content_override: Optional[str] = None,
    precision_override: Optional[int] = None,
) -> str:
    """
    Render a transaction or response template using exact Decimal arithmetic, Unicode digits,
    strict voucher visibility rules, and missing-field omission for player profile templates.
    """
    tpl = get_template(template_key)
    raw_content = content_override if content_override is not None else tpl["content"]
    precision = (
        max(0, min(6, int(precision_override)))
        if precision_override is not None
        else int(tpl.get("decimal_precision", 2))
    )

    # Delegate player_profile rendering to the strict missing-field-omitting renderer
    if template_key == "player_profile":
        from services.player_profile import format_standardized_profile
        credit = str(context.get("developer_credit") or get_settings().developer_credit)
        return format_standardized_profile(
            context,
            template_override=raw_content,
            escape_html=False,
            footer_credit=credit,
        )

    is_failure = template_key in {"topup_failure", "payment_failure"}
    voucher_code = "" if is_failure else str(context.get("voucher_code") or "").strip()

    # Format money fields with Decimal + Unicode digits
    unit_val = context.get("unit_price", 0)
    total_val = context.get("total_price", context.get("amount", 0))
    prev_val = context.get("previous_balance", 0)
    rem_val = context.get("remaining_balance", 0)
    amt_val = context.get("amount", total_val)

    unit_u = format_unicode_money(unit_val, precision)
    total_u = format_unicode_money(total_val, precision)
    prev_u = format_unicode_money(prev_val, precision)
    rem_u = format_unicode_money(rem_val, precision)
    amt_u = format_unicode_money(amt_val, precision)

    balance_info = context.get("balance_information")
    if not balance_info:
        if is_failure:
            balance_info = f"{rem_u} ʙᴅᴛ (Rᴇꜰᴜɴᴅᴇᴅ / Uɴᴄʜᴀʀɢᴇᴅ)"
        else:
            balance_info = f"{prev_u} - {total_u} = {rem_u} ʙᴅᴛ"

    username_raw = str(context.get("username") or "").strip()
    if username_raw and not username_raw.startswith("@"):
        username_fmt = f"@{username_raw}"
    else:
        username_fmt = username_raw or "N/A"

    values = dict(context)
    values.update({
        "ordered_by": str(context.get("ordered_by") or "Operator"),
        "username": username_fmt,
        "user_id": str(context.get("user_id") or ""),
        "time": str(context.get("time") or format_bd_time()),
        "player_name": str(context.get("player_name") or ""),
        "player_uid": str(context.get("player_uid") or ""),
        "duration": str(context.get("duration") or "0.0s"),
        "package_name": str(context.get("package_name") or ""),
        "voucher_code": voucher_code,
        "quantity": str(context.get("quantity") or 1),
        "unit_price": unit_u,
        "total_price": total_u,
        "previous_balance": prev_u,
        "remaining_balance": rem_u,
        "balance_information": str(balance_info),
        "failure_reason": str(context.get("failure_reason") or "Transaction could not be completed"),
        "invoice_id": str(context.get("invoice_id") or ""),
        "transaction_id": str(context.get("transaction_id") or ""),
        "payment_method": str(context.get("payment_method") or ""),
        "amount": amt_u,
        "operator": str(context.get("operator") or context.get("ordered_by") or "System"),
        "reason": str(context.get("reason") or "-"),
        "customer_name": str(context.get("customer_name") or context.get("ordered_by") or "Customer"),
        "customer_number": str(context.get("customer_number") or ""),
        "provider": str(context.get("provider") or context.get("payment_method") or ""),
        "trx_id": str(context.get("trx_id") or context.get("transaction_id") or ""),
        "new_balance": format_decimal(context.get("new_balance", context.get("remaining_balance", 0)), precision),
        "developer_credit": str(context.get("developer_credit") or get_settings().developer_credit),
        "bot_name": str(context.get("bot_name") or get_settings().bot_name),
    })

    # Enforce voucher visibility rules
    lines = raw_content.splitlines()
    filtered_lines: List[str] = []
    skip_next_sep = False
    for line in lines:
        has_voucher_ref = "{voucher_code}" in line or "unipin voucher" in line.lower()
        if (is_failure or not voucher_code) and has_voucher_ref:
            skip_next_sep = True
            continue
        if skip_next_sep and re.fullmatch(r"[-─━=]+", line.strip()):
            skip_next_sep = False
            continue
        skip_next_sep = False
        filtered_lines.append(line)

    cleaned_tpl = "\n".join(filtered_lines)
    rendered = cleaned_tpl.format_map(_SafeDict(values))
    return rendered[:4096]


def sample_context(template_key: str) -> Dict[str, Any]:
    """Sample realistic data for Live Message Preview in the Admin Panel."""
    base = {
        "ordered_by": "SAJID AHMED",
        "username": "@aura_sajid",
        "user_id": "1730209064",
        "time": format_bd_time(),
        "player_name": "KNGᴇꜱᏙᴀᴍᴘɪʀᴇ",
        "player_uid": "2716319203",
        "duration": "2.4s",
        "package_name": "240 Diamond",
        "voucher_code": "UPBD-F-S-04507970 5622-7421-3933-5243",
        "quantity": 1,
        "unit_price": "153.50",
        "total_price": "153.50",
        "previous_balance": "154.80",
        "remaining_balance": "1.30",
        "failure_reason": "Player UID region is not supported",
        "invoice_id": "97f4eb5c-d64b-4e1a",
        "transaction_id": "CLS3IT2ZPT",
        "payment_method": "bKash",
        "amount": "500.00",
        "operator": "Admin",
        "reason": "Manual recharge",
    }
    if template_key == "topup_failure":
        base["voucher_code"] = ""
        base["remaining_balance"] = "154.80"
        base["balance_information"] = f"{format_unicode_money('154.80')} ʙᴅᴛ (Rᴇꜰᴜɴᴅᴇᴅ)"
    elif template_key in {"balance_addition", "payment_success", "manual_mfs_receipt"}:
        base["previous_balance"] = "100.00"
        base["remaining_balance"] = "600.00"
    elif template_key == "balance_deduction":
        base["amount"] = "50.00"
        base["previous_balance"] = "600.00"
        base["remaining_balance"] = "550.00"
    elif template_key == "due_cleared":
        base["amount"] = "200.00"
        base["balance_information"] = "𝟶.𝟶𝟶 ʙᴅᴛ ᴅᴜᴇ ʀᴇᴍᴀɪɴɪɴɢ"
    elif template_key.startswith("player_profile"):
        base.update({
            "player_name": "—͞ARIFあ.",
            "player_uid": "3761036809",
            "player_level": "67",
            "player_exp": "2,279,964",
            "level_progress": "99.43%",
            "player_region": "BD",
            "player_likes": "23,492",
            "account_type": "Garena",
            "release_version": "OB56",
            "created_at": "14 Aug 2021, 04:34 AM",
            "last_login_at": "30 Dec 2026, 10:02 AM",
            "title_name": "5 Years Old",
            "elite_pass": "Yes",
            "badge_count": "128",
            "prime_level": "7",
            "player_guild": "Ꮮᴜxᴜʀʏㅤ",
            "guild_level": "7",
            "guild_members": "52/55",
            "br_rank": "Master I (6639)",
            "br_rank_points": "6,639",
            "br_max_rank": "Master (326)",
            "cs_rank": "Heroic (22 Star)",
            "cs_rank_points": "109",
            "cs_max_rank": "Heroic (321)",
            "cs_peak_points": "1,328",
            "pet_name": "Kitty",
            "pet_level": "4",
            "pet_skill": "Helping Hand",
            "avatar_name": "Wolfrahh",
            "equipped_skills": "Tatsuya (Active), Dasha (Passive), Leon (Passive), J.Biebs (Passive)",
            "credit_score": "100",
            "diamond_cost": "390",
            "gender": "Female",
            "language": "English",
            "signature": "id owner: SAJID",
            "profile_provider": "QuickInfo API",
        })
    base.update({
        "due_balance": "120.00",
        "due_limit": "500.00",
        "group_id": "-1001234567890",
        "rate_list": "25 Diamond: 22 BDT\n115 Diamond: 78 BDT",
        "payment_instructions": "Send Money to bKash: 017XXXXXXXX",
        "stock_summary": "25D: 120 codes\n115D: 45 codes",
        "help_text": "Use .rate, .balance, .cid <uid> for commands.",
        "error_message": "Service temporarily unavailable.",
        "maintenance_message": "Scheduled maintenance in progress.",
    })
    return base
