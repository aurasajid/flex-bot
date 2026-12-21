"""
CID Command - Get Free Fire player profile / UID name lookup.
Auto-triggers on 7-12 digit numbers when enabled.
"""

from __future__ import annotations

import logging

from telethon import events

from database.sqlite_db import get_setting
from .helpers import fetch_player_data, format_player_profile

logger = logging.getLogger("UCBot.cid")


async def _handle_uid_lookup(event, uid: str, initial_text: str) -> None:
    processing_msg = await event.respond(initial_text)
    data = await fetch_player_data(uid)

    if data is None:
        await processing_msg.edit("```\n✗ Eʀʀᴏʀ: Uɴᴀʙʟᴇ ᴛᴏ ғᴇᴛᴄʜ ᴅᴀᴛᴀ ғʀᴏᴍ UID API.\n```")
        return

    if data.get("success") is False or (
        "basicinfo" not in data and not data.get("nickname") and not data.get("name")
    ):
        err = data.get("error", "Player not found")
        if data.get("invalid_uid"):
            await processing_msg.edit(f"```\n✗ Eʀʀᴏʀ: Pʟᴀʏᴇʀ ɴᴏᴛ ғᴏᴜɴᴅ. UID: {uid}\n```")
        else:
            await processing_msg.edit(f"```\n✗ Eʀʀᴏʀ: Uɴᴀʙʟᴇ ᴛᴏ ғᴇᴛᴄʜ UID {uid} ({err})\n```")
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
            await event.respond(f"```\n✗ Eʀʀᴏʀ: {exc}\n```")

    @client.on(events.NewMessage(pattern=r"^(\d{7,12})$"))
    async def auto_cid_handler(event):
        """Auto-trigger player lookup for 7-12 digit numbers."""
        try:
            if not bool(get_setting("auto_cid_enabled", True)):
                return
            uid = event.pattern_match.group(1)
            await _handle_uid_lookup(event, uid, "❏ Fᴇᴛᴄʜɪɴɢ ᴘʟᴀʏᴇʀ ᴅᴇᴛᴀɪʟs...")
        except Exception as exc:
            logger.error("Auto CID Error: %s", exc, exc_info=True)
            await event.respond(f"```\n✗ Eʀʀᴏʀ: {exc}\n```")
