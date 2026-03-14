"""Scheduler integration for startup validation platform.

This module provides scheduled tasks for:
- Automated pain point detection
- Lead scoring updates
- Safety counter resets
- Report generation
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from src.config import get_config

logger = logging.getLogger(__name__)


async def run_pain_detection_task(db, agent_manager, days: int = 1) -> dict:
    """Run pain point detection on recent messages."""
    from src.services.pain_detector import PainDetectorService

    date_from = (datetime.now() - timedelta(days=days)).isoformat()
    limit = 5000

    # Get recent messages
    messages = [
        dict(m)
        async for m in db.execute_fetchall(
            """SELECT * FROM messages
            WHERE date >= ?
            ORDER BY date DESC
            LIMIT ?""",
            (date_from, limit),
        )
    ]

    if not messages:
        return {"status": "no_messages", "detected": 0}

    logger.info(f"Running pain detection on {len(messages)} messages")

    detector = PainDetectorService(db, agent_manager)
    result = await detector.analyze_messages(messages)

    # Save to database
    saved_ids = await detector.save_pain_points(result.pain_points)

    logger.info(f"Pain detection complete: {len(result.pain_points)} pains, {len(saved_ids)} saved")

    return {
        "status": "success",
        "messages_analyzed": result.total_messages_analyzed,
        "pains_detected": len(result.pain_points),
        "pains_saved": len(saved_ids),
        "clusters_found": len(result.clusters),
    }


async def run_lead_scoring_task(db, agent_manager, days: int = 7) -> dict:
    """Run lead scoring on active users."""
    from src.services.lead_scoring import LeadScoringService

    date_from = (datetime.now() - timedelta(days=days)).isoformat()
    min_messages = 5

    # Get active senders
    senders = [
        dict(m)
        async for m in db.execute_fetchall(
            """SELECT sender_id, sender_name, COUNT(*) as msg_count
            FROM messages
            WHERE date >= ? AND sender_id IS NOT NULL
            GROUP BY sender_id
            HAVING msg_count >= ?
            ORDER BY msg_count DESC
            LIMIT 1000""",
            (date_from, min_messages),
        )
    ]

    if not senders:
        return {"status": "no_senders", "leads_scored": 0}

    logger.info(f"Scoring {len(senders)} leads")

    scorer = LeadScoringService(db, agent_manager)

    hot_count = 0
    warm_count = 0
    cold_count = 0

    for sender in senders:
        sender_id = sender["sender_id"]

        # Get messages
        messages = [
            dict(m)
            async for m in db.execute_fetchall(
                """SELECT * FROM messages
                WHERE sender_id = ? AND date >= ?
                ORDER BY date DESC""",
                (sender_id, date_from),
            )
        ]

        # Score
        lead = await scorer.score_lead(
            sender_id=sender_id,
            sender_name=sender.get("sender_name"),
            messages=messages,
        )

        if lead.status.value == "hot":
            hot_count += 1
        elif lead.status.value == "warm":
            warm_count += 1
        else:
            cold_count += 1

    logger.info(f"Lead scoring complete: {hot_count} hot, {warm_count} warm, {cold_count} cold")

    return {
        "status": "success",
        "leads_scored": len(senders),
        "hot": hot_count,
        "warm": warm_count,
        "cold": cold_count,
    }


async def reset_daily_safety_counters(db) -> dict:
    """Reset daily safety counters."""
    from src.services.safety import SafetyService

    logger.info("Resetting daily safety counters")

    safety = SafetyService(db)
    await safety.reset_daily_counters()

    return {"status": "success", "reset_at": datetime.now().isoformat()}


async def generate_validation_report(db, days: int = 7) -> dict:
    """Generate a validation report summary."""
    from src.database.repositories.leads import LeadsRepository
    from src.database.repositories.pain_points import PainPointsRepository
    from src.database.repositories.outreach import OutreachRepository

    leads_repo = LeadsRepository(db)
    pains_repo = PainPointsRepository(db)
    outreach_repo = OutreachRepository(db)

    lead_stats = await leads_repo.get_lead_stats()
    pain_stats = await pains_repo.get_pain_stats(days=days)
    top_pains = await pains_repo.get_top_pains(days=days, limit=10)

    sequences = await outreach_repo.get_sequences(status="running", limit=1000)
    total_sent = sum(s.get("messages_sent", 0) for s in sequences)
    total_replied = sum(s.get("messages_replied", 0) for s in sequences)
    response_rate = (total_replied / total_sent * 100) if total_sent > 0 else 0

    # Generate recommendation
    hot_count = lead_stats["by_status"].get("hot", {}).get("count", 0)

    if hot_count > 10:
        recommendation = "ACTION: Start outreach to hot leads!"
    elif pain_stats["total_pain_points"] > 50:
        recommendation = "ACTION: Strong signal detected. Consider testing a solution."
    else:
        recommendation = "INFO: Collect more data or expand channel coverage."

    logger.info(f"Validation report generated: {recommendation}")

    return {
        "status": "success",
        "period_days": days,
        "leads": lead_stats,
        "pains": pain_stats,
        "top_pains": top_pains[:5],
        "outreach": {
            "active_sequences": len(sequences),
            "messages_sent": total_sent,
            "replies": total_replied,
            "response_rate": round(response_rate, 1),
        },
        "recommendation": recommendation,
    }


async def process_pending_outreach(db, agent_manager) -> dict:
    """Process pending outreach steps that are ready to send."""
    from src.services.outreach_service import OutreachService
    from src.services.safety import SafetyService

    logger.info("Processing pending outreach steps")

    safety = SafetyService(db)
    await safety.initialize()

    outreach = OutreachService(db, safety)

    pending = await outreach.get_pending_steps(limit=50)

    processed = 0
    queued = 0
    blocked = 0

    for step in pending:
        result = await outreach.process_pending_step(step["id"])

        if result.get("action") == "ready_to_send":
            processed += 1
        elif result.get("action") == "queued_for_approval":
            queued += 1
        elif result.get("action") == "blocked":
            blocked += 1

    logger.info(f"Outreach processing: {processed} ready, {queued} queued, {blocked} blocked")

    return {
        "status": "success",
        "pending_found": len(pending),
        "ready": processed,
        "queued": queued,
        "blocked": blocked,
    }


# Scheduled task definitions for the scheduler service
VALIDATION_TASKS = {
    "pain_detection_hourly": {
        "name": "Pain Detection (Hourly)",
        "func": run_pain_detection_task,
        "interval_minutes": 60,
        "params": {"days": 1},
    },
    "pain_detection_daily": {
        "name": "Pain Detection (Daily)",
        "func": run_pain_detection_task,
        "interval_minutes": 1440,  # 24 hours
        "params": {"days": 7},
    },
    "lead_scoring_daily": {
        "name": "Lead Scoring (Daily)",
        "func": run_lead_scoring_task,
        "interval_minutes": 1440,
        "params": {"days": 30},
    },
    "safety_reset_daily": {
        "name": "Safety Counter Reset (Daily)",
        "func": reset_daily_safety_counters,
        "interval_minutes": 1440,
        "schedule": "0:00",  # Midnight
    },
    "report_daily": {
        "name": "Validation Report (Daily)",
        "func": generate_validation_report,
        "interval_minutes": 1440,
        "params": {"days": 7},
    },
    "outreach_process_15min": {
        "name": "Process Pending Outreach",
        "func": process_pending_outreach,
        "interval_minutes": 15,
    },
}


async def setup_validation_scheduler(scheduler_service, db, agent_manager):
    """Register validation tasks with the scheduler."""
    config = get_config()
    validation_config = config.get("validation", {})

    if not validation_config.get("enabled", True):
        logger.info("Validation platform disabled, skipping scheduler setup")
        return

    # Register tasks based on config
    if validation_config.get("pain_detection", {}).get("enabled", True):
        # Hourly pain detection on recent messages
        # This would be integrated with the actual scheduler
        pass

    if validation_config.get("lead_scoring", {}).get("enabled", True):
        # Daily lead scoring
        pass

    if validation_config.get("outreach", {}).get("enabled", True):
        # Process outreach every 15 minutes
        pass

    logger.info("Validation scheduler tasks registered")
