"""
Combined Purchase Command Module
- Auto Top-up ({prefix}tp / {prefix}tpbaki) - Purchase and deliver game top-ups automatically
- UC Purchase ({prefix}uc / {prefix}ucbaki) - Buy UC codes directly
Uses Decimal arithmetic, atomic code reservation, auditable balance/transaction history,
and customizable Transaction Message Templates.
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
import time
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

import aiohttp
from telethon import events

from config.settings import get_settings
from database.sqlite_db import (
    add_transaction_sync,
    finalize_reserved_codes,
    get_code_count,
    get_effective_price,
    get_product,
    get_setting,
    get_user,
    release_reserved_codes,
    reserve_and_deliver_codes,
    update_transaction_sync,
)
from services.bot_operations import adjust_user_balance, adjust_user_due
from services.templates import format_bd_time, format_unicode_money, render_transaction_message
from services.uid_checker import fetch_player_name

logger = logging.getLogger("UCBot.uc")


def get_admin_ids() -> List[int]:
    return list(get_settings().admin_ids)


LITE_CODE = os.getenv("LITE_CODE", "sgshell")
EVO_3DAY_CODE = os.getenv("EVO_3DAY_CODE", "shell")
EVO_7DAY_CODE = os.getenv("EVO_7DAY_CODE", "shell")
EVO_30DAY_CODE = os.getenv("EVO_30DAY_CODE", "sgshell")
LVL6_CODE = os.getenv("LVL6_CODE", "shell")
LVL10_CODE = os.getenv("LVL10_CODE", "shell")
LVL15_CODE = os.getenv("LVL15_CODE", "shell")
LVL20_CODE = os.getenv("LVL20_CODE", "shell")
LVL25_CODE = os.getenv("LVL25_CODE", "shell")
LVL30_CODE = os.getenv("LVL30_CODE", "shell")

user_locks: Dict[int, asyncio.Lock] = {}
product_locks: Dict[str, asyncio.Lock] = {}


def get_user_lock(user_id: int) -> asyncio.Lock:
    if user_id not in user_locks:
        user_locks[user_id] = asyncio.Lock()
    return user_locks[user_id]


def get_product_lock(product_name: str) -> asyncio.Lock:
    if product_name not in product_locks:
        product_locks[product_name] = asyncio.Lock()
    return product_locks[product_name]


async def cleanup_user_lock(user_id: int, delay: int = 60) -> None:
    await asyncio.sleep(delay)
    lock = user_locks.get(user_id)
    if lock and not lock.locked():
        user_locks.pop(user_id, None)


def generate_order_id() -> str:
    return f"{int(time.time() * 1000)}{random.randint(1000, 9999)}"


def format_time_taken(seconds: float) -> str:
    if seconds < 1:
        return f"{seconds * 1000:.0f}ms"
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes = int(seconds // 60)
    secs = seconds % 60
    return f"{minutes}m {secs:.1f}s"


TP_PRODUCT_MAPPING = {
    "lite": {"db_name": "Weeklylite", "api_code": "LITE", "code_type": LITE_CODE, "display_name": "Weekly Lite", "duration": "7 Days"},
    "evo3": {"db_name": "Evo3day", "api_code": "3D", "code_type": EVO_3DAY_CODE, "display_name": "EVO 3 Day", "duration": "3 Days"},
    "evo7": {"db_name": "Evo7day", "api_code": "7D", "code_type": EVO_7DAY_CODE, "display_name": "EVO 7 Day", "duration": "7 Days"},
    "evo30": {"db_name": "Evo30day", "api_code": "30D", "code_type": EVO_30DAY_CODE, "display_name": "EVO 30 Day", "duration": "30 Days"},
    "lvl6": {"db_name": "Levelup6", "api_code": "108588", "code_type": LVL6_CODE, "display_name": "Level Up 6", "duration": "Permanent"},
    "lvl10": {"db_name": "Levelup10", "api_code": "108589", "code_type": LVL10_CODE, "display_name": "Level Up 10", "duration": "Permanent"},
    "lvl15": {"db_name": "Levelup15", "api_code": "108590", "code_type": LVL15_CODE, "display_name": "Level Up 15", "duration": "Permanent"},
    "lvl20": {"db_name": "Levelup20", "api_code": "108591", "code_type": LVL20_CODE, "display_name": "Level Up 20", "duration": "Permanent"},
    "lvl25": {"db_name": "Levelup25", "api_code": "108592", "code_type": LVL25_CODE, "display_name": "Level Up 25", "duration": "Permanent"},
    "lvl30": {"db_name": "Levelup30", "api_code": "108593", "code_type": LVL30_CODE, "display_name": "Level Up 30", "duration": "Permanent"},
    "25": {"db_name": "25Diamond", "api_code": "20UC", "code_type": "voucher", "display_name": "25 Diamond", "duration": "Instant"},
    "50": {"db_name": "50Diamond", "api_code": "36UC", "code_type": "voucher", "display_name": "50 Diamond", "duration": "Instant"},
    "115": {"db_name": "115Diamond", "api_code": "80UC", "code_type": "voucher", "display_name": "115 Diamond", "duration": "Instant"},
    "240": {"db_name": "240Diamond", "api_code": "160UC", "code_type": "voucher", "display_name": "240 Diamond", "duration": "Instant"},
    "610": {"db_name": "610Diamond", "api_code": "405UC", "code_type": "voucher", "display_name": "610 Diamond", "duration": "Instant"},
    "1240": {"db_name": "1240Diamond", "api_code": "810UC", "code_type": "voucher", "display_name": "1240 Diamond", "duration": "Instant"},
    "2530": {"db_name": "2530Diamond", "api_code": "1625UC", "code_type": "voucher", "display_name": "2530 Diamond", "duration": "Instant"},
    "weekly": {"db_name": "WeeklyDiamond", "api_code": "161UC", "code_type": "voucher", "display_name": "Weekly Diamond", "duration": "7 Days"},
    "monthly": {"db_name": "MonthlyDiamond", "api_code": "800UC", "code_type": "voucher", "display_name": "Monthly Diamond", "duration": "30 Days"},
}

UC_PRODUCT_MAPPING = {
    "20": "20UC", "36": "36UC", "80": "80UC", "160": "160UC", "161": "161UC",
    "405": "405UC", "800": "800UC", "810": "810UC", "1625": "1625UC", "2000": "2000UC",
}


async def call_topup_api_sync(
    order_id: str,
    player_id: str,
    product_info: dict,
    voucher_code: Optional[str] = None,
) -> Tuple[bool, dict, str]:
    """Call external top-up API without exposing credentials or voucher codes in logs."""
    settings = get_settings()
    topup_url = settings.topup_url
    if not topup_url:
        return False, {"error": "Top-up service is not configured", "should_refund": True}, "Unknown"

    api_url = f"{topup_url.rstrip('/')}/topup-sync"
    if product_info["code_type"] == "voucher":
        payload = {"orderid": order_id, "playerid": player_id, "code": voucher_code}
        logger.info("Voucher top-up request order=%s uid=%s", order_id, player_id)
    else:
        if product_info["code_type"] == "sgshell":
            username = os.getenv("SG_USERNAME", "")
            password = os.getenv("SG_PASSWORD", "")
            autocode = os.getenv("SG_AUTOCODE", "")
            code = "sgshell"
        else:
            username = os.getenv("INDO_USERNAME", "")
            password = os.getenv("INDO_PASSWORD", "")
            autocode = os.getenv("INDO_AUTOCODE", "")
            code = "shell"

        payload = {
            "orderid": order_id,
            "playerid": player_id,
            "code": code,
            "url": settings.topup_receiver_url,
            "pacakge": product_info["api_code"],
            "username": username,
            "password": password,
            "autocode": autocode,
        }
        logger.info("Shell top-up request order=%s uid=%s pkg=%s", order_id, player_id, product_info["api_code"])

    headers = {"Authorization": settings.topup_api_key, "Content-Type": "application/json"}

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(api_url, json=payload, headers=headers, timeout=30) as response:
                if response.status == 200:
                    response_data = await response.json()
                    if product_info["code_type"] == "voucher":
                        batch = response_data.get("batch", [])
                        if batch and len(batch) > 0:
                            first_item = batch[0]
                            is_success = first_item.get("ok", False)
                            detail = first_item.get("detail", "")
                            username_from_response = response_data.get("username", "Unknown")
                            if is_success:
                                return True, response_data, username_from_response
                            should_refund = "used uc code" in detail.lower()
                            response_data["should_refund"] = should_refund
                            return False, response_data, "Unknown"
                        return False, {"error": "Invalid top-up response", "should_refund": False}, "Unknown"

                    status = response_data.get("status", "")
                    if status == "success":
                        return True, response_data, response_data.get("nickname", "Unknown")
                    response_data["should_refund"] = True
                    return False, response_data, "Unknown"

                logger.warning("Topup API HTTP %s for order=%s", response.status, order_id)
                is_voucher = product_info["code_type"] == "voucher"
                return False, {"error": "Top-up provider rejected the request", "should_refund": not is_voucher}, "Unknown"
    except asyncio.TimeoutError:
        logger.warning("Topup API timeout for order=%s", order_id)
        is_voucher = product_info["code_type"] == "voucher"
        return False, {"error": "Top-up request timed out", "should_refund": not is_voucher}, "Unknown"
    except Exception as exc:
        logger.error("Topup API exception order=%s: %s", order_id, exc)
        is_voucher = product_info["code_type"] == "voucher"
        return False, {"error": "Unable to complete top-up request", "should_refund": not is_voucher}, "Unknown"


async def handle_balance_deduction(
    user_id: int,
    user: dict,
    total_price: Decimal,
    is_due_purchase: bool,
    is_admin: bool,
    processing_msg,
    order_id: str,
) -> Tuple[bool, Decimal, Decimal]:
    if is_admin:
        return True, Decimal("0"), Decimal("0")

    if is_due_purchase:
        if not bool(user.get("baki_enabled", True)) or str(get_setting("baki_system", "on")).lower() != "on":
            await processing_msg.edit("✗ **Bᴀᴋɪ Pᴜʀᴄʜᴀsᴇ Is Dɪsᴀʙʟᴇᴅ!**")
            return False, Decimal("0"), Decimal("0")

        due_limit = Decimal(str(user.get("due_limit", 0.0)))
        current_due = Decimal(str(user.get("due_balance", 0.0)))
        available = due_limit - current_due

        if due_limit <= 0:
            await processing_msg.edit(
                "✗ **Dᴜᴇ Pᴜʀᴄʜᴀsᴇ Nᴏᴛ Aᴠᴀɪʟᴀʙʟᴇ!**\n\nYᴏᴜ Dᴏɴ'ᴛ Hᴀᴠᴇ A Dᴜᴇ Lɪᴍɪᴛ Sᴇᴛ."
            )
            return False, Decimal("0"), Decimal("0")

        if available < total_price:
            await processing_msg.edit(
                f"✗ **Iɴsᴜғғɪᴄɪᴇɴᴛ Dᴜᴇ Cʀᴇᴅɪᴛ!**\n\n"
                f"▢ Dᴜᴇ Lɪᴍɪᴛ: **{due_limit:.2f}** BDT\n"
                f"▢ Cᴜʀʀᴇɴᴛ Dᴜᴇ: **{current_due:.2f}** BDT\n"
                f"▢ Aᴠᴀɪʟᴀʙʟᴇ: **{available:.2f}** BDT\n"
                f"▢ Rᴇǫᴜɪʀᴇᴅ: **{total_price:.2f}** BDT\n"
                f"▢ Sʜᴏʀᴛ: **{(total_price - available):.2f}** BDT"
            )
            return False, Decimal("0"), Decimal("0")

        res = adjust_user_due(user_id, "add", total_price, operator=f"user:{user_id}", reason=f"Order {order_id}")
        if not res.get("ok"):
            await processing_msg.edit(f"✗ {res.get('error', 'Failed to update due balance')}")
            return False, Decimal("0"), Decimal("0")
        return True, Decimal(str(res["previous_due"])), Decimal(str(res["new_due"]))

    current_bal = Decimal(str(user.get("balance", 0.0)))
    if current_bal < total_price:
        await processing_msg.edit(
            f"✗ **Iɴsᴜғғɪᴄɪᴇɴᴛ Bᴀʟᴀɴᴄᴇ!**\n\n"
            f"▢ Yᴏᴜʀ Bᴀʟᴀɴᴄᴇ: **{current_bal:.2f}** BDT\n"
            f"▢ Rᴇǫᴜɪʀᴇᴅ: **{total_price:.2f}** BDT\n"
            f"▢ Sʜᴏʀᴛ: **{(total_price - current_bal):.2f}** BDT"
        )
        return False, Decimal("0"), Decimal("0")

    res = adjust_user_balance(
        user_id,
        "deduct",
        total_price,
        operator=f"user:{user_id}",
        reason=f"Order {order_id}",
        order_id=order_id,
    )
    if not res.get("ok"):
        await processing_msg.edit(f"✗ {res.get('error', 'Balance deduction failed')}")
        return False, Decimal("0"), Decimal("0")
    return True, Decimal(str(res["previous_balance"])), Decimal(str(res["new_balance"]))


def refund_balance(
    user_id: int,
    amount: Decimal,
    is_due_purchase: bool,
    is_admin: bool,
    order_id: str = "",
) -> bool:
    if is_admin or amount <= 0:
        return True
    if is_due_purchase:
        res = adjust_user_due(user_id, "add", -amount, operator="system:refund", reason=f"Refund {order_id}")
        return bool(res.get("ok"))
    res = adjust_user_balance(
        user_id, "add", amount, operator="system:refund", reason=f"Refund {order_id}", order_id=order_id
    )
    return bool(res.get("ok"))


async def get_voucher_code_atomic(
    product_name: str,
    quantity: int = 1,
    order_id: str = "",
    user_id: int = 0,
    mark_delivered: bool = True,
) -> Tuple[bool, List[str], str]:
    """Reserve/allocate voucher codes atomically under product lock + DB IMMEDIATE transaction."""
    product_lock = get_product_lock(product_name)
    async with product_lock:
        oid = order_id or generate_order_id()
        return reserve_and_deliver_codes(
            product_name, quantity, oid, user_id, mark_delivered=mark_delivered
        )


async def _sender_meta(event, user_doc: Optional[dict]) -> Tuple[str, str]:
    ordered_by = (user_doc or {}).get("name") or "User"
    username = (user_doc or {}).get("username") or ""
    try:
        sender = await event.get_sender()
        if sender:
            fname = getattr(sender, "first_name", "") or ""
            lname = getattr(sender, "last_name", "") or ""
            full = f"{fname} {lname}".strip()
            if full:
                ordered_by = full
            if getattr(sender, "username", None):
                username = sender.username
    except Exception:
        pass
    return ordered_by, username


def register(client, prefix):
    """Register both tp and uc commands."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}tp(baki)?\s+(\S+)\s+(\S+)$"))
    async def topup_handler(event):
        """Auto top-up command: {prefix}tp {uid} {pkg}."""
        ADMIN_IDS = get_admin_ids()
        match = event.pattern_match
        is_due_purchase = match.group(1) is not None
        player_id = match.group(2).strip()
        product_cmd = match.group(3).lower().strip()

        if not player_id.isdigit() or len(player_id) < 5:
            await event.respond(f"✗ Iɴᴠᴀʟɪᴅ Pʟᴀʏᴇʀ ID!\n\n**Usᴀɢᴇ:** `tp <uid> <pkg>` (e.g. `tp 123456789 115`)")
            return

        if product_cmd not in TP_PRODUCT_MAPPING:
            available = ", ".join(sorted(TP_PRODUCT_MAPPING.keys()))
            await event.respond(f"✗ Iɴᴠᴀʟɪᴅ Pʀᴏᴅᴜᴄᴛ!\n\n**Aᴠᴀɪʟᴀʙʟᴇ:** {available}")
            return

        product_info = TP_PRODUCT_MAPPING[product_cmd]
        db_product_name = product_info["db_name"]
        is_voucher_product = product_info["code_type"] == "voucher"
        voucher_code_product_name = product_info["api_code"] if is_voucher_product else None

        user_id = event.sender_id
        chat_id = str(event.chat_id)
        is_admin = user_id in ADMIN_IDS

        if is_admin and is_due_purchase:
            await event.respond("✗ Aᴅᴍɪɴs Cᴀɴɴᴏᴛ Usᴇ Dᴜᴇ Pᴜʀᴄʜᴀsᴇ!")
            return

        processing_msg = await event.respond("▢ 𝑷𝒓𝒐𝒄𝒆𝒔𝒔𝒊𝒏𝒈 𝒀𝒐𝒖𝒓 𝑶𝒓𝒅𝒆𝒓.....")

        user_lock = get_user_lock(user_id)
        if user_lock.locked():
            await processing_msg.edit("▣ Yᴏᴜ Aʟʀᴇᴀᴅʏ Hᴀᴠᴇ Aɴ Oʀᴅᴇʀ Bᴇɪɴɢ Pʀᴏᴄᴇssᴇᴅ!")
            return

        async with user_lock:
            start_time = time.time()
            price = Decimal("0")
            balance_deducted = False
            order_id = generate_order_id()
            player_name = "Unknown"
            selected_voucher_codes: List[str] = []
            old_balance = Decimal("0")
            new_balance = Decimal("0")
            ordered_by = "Admin" if is_admin else "User"
            username = ""

            try:
                asyncio.create_task(cleanup_user_lock(user_id, 60))

                user = get_user(user_id)
                if not is_admin and not user:
                    await processing_msg.edit("✗ Yᴏᴜ Aʀᴇ Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ!")
                    return

                ordered_by, username = await _sender_meta(event, user)

                if not is_admin:
                    user_group_id = user.get("group_id", "")
                    if user_group_id != chat_id:
                        await processing_msg.edit("✗ 𝙿𝚕𝚎𝚊𝚜𝚎 𝚐𝚘 𝚝𝚘 𝚝𝚑𝚎 𝚐𝚛𝚘𝚞𝚙 𝚢𝚘𝚞 𝚊𝚛ᴇ 𝚊𝚞𝚝𝚑𝚘𝚛𝚒𝚣𝚎𝚍 𝚒𝚗!")
                        return

                product = get_product(db_product_name)
                if not product:
                    await processing_msg.edit(f"✗ Pʀᴏᴅᴜᴄᴛ '{db_product_name}' Nᴏᴛ Fᴏᴜɴᴅ!")
                    return

                if is_voucher_product and voucher_code_product_name:
                    stock_count = get_code_count(voucher_code_product_name)
                    if stock_count is None or stock_count <= 0:
                        await processing_msg.edit(
                            f"✗ **Sᴛᴏᴄᴋ Oᴜᴛ!**\n\n▢ Pʀᴏᴅᴜᴄᴛ: **{product_info['display_name']}**\n▢ Sᴛᴏᴄᴋ: **0**"
                        )
                        return

                if not is_admin:
                    eff_price = get_effective_price(user_id, db_product_name)
                    price = Decimal(str(eff_price if eff_price is not None else product.get("price", 0.0)))
                    success, old_balance, new_balance = await handle_balance_deduction(
                        user_id, user, price, is_due_purchase, is_admin, processing_msg, order_id
                    )
                    if not success:
                        return
                    balance_deducted = True

                if is_voucher_product and voucher_code_product_name:
                    code_ok, selected_voucher_codes, error_msg = await get_voucher_code_atomic(
                        voucher_code_product_name, quantity=1, order_id=order_id, user_id=user_id, mark_delivered=False
                    )
                    if not code_ok:
                        refund_balance(user_id, price, is_due_purchase, is_admin, order_id)
                        await processing_msg.edit(
                            f"✗ **Cᴏᴅᴇ Rᴇsᴇʀᴠᴀᴛɪᴏɴ Fᴀɪʟᴇᴅ!**\n\n{error_msg}\n\n✓ Yᴏᴜʀ Bᴀʟᴀɴᴄᴇ Hᴀs Bᴇᴇɴ Rᴇғᴜɴᴅᴇᴅ."
                        )
                        return

                selected_voucher_code = selected_voucher_codes[0] if selected_voucher_codes else None
                add_transaction_sync(
                    trxid=order_id,
                    amount=float(price),
                    gateway="TopUp_Due" if is_due_purchase else ("TopUp_Admin" if is_admin else "TopUp_Balance"),
                    subtype=product_info["display_name"],
                    user_id=user_id,
                    username=username,
                    operator=ordered_by,
                    status="pending",
                    from_balance=float(price if not is_due_purchase and not is_admin else 0),
                    from_due=float(price if is_due_purchase else 0),
                    player_id=player_id,
                    package_name=product_info["display_name"],
                    quantity=1,
                    unit_price=float(price),
                    previous_balance=float(old_balance),
                    remaining_balance=float(new_balance),
                )

                api_success, api_response, player_name = await call_topup_api_sync(
                    order_id, player_id, product_info, selected_voucher_code
                )
                if player_name in ("Unknown", "Unknown Player", "Topup is not done", ""):
                    looked_up = await fetch_player_name(player_id)
                    if looked_up:
                        player_name = looked_up

                time_taken = format_time_taken(time.time() - start_time)

                if api_success:
                    if is_voucher_product:
                        finalize_reserved_codes(order_id, user_id, "delivered")

                    update_transaction_sync(
                        order_id,
                        status="success",
                        player=player_name,
                        charged=float(price),
                        voucher_code=selected_voucher_code or "",
                        duration=time_taken,
                    )

                    response = render_transaction_message(
                        "topup_success",
                        {
                            "ordered_by": ordered_by,
                            "username": username,
                            "user_id": str(user_id),
                            "time": format_bd_time(),
                            "player_name": player_name,
                            "player_uid": player_id,
                            "duration": time_taken,
                            "package_name": product_info["display_name"],
                            "voucher_code": selected_voucher_code or "",
                            "quantity": 1,
                            "unit_price": price,
                            "total_price": price,
                            "previous_balance": old_balance,
                            "remaining_balance": new_balance,
                        },
                    )
                    await processing_msg.delete()
                    await event.respond(response)
                    logger.info("TP SUCCESS order=%s user=%s pkg=%s", order_id, user_id, db_product_name)
                else:
                    should_refund = bool(api_response.get("should_refund", False))
                    if is_voucher_product:
                        if should_refund:
                            release_reserved_codes(order_id)
                        else:
                            finalize_reserved_codes(order_id, user_id, "used")

                    final_bal = old_balance
                    if should_refund and balance_deducted:
                        refund_balance(user_id, price, is_due_purchase, is_admin, order_id)
                        bal_info = f"{format_unicode_money(old_balance)} ʙᴅᴛ (Rᴇꜰᴜɴᴅᴇᴅ)"
                    elif is_admin:
                        bal_info = "ᴀᴅᴍɪɴ ᴏʀᴅᴇʀ (ɴᴏ ᴄʜᴀʀɢᴇ)"
                    else:
                        final_bal = new_balance
                        bal_info = f"{format_unicode_money(new_balance)} ʙᴅᴛ"

                    failure_reason = str(api_response.get("error") or "Top-up could not be completed")
                    if is_voucher_product:
                        batch = api_response.get("batch", [])
                        if batch and isinstance(batch, list) and batch[0].get("detail"):
                            failure_reason = str(batch[0]["detail"])

                    update_transaction_sync(
                        order_id,
                        status="failed",
                        player=player_name,
                        charged=0.0 if should_refund else float(price),
                        remaining_balance=float(final_bal),
                        failure_reason=failure_reason,
                        duration=time_taken,
                    )

                    # Failure message NEVER contains voucher code
                    response = render_transaction_message(
                        "topup_failure",
                        {
                            "ordered_by": ordered_by,
                            "username": username,
                            "user_id": str(user_id),
                            "time": format_bd_time(),
                            "player_name": player_name,
                            "player_uid": player_id,
                            "package_name": product_info["display_name"],
                            "voucher_code": "",
                            "failure_reason": failure_reason,
                            "total_price": price,
                            "previous_balance": old_balance,
                            "remaining_balance": final_bal,
                            "balance_information": bal_info,
                        },
                    )
                    await processing_msg.delete()
                    await event.respond(response)
                    logger.warning("TP FAILED order=%s reason=%s", order_id, failure_reason)

            except Exception as exc:
                if is_voucher_product:
                    release_reserved_codes(order_id)
                if balance_deducted:
                    refund_balance(user_id, price, is_due_purchase, is_admin, order_id)
                update_transaction_sync(order_id, status="failed", failure_reason=str(exc))
                logger.error("TP Exception user=%s: %s", user_id, exc, exc_info=True)
                await processing_msg.edit(f"✗ Eʀʀᴏʀ: {exc}")

    @client.on(events.NewMessage(pattern=rf"^{prefix}uc(baki)?\s+(.+)$"))
    async def uc_handler(event):
        """UC purchase command - supports multiple products."""
        ADMIN_IDS = get_admin_ids()
        match = event.pattern_match
        is_due_purchase = match.group(1) is not None
        args_text = match.group(2).strip()
        args = args_text.split()

        order_items: List[Tuple[str, int]] = []
        i = 0
        while i < len(args):
            product_cmd = args[i].lower()
            if product_cmd not in UC_PRODUCT_MAPPING:
                available = ", ".join(sorted(UC_PRODUCT_MAPPING.keys()))
                await event.respond(f"✗ Iɴᴠᴀʟɪᴅ Pʀᴏᴅᴜᴄᴛ '{product_cmd}'!\n\n**Aᴠᴀɪʟᴀʙʟᴇ:** {available}")
                return
            quantity = 1
            if i + 1 < len(args):
                try:
                    potential_qty = int(args[i + 1])
                    if potential_qty > 0:
                        quantity = potential_qty
                        i += 1
                except ValueError:
                    pass
            order_items.append((product_cmd, quantity))
            i += 1

        if not order_items:
            await event.respond("✗ Nᴏ Vᴀʟɪᴅ Pʀᴏᴅᴜᴄᴛs Sᴘᴇᴄɪғɪᴇᴅ!")
            return

        for product_cmd, qty in order_items:
            if qty > 50:
                await event.respond(f"✗ Mᴀxɪᴍᴜᴍ Qᴜᴀɴᴛɪᴛʏ Pᴇʀ Pʀᴏᴅᴜᴄᴛ Is 50!\n▢ {product_cmd}: {qty}")
                return

        user_id = event.sender_id
        chat_id = str(event.chat_id)
        is_admin = user_id in ADMIN_IDS

        if is_admin and is_due_purchase:
            await event.respond("✗ Aᴅᴍɪɴs Cᴀɴɴᴏᴛ Usᴇ Dᴜᴇ Pᴜʀᴄʜᴀsᴇ!")
            return

        processing_msg = await event.respond("▢ 𝙿𝚛𝚘𝚌𝚎𝚜𝚜𝚒𝚗𝚐 𝚢𝚘𝚞𝚛 𝚄𝙲 𝚘𝚛𝚍𝚎𝚛...")
        user_lock = get_user_lock(user_id)
        if user_lock.locked():
            await processing_msg.edit("▣ Yᴏᴜ Aʟʀᴇᴀᴅʏ Hᴀᴠᴇ Aɴ Oʀᴅᴇʀ Bᴇɪɴɢ Pʀᴏᴄᴇssᴇᴅ!")
            return

        async with user_lock:
            total_price = Decimal("0")
            balance_deducted = False
            old_balance = Decimal("0")
            new_balance = Decimal("0")
            order_id = generate_order_id()
            reserved_codes: Dict[str, List[str]] = {}
            ordered_by = "Admin" if is_admin else "User"
            username = ""

            try:
                asyncio.create_task(cleanup_user_lock(user_id, 60))

                user = get_user(user_id)
                if not is_admin and not user:
                    await processing_msg.edit("✗ Yᴏᴜ Aʀᴇ Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ!")
                    return

                ordered_by, username = await _sender_meta(event, user)

                if not is_admin:
                    user_group_id = user.get("group_id", "")
                    if user_group_id != chat_id:
                        await processing_msg.edit("✗ 𝙿𝚕𝚎𝚊𝚜𝚎 𝚐𝚘 𝚝𝚘 𝚢𝚘𝚞𝚛 𝚊𝚞𝚝𝚑𝚘𝚛𝚒𝚣𝚎𝚍 𝚐𝚛𝚘𝚞𝚙!")
                        return

                order_details = []
                for product_cmd, quantity in order_items:
                    product_name = UC_PRODUCT_MAPPING[product_cmd]
                    product = get_product(product_name)
                    if not product:
                        await processing_msg.edit(f"✗ Pʀᴏᴅᴜᴄᴛ '{product_name}' Nᴏᴛ Fᴏᴜɴᴅ!")
                        return

                    code_count = get_code_count(product_name) or 0
                    if code_count == 0:
                        await processing_msg.edit(f"✗ **Oᴜᴛ Oғ Sᴛᴏᴄᴋ!**\n\n▢ {product_name} Uɴᴀᴠᴀɪʟᴀʙʟᴇ.")
                        return
                    if code_count < quantity:
                        await processing_msg.edit(
                            f"✗ **Iɴsᴜғғɪᴄɪᴇɴᴛ Sᴛᴏᴄᴋ!**\n\n"
                            f"▢ Pʀᴏᴅᴜᴄᴛ: {product_name}\n▢ Rᴇǫᴜᴇsᴛᴇᴅ: **{quantity}**\n▢ Aᴠᴀɪʟᴀʙʟᴇ: **{code_count}**"
                        )
                        return

                    if not is_admin:
                        eff = get_effective_price(user_id, product_name)
                        ppu = Decimal(str(eff if eff is not None else product.get("price", 0.0)))
                        subtotal = ppu * Decimal(quantity)
                        total_price += subtotal
                    else:
                        ppu = Decimal("0")
                        subtotal = Decimal("0")

                    order_details.append((product_name, product_cmd, quantity, ppu, subtotal))

                if not is_admin:
                    success, old_balance, new_balance = await handle_balance_deduction(
                        user_id, user, total_price, is_due_purchase, is_admin, processing_msg, order_id
                    )
                    if not success:
                        return
                    balance_deducted = True

                for product_name, product_cmd, quantity, _, _ in order_details:
                    code_ok, codes_to_deliver, error_msg = await get_voucher_code_atomic(
                        product_name, quantity=quantity, order_id=order_id, user_id=user_id, mark_delivered=False
                    )
                    if not code_ok:
                        release_reserved_codes(order_id)
                        if balance_deducted:
                            refund_balance(user_id, total_price, is_due_purchase, is_admin, order_id)
                        await processing_msg.edit(
                            f"✗ **Oʀᴅᴇʀ Fᴀɪʟᴇᴅ!**\n\nPʀᴏᴅᴜᴄᴛ: {product_name}\n{error_msg}\n\n✓ Yᴏᴜʀ Bᴀʟᴀɴᴄᴇ Hᴀs Bᴇᴇɴ Rᴇғᴜɴᴅᴇᴅ."
                        )
                        return
                    reserved_codes[product_name] = codes_to_deliver

                # Render voucher delivery receipt
                all_codes_flat = [c for cl in reserved_codes.values() for c in cl]
                total_qty = sum(q for _, _, q, _, _ in order_details)
                pkg_label = ", ".join(f"{cmd}UC x{q}" for _, cmd, q, _, _ in order_details)
                unit_display = order_details[0][3] if len(order_details) == 1 else total_price

                response = render_transaction_message(
                    "voucher_delivery",
                    {
                        "ordered_by": ordered_by,
                        "username": username,
                        "user_id": str(user_id),
                        "time": format_bd_time(),
                        "package_name": pkg_label,
                        "voucher_code": "\n".join(all_codes_flat),
                        "quantity": total_qty if len(order_details) == 1 else 1,
                        "unit_price": unit_display,
                        "total_price": total_price,
                        "previous_balance": old_balance,
                        "remaining_balance": new_balance,
                    },
                )

                await processing_msg.delete()
                await event.respond(response)

                # Mark codes as delivered ONLY after Telegram delivery succeeded
                finalize_reserved_codes(order_id, user_id, "delivered")

                add_transaction_sync(
                    trxid=order_id,
                    amount=float(total_price),
                    gateway="UC_Due" if is_due_purchase else ("UC_Admin" if is_admin else "UC_Balance"),
                    subtype=pkg_label,
                    user_id=user_id,
                    username=username,
                    operator=ordered_by,
                    status="delivered",
                    from_balance=float(total_price if not is_due_purchase and not is_admin else 0),
                    from_due=float(total_price if is_due_purchase else 0),
                    package_name=pkg_label,
                    quantity=total_qty,
                    unit_price=float(unit_display),
                    previous_balance=float(old_balance),
                    remaining_balance=float(new_balance),
                )
                logger.info("UC SUCCESS order=%s user=%s items=%s total=%.2f", order_id, user_id, total_qty, float(total_price))

            except Exception as exc:
                release_reserved_codes(order_id)
                if balance_deducted:
                    refund_balance(user_id, total_price, is_due_purchase, is_admin, order_id)
                logger.error("UC Exception user=%s: %s", user_id, exc, exc_info=True)
                await processing_msg.edit(f"✗ Eʀʀᴏʀ: {exc}")
