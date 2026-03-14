"""Outreach sequence service for customer development.

This service manages multi-step outreach sequences, message personalization,
and automated follow-ups for lead engagement.
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta
from typing import Any

from src.config import load_config
from src.validation_models.outreach import (
    OutreachSequence,
    OutreachStep,
    OutreachStatus,
    MessageStatus,
    MessageType,
    OutreachTemplate,
    OutreachConfig,
    OutreachMessage,
    DEFAULT_OUTREACH_TEMPLATES,
)


class OutreachService:
    """Service for managing outreach sequences."""

    def __init__(self, db, safety_service, config: OutreachConfig | None = None):
        self._db = db
        self._safety = safety_service
        self._config = config or OutreachConfig()

    async def create_sequence(
        self,
        name: str,
        target_sender_id: int,
        template_name: str = "customer_discovery_3step",
        account_phone: str | None = None,
        start_delay_hours: int = 0,
        personalization_vars: dict | None = None,
    ) -> OutreachSequence:
        """Create a new outreach sequence from a template."""
        # Get template
        template = await self._get_template(template_name)
        if not template:
            template = DEFAULT_OUTREACH_TEMPLATES.get(template_name)
            if not template:
                raise ValueError(f"Template not found: {template_name}")

        steps_data = template.get("steps", [])

        # Create sequence
        from src.database.repositories.outreach import OutreachRepository
        repo = OutreachRepository(self._db)

        start_at = None
        if start_delay_hours > 0:
            start_at = (datetime.now() + timedelta(hours=start_delay_hours)).isoformat()

        seq_dict = await repo.create_sequence(
            name=name,
            target_sender_id=target_sender_id,
            account_phone=account_phone,
            template_type=template_name,
            start_at=start_at,
            description=template.get("description"),
        )

        # Create steps
        for i, step_data in enumerate(steps_data):
            delay_days = step_data.get("delay_days", 0)
            delay_hours = step_data.get("delay_hours", 0)

            # Calculate scheduled time
            scheduled_at = None
            if start_at:
                base = datetime.fromisoformat(start_at)
            else:
                base = datetime.now()

            scheduled_at = (base + timedelta(days=delay_days, hours=delay_hours)).isoformat()

            # Personalize template
            template_text = step_data.get("template", "")
            if personalization_vars:
                template_text = self._personalize_template(template_text, personalization_vars)

            await repo.create_step(
                sequence_id=seq_dict["id"],
                name=step_data.get("name", f"Step {i + 1}"),
                message_type=step_data.get("type", "follow_up"),
                template=template_text,
                step_order=i,
                delay_days=delay_days,
                delay_hours=delay_hours,
                scheduled_at=scheduled_at,
                requires_approval=self._config.require_approval_first_message and i == 0,
            )

        # Update step count
        await repo.update_sequence(seq_dict["id"], total_steps=len(steps_data))

        return OutreachSequence(**seq_dict)

    async def _get_template(self, name: str) -> dict | None:
        """Get a template from database."""
        from src.database.repositories.outreach import OutreachRepository

        repo = OutreachRepository(self._db)
        templates = await repo.get_templates()
        for t in templates:
            if t.get("name") == name:
                return t
        return None

    def _personalize_template(self, template: str, vars: dict) -> str:
        """Personalize a template with variables."""
        result = template
        for key, value in vars.items():
            placeholder = f"{{{key}}}"
            result = result.replace(placeholder, str(value))
        return result

    async def get_pending_steps(self, limit: int = 50) -> list[OutreachStep]:
        """Get steps that are ready to send."""
        from src.database.repositories.outreach import OutreachRepository

        repo = OutreachRepository(self._db)
        step_dicts = await repo.get_pending_steps(limit=limit)
        return [OutreachStep(**s) for s in step_dicts]

    async def process_pending_step(self, step_id: int) -> dict:
        """Process a pending outreach step - check safety and send or queue for approval."""
        from src.database.repositories.outreach import OutreachRepository

        repo = OutreachRepository(self._db)
        step_dict = await repo.get_step_by_id(step_id)
        if not step_dict:
            return {"error": "Step not found"}

        step = OutreachStep(**step_dict)
        sequence_dict = await repo.get_sequence_by_id(step.sequence_id)
        if not sequence_dict:
            return {"error": "Sequence not found"}

        sequence = OutreachSequence(**sequence_dict)

        # Check safety
        safety_check = await self._safety.check_can_send(
            account_phone=sequence.account_phone or "unknown",
            channel_id=sequence.target_channel_id,
            is_new_contact=True,  # Assume new contact for outreach
        )

        if not safety_check.is_allowed:
            # Rejection reason
            return {
                "action": "blocked",
                "reason": safety_check.rejection_reason,
                "suggested_delay": safety_check.suggested_delay_seconds,
            }

        # Analyze message safety
        safety_report = await self._safety.analyze_message_safety(
            message_text=step.template,
            target_channel_id=sequence.target_channel_id,
            account_phone=sequence.account_phone,
        )

        # Determine if approval needed
        needs_approval = (
            step.requires_approval or
            safety_report.risk_level.value in ["medium", "high"] or
            not safety_report.is_allowed
        )

        if needs_approval:
            # Add to approval queue
            from src.database.repositories.safety import SafetyRepository
            safety_repo = SafetyRepository(self._db)

            queue_id = await safety_repo.create_approval_queue_item(
                message_text=step.template,
                target_channel_id=sequence.target_channel_id,
                target_user_id=sequence.target_sender_id,
                account_phone=sequence.account_phone,
                sequence_id=sequence.id,
                step_id=step_id,
                spam_probability=safety_report.spam_probability,
                duplicate_probability=safety_report.duplicate_similarity,
                risk_level=safety_report.risk_level.value,
            )

            # Update step status
            await repo.update_step(step_id, status="approved" if safety_report.approval_status.value == "auto_approved" else "pending")

            return {
                "action": "queued_for_approval",
                "queue_id": queue_id,
                "safety_report": safety_report.model_dump(),
            }

        # Auto-approved - ready to send
        return {
            "action": "ready_to_send",
            "step_id": step_id,
            "sequence_id": sequence.id,
            "message": step.template,
            "target_sender_id": sequence.target_sender_id,
        }

    async def execute_step(self, step_id: int, send_func) -> dict:
        """Execute an outreach step by sending the message.

        Args:
            step_id: The step to execute
            send_func: Async function to send message (phone, user_id, text) -> telegram_message_id
        """
        from src.database.repositories.outreach import OutreachRepository

        repo = OutreachRepository(self._db)

        step_dict = await repo.get_step_by_id(step_id)
        if not step_dict:
            return {"error": "Step not found"}

        step = OutreachStep(**step_dict)
        sequence_dict = await repo.get_sequence_by_id(step.sequence_id)
        sequence = OutreachSequence(**sequence_dict)

        try:
            # Send the message
            telegram_msg_id = await send_func(
                sequence.account_phone,
                sequence.target_sender_id,
                step.template
            )

            # Mark as sent
            await repo.mark_step_sent(step_id, telegram_message_id=telegram_msg_id)

            # Record in outreach messages
            await repo.create_message(
                sequence_id=sequence.id,
                step_id=step_id,
                text=step.template,
                direction="outbound",
                sender_phone=sequence.account_phone,
                recipient_id=sequence.target_sender_id,
                telegram_message_id=telegram_msg_id,
            )

            # Update sequence metrics
            await repo.update_sequence_metrics(
                sequence.id,
                messages_sent=(sequence.messages_sent or 0) + 1,
            )

            # Record in safety service
            await self._safety.record_message_sent(
                account_phone=sequence.account_phone or "unknown",
                channel_id=sequence.target_channel_id,
                is_new_contact=True,
                telegram_message_id=telegram_msg_id,
            )

            return {
                "success": True,
                "step_id": step_id,
                "telegram_message_id": telegram_msg_id,
            }

        except Exception as e:
            await repo.update_step(step_id, status="failed", error_message=str(e))
            return {
                "success": False,
                "error": str(e),
                "step_id": step_id,
            }

    async def record_reply(
        self,
        sequence_id: int,
        step_id: int,
        reply_text: str,
        telegram_message_id: int | None = None,
    ) -> dict:
        """Record a reply to an outreach message."""
        from src.database.repositories.outreach import OutreachRepository

        repo = OutreachRepository(self._db)

        # Record as message
        await repo.create_message(
            sequence_id=sequence_id,
            step_id=step_id,
            text=reply_text,
            direction="inbound",
            recipient_id=None,  # We are the recipient
            telegram_message_id=telegram_message_id,
        )

        # Update step
        await repo.record_step_reply(step_id, reply_text, telegram_message_id)

        # Update sequence metrics
        seq = await repo.get_sequence_by_id(sequence_id)
        await repo.update_sequence_metrics(
            sequence_id,
            messages_replied=(seq.get("messages_replied", 0) + 1),
        )

        return {"success": True}

    async def get_sequence_status(self, sequence_id: int) -> dict:
        """Get the current status of an outreach sequence."""
        from src.database.repositories.outreach import OutreachRepository

        repo = OutreachRepository(self._db)

        seq_dict = await repo.get_sequence_by_id(sequence_id)
        steps = await repo.get_steps_for_sequence(sequence_id)
        messages = await repo.get_messages_for_sequence(sequence_id)

        return {
            **seq_dict,
            "steps": steps,
            "messages": messages,
            "progress": {
                "total": len(steps),
                "completed": sum(1 for s in steps if s.get("status") in ["sent", "delivered", "replied"]),
                "pending": sum(1 for s in steps if s.get("status") == "pending"),
                "failed": sum(1 for s in steps if s.get("status") == "failed"),
            },
        }

    async def create_custom_sequence(
        self,
        name: str,
        target_sender_id: int,
        steps: list[dict],
        account_phone: str | None = None,
    ) -> OutreachSequence:
        """Create a custom outreach sequence with defined steps."""
        from src.database.repositories.outreach import OutreachRepository

        repo = OutreachRepository(self._db)

        seq_dict = await repo.create_sequence(
            name=name,
            target_sender_id=target_sender_id,
            account_phone=account_phone,
            template_type="custom",
        )

        for i, step_data in enumerate(steps):
            delay_days = step_data.get("delay_days", 0)
            delay_hours = step_data.get("delay_hours", 0)

            # Calculate scheduled time
            base = datetime.now()
            scheduled_at = (base + timedelta(days=delay_days, hours=delay_hours)).isoformat()

            await repo.create_step(
                sequence_id=seq_dict["id"],
                name=step_data.get("name", f"Step {i + 1}"),
                message_type=step_data.get("type", "follow_up"),
                template=step_data.get("template", ""),
                step_order=i,
                delay_days=delay_days,
                delay_hours=delay_hours,
                scheduled_at=scheduled_at,
                personalization_vars=step_data.get("personalization_vars"),
                requires_approval=step_data.get("requires_approval", False),
            )

        await repo.update_sequence(seq_dict["id"], total_steps=len(steps))

        return OutreachSequence(**seq_dict)

    async def save_template(
        self,
        name: str,
        steps: list[dict],
        category: str = "customer_dev",
        description: str | None = None,
    ) -> OutreachTemplate:
        """Save an outreach template for reuse."""
        from src.database.repositories.outreach import OutreachRepository

        repo = OutreachRepository(self._db)
        template_dict = await repo.save_template(
            name=name,
            steps=steps,
            category=category,
            description=description,
        )

        return OutreachTemplate(**template_dict)

    async def get_templates(self, category: str | None = None) -> list[OutreachTemplate]:
        """Get available outreach templates."""
        from src.database.repositories.outreach import OutreachRepository

        repo = OutreachRepository(self._db)
        template_dicts = await repo.get_templates(category=category)

        # Add default templates
        all_templates = []
        for t_dict in template_dicts:
            all_templates.append(OutreachTemplate(**t_dict))

        # Add built-in templates
        for name, template in DEFAULT_OUTREACH_TEMPLATES.items():
            if not any(t.name == name for t in all_templates):
                all_templates.append(OutreachTemplate(
                    name=name,
                    description=template.get("description"),
                    category="customer_dev",
                    steps=template.get("steps", []),
                ))

        return all_templates

    async def pause_sequence(self, sequence_id: int) -> dict:
        """Pause an active sequence."""
        from src.database.repositories.outreach import OutreachRepository

        repo = OutreachRepository(self._db)
        result = await repo.update_sequence(sequence_id, status="paused")
        return result

    async def resume_sequence(self, sequence_id: int) -> dict:
        """Resume a paused sequence."""
        from src.database.repositories.outreach import OutreachRepository

        repo = OutreachRepository(self._db)
        result = await repo.update_sequence(sequence_id, status="running")
        return result

    async def cancel_sequence(self, sequence_id: int) -> dict:
        """Cancel a sequence."""
        from src.database.repositories.outreach import OutreachRepository

        repo = OutreachRepository(self._db)
        result = await repo.update_sequence(sequence_id, status="cancelled")
        return result

    async def get_active_sequences(self, account_phone: str | None = None) -> list[OutreachSequence]:
        """Get all active (running/scheduled) sequences."""
        from src.database.repositories.outreach import OutreachRepository

        repo = OutreachRepository(self._db)
        seq_dicts = await repo.get_sequences(
            status="running",
            account_phone=account_phone,
        )

        return [OutreachSequence(**s) for s in seq_dicts]
