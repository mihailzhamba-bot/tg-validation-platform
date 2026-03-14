"""Service for sending text messages to Telegram channels/chats."""

from __future__ import annotations

import inspect
import logging

from telethon.errors import FloodWaitError

from src.telegram.client_pool import ClientPool

logger = logging.getLogger(__name__)


class MessageSendService:
    """Service for sending text messages from connected account to channels/chats."""

    def __init__(self, pool: ClientPool):
        self._pool = pool

    async def send_message(
        self,
        *,
        phone: str,
        target_dialog_id: int,
        target_type: str | None = None,
        text: str,
        reply_to: int | None = None,
    ) -> int:
        """
        Send a text message to a Telegram channel or chat.

        Args:
            phone: Phone number of the account to send from
            target_dialog_id: Target channel/chat ID (negative for channels)
            target_type: Optional type hint ('channel', 'chat', etc.)
            text: Message text to send
            reply_to: Optional message ID to reply to

        Returns:
            ID of the sent message

        Raises:
            RuntimeError: If no client is available for the phone
        """
        result = await self._pool.get_client_by_phone(phone)
        if result is None:
            raise RuntimeError("no_client")

        session, acquired_phone = result

        try:
            # Resolve entity if needed
            entity = target_dialog_id
            resolver = getattr(self._pool, "resolve_dialog_entity", None)
            if callable(resolver):
                resolved = resolver(
                    session,
                    acquired_phone,
                    target_dialog_id,
                    target_type,
                )
                entity = await resolved if inspect.isawaitable(resolved) else resolved

            # Send message
            sent = await session.send_message(
                entity,
                text,
                reply_to=reply_to,
            )
            logger.info(
                "Message sent from %s to %s: %s chars (msg_id: %s)",
                acquired_phone,
                target_dialog_id,
                len(text),
                sent.id,
            )
            return int(sent.id)

        except FloodWaitError as exc:
            wait_for = max(1, int(getattr(exc, "seconds", 0) or 0))
            await self._pool.report_flood(acquired_phone, wait_for)
            logger.warning("Message send flood wait for %s: %s seconds", acquired_phone, wait_for)
            raise
        finally:
            await self._pool.release_client(acquired_phone)

    async def get_available_phones(self) -> list[str]:
        """Get list of phone numbers with active clients."""
        return list(self._pool._connected_phones())
