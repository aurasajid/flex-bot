"""
Automatic Telegram StringSession Management using Telethon.

Responsibilities:
- Validate existing SESSION_STRING from .env without prompting for login.
- Automatically run interactive Telegram authentication (phone, OTP code, 2FA password)
  when SESSION_STRING is missing, invalid, or expired.
- Persist API_ID, API_HASH, and SESSION_STRING safely into .env without overwriting
  unrelated configuration keys or comments.
- Never log or print session strings, verification codes, or passwords.
"""

from __future__ import annotations

import asyncio
import getpass
import logging
import os
import re
from pathlib import Path
from typing import Optional, Tuple

from telethon import TelegramClient
from telethon.errors import (
    ApiIdInvalidError,
    AuthKeyDuplicatedError,
    AuthKeyError,
    AuthKeyUnregisteredError,
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    PhoneNumberInvalidError,
    SessionExpiredError,
    SessionPasswordNeededError,
    SessionRevokedError,
    UserDeactivatedBanError,
)
from telethon.sessions import StringSession

from config.settings import ENV_FILE_PATH, Settings, get_settings, reload_settings

logger = logging.getLogger("UCBot.session")

_PLACEHOLDER_VALUES = {
    "",
    "your_telegram_api_id",
    "your_telegram_api_hash",
    "your_session_string",
    "change_me",
}


class TelegramSessionError(Exception):
    """Raised when Telegram session initialization or authentication fails."""


def _is_placeholder(value: Optional[str]) -> bool:
    if not value:
        return True
    return value.strip().lower() in _PLACEHOLDER_VALUES


def update_env_file(updates: dict[str, str], env_path: Path = ENV_FILE_PATH) -> None:
    """
    Update specific keys in .env while preserving all unrelated keys,
    comments, ordering, and blank lines.
    """
    if not updates:
        return

    if not env_path.exists():
        example_path = env_path.parent / ".env.example"
        if example_path.exists():
            lines = example_path.read_text(encoding="utf-8").splitlines(keepends=True)
        else:
            lines = []
    else:
        lines = env_path.read_text(encoding="utf-8").splitlines(keepends=True)

    remaining = dict(updates)
    new_lines: list[str] = []
    key_pattern = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")

    for line in lines:
        match = key_pattern.match(line)
        if match:
            key = match.group(1)
            if key in remaining:
                val = remaining.pop(key)
                # Quote value if it contains spaces, hashes, or quotes
                formatted = _format_env_value(val)
                newline = "\n" if line.endswith("\n") else ""
                new_lines.append(f"{key}={formatted}{newline}")
                continue
        new_lines.append(line)

    if remaining:
        if new_lines and not new_lines[-1].endswith("\n"):
            new_lines[-1] = new_lines[-1] + "\n"
        for key, val in remaining.items():
            new_lines.append(f"{key}={_format_env_value(val)}\n")

    tmp_path = env_path.with_suffix(".env.tmp")
    tmp_path.write_text("".join(new_lines), encoding="utf-8")
    tmp_path.replace(env_path)

    for key, val in updates.items():
        os.environ[key] = val


def _format_env_value(value: str) -> str:
    if any(ch in value for ch in (" ", "#", '"', "'", "\n")):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return value


def create_client(
    session_string: Optional[str],
    api_id: int,
    api_hash: str,
) -> TelegramClient:
    """Create a configured Telethon TelegramClient backed by StringSession."""
    session = StringSession(session_string) if session_string else StringSession()
    return TelegramClient(
        session,
        int(api_id),
        api_hash,
        system_version="4.16.30-vxCUSTOM",
    )


async def validate_session(
    api_id: int,
    api_hash: str,
    session_string: str,
) -> Tuple[bool, Optional[str]]:
    """
    Verify whether a StringSession is currently authorized on Telegram.
    Returns (is_valid, reason). Never logs the session string.
    """
    if _is_placeholder(session_string):
        return False, "No session string configured"

    client: Optional[TelegramClient] = None
    try:
        client = create_client(session_string, api_id, api_hash)
        await client.connect()
        authorized = await client.is_user_authorized()
        if not authorized:
            return False, "Session is not authorized"
        me = await client.get_me()
        if not me:
            return False, "Unable to fetch authenticated account"
        return True, None
    except (
        AuthKeyError,
        AuthKeyUnregisteredError,
        AuthKeyDuplicatedError,
        SessionExpiredError,
        SessionRevokedError,
    ) as exc:
        return False, f"Session invalid or expired ({type(exc).__name__})"
    except ApiIdInvalidError:
        raise TelegramSessionError("Invalid Telegram API_ID or API_HASH.")
    except UserDeactivatedBanError as exc:
        raise TelegramSessionError("Telegram account is deactivated or banned.") from exc
    except Exception as exc:
        return False, f"Connection check failed: {exc}"
    finally:
        if client and client.is_connected():
            await client.disconnect()


