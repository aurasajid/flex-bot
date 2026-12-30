"""
CID Command - Get Free Fire player profile / UID name lookup.
Auto-triggers on 7-12 digit numbers when enabled.
"""

from __future__ import annotations

import logging

from telethon import events

from services.app_config import get_app_config
from services.templates import render_transaction_message
from .helpers import fetch_player_data, format_player_profile

logger = logging.getLogger("UCBot.cid")


async def _handle_uid_lookup(event, uid: str, initial_text: str) -> None:
    processing_msg = await event.respond(initial_text)
    requester_id = str(getattr(event, "sender_id", "") or "")
    data = await fetch_player_data(uid, requester_id=requester_id)

    if data is None:
        err_msg = render_transaction_message("player_profile_error", {"player_uid": uid})
        await processing_msg.edit(err_msg)
        return

    if data.get("success") is False or (
        "basicinfo" not in data
        and "standardized_profile" not in data
        and not data.get("nickname")
        and not data.get("name")
    ):
        err = data.get("error", "Player not found")
        if data.get("rate_limited"):
            await processing_msg.edit(f"```\n{err}\n```")
        elif data.get("invalid_uid"):
            msg = render_transaction_message("player_profile_not_found", {"player_uid": uid})
            await processing_msg.edit(msg)
        else:
            logger.warning("UID lookup failed for %s: %s", uid, err)
            msg = render_transaction_message("player_profile_error", {"player_uid": uid})
            await processing_msg.edit(msg)
        return

    formatted_profile = format_player_profile(data)
    await processing_msg.edit(formatted_profile)


def register(client, prefix):
    """Register CID command."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}cid\s+(\d+)$"))
    async def cid_handler(event):
        """Get player profile by UID using prefix command."""
        try:
            uid = event.pattern_match.group(1)
            await _handle_uid_lookup(event, uid, "🔍 Fᴇᴛᴄʜɪɴɢ ᴘʟᴀʏᴇʀ ᴅᴇᴛᴀɪʟs...")
        except Exception as exc:
            logger.error("CID Command Error: %s", exc, exc_info=True)
            msg = render_transaction_message("error_message", {"error_message": "Unable to process profile request."})
            await event.respond(msg)

    @client.on(events.NewMessage(pattern=r"^(\d{7,12})$"))
    async def auto_cid_handler(event):
        """Auto-trigger player lookup for 7-12 digit numbers."""
        try:
            if not bool(get_app_config("auto_cid_enabled", True)):
                return
            uid = event.pattern_match.group(1)
            await _handle_uid_lookup(event, uid, "❏ Fᴇᴛᴄʜɪɴɢ ᴘʟᴀʏᴇʀ ᴅᴇᴛᴀɪʟs...")
        except Exception as exc:
            logger.error("Auto CID Error: %s", exc, exc_info=True)
            msg = render_transaction_message("error_message", {"error_message": "Unable to process profile request."})
            await event.respond(msg)
