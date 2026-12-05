"""
AI Helper Docstring
Purpose: Lightweight in-process pub/sub and soft-presence registry (`DomainSyncHub`) for collaborative NiceGUI Domain pages. Broadcasts domain mutations (`header_updated`, `card_created`, `card_updated`, `card_deleted`, `cards_reordered`, `presence_changed`) to other open browser tabs viewing the same `domain_id` and tracks soft `"Editing: <username>"` indicators per card, cleaning up automatically on `client.on_disconnect`.
Interactions:
- `nicegui.background_tasks`: dispatches remote notifications off the caller's request path.
- `app.ui.pages.domains` & `app.ui.components.domains.*`: subscribe, announce edits, and render presence badges.
"""

from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
import logging
from typing import Any, Awaitable, Callable

from nicegui import background_tasks

logger = logging.getLogger(__name__)


@dataclass
class _Subscriber:
    client_id: str
    user_id: str
    username: str
    callback: Callable[[str, str, dict[str, Any]], Awaitable[None]]
    editing_card_id: str | None = None


class DomainSyncHub:
    """Process-local collaborative sync & soft-presence hub keyed by `domain_id`."""

    def __init__(self) -> None:
        self._rooms: dict[str, dict[str, _Subscriber]] = {}

    def subscribe(
        self,
        domain_id: str,
        client: Any,
        *,
        user_id: str,
        username: str,
        on_event: Callable[[str, str, dict[str, Any]], Awaitable[None]],
    ) -> str:
        """Register a NiceGUI client in `domain_id`'s live-sync room and hook disconnect cleanup."""
        client_id = str(getattr(client, "id", id(client)))
        room = self._rooms.setdefault(domain_id, {})
        room[client_id] = _Subscriber(
            client_id=client_id,
            user_id=user_id,
            username=username,
            callback=on_event,
        )

        def _on_disconnect() -> None:
            self.unsubscribe(domain_id, client_id)

        with suppress(Exception):
            client.on_disconnect(_on_disconnect)

        self.broadcast(
            domain_id,
            "presence_changed",
            actor_username=username,
            exclude_client_id=client_id,
        )
        return client_id

    def unsubscribe(self, domain_id: str, client_id: str) -> None:
        """Remove a disconnected client and notify remaining viewers."""
        room = self._rooms.get(domain_id)
        if not room:
            return
        removed = room.pop(client_id, None)
        if not room:
            self._rooms.pop(domain_id, None)
        if removed is not None:
            self.broadcast(
                domain_id,
                "presence_changed",
                actor_username=removed.username,
                exclude_client_id=client_id,
            )

    def set_editing_card(
        self, domain_id: str, client_id: str, card_id: str | None
    ) -> None:
        """Update which card `client_id` currently has open in an Edit dialog."""
        room = self._rooms.get(domain_id)
        if not room or client_id not in room:
            return
        sub = room[client_id]
        if sub.editing_card_id == card_id:
            return
        sub.editing_card_id = card_id
        self.broadcast(
            domain_id,
            "presence_changed",
            actor_username=sub.username,
            exclude_client_id=client_id,
        )

    def get_viewers(self, domain_id: str, *, exclude_client_id: str | None = None) -> list[str]:
        """Return deduplicated sorted usernames of other active viewers in `domain_id`."""
        room = self._rooms.get(domain_id, {})
        names = {
            sub.username
            for cid, sub in room.items()
            if cid != exclude_client_id and sub.username
        }
        return sorted(names)

    def get_card_editors(
        self, domain_id: str, *, exclude_client_id: str | None = None
    ) -> dict[str, list[str]]:
        """Map `card_id -> sorted list of usernames` currently editing that card."""
        room = self._rooms.get(domain_id, {})
        out: dict[str, set[str]] = {}
        for cid, sub in room.items():
            if cid == exclude_client_id or not sub.editing_card_id:
                continue
            out.setdefault(sub.editing_card_id, set()).add(sub.username)
        return {card_id: sorted(users) for card_id, users in out.items()}

    def broadcast(
        self,
        domain_id: str,
        event_type: str,
        *,
        actor_username: str,
        exclude_client_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        """Fan out an event asynchronously to all other subscribers in `domain_id`."""
        room = self._rooms.get(domain_id)
        if not room:
            return
        targets = [
            sub
            for cid, sub in list(room.items())
            if cid != exclude_client_id
        ]
        if not targets:
            return
        data = dict(payload or {})

        async def _deliver(sub: _Subscriber) -> None:
            try:
                await sub.callback(event_type, actor_username, data)
            except RuntimeError:
                # Client slot was torn down before disconnect fired; prune cleanly.
                self.unsubscribe(domain_id, sub.client_id)
            except Exception as exc:
                logger.debug("DomainSyncHub deliver failed for %s: %s", sub.client_id, exc)

        for target in targets:
            background_tasks.create(
                _deliver(target),
                name=f"domain_sync:{domain_id}:{event_type}",
            )


domain_sync_hub = DomainSyncHub()
