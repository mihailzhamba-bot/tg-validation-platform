"""Auto-reply service for intelligent responses in Telegram chats."""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel

from src.services.notebooklm_service import NotebookLMService, NotebookLMConfig
from src.telegram.client_pool import ClientPool

logger = logging.getLogger(__name__)


@dataclass
class IncomingMessage:
    """Incoming Telegram message."""

    chat_id: int
    message_id: int
    sender_id: int
    sender_username: str | None
    text: str
    timestamp: datetime


class AutoReplyService:
    """
    Service for automatically replying to questions in monitored Telegram chats.

    Pipeline:
    1. Monitor chat for new messages
    2. Detect questions using NLP heuristics
    3. Query NotebookLM for answer
    4. (Optional) Process through skills
    5. Send reply to chat
    """

    def __init__(
        self,
        pool: ClientPool,
        notebooklm: NotebookLMService,
        config: NotebookLMConfig,
    ):
        self._pool = pool
        self._notebooklm = notebooklm
        self._config = config
        self._running = False
        self._task: asyncio.Task | None = None
        self._processed_messages: set[tuple[int, int]] = set()  # (chat_id, message_id)

    async def start(self) -> None:
        """Start the auto-reply worker."""
        if self._running:
            logger.warning("AutoReplyService already running")
            return

        if not self._config.enabled:
            logger.info("AutoReplyService disabled in config")
            return

        self._running = True
        self._task = asyncio.create_task(self._worker_loop())
        logger.info("AutoReplyService started")

    async def stop(self) -> None:
        """Stop the auto-reply worker."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("AutoReplyService stopped")

    async def _worker_loop(self) -> None:
        """Main worker loop that monitors chats and replies."""
        logger.info("Auto-reply worker loop started")

        while self._running:
            try:
                # Check each monitored chat
                for chat_identifier in self._config.auto_reply_chats:
                    await self._process_chat(chat_identifier)

                # Sleep before next check
                await asyncio.sleep(5)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("Error in auto-reply worker: %s", e)
                await asyncio.sleep(10)

    async def _process_chat(self, chat_identifier: str) -> None:
        """
        Process a single chat for new messages.

        Args:
            chat_identifier: Chat username, ID, or link
        """
        try:
            # Get native client
            phones = list(self._pool._connected_phones())
            if not phones:
                return

            result = await self._pool.get_native_client_by_phone(phones[0])
            if not result:
                return

            client, _phone = result

            # Resolve chat entity
            try:
                entity = await client.get_entity(chat_identifier)
            except Exception:
                logger.warning("Could not resolve chat: %s", chat_identifier)
                return

            chat_id = entity.id

            # Get recent messages
            async for message in client.iter_messages(entity, limit=10):
                # Skip already processed
                if (chat_id, message.id) in self._processed_messages:
                    continue

                # Skip messages without text or from ourselves
                if not message.text or message.out:
                    self._processed_messages.add((chat_id, message.id))
                    continue

                # Create incoming message
                incoming = IncomingMessage(
                    chat_id=chat_id,
                    message_id=message.id,
                    sender_id=message.sender_id,
                    sender_username=getattr(message.sender, "username", None)
                    if message.sender
                    else None,
                    text=message.text,
                    timestamp=message.date,
                )

                # Check if this is a question we should answer
                if await self._should_answer(incoming):
                    await self._generate_and_send_reply(client, entity, incoming)

                # Mark as processed
                self._processed_messages.add((chat_id, message.id))

        except Exception as e:
            logger.error("Error processing chat %s: %s", chat_identifier, e)

    async def _should_answer(self, message: IncomingMessage) -> bool:
        """
        Determine if we should answer this message.

        Uses heuristics:
        - Contains question keywords
        - Ends with question mark
        - Not too short (at least 10 chars)
        """
        text_lower = message.text.lower().strip()

        # Skip very short messages
        if len(text_lower) < 10:
            return False

        # Check for question keywords
        for keyword in self._config.question_keywords:
            if keyword.lower() in text_lower:
                return True

        # Check for question patterns
        question_patterns = [
            r"\bкак\b",
            r"\bчто\b",
            r"\bпочему\b",
            r"\bзачем\b",
            r"\bкто\b",
            r"\bгде\b",
            r"\bкогда\b",
            r"\?$",
        ]

        for pattern in question_patterns:
            if re.search(pattern, text_lower):
                return True

        return False

    async def _generate_and_send_reply(
        self,
        client,
        chat_entity,
        incoming: IncomingMessage,
    ) -> None:
        """
        Generate answer and send reply to chat.

        Args:
            client: Telegram client
            chat_entity: Chat entity
            incoming: Incoming message
        """
        try:
            # Query NotebookLM
            logger.info("Querying NotebookLM for: %s", incoming.text[:100])
            answer = await self._notebooklm.chat(incoming.text)

            # Apply skills if configured (future enhancement)
            # processed_answer = await self._apply_skills(answer)

            processed_answer = answer

            # Send reply
            await client.send_message(
                chat_entity,
                processed_answer,
                reply_to=incoming.message_id,
            )

            logger.info(
                "Reply sent to chat %s, message %s",
                incoming.chat_id,
                incoming.message_id,
            )

        except Exception as e:
            logger.error("Failed to generate/send reply: %s", e)


class AutoReplyConfig(BaseModel):
    """Configuration model for auto-reply."""

    enabled: bool = False
    notebook_id: str | None = None
    monitored_chats: list[str] = []
    skills_chain: list[str] = []
    min_message_length: int = 10
    reply_delay_seconds: int = 2
