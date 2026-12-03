"""
AI Helper Docstring
Purpose: Reusable optimistic-UI debounced persistence queue (`DebouncedSaver`) and subtle save-status pill (`build_save_status_pill`) for NiceGUI pages (`combat.py`, `character_sheet.py`). Lets clicks paint immediately in memory (~0 ms DB wait), coalesces rapid edits into a single DB write after a short debounce window (with a max-wait cap), flushes on client disconnect, and provides an in-process pending-write barrier (`flush_pending_saver`) so instant `F5` reloads never read stale DB state.
Interactions:
- `nicegui.background_tasks`: schedules debounce timers & disconnect flushes off the slot stack so client teardown never throws.
- `app.ui.pages.{combat, character_sheet}`: consumers.
"""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import suppress
from typing import Any, Awaitable, Callable, Literal

from nicegui import background_tasks, ui

logger = logging.getLogger(__name__)

SaveStatus = Literal["idle", "saving", "saved", "error"]

# Process-local registry of active savers keyed by resource (e.g. "combat:<id>", "char:<id>").
# Ensures an immediate page reload (`F5`) or navigation waits for any queued write before reading DB.
_ACTIVE_SAVERS: dict[str, set["DebouncedSaver"]] = {}


class DebouncedSaver:
    """Coalesce rapid optimistic edits into serialized background DB writes."""

    def __init__(
        self,
        *,
        key: str,
        persist_fn: Callable[[Any], Awaitable[None]],
        debounce_seconds: float = 0.4,
        max_wait_seconds: float = 2.0,
        on_status: Callable[[SaveStatus, str | None], None] | None = None,
    ) -> None:
        self.key = key
        self._persist_fn = persist_fn
        self._debounce_seconds = debounce_seconds
        self._max_wait_seconds = max_wait_seconds
        self._on_status = on_status

        self._latest_payload: Any = None
        self._dirty_seq: int = 0
        self._flushed_seq: int = 0
        self._first_dirty_at: float | None = None
        self._timer_task: asyncio.Task | None = None
        self._flush_lock = asyncio.Lock()
        self._status: SaveStatus = "idle"
        self._last_error: str | None = None

        _ACTIVE_SAVERS.setdefault(self.key, set()).add(self)

    @property
    def is_dirty(self) -> bool:
        return self._dirty_seq > self._flushed_seq

    @property
    def status(self) -> SaveStatus:
        return self._status

    def _emit_status(self, status: SaveStatus, error: str | None = None) -> None:
        self._status = status
        self._last_error = error
        if self._on_status is not None:
            with suppress(RuntimeError):
                self._on_status(status, error)

    def schedule(self, payload: Any) -> None:
        """Record the latest optimistic payload and schedule a coalesced background flush."""
        self._latest_payload = payload
        self._dirty_seq += 1
        now = time.monotonic()
        if self._first_dirty_at is None:
            self._first_dirty_at = now
        self._emit_status("saving")

        # Cancel any sleeping debounce timer; if max_wait has elapsed, flush immediately.
        if self._timer_task is not None and not self._timer_task.done():
            self._timer_task.cancel()

        elapsed = now - self._first_dirty_at
        delay = 0.0 if elapsed >= self._max_wait_seconds else self._debounce_seconds

        async def _delayed_flush() -> None:
            try:
                if delay > 0:
                    await asyncio.sleep(delay)
                await self.flush_now()
            except asyncio.CancelledError:
                return

        self._timer_task = background_tasks.create(
            _delayed_flush(), name=f"debounced_save:{self.key}"
        )

    async def flush_now(self) -> bool:
        """Persist any queued payload immediately. Returns True if clean, False on error."""
        if self._timer_task is not None and not self._timer_task.done():
            current = asyncio.current_task()
            if self._timer_task is not current:
                self._timer_task.cancel()

        async with self._flush_lock:
            while self._flushed_seq < self._dirty_seq:
                target_seq = self._dirty_seq
                payload = self._latest_payload
                self._emit_status("saving")
                try:
                    await self._persist_fn(payload)
                except Exception as exc:
                    msg = getattr(exc, "message", None) or str(exc) or "Save failed"
                    logger.warning("DebouncedSaver(%s) persist failed: %s", self.key, msg)
                    self._emit_status("error", msg)
                    return False
                self._flushed_seq = target_seq
            self._first_dirty_at = None
            if self._dirty_seq > 0:
                self._emit_status("saved")
            return True

    async def _flush_and_dispose(self) -> None:
        try:
            if self.is_dirty:
                await self.flush_now()
        finally:
            self.dispose()

    def dispose(self) -> None:
        """Unregister this saver from the active-saver map."""
        if self._timer_task is not None and not self._timer_task.done():
            self._timer_task.cancel()
        bucket = _ACTIVE_SAVERS.get(self.key)
        if bucket is not None:
            bucket.discard(self)
            if not bucket:
                _ACTIVE_SAVERS.pop(self.key, None)

    def attach_client(self, client) -> None:
        """Flush queued writes automatically when the NiceGUI client disconnects."""
        def _on_disc():
            background_tasks.create(self._flush_and_dispose(), name=f"flush_disconnect:{self.key}")

        client.on_disconnect(_on_disc)


async def flush_pending_saver(key: str) -> None:
    """Await any pending/in-flight debounced save for `key` before reading from DB."""
    bucket = list(_ACTIVE_SAVERS.get(key, ()))
    for saver in bucket:
        if saver.is_dirty or saver._flush_lock.locked():
            await saver.flush_now()


async def flush_pending_prefix(prefix: str) -> None:
    """Await all pending/in-flight debounced savers whose key starts with `prefix`."""
    matching_keys = [k for k in list(_ACTIVE_SAVERS.keys()) if k.startswith(prefix)]
    for k in matching_keys:
        await flush_pending_saver(k)


def build_save_status_pill(
    on_retry: Callable[[], Awaitable[Any]],
) -> Callable[[SaveStatus, str | None], None]:
    """Render a compact inline save-status chip (`Saving…` / `Saved` / clickable `Retry`) and return its updater."""
    with ui.row().classes("items-center gap-1 no-wrap"):
        badge = ui.badge("", color="grey-8").props("outline").classes("text-[10px] font-mono")
        badge.set_visibility(False)
        retry_btn = ui.button(
            "Retry",
            icon="refresh",
            on_click=on_retry,
            color=None,
        ).props("flat dense no-caps size=xs").classes("text-red-300 text-[10px]")
        retry_btn.set_visibility(False)

    def _update(status: SaveStatus, error: str | None = None) -> None:
        if status == "idle":
            badge.set_visibility(False)
            retry_btn.set_visibility(False)
        elif status == "saving":
            badge.set_text("Saving…")
            badge.props("outline color=amber-8")
            badge.classes(replace="text-[10px] font-mono text-amber-300")
            badge.set_visibility(True)
            retry_btn.set_visibility(False)
        elif status == "saved":
            badge.set_text("Saved")
            badge.props("outline color=emerald-9")
            badge.classes(replace="text-[10px] font-mono text-emerald-300")
            badge.set_visibility(True)
            retry_btn.set_visibility(False)
        elif status == "error":
            badge.set_text("Save failed")
            badge.props("outline color=red-9")
            badge.classes(replace="text-[10px] font-mono text-red-300")
            badge.tooltip(error or "Failed to save changes — click Retry")
            badge.set_visibility(True)
            retry_btn.set_visibility(True)

    return _update
