"""
Main Application Entry Point

Orchestrates:
- Centralized configuration & validation (.env)
- Application-wide redacted logging
- SQLite database initialization & clean shutdown
- Automatic Telegram StringSession management (session.py)
- Dynamic command module loading (with enable/disable support)
- Integrated FastAPI Admin Panel & REST API server
- Graceful shutdown and safe restart
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import logging
import os
import re
import sys
from typing import List, Optional

import uvicorn
from telethon import TelegramClient
from telethon.errors import AuthKeyError, FloodWaitError, SessionPasswordNeededError

from admin.app import create_app
from config.settings import ConfigError, get_settings, reload_settings, validate_startup_config
from database.sqlite_db import close_all_connections, get_setting, init_database
from services.bot_operations import seed_payment_providers_from_env
from services.catalog_manager import seed_default_catalog
from services.command_manager import ManagedTelegramClient, seed_default_commands
from services.runtime import runtime
from services.templates import seed_default_templates
from services.app_config import invalidate_app_config_cache
from services.player_profile import close_profile_http_client
from services.uid_checker import close_http_client
from session import TelegramSessionError, create_client, ensure_session
from utils.logging_config import setup_logging


def make_prefix_case_insensitive(prefix: str) -> str:
    """Convert a command prefix into a case-insensitive regex pattern."""
    return "".join(
        f"[{c.upper()}{c.lower()}]" if c.isalpha() else re.escape(c)
        for c in prefix
    )


def load_all_commands(client: Optional[TelegramClient], logger: logging.Logger) -> int:
    """
    Discover and register all enabled command modules from commands/.
    Clears prior Telethon event builders before reloading so modules can be
    toggled/reloaded cleanly without duplicate handlers.
    """
    settings = get_settings()
    commands_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "commands")

    if not os.path.exists(commands_dir):
        logger.warning("Commands directory not found: %s", commands_dir)
        return 0

    disabled = set(get_setting("disabled_modules", []) or [])
    runtime.disabled_modules = disabled

    if client is not None:
        for callback, builder in list(client.list_event_handlers()):
            client.remove_event_handler(callback, builder)

    command_files: List[str] = sorted(
        f[:-3]
        for f in os.listdir(commands_dir)
        if f.endswith(".py") and not f.startswith("_")
    )

    ci_prefix = make_prefix_case_insensitive(settings.command_prefix)
    loaded: List[str] = []
    failed: dict[str, str] = {}
    managed_client = ManagedTelegramClient(client) if client is not None else None

    for command_file in command_files:
        if command_file in disabled:
            logger.info("Skipping disabled command module: %s", command_file)
            continue
        module_name = f"commands.{command_file}"
        try:
            if module_name in sys.modules:
                module = importlib.reload(sys.modules[module_name])
            else:
                module = importlib.import_module(module_name)

            if hasattr(module, "register"):
                if managed_client is not None:
                    managed_client.set_module(command_file)
                    module.register(managed_client, ci_prefix)
                loaded.append(command_file)
            else:
                logger.debug("Helper module %s has no register(), skipped", command_file)
        except Exception as exc:
            failed[command_file] = str(exc)
            logger.error("Failed to load command module '%s': %s", command_file, exc, exc_info=True)

    runtime.loaded_modules = loaded
    runtime.failed_modules = failed
    logger.info(
        "Command modules loaded=%d disabled=%d failed=%d",
        len(loaded),
        len(disabled),
        len(failed),
    )
    return len(loaded)


async def _start_admin_server(logger: logging.Logger) -> tuple[Optional[uvicorn.Server], Optional[asyncio.Task]]:
    settings = get_settings()
    if not settings.admin_enabled:
        logger.info("Admin panel is disabled via ADMIN_ENABLED=false")
        return None, None

    app = create_app()
    uv_config = uvicorn.Config(
        app=app,
        host=settings.admin_host,
        port=settings.admin_port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(uv_config)
    # Prevent uvicorn from overriding main asyncio signal handlers
    server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
    task = asyncio.create_task(server.serve(), name="admin_web_server")
    runtime.register_task(
        "admin_web_server",
        task,
        f"FastAPI Admin Panel & REST API on {settings.admin_host}:{settings.admin_port}",
    )
    logger.info(
        "Admin Panel & API listening on http://%s:%d/admin",
        "127.0.0.1" if settings.admin_host == "0.0.0.0" else settings.admin_host,
        settings.admin_port,
    )
    return server, task


async def run_application(admin_only: bool = False) -> int:
    """Initialize all subsystems, run the bot + admin panel, and handle graceful shutdown."""
    settings = reload_settings()
    logger = setup_logging(
        log_dir=settings.log_dir,
        level_name=settings.log_level,
        secret_provider=lambda: get_settings().sensitive_values(),
    )

    logger.info("Starting %s (%s)...", settings.bot_name, settings.developer_credit)

    try:
        warnings = validate_startup_config(require_telegram=False)
        for warn in warnings:
            logger.warning("Config warning: %s", warn)
    except ConfigError as exc:
        logger.critical("Configuration error: %s", exc)
        return 1

    if not init_database():
        logger.critical("Failed to initialize SQLite database; aborting startup.")
        return 1

    seed_default_commands()
    seed_default_templates()
    seed_payment_providers_from_env()
    seed_default_catalog()

    runtime.shutdown_event = asyncio.Event()
    client: Optional[TelegramClient] = None
    uv_server: Optional[uvicorn.Server] = None

    try:
        uv_server, _ = await _start_admin_server(logger)

        if admin_only:
            logger.info("Running in --admin-only mode (Telegram client skipped).")
            await runtime.shutdown_event.wait()
            return 0

        # Automatic Telegram session initialization & persistence
        api_id, api_hash, session_string = await ensure_session(interactive=True)
        client = create_client(session_string, api_id, api_hash)
        runtime.telegram_client = client
        runtime.reload_commands_callback = lambda: load_all_commands(client, logger)

        max_retries = 5
        retry_count = 0

        while retry_count < max_retries and not runtime.shutdown_event.is_set():
            try:
                logger.info("Connecting Telegram client...")
                await client.start()
                me = await client.get_me()
                runtime.bot_connected = True
                runtime.bot_user = {
                    "id": getattr(me, "id", None),
                    "first_name": getattr(me, "first_name", "") or "",
                    "username": getattr(me, "username", "") or "",
                }
                logger.info(
                    "Telegram connected as %s (id=%s, prefix=%r)",
                    runtime.bot_user.get("username") or runtime.bot_user.get("first_name"),
                    runtime.bot_user.get("id"),
                    get_settings().command_prefix,
                )

                loaded_count = load_all_commands(client, logger)
                if loaded_count == 0:
                    logger.warning("No command modules loaded.")

                retry_count = 0
                disconnect_task = asyncio.create_task(
                    client.run_until_disconnected(), name="telegram_runner"
                )
                shutdown_wait = asyncio.create_task(
                    runtime.shutdown_event.wait(), name="shutdown_watcher"
                )
                done, pending = await asyncio.wait(
                    {disconnect_task, shutdown_wait},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for p in pending:
                    p.cancel()
                    try:
                        await p
                    except asyncio.CancelledError:
                        pass

                for d in done:
                    exc = d.exception()
                    if exc:
                        raise exc

                break

            except FloodWaitError as exc:
                retry_count += 1
                logger.error("Telegram FloodWaitError (%ss); retry %d/%d", exc.seconds, retry_count, max_retries)
                if retry_count < max_retries:
                    await asyncio.sleep(exc.seconds)
            except (AuthKeyError, SessionPasswordNeededError) as exc:
                logger.error("Telegram session invalidated (%s). Re-authenticating...", type(exc).__name__)
                api_id, api_hash, new_session = await ensure_session(interactive=True)
                client = create_client(new_session, api_id, api_hash)
                runtime.telegram_client = client
                retry_count += 1
            except asyncio.CancelledError:
                break
            except Exception as exc:
                retry_count += 1
                logger.error("Unexpected runtime error: %s (retry %d/%d)", exc, retry_count, max_retries, exc_info=True)
                if retry_count < max_retries:
                    await asyncio.sleep(5)

        return 0
    except TelegramSessionError as exc:
        logger.critical("Telegram session initialization failed: %s", exc)
        return 1
    except KeyboardInterrupt:
        logger.info("Shutdown requested via keyboard interrupt.")
        return 0
    finally:
        runtime.bot_connected = False
        logger.info("Shutting down %s cleanly...", settings.bot_name)

        if uv_server is not None:
            uv_server.should_exit = True

        await runtime.cancel_all_tasks()

        if client is not None and client.is_connected():
            try:
                await client.disconnect()
                logger.info("Telegram client disconnected.")
            except Exception as exc:
                logger.warning("Error disconnecting Telegram client: %s", exc)

        await close_profile_http_client()
        await close_http_client()
        close_all_connections()
        logger.info("Shutdown complete.")


def main() -> None:
    parser = argparse.ArgumentParser(description=f"{get_settings().bot_name} Telegram Userbot & Admin Panel")
    parser.add_argument(
        "--admin-only",
        action="store_true",
        help="Start only the Admin Panel and REST API without connecting Telegram",
    )
    args = parser.parse_args()

    while True:
        runtime.restart_requested = False
        exit_code = asyncio.run(run_application(admin_only=args.admin_only))
        if runtime.restart_requested:
            # Re-exec the Python process for a clean full restart
            os.execv(sys.executable, [sys.executable, *sys.argv])
        raise SystemExit(exit_code)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
