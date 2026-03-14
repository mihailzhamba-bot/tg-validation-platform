"""API routes for startup validation platform."""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import Request, Response
from pydantic import BaseModel


class SafetyCheckRequest(BaseModel):
    account_phone: str
    channel_id: int | None = None
    is_new_contact: bool = False


class PainAnalysisRequest(BaseModel):
    channel_ids: list[int] | None = None
    days: int = 7
    limit: int = 1000


async def api_safety_check(request: Request, data: SafetyCheckRequest) -> Response:
    """Check if a message can be sent based on safety rules."""
    from src.services.safety import SafetyService
    import json

    safety = SafetyService(request.app.state.db)
    await safety.initialize()

    check = await safety.check_can_send(
        account_phone=data.account_phone,
        channel_id=data.channel_id,
        is_new_contact=data.is_new_contact,
    )

    return Response(
        content=json.dumps(check.model_dump()),
        media_type="application/json",
    )


async def api_pain_analyze(request: Request, data: PainAnalysisRequest) -> Response:
    """Analyze messages for pain points."""
    from src.services.pain_detector import PainDetectorService
    import json

    db = request.app.state.db

    # Get messages to analyze
    date_from = (datetime.now() - timedelta(days=data.days)).isoformat()

    if data.channel_ids:
        placeholders = ",".join("?" * len(data.channel_ids))
        query = f"""SELECT * FROM messages
        WHERE channel_id IN ({placeholders})
        AND date >= ?
        ORDER BY date DESC
        LIMIT ?"""
        params = [*data.channel_ids, date_from, data.limit]
    else:
        query = """SELECT * FROM messages
        WHERE date >= ?
        ORDER BY date DESC
        LIMIT ?"""
        params = [date_from, data.limit]

    messages = [dict(m) async for m in db.execute_fetchall(query, params)]

    # Run analysis
    pain_detector = PainDetectorService(
        db,
        request.app.state.agent_manager,
    )

    result = await pain_detector.analyze_messages(messages)

    return Response(
        content=json.dumps(result.model_dump()),
        media_type="application/json",
    )


async def api_outreach_pause(request: Request, sequence_id: int) -> Response:
    """Pause an outreach sequence."""
    from src.services.outreach_service import OutreachService
    import json

    service = OutreachService(
        request.app.state.db,
        None,  # Safety service would be injected properly
    )

    result = await service.pause_sequence(sequence_id)

    return Response(
        content=json.dumps(result),
        media_type="application/json",
    )


async def api_outreach_resume(request: Request, sequence_id: int) -> Response:
    """Resume a paused sequence."""
    from src.services.outreach_service import OutreachService
    import json

    service = OutreachService(
        request.app.state.db,
        None,
    )

    result = await service.resume_sequence(sequence_id)

    return Response(
        content=json.dumps(result),
        media_type="application/json",
    )


async def api_safety_approve(request: Request, queue_id: int) -> Response:
    """Approve a pending message."""
    from src.database.repositories.safety import SafetyRepository
    import json

    repo = SafetyRepository(request.app.state.db)
    await repo.update_approval_status(queue_id, "approved", "api_user")

    return Response(
        content=json.dumps({"success": True}),
        media_type="application/json",
    )


async def api_safety_reject(request: Request, queue_id: int) -> Response:
    """Reject a pending message."""
    from src.database.repositories.safety import SafetyRepository
    import json

    body = await request.json()
    reason = body.get("reason", "Rejected via API")

    repo = SafetyRepository(request.app.state.db)
    await repo.update_approval_status(queue_id, "rejected", "api_user", reason)

    return Response(
        content=json.dumps({"success": True}),
        media_type="application/json",
    )


def register_validation_api_routes(app):
    """Register validation API routes."""
    from fastapi import APIRouter

    router = APIRouter()

    router.add_api_route(
        "/api/validation/safety/check",
        lambda r, d: api_safety_check(r, SafetyCheckRequest(**d)),
        methods=["POST"],
    )

    router.add_api_route(
        "/api/validation/pains/analyze",
        lambda r, d: api_pain_analyze(r, PainAnalysisRequest(**d)),
        methods=["POST"],
    )

    router.add_api_route(
        "/api/validation/outreach/{sequence_id:int}/pause",
        lambda r, sid: api_outreach_pause(r, sid),
        methods=["POST"],
    )

    router.add_api_route(
        "/api/validation/outreach/{sequence_id:int}/resume",
        lambda r, sid: api_outreach_resume(r, sid),
        methods=["POST"],
    )

    router.add_api_route(
        "/api/validation/safety/approve/{queue_id:int}",
        lambda r, qid: api_safety_approve(r, qid),
        methods=["POST"],
    )

    router.add_api_route(
        "/api/validation/safety/reject/{queue_id:int}",
        lambda r, qid: api_safety_reject(r, qid),
        methods=["POST"],
    )

    app.include_router(router)
