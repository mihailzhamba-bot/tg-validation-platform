"""NotebookLM service for querying knowledge base and generating responses."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# NotebookLM storage path
NOTEBOOKLM_STORAGE_PATH = Path.home() / ".notebooklm-py"


class NotebookLMService:
    """
    Service for interacting with Google NotebookLM via notebooklm-py.

    Provides chat capabilities with user's knowledge sources stored in NotebookLM.
    """

    def __init__(self, notebook_id: str | None = None):
        """
        Initialize NotebookLM service.

        Args:
            notebook_id: Default notebook ID to query. Can be overridden per request.
        """
        self._notebook_id = notebook_id
        self._client = None

    async def _get_client(self):
        """Get or create NotebookLM client."""
        if self._client is None:
            try:
                from notebooklm import NotebookLMClient

                # Try to use stored credentials
                storage_path = NOTEBOOKLM_STORAGE_PATH
                if storage_path.exists():
                    self._client = await NotebookLMClient.from_storage()
                    logger.info("NotebookLM client loaded from storage")
                else:
                    logger.warning(
                        "NotebookLM credentials not found. Run 'notebooklm login' first."
                    )
                    raise RuntimeError("NotebookLM not authenticated")
            except ImportError:
                logger.error("notebooklm-py not installed. Run: pip install notebooklm-py")
                raise RuntimeError("notebooklm-py not installed")
            except Exception as e:
                logger.error("Failed to initialize NotebookLM client: %s", e)
                raise

        return self._client

    async def chat(
        self,
        question: str,
        notebook_id: str | None = None,
    ) -> str:
        """
        Ask a question to NotebookLM and get the answer.

        Args:
            question: The question to ask
            notebook_id: Override default notebook ID

        Returns:
            The answer from NotebookLM

        Raises:
            RuntimeError: If client is not initialized or query fails
        """
        client = await self._get_client()

        # Use provided notebook_id or fall back to default
        target_notebook = notebook_id or self._notebook_id
        if not target_notebook:
            raise ValueError("No notebook_id provided and no default notebook_id set")

        try:
            result = await client.chat.ask(target_notebook, question)
            return result.answer
        except Exception as e:
            logger.error("NotebookLM query failed: %s", e)
            raise RuntimeError(f"NotebookLM query failed: {e}")

    async def get_notebooks(self) -> list[dict[str, Any]]:
        """
        Get list of available notebooks.

        Returns:
            List of notebooks with id, title, and metadata
        """
        client = await self._get_client()

        try:
            notebooks = await client.notebooks.list()
            return [
                {
                    "id": nb.get("id") or nb.get("name"),  # API may return different field names
                    "title": nb.get("title") or nb.get("name", "Unknown"),
                }
                for nb in notebooks
            ]
        except Exception as e:
            logger.error("Failed to list notebooks: %s", e)
            return []

    async def is_authenticated(self) -> bool:
        """Check if NotebookLM is authenticated."""
        try:
            await self._get_client()
            return True
        except Exception:
            return False

    def set_default_notebook(self, notebook_id: str) -> None:
        """Set the default notebook ID for queries."""
        self._notebook_id = notebook_id


class NotebookLMConfig:
    """Configuration for NotebookLM integration."""

    def __init__(
        self,
        enabled: bool = False,
        default_notebook_id: str | None = None,
        auto_reply_chats: list[str] | None = None,
        skills_chain: list[str] | None = None,
        question_keywords: list[str] | None = None,
    ):
        self.enabled = enabled
        self.default_notebook_id = default_notebook_id
        self.auto_reply_chats = auto_reply_chats or []
        self.skills_chain = skills_chain or []
        self.question_keywords = question_keywords or [
            "как",
            "что",
            "почему",
            "зачем",
            "когда",
            "где",
            "кто",
            "?",
            "помощь",
            "подскажи",
            "знаешь",
            "there",
        ]
