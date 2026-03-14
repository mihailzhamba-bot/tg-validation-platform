from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import AsyncGenerator

from src.config import AppConfig
from src.database import Database

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = (
    "Ты — аналитический ассистент для работы с данными из Telegram-каналов.\n"
    "Используй доступные инструменты для поиска сообщений и получения списка каналов.\n"
    "Основной use-case: анализ вопросов и ответов из каналов для создания учебного курса.\n"
    "Отвечай на русском языке. Будь точным и структурированным."
)

_GLIM_MODELS = {
    "glm-5",
    "glm-5-plus",
    "glm-5-flash",
}


class ZaiBackend:
    """Backend for Z.AI (Zhipu AI) GLM models."""

    def __init__(self, db: Database, config: AppConfig) -> None:
        self._db = db
        self._config = config
        self._client = None

    def initialize(self) -> None:
        """Initialize the ZhipuAI client."""
        try:
            import zhipuai

            api_key = self._config.agent.zai_api_key or os.environ.get("ZAI_API_KEY", "").strip()
            if not api_key:
                logger.warning("Z.AI backend: no API key configured")
                return

            self._client = zhipuai.ZhipuAI(api_key=api_key)
            logger.info("Z.AI backend initialized")
        except ImportError as exc:
            logger.warning("Z.AI backend failed: zhipuai package not installed (%s)", exc)
            raise RuntimeError("zhipuai не установлен. Установите: pip install zhipuai>=2.1.0") from exc
        except Exception as exc:
            logger.warning("Z.AI backend initialization failed: %s", exc)
            raise

    @property
    def available(self) -> bool:
        """Check if Z.AI backend is available."""
        return bool(
            self._config.agent.zai_api_key
            or os.environ.get("ZAI_API_KEY", "").strip()
        )

    async def _search_messages_tool(self, query_text: str, limit: int = 20) -> str:
        """Search recent Telegram messages by free-text query and return short previews."""
        try:
            messages, total = await self._db.search_messages(query_text, limit=limit)
        except Exception as exc:
            logger.warning("Z.AI search_messages tool failed: %s", exc)
            return "Поиск сообщений временно недоступен из-за внутренней ошибки."

        if not messages:
            return f"Ничего не найдено по запросу: {query_text}"

        lines = [f"Найдено {total} сообщений по запросу '{query_text}'. Топ результатов:"]
        for message in messages:
            preview = (message.text or "").replace("\n", " ")[:200]
            lines.append(
                f"- [{message.date}] channel_id={message.channel_id} "
                f"message_id={message.message_id}: {preview}"
            )
        return "\n".join(lines)

    async def _get_channels_tool(self) -> str:
        """List active Telegram channels that are available to the agent."""
        try:
            channels = await self._db.get_channels(active_only=True, include_filtered=False)
        except Exception as exc:
            logger.warning("Z.AI get_channels tool failed: %s", exc)
            return "Список активных каналов временно недоступен из-за внутренней ошибки."
        if not channels:
            return "Активные каналы не найдены."
        lines = ["Активные каналы:"]
        for channel in channels[:200]:
            title = channel.title or str(channel.channel_id)
            lines.append(
                f"- channel_id={channel.channel_id}, title={title}, type={channel.channel_type}"
            )
        return "\n".join(lines)

    async def _execute_tools(self, prompt: str) -> tuple[str, list[str]]:
        """Simple tool execution for function calling.

        Parses the prompt for tool calls and executes them.
        Returns (augmented_prompt, tool_results).
        """
        tool_results = []
        augmented_prompt = prompt

        # Check if prompt mentions search or channels
        prompt_lower = prompt.lower()

        if "search_messages" in prompt_lower or ("поиск" in prompt_lower and "сообщен" in prompt_lower):
            # Extract query from prompt
            import re

            query_match = re.search(r'query["\']?\s*[:=]\s*["\']([^"\']+)["\']', prompt, re.IGNORECASE)
            if query_match:
                query = query_match.group(1)
            else:
                # Fallback: try to find the search term in Russian
                query_match = re.search(r'поиск\s+["\']?([^"\']+)["\']?', prompt, re.IGNORECASE)
                query = query_match.group(1) if query_match else prompt[:100]

            result = await self._search_messages_tool(query)
            tool_results.append(result)
            augmented_prompt = f"{prompt}\n\nРезультаты поиска сообщений:\n{result}"

        if "get_channels" in prompt_lower or "канал" in prompt_lower or "channel" in prompt_lower:
            result = await self._get_channels_tool()
            tool_results.append(result)
            augmented_prompt = f"{prompt}\n\nСписок каналов:\n{result}"

        return augmented_prompt, tool_results

    async def chat_stream(
        self,
        *,
        thread_id: int,
        prompt: str,
        stats: dict,
        model: str | None,
        queue: asyncio.Queue[str | None],
    ) -> None:
        """Stream chat completion from Z.AI."""
        del thread_id, stats

        if self._client is None:
            raise RuntimeError("Z.AI client не инициализирован. Проверьте ZAI_API_KEY.")

        resolved_model = model or self._config.agent.zai_model or "glm-5"

        # Execute tools if mentioned in prompt
        augmented_prompt, tool_results = await self._execute_tools(prompt)
        final_prompt = augmented_prompt

        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": final_prompt},
        ]

        logger.info("Z.AI calling model %s", resolved_model)

        try:
            response = self._client.chat.completions.create(
                model=resolved_model,
                messages=messages,
                stream=True,
            )
        except Exception as exc:
            logger.error("Z.AI API error: %s", exc)
            raise RuntimeError(f"Ошибка Z.AI API: {exc}") from exc

        full_text = ""

        try:
            for chunk in response:
                if chunk.choices:
                    delta = chunk.choices[0].delta
                    if hasattr(delta, "content") and delta.content:
                        full_text += delta.content
                        chunk_payload = json.dumps({"text": delta.content}, ensure_ascii=False)
                        await queue.put(f"data: {chunk_payload}\n\n")
        except Exception as exc:
            logger.warning("Z.AI stream interrupted: %s", exc)
            # Still send done if we have partial content
            if full_text:
                done_payload = json.dumps(
                    {"done": True, "full_text": full_text, "backend": "zai", "model": resolved_model},
                    ensure_ascii=False,
                )
                await queue.put(f"data: {done_payload}\n\n")
            raise

        done_payload = json.dumps(
            {"done": True, "full_text": full_text, "backend": "zai", "model": resolved_model},
            ensure_ascii=False,
        )
        await queue.put(f"data: {done_payload}\n\n")
