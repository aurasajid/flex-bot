"""
Application-wide logging configuration with sensitive-data scrubbing,
1 MB auto-clearing log file, quiet terminal (warnings, errors, transactions only),
and an in-memory ring buffer for the Admin Panel.
"""

from __future__ import annotations

import logging
import os
import re
from collections import deque
from datetime import datetime, timezone
from threading import Lock
from typing import Callable, Deque, Dict, List, Optional


_LOG_BUFFER_MAX = 500
_LOG_FILE_MAX_BYTES = 1 * 1024 * 1024  # 1 MB auto-clear threshold
_log_buffer: Deque[Dict[str, str]] = deque(maxlen=_LOG_BUFFER_MAX)
_buffer_lock = Lock()
_configured = False


def _bot_logger_name() -> str:
    """Resolve logger root name dynamically from BOT_NAME in environment."""
    return os.getenv("BOT_NAME", "Bot").strip() or "Bot"


def _log_filename() -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", _bot_logger_name()).strip("_").lower() or "bot"
    return f"{slug}.log"


class SensitiveDataFilter(logging.Filter):
    """Mask secrets, tokens, session strings, and passwords in log messages."""

    _PATTERN_MASKERS = [
        (re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.I), r"\1***REDACTED***"),
        (re.compile(r"(zini-api-key['\"]?\s*[:=]\s*['\"]?)[^'\"\s,}]+", re.I), r"\1***REDACTED***"),
        (re.compile(r"(session_string\s*[:=]\s*['\"]?)[^'\"\s]+", re.I), r"\1***REDACTED***"),
        (re.compile(r"(password\s*[:=]\s*['\"]?)[^'\"\s,}]+", re.I), r"\1***REDACTED***"),
    ]

    def __init__(self, secret_provider: Optional[Callable[[], List[str]]] = None) -> None:
        super().__init__()
        self._secret_provider = secret_provider

    def _scrub(self, text: str) -> str:
        if not text:
            return text
        if self._secret_provider:
            for secret in self._secret_provider():
                if secret and secret in text:
                    text = text.replace(secret, "***REDACTED***")
        for pat, repl in self._PATTERN_MASKERS:
            text = pat.sub(repl, text)
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            scrubbed = self._scrub(rendered)
            if scrubbed != rendered:
                record.msg = scrubbed
                record.args = ()
        except Exception:
            pass
        return True


class TerminalTransactionFilter(logging.Filter):
    """Only emit WARNING, ERROR, CRITICAL, or transaction-related INFO logs to the terminal."""

    _TX_PATTERN = re.compile(
        r"\b("
        r"tx|trx|trxid|order|topup|top-up|tp success|tp failed|uc success|uc failed|"
        r"purchase|payment|invoice|verify|verified|manual_tx|credited|claimed|"
        r"reversed|reversal|refund|refunded|deduct|balance|baki|due|deliver|voucher|"
        r"sms verification|adding\s+\d"
        r")\b",
        re.I,
    )

    _TX_LOGGERS = (
        ".uc",
        ".shell",
        ".verify",
        ".pay",
        ".adminverify",
        ".addbalance",
        ".baki",
        ".bakiclear",
        ".bakilimit",
        ".resetbaki",
        ".manual_tx",
        ".tx",
    )

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno >= logging.WARNING:
            return True
        if record.levelno >= logging.INFO:
            if getattr(record, "is_transaction", False):
                return True
            lname = (record.name or "").lower()
            msg = ""
            try:
                msg = record.getMessage()
            except Exception:
                msg = str(record.msg)
            if any(lname.endswith(suffix) for suffix in self._TX_LOGGERS) and self._TX_PATTERN.search(msg):
                return True
            if self._TX_PATTERN.search(msg):
                # Exclude noisy startup/config lines that happen to mention words like "balance"
                if any(skip in msg.lower() for skip in ("module ", "loaded=", "seeded", "initialized", "listening on", "starting ")):
                    return False
                return True
        return False


class AutoClearFileHandler(logging.FileHandler):
    """File handler that automatically clears (truncates) the log file when it reaches max_bytes (1 MB)."""

    def __init__(self, filename: str, max_bytes: int = _LOG_FILE_MAX_BYTES, encoding: str = "utf-8") -> None:
        self.max_bytes = max_bytes
        super().__init__(filename, mode="a", encoding=encoding)
        self._maybe_clear()

    def _maybe_clear(self) -> None:
        try:
            if os.path.exists(self.baseFilename) and os.path.getsize(self.baseFilename) >= self.max_bytes:
                if self.stream is not None:
                    self.stream.flush()
                    self.stream.seek(0)
                    self.stream.truncate(0)
                else:
                    with open(self.baseFilename, "w", encoding=self.encoding or "utf-8"):
                        pass
        except Exception:
            pass

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._maybe_clear()
        except Exception:
            pass
        super().emit(record)


class MemoryBufferHandler(logging.Handler):
    """Stores recent formatted log entries in memory for the Admin Panel."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            entry = {
                "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).strftime(
                    "%Y-%m-%d %H:%M:%S UTC"
                ),
                "level": record.levelname,
                "logger": record.name,
                "message": self.format(record),
            }
            with _buffer_lock:
                _log_buffer.append(entry)
        except Exception:
            pass


def setup_logging(
    log_dir: str = "logs",
    level_name: str = "INFO",
    secret_provider: Optional[Callable[[], List[str]]] = None,
) -> logging.Logger:
    """Configure root and application loggers once."""
    global _configured

    os.makedirs(log_dir, exist_ok=True)
    numeric_level = getattr(logging, level_name.upper(), logging.INFO)

    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)

    if not _configured:
        root_logger.handlers.clear()

        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        secret_filter = SensitiveDataFilter(secret_provider=secret_provider)
        terminal_filter = TerminalTransactionFilter()

        log_path = os.path.join(log_dir, _log_filename())
        file_handler = AutoClearFileHandler(
            log_path,
            max_bytes=_LOG_FILE_MAX_BYTES,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        file_handler.addFilter(secret_filter)

        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        console_handler.addFilter(secret_filter)
        console_handler.addFilter(terminal_filter)

        mem_formatter = logging.Formatter("%(message)s")
        mem_handler = MemoryBufferHandler()
        mem_handler.setFormatter(mem_formatter)
        mem_handler.addFilter(secret_filter)

        root_logger.addHandler(file_handler)
        root_logger.addHandler(console_handler)
        root_logger.addHandler(mem_handler)

        # Quiet noisy third-party loggers
        logging.getLogger("telethon").setLevel(logging.WARNING)
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)
        logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
        logging.getLogger("uvicorn.error").setLevel(logging.WARNING)

        _configured = True

    return logging.getLogger(_bot_logger_name())


def get_recent_logs(
    level: Optional[str] = None,
    limit: int = 100,
    errors_only: bool = False,
) -> List[Dict[str, str]]:
    """Return recent logs from the in-memory buffer, newest first."""
    with _buffer_lock:
        items = list(_log_buffer)

    if errors_only:
        items = [x for x in items if x["level"] in {"ERROR", "CRITICAL", "WARNING"}]
    elif level and level.upper() != "ALL":
        target = level.upper()
        items = [x for x in items if x["level"] == target]

    items.reverse()
    return items[: max(1, min(limit, _LOG_BUFFER_MAX))]


def clear_recent_logs() -> None:
    """Clear the in-memory log buffer."""
    with _buffer_lock:
        _log_buffer.clear()
