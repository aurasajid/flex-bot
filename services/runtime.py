"""
Shared runtime state registry connecting main.py, Telegram client,
background tasks, command modules, and the Admin Panel.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class TaskStatus:
    name: str
    status: str = "running"
    started_at: float = field(default_factory=time.time)
    details: str = ""


class RuntimeRegistry:
    """In-process singleton tracking live application health and controls."""

    def __init__(self) -> None:
        self.start_time: float = time.time()
        self.telegram_client: Any = None
        self.bot_connected: bool = False
        self.bot_user: Dict[str, Any] = {}
        self.loaded_modules: List[str] = []
        self.failed_modules: Dict[str, str] = {}
        self.disabled_modules: set[str] = set()
        self.background_tasks: Dict[str, asyncio.Task] = {}
        self.task_meta: Dict[str, TaskStatus] = {}
        self.restart_requested: bool = False
        self.reload_commands_callback: Any = None
        self.shutdown_event: Optional[asyncio.Event] = None

    def uptime_seconds(self) -> float:
        return max(0.0, time.time() - self.start_time)

    def register_task(self, name: str, task: asyncio.Task, details: str = "") -> None:
        # Cancel any stale finished/duplicate task under same name
        existing = self.background_tasks.get(name)
        if existing and not existing.done() and existing is not task:
            existing.cancel()
        self.background_tasks[name] = task
        self.task_meta[name] = TaskStatus(name=name, status="running", details=details)

    def get_tasks_snapshot(self) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for name, task in list(self.background_tasks.items()):
            meta = self.task_meta.get(name)
            if task.cancelled():
                state = "cancelled"
            elif task.done():
                exc = task.exception() if not task.cancelled() else None
                state = f"failed: {exc}" if exc else "completed"
            else:
                state = "running"
            rows.append(
                {
                    "name": name,
                    "state": state,
                    "uptime_sec": round(time.time() - (meta.started_at if meta else self.start_time), 1),
                    "details": meta.details if meta else "",
                }
            )
        return rows

    async def cancel_all_tasks(self) -> None:
        for name, task in list(self.background_tasks.items()):
            if not task.done():
                task.cancel()
                try:
                    await asyncio.wait_for(task, timeout=3.0)
                except (asyncio.CancelledError, asyncio.TimeoutError, Exception):
                    pass

    def is_module_enabled(self, module_name: str) -> bool:
        return module_name not in self.disabled_modules


runtime = RuntimeRegistry()