def _prompt_api_credentials(settings: Settings) -> Tuple[int, str]:
    """Ensure valid API_ID and API_HASH, prompting securely if missing."""
    api_id = settings.api_id
    api_hash = "" if _is_placeholder(settings.api_hash) else settings.api_hash
    updates: dict[str, str] = {}

    if not api_id:
        print("\nTelegram API credentials are required (from https://my.telegram.org).")
        while True:
            raw_id = input("Enter Telegram API_ID: ").strip()
            if raw_id.isdigit() and int(raw_id) > 0:
                api_id = int(raw_id)
                updates["API_ID"] = str(api_id)
                break
            print("Invalid API_ID. Please enter a positive numeric ID.")

    if not api_hash:
        while True:
            raw_hash = getpass.getpass("Enter Telegram API_HASH (hidden input): ").strip()
            if len(raw_hash) >= 16:
                api_hash = raw_hash
                updates["API_HASH"] = api_hash
                break
            print("Invalid API_HASH. Please enter a valid API hash from my.telegram.org.")

    if updates:
        update_env_file(updates)
        reload_settings()
        logger.info("Saved Telegram API credentials to .env")

    assert api_id is not None
    return api_id, api_hash


async def authenticate_interactive(api_id: int, api_hash: str) -> str:
    """
    Run interactive Telegram login (phone + verification code + optional 2FA password)
    and return a freshly generated StringSession string.
    """
    import sys

    if not sys.stdin or not sys.stdin.isatty():
        raise TelegramSessionError(
            "Valid SESSION_STRING is missing and no interactive terminal is available. "
            "Run 'python session.py' interactively or set SESSION_STRING in .env."
        )

    print("\n" + "=" * 60)
    print("Telegram Session Authentication")
    print("=" * 60)

    client = create_client(None, api_id, api_hash)
    try:
        await client.connect()

        phone = ""
        for attempt in range(3):
            phone = input("Enter phone number with country code (e.g., +8801XXXXXXXXX): ").strip()
            if not phone:
                print("Phone number cannot be empty.")
                continue
            try:
                await client.send_code_request(phone)
                break
            except PhoneNumberInvalidError:
                print("Invalid phone number format. Include country code (e.g., +880...).")
            except FloodWaitError as exc:
                raise TelegramSessionError(
                    f"Telegram rate limit active. Retry after {exc.seconds} seconds."
                ) from exc
            except ApiIdInvalidError as exc:
                raise TelegramSessionError("Invalid API_ID or API_HASH.") from exc
        else:
            raise TelegramSessionError("Failed to request verification code after 3 attempts.")

        signed_in = False
        for attempt in range(3):
            code = input("Enter Telegram verification code: ").strip()
            if not code:
                print("Verification code cannot be empty.")
                continue
            try:
                await client.sign_in(phone=phone, code=code)
                signed_in = True
                break
            except PhoneCodeInvalidError:
                print(f"Incorrect verification code (attempt {attempt + 1}/3).")
            except PhoneCodeExpiredError:
                print("Verification code expired. Requesting a new code...")
                await client.send_code_request(phone)
            except SessionPasswordNeededError:
                for pw_attempt in range(3):
                    password = getpass.getpass("Enter Two-Step Verification (2FA) password: ")
                    try:
                        await client.sign_in(password=password)
                        signed_in = True
                        break
                    except PasswordHashInvalidError:
                        print(f"Incorrect 2FA password (attempt {pw_attempt + 1}/3).")
                if signed_in:
                    break
                raise TelegramSessionError("2FA authentication failed after 3 attempts.")
            except FloodWaitError as exc:
                raise TelegramSessionError(
                    f"Telegram flood wait: wait {exc.seconds} seconds before retrying."
                ) from exc

        if not signed_in:
            raise TelegramSessionError("Telegram sign-in did not complete.")

        session_str = client.session.save()
        if not session_str:
            raise TelegramSessionError("Failed to export StringSession after authentication.")

        me = await client.get_me()
        logger.info(
            "Telegram authentication completed for user_id=%s",
            getattr(me, "id", "unknown"),
        )
        print("Authentication successful. Session saved securely to .env.\n")
        return session_str
    finally:
        if client.is_connected():
            await client.disconnect()


async def ensure_session(interactive: bool = True) -> Tuple[int, str, str]:
    """
    Ensure a valid Telegram StringSession is available.

    1. Checks SESSION_STRING in .env.
    2. Validates it against Telegram without printing sensitive data.
    3. If missing/invalid/expired and interactive=True, initiates login and persists
       the new SESSION_STRING to .env.

    Returns:
        (api_id, api_hash, session_string)
    """
    settings = reload_settings()
    if interactive:
        api_id, api_hash = _prompt_api_credentials(settings)
    else:
        if not settings.api_id or _is_placeholder(settings.api_hash):
            raise TelegramSessionError("API_ID and API_HASH must be configured in .env.")
        api_id, api_hash = settings.api_id, settings.api_hash

    settings = get_settings()
    existing_session = settings.session_string

    if not _is_placeholder(existing_session):
        logger.info("Validating existing Telegram session from .env...")
        is_valid, reason = await validate_session(api_id, api_hash, existing_session)
        if is_valid:
            logger.info("Existing Telegram session is valid; reusing without login prompt.")
            return api_id, api_hash, existing_session
        logger.warning("Existing Telegram session could not be reused: %s", reason)
    else:
        logger.info("No SESSION_STRING found in .env; starting automatic session setup.")

    if not interactive:
        raise TelegramSessionError("Valid SESSION_STRING is required in non-interactive mode.")

    new_session = await authenticate_interactive(api_id, api_hash)
    update_env_file({"SESSION_STRING": new_session})
    reload_settings()
    logger.info("Updated SESSION_STRING in .env successfully.")
    return api_id, api_hash, new_session


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    try:
        asyncio.run(ensure_session(interactive=True))
    except KeyboardInterrupt:
        print("\nSession setup cancelled.")
    except TelegramSessionError as exc:
        print(f"\nSession Error: {exc}")
        raise SystemExit(1)
