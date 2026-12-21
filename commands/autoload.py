"""
Auto Load Codes command - Admin can reply to a message with codes to auto-load them
"""

import os
import re
import asyncio

from firestoredb import add_product_codes, product_exists, get_code_count
from commands.text_utils import normalize_text          # ← shared normaliser


def register(client, prefix):
    """Register autoload command"""

    from telethon import events

    # ── Code pattern → product name ──────────────────────────────────────────
    # \s+ already handled by normalize_text collapsing whitespace to a single
    # space, so patterns use a literal space for clarity.
    CODE_PATTERNS = {
        # 20UC
        r'^BDMB-T-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '20UC',
        r'^UPBD-Q-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '20UC',

        # 36UC
        r'^BDMB-U-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '36UC',
        r'^UPBD-R-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '36UC',

        # 80UC
        r'^BDMB-J-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '80UC',
        r'^UPBD-G-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '80UC',

        # 160UC
        r'^BDMB-I-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '160UC',
        r'^UPBD-F-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '160UC',

        # 161UC
        r'^BDMB-Q-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '161UC',
        r'^UPBD-N-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '161UC',

        # 405UC
        r'^BDMB-K-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '405UC',
        r'^UPBD-H-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '405UC',

        # 800UC
        r'^BDMB-S-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '800UC',
        r'^UPBD-P-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '800UC',

        # 810UC
        r'^BDMB-L-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '810UC',
        r'^UPBD-I-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '810UC',

        # 1625UC
        r'^BDMB-M-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '1625UC',
        r'^UPBD-J-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '1625UC',

        # 2000UC
        r'^UPBD-7-S-\d{8} \d{4}-\d{4}-\d{4}-\d{4}$': '2000UC',
    }

    # Pre-compiled "looks like a code but unknown" detector
    _LOOKS_LIKE_CODE = re.compile(r'^[A-Z0-9-]+ \d{4}-\d{4}-\d{4}-\d{4}$')

    def detect_code_type(code: str) -> str | None:
        """
        Return the product name for *code*, or None if unrecognised.

        The caller must pass an already-normalised (single-space) string.
        """
        for pattern, product_name in CODE_PATTERNS.items():
            if re.match(pattern, code):
                return product_name
        return None

    def parse_codes_from_message(raw_text: str):
        """
        Normalise *raw_text* (stripping all Unicode styling & collapsing
        whitespace), then extract and classify every code line.

        Returns:
            product_codes   – dict[product_name, list[str]]
            unrecognised    – list[str]  (valid format but unknown prefix)
        """
        # ── Key change: normalise the entire text first ──────────────────────
        text = normalize_text(raw_text)

        product_codes: dict[str, list[str]] = {}
        unrecognised: list[str] = []

        for line in text.split('\n'):
            line = line.strip()
            if not line:
                continue

            product_name = detect_code_type(line)

            if product_name:
                product_codes.setdefault(product_name, []).append(line)
            elif _LOOKS_LIKE_CODE.match(line):
                unrecognised.append(line)
            # else: noise / header text – silently ignored

        return product_codes, unrecognised

    # ────────────────────────────────────────────────────────────────────────
    # Helper: validate admins (shared boilerplate)
    # ────────────────────────────────────────────────────────────────────────
    async def get_admin_ids(event) -> list[int] | None:
        """
        Return the list of admin IDs, or None if misconfigured (already
        responded with an error message in that case).
        """
        raw = os.getenv('ADMIN_IDS', '')
        if not raw:
            await event.respond("✗ Nᴏ Aᴅᴍɪɴs Cᴏɴғɪɢᴜʀᴇᴅ!")
            return None
        try:
            return [int(i.strip()) for i in raw.split(',') if i.strip()]
        except ValueError:
            await event.respond("✗ Iɴᴠᴀʟɪᴅ Aᴅᴍɪɴ Cᴏɴғɪɢᴜʀᴀᴛɪᴏɴ!")
            return None

    # ────────────────────────────────────────────────────────────────────────
    # Command handler
    # ────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=rf'^{prefix}autoload$'))
    async def autoload_handler(event):
        """Auto load codes command - Admin only"""

        admin_ids = await get_admin_ids(event)
        if admin_ids is None:
            return

        if event.sender_id not in admin_ids:
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return

        if not event.is_reply:
            await event.respond("✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Mᴇssᴀɢᴇ Cᴏɴᴛᴀɪɴɪɴɢ Cᴏᴅᴇs!")
            return

        try:
            replied_msg = await event.get_reply_message()

            # Use raw_text so we get the undecorated string; normalize_text
            # handles the rest (Unicode styles, whitespace collapsing).
            message_text = replied_msg.raw_text

            if not message_text:
                await event.respond("✗ Tʜᴇ Rᴇᴘʟɪᴇᴅ Mᴇssᴀɢᴇ Dᴏᴇsɴ'ᴛ Cᴏɴᴛᴀɪɴ Aɴʏ Tᴇxᴛ!")
                return

            processing_msg = await event.respond(
                "⇄ **Pʀᴏᴄᴇssɪɴɢ Cᴏᴅᴇs...**\nAɴᴀʟʏᴢɪɴɢ Mᴇssᴀɢᴇ Cᴏɴᴛᴇɴᴛ..."
            )

            product_codes, unrecognised = parse_codes_from_message(message_text)

            if not product_codes and not unrecognised:
                await processing_msg.edit("✗ Nᴏ Vᴀʟɪᴅ Cᴏᴅᴇs Fᴏᴜɴᴅ Iɴ Tʜᴇ Mᴇssᴀɢᴇ!")
                return

            # ── Detection summary ────────────────────────────────────────────
            total_codes = sum(len(v) for v in product_codes.values())
            summary = ["▢ **Cᴏᴅᴇ Dᴇᴛᴇᴄᴛɪᴏɴ Sᴜᴍᴍᴀʀʏ:**\n"]
            for name, codes in sorted(product_codes.items()):
                summary.append(f"✓ **{name}**: {len(codes)} code(s)")
            if unrecognised:
                summary.append(f"\n▣ **Uɴʀᴇᴄᴏɢɴɪᴢᴇᴅ**: {len(unrecognised)} code(s)")
            summary.append(f"\n**Tᴏᴛᴀʟ Vᴀʟɪᴅ Cᴏᴅᴇs:** {total_codes}")
            summary.append("\n⏳ Sᴛᴀʀᴛɪɴɢ Tᴏ Lᴏᴀᴅ Cᴏᴅᴇs...")

            await processing_msg.edit('\n'.join(summary))
            await asyncio.sleep(2)

            # ── Load codes product by product ────────────────────────────────
            results = []
            ok_count = fail_count = total_loaded = 0
            BATCH = 50

            for name, codes in sorted(product_codes.items()):
                if not product_exists(name):
                    results.append(f"✗ **{name}**: Pʀᴏᴅᴜᴄᴛ Dᴏᴇsɴ'ᴛ Exɪsᴛ Iɴ Dᴀᴛᴀʙᴀsᴇ!")
                    fail_count += 1
                    continue

                before = get_code_count(name)
                loaded = 0

                for i in range(0, len(codes), BATCH):
                    if add_product_codes(name, codes[i:i + BATCH]):
                        loaded += len(codes[i:i + BATCH])
                        total_loaded += len(codes[i:i + BATCH])
                    await asyncio.sleep(0.1)

                after = get_code_count(name)

                if loaded == len(codes):
                    results.append(
                        f"✓ **{name}**: Lᴏᴀᴅᴇᴅ {loaded}/{len(codes)} ᴄᴏᴅᴇs\n"
                        f"   └ Sᴛᴏᴄᴋ: {before} → {after}"
                    )
                    ok_count += 1
                else:
                    results.append(
                        f"▣ **{name}**: Lᴏᴀᴅᴇᴅ {loaded}/{len(codes)} ᴄᴏᴅᴇs (ᴘᴀʀᴛɪᴀʟ)\n"
                        f"   └ Sᴛᴏᴄᴋ: {before} → {after}"
                    )
                    fail_count += 1

            # ── Final report ─────────────────────────────────────────────────
            report = ["═══════════════════════\n**▢ Aᴜᴛᴏ-Lᴏᴀᴅ Cᴏᴍᴘʟᴇᴛᴇ**\n═══════════════════════\n"]
            report.extend(results)

            if unrecognised:
                report.append(f"\n▣ **Uɴʀᴇᴄᴏɢɴɪᴢᴇᴅ Cᴏᴅᴇs:** {len(unrecognised)}")
                report.append("Tʜᴇsᴇ Cᴏᴅᴇs Dᴏɴ'ᴛ Mᴀᴛᴄʜ Aɴʏ Kɴᴏᴡɴ Pᴀᴛᴛᴇʀɴ.")

            report.append("\n▰ **Sᴜᴍᴍᴀʀʏ:**")
            report.append(f"✓ Pʀᴏᴅᴜᴄᴛs Pʀᴏᴄᴇssᴇᴅ: {ok_count}")
            if fail_count:
                report.append(f"✗ Pʀᴏᴅᴜᴄᴛs Fᴀɪʟᴇᴅ: {fail_count}")
            report.append(f"▢ Tᴏᴛᴀʟ Cᴏᴅᴇs Lᴏᴀᴅᴇᴅ: {total_loaded}")

            await processing_msg.edit('\n'.join(report))

        except Exception as e:
            err = str(e)[:100] + ('...' if len(str(e)) > 100 else '')
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {err}")
            print(f"✗ Error in autoload command: {e}")
            import traceback
            traceback.print_exc()
