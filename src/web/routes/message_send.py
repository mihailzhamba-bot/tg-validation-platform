"""API routes for sending messages to Telegram channels/chats."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from src.services.message_send_service import MessageSendService
from src.web import deps

router = APIRouter()
logger = logging.getLogger(__name__)


class SendMessageRequest(BaseModel):
    """Request model for sending a message."""

    channel_id: int
    text: str
    reply_to: int | None = None


class SendMessageResponse(BaseModel):
    """Response model for sent message."""

    success: bool
    message_id: int | None = None
    error: str | None = None


@router.get("/accounts")
async def get_available_accounts(request: Request):
    """Get list of available accounts for sending messages."""
    pool = deps.get_pool(request)
    phones = list(pool._connected_phones())
    return {"accounts": phones}


@router.post("/send")
async def send_message(request: Request, body: SendMessageRequest) -> SendMessageResponse:
    """
    Send a text message to a Telegram channel or chat.

    Args:
        request: FastAPI request
        body: Message send request with channel_id, text, and optional reply_to

    Returns:
        SendMessageResponse with success status, message_id, or error
    """
    if not body.text or not body.text.strip():
        return SendMessageResponse(success=False, error="Message text cannot be empty")

    db = deps.get_db(request)
    pool = deps.get_pool(request)

    # Get channel info
    channel = await db.get_channel_by_channel_id(body.channel_id)
    if channel is None:
        return SendMessageResponse(success=False, error=f"Channel {body.channel_id} not found in database")

    # Get available account
    phones = list(pool._connected_phones())
    if not phones:
        return SendMessageResponse(success=False, error="No active Telegram accounts")

    phone = phones[0]  # Use first available account

    # Create service and send
    service = MessageSendService(pool)

    try:
        message_id = await service.send_message(
            phone=phone,
            target_dialog_id=body.channel_id,
            target_type=channel.channel_type,
            text=body.text.strip(),
            reply_to=body.reply_to,
        )
        logger.info(
            "Message sent via API: channel=%s, phone=%s, msg_id=%s",
            body.channel_id,
            phone,
            message_id,
        )
        return SendMessageResponse(success=True, message_id=message_id)

    except RuntimeError as e:
        logger.error("Runtime error sending message: %s", e)
        return SendMessageResponse(success=False, error=str(e))
    except Exception as e:
        logger.exception("Failed to send message: %s", e)
        return SendMessageResponse(success=False, error=f"Failed to send: {str(e)}")
