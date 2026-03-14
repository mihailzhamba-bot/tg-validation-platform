"""API routes for NotebookLM integration and auto-reply management."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from src.services.auto_reply_service import AutoReplyConfig
from src.services.notebooklm_service import NotebookLMConfig
from src.web import deps

router = APIRouter()
logger = logging.getLogger(__name__)


class NotebookLMStatusResponse(BaseModel):
    """Response model for NotebookLM status."""

    authenticated: bool
    enabled: bool
    notebook_id: str | None
    notebooks: list[dict]
    monitored_chats: list[str]


class ChatRequest(BaseModel):
    """Request model for chatting with NotebookLM."""

    question: str
    notebook_id: str | None = None


class ChatResponse(BaseModel):
    """Response model for NotebookLM chat."""

    success: bool
    answer: str | None = None
    error: str | None = None


class AutoReplyUpdateRequest(BaseModel):
    """Request model for updating auto-reply settings."""

    enabled: bool
    notebook_id: str | None = None
    monitored_chats: list[str]


@router.get("", response_class=HTMLResponse)
async def notebooklm_page(request: Request):
    """NotebookLM management page."""
    return deps.get_templates(request).TemplateResponse(
        request,
        "notebooklm.html",
        {
            "active_page": "notebooklm",
        },
    )


@router.get("/status")
async def get_status(request: Request) -> NotebookLMStatusResponse:
    """Get NotebookLM integration status."""
    container = deps.get_container(request)

    if container.notebooklm_service is None:
        return NotebookLMStatusResponse(
            authenticated=False,
            enabled=False,
            notebook_id=None,
            notebooks=[],
            monitored_chats=[],
        )

    try:
        authenticated = await container.notebooklm_service.is_authenticated()
        notebooks = [] if not authenticated else await container.notebooklm_service.get_notebooks()

        # Get config from settings
        enabled = await request.app.state.db.get_setting("notebooklm_enabled") == "true"
        notebook_id = await request.app.state.db.get_setting("notebooklm_notebook_id")
        monitored_chats_str = await request.app.state.db.get_setting("notebooklm_chats") or ""
        monitored_chats = [c.strip() for c in monitored_chats_str.split(",") if c.strip()]

        return NotebookLMStatusResponse(
            authenticated=authenticated,
            enabled=enabled,
            notebook_id=notebook_id,
            notebooks=notebooks,
            monitored_chats=monitored_chats,
        )
    except Exception as e:
        logger.error("Error getting NotebookLM status: %s", e)
        return NotebookLMStatusResponse(
            authenticated=False,
            enabled=False,
            notebook_id=None,
            notebooks=[],
            monitored_chats=[],
        )


@router.post("/chat")
async def chat(request: Request, body: ChatRequest) -> ChatResponse:
    """Ask a question to NotebookLM."""
    container = deps.get_container(request)

    if container.notebooklm_service is None:
        return ChatResponse(success=False, error="NotebookLM service not available")

    try:
        # Get notebook_id from request or settings
        notebook_id = body.notebook_id
        if not notebook_id:
            notebook_id = await request.app.state.db.get_setting("notebooklm_notebook_id")

        if not notebook_id:
            return ChatResponse(success=False, error="No notebook configured")

        answer = await container.notebooklm_service.chat(body.question, notebook_id)
        return ChatResponse(success=True, answer=answer)

    except Exception as e:
        logger.error("NotebookLM chat error: %s", e)
        return ChatResponse(success=False, error=str(e))


@router.post("/auto-reply")
async def update_auto_reply(request: Request, body: AutoReplyUpdateRequest) -> JSONResponse:
    """Update auto-reply settings."""
    db = deps.get_db(request)

    try:
        # Save settings to database
        await db.set_setting("notebooklm_enabled", "true" if body.enabled else "false")
        if body.notebook_id:
            await db.set_setting("notebooklm_notebook_id", body.notebook_id)
        await db.set_setting("notebooklm_chats", ",".join(body.monitored_chats))

        return JSONResponse({"success": True})

    except Exception as e:
        logger.error("Error updating auto-reply settings: %s", e)
        return JSONResponse({"success": False, "error": str(e)})


@router.post("/restart")
async def restart_auto_reply(request: Request) -> JSONResponse:
    """Restart auto-reply service with new settings."""
    container = deps.get_container(request)

    if container.auto_reply_service is None:
        return JSONResponse({"success": False, "error": "Auto-reply service not available"})

    try:
        # Stop and restart
        await container.auto_reply_service.stop()

        # Update config from database
        enabled = await request.app.state.db.get_setting("notebooklm_enabled") == "true"
        notebook_id = await request.app.state.db.get_setting("notebooklm_notebook_id")
        chats_str = await request.app.state.db.get_setting("notebooklm_chats") or ""

        container.auto_reply_service._config.enabled = enabled
        if notebook_id:
            container.auto_reply_service._notebooklm.set_default_notebook(notebook_id)
        container.auto_reply_service._config.auto_reply_chats = [
            c.strip() for c in chats_str.split(",") if c.strip()
        ]

        if enabled:
            await container.auto_reply_service.start()

        return JSONResponse({"success": True})

    except Exception as e:
        logger.error("Error restarting auto-reply service: %s", e)
        return JSONResponse({"success": False, "error": str(e)})
