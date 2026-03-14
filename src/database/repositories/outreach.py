"""Repository for outreach sequence data."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any


class OutreachRepository:
    """Repository for outreach sequence operations."""

    def __init__(self, db):
        self._db = db

    async def create_sequence(
        self,
        name: str,
        target_lead_id: int | None = None,
        target_sender_id: int | None = None,
        target_channel_id: int | None = None,
        account_phone: str | None = None,
        template_type: str = "customer_dev",
        pain_point_id: int | None = None,
        start_at: str | None = None,
        **kwargs
    ) -> dict:
        """Create a new outreach sequence."""
        cur = await self._db.execute(
            """INSERT INTO outreach_sequences (
                name, target_lead_id, target_sender_id, target_channel_id,
                account_phone, template_type, pain_point_id, start_at,
                description, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                name, target_lead_id, target_sender_id, target_channel_id,
                account_phone, template_type, pain_point_id, start_at,
                kwargs.get("description"), kwargs.get("status", "draft"),
                datetime.now().isoformat(), datetime.now().isoformat()
            )
        )
        await self._db.commit()

        return await self.get_sequence_by_id(cur.lastrowid)

    async def get_sequence_by_id(self, sequence_id: int) -> dict | None:
        """Get a sequence by ID."""
        cur = await self._db.execute(
            "SELECT * FROM outreach_sequences WHERE id = ?",
            (sequence_id,)
        )
        row = await cur.fetchone()
        if not row:
            return None
        return self._row_to_sequence_dict(row)

    async def get_sequences(
        self,
        status: str | None = None,
        target_lead_id: int | None = None,
        account_phone: str | None = None,
        limit: int = 50,
    ) -> list[dict]:
        """Get sequences with filtering."""
        query = "SELECT * FROM outreach_sequences WHERE 1=1"
        params = []

        if status:
            query += " AND status = ?"
            params.append(status)

        if target_lead_id:
            query += " AND target_lead_id = ?"
            params.append(target_lead_id)

        if account_phone:
            query += " AND account_phone = ?"
            params.append(account_phone)

        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        cur = await self._db.execute(query, params)
        rows = await cur.fetchall()
        return [self._row_to_sequence_dict(row) for row in rows]

    async def update_sequence(
        self,
        sequence_id: int,
        **updates
    ) -> dict | None:
        """Update a sequence."""
        set_clauses = []
        values = []

        for key, value in updates.items():
            set_clauses.append(f"{key} = ?")
            values.append(value)

        set_clauses.append("updated_at = ?")
        values.append(datetime.now().isoformat())
        values.append(sequence_id)

        await self._db.execute(
            f"UPDATE outreach_sequences SET {', '.join(set_clauses)} WHERE id = ?",
            values
        )
        await self._db.commit()

        return await self.get_sequence_by_id(sequence_id)

    async def update_sequence_metrics(
        self,
        sequence_id: int,
        messages_sent: int | None = None,
        messages_replied: int | None = None,
    ) -> dict | None:
        """Update sequence metrics and recalculate response rate."""
        seq = await self.get_sequence_by_id(sequence_id)
        if not seq:
            return None

        if messages_sent is not None:
            seq["messages_sent"] = messages_sent
        if messages_replied is not None:
            seq["messages_replied"] = messages_replied

        response_rate = (
            (seq["messages_replied"] / seq["messages_sent"] * 100)
            if seq["messages_sent"] > 0 else 0.0
        )

        return await self.update_sequence(
            sequence_id,
            messages_sent=seq["messages_sent"],
            messages_replied=seq["messages_replied"],
            response_rate=response_rate
        )

    async def create_step(
        self,
        sequence_id: int,
        name: str,
        message_type: str,
        template: str,
        step_order: int = 0,
        delay_days: int = 0,
        delay_hours: int = 0,
        personalization_vars: dict | None = None,
        requires_approval: bool = False,
        scheduled_at: str | None = None,
    ) -> dict:
        """Create a new outreach step."""
        cur = await self._db.execute(
            """INSERT INTO outreach_steps (
                sequence_id, step_order, name, message_type, delay_days, delay_hours,
                template, personalization_vars, requires_approval, scheduled_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                sequence_id, step_order, name, message_type, delay_days, delay_hours,
                template, json.dumps(personalization_vars or {}),
                1 if requires_approval else 0, scheduled_at
            )
        )
        await self._db.commit()

        return await self.get_step_by_id(cur.lastrowid)

    async def get_step_by_id(self, step_id: int) -> dict | None:
        """Get a step by ID."""
        cur = await self._db.execute(
            "SELECT * FROM outreach_steps WHERE id = ?",
            (step_id,)
        )
        row = await cur.fetchone()
        if not row:
            return None
        return self._row_to_step_dict(row)

    async def get_steps_for_sequence(self, sequence_id: int) -> list[dict]:
        """Get all steps for a sequence."""
        cur = await self._db.execute(
            "SELECT * FROM outreach_steps WHERE sequence_id = ? ORDER BY step_order ASC",
            (sequence_id,)
        )
        rows = await cur.fetchall()
        return [self._row_to_step_dict(row) for row in rows]

    async def get_pending_steps(self, limit: int = 50) -> list[dict]:
        """Get steps that are pending and ready to send."""
        now = datetime.now().isoformat()
        cur = await self._db.execute(
            """SELECT s.* FROM outreach_steps s
            INNER JOIN outreach_sequences seq ON s.sequence_id = seq.id
            WHERE s.status = 'pending'
                AND s.scheduled_at IS NOT NULL
                AND s.scheduled_at <= ?
                AND seq.status IN ('running', 'scheduled')
            ORDER BY s.scheduled_at ASC
            LIMIT ?""",
            (now, limit)
        )
        rows = await cur.fetchall()
        return [self._row_to_step_dict(row) for row in rows]

    async def update_step(
        self,
        step_id: int,
        **updates
    ) -> dict | None:
        """Update a step."""
        set_clauses = []
        values = []

        for key, value in updates.items():
            if key == "personalization_vars":
                value = json.dumps(value)
            if isinstance(value, bool):
                value = 1 if value else 0
            set_clauses.append(f"{key} = ?")
            values.append(value)

        if not set_clauses:
            return await self.get_step_by_id(step_id)

        values.append(step_id)

        await self._db.execute(
            f"UPDATE outreach_steps SET {', '.join(set_clauses)} WHERE id = ?",
            values
        )
        await self._db.commit()

        return await self.get_step_by_id(step_id)

    async def mark_step_sent(
        self,
        step_id: int,
        telegram_message_id: int | None = None,
    ) -> dict | None:
        """Mark a step as sent."""
        return await self.update_step(
            step_id,
            status="sent",
            sent_at=datetime.now().isoformat(),
        )

    async def mark_step_delivered(self, step_id: int) -> dict | None:
        """Mark a step as delivered."""
        return await self.update_step(
            step_id,
            status="delivered",
            delivered_at=datetime.now().isoformat(),
        )

    async def record_step_reply(
        self,
        step_id: int,
        reply_text: str,
        reply_message_id: int | None = None,
    ) -> dict | None:
        """Record a reply to a step."""
        return await self.update_step(
            step_id,
            status="replied",
            reply_text=reply_text,
            reply_message_id=reply_message_id,
            read_at=datetime.now().isoformat(),
        )

    async def create_message(
        self,
        sequence_id: int,
        text: str,
        step_id: int | None = None,
        direction: str = "outbound",
        sender_phone: str | None = None,
        recipient_id: int | None = None,
        recipient_username: str | None = None,
        telegram_message_id: int | None = None,
    ) -> dict:
        """Create an outreach message record."""
        cur = await self._db.execute(
            """INSERT INTO outreach_messages (
                sequence_id, step_id, direction, text, sender_phone,
                recipient_id, recipient_username, telegram_message_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                sequence_id, step_id, direction, text, sender_phone,
                recipient_id, recipient_username, telegram_message_id,
                datetime.now().isoformat()
            )
        )
        await self._db.commit()

        return await self.get_message_by_id(cur.lastrowid)

    async def get_message_by_id(self, message_id: int) -> dict | None:
        """Get a message by ID."""
        cur = await self._db.execute(
            "SELECT * FROM outreach_messages WHERE id = ?",
            (message_id,)
        )
        row = await cur.fetchone()
        if not row:
            return None
        return self._row_to_message_dict(row)

    async def get_messages_for_sequence(self, sequence_id: int) -> list[dict]:
        """Get all messages for a sequence."""
        cur = await self._db.execute(
            "SELECT * FROM outreach_messages WHERE sequence_id = ? ORDER BY created_at ASC",
            (sequence_id,)
        )
        rows = await cur.fetchall()
        return [self._row_to_message_dict(row) for row in rows]

    async def get_thread_for_recipient(self, recipient_id: int, limit: int = 50) -> list[dict]:
        """Get message thread for a recipient."""
        cur = await self._db.execute(
            """SELECT * FROM outreach_messages
            WHERE recipient_id = ?
            ORDER BY created_at DESC
            LIMIT ?""",
            (recipient_id, limit)
        )
        rows = await cur.fetchall()
        return [self._row_to_message_dict(row) for row in rows]

    async def update_message(
        self,
        message_id: int,
        **updates
    ) -> dict | None:
        """Update a message."""
        set_clauses = []
        values = []

        for key, value in updates.items():
            set_clauses.append(f"{key} = ?")
            values.append(value)

        values.append(message_id)

        await self._db.execute(
            f"UPDATE outreach_messages SET {', '.join(set_clauses)} WHERE id = ?",
            values
        )
        await self._db.commit()

        return await self.get_message_by_id(message_id)

    async def save_template(
        self,
        name: str,
        steps: list[dict],
        category: str = "customer_dev",
        description: str | None = None,
    ) -> dict:
        """Save an outreach template."""
        cur = await self._db.execute(
            """INSERT INTO outreach_templates (
                name, steps, category, description, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)""",
            (
                name, json.dumps(steps), category, description,
                datetime.now().isoformat(), datetime.now().isoformat()
            )
        )
        await self._db.commit()

        cur = await self._db.execute("SELECT * FROM outreach_templates WHERE id = ?", (cur.lastrowid,))
        row = await cur.fetchone()
        return dict(row)

    async def get_templates(self, category: str | None = None) -> list[dict]:
        """Get outreach templates."""
        if category:
            cur = await self._db.execute(
                "SELECT * FROM outreach_templates WHERE category = ? AND is_active = 1",
                (category,)
            )
        else:
            cur = await self._db.execute(
                "SELECT * FROM outreach_templates WHERE is_active = 1"
            )

        rows = await cur.fetchall()
        return [
            {
                **dict(row),
                "steps": json.loads(row["steps"] or "[]"),
            }
            for row in rows
        ]

    async def get_template_by_id(self, template_id: int) -> dict | None:
        """Get a template by ID."""
        cur = await self._db.execute(
            "SELECT * FROM outreach_templates WHERE id = ?",
            (template_id,)
        )
        row = await cur.fetchone()
        if not row:
            return None
        return {
            **dict(row),
            "steps": json.loads(row["steps"] or "[]"),
        }

    def _row_to_sequence_dict(self, row: dict) -> dict:
        """Convert a database row to a sequence dictionary."""
        return {
            "id": row["id"],
            "name": row["name"],
            "description": row["description"],
            "status": row["status"],
            "target_lead_id": row["target_lead_id"],
            "target_sender_id": row["target_sender_id"],
            "target_channel_id": row["target_channel_id"],
            "account_phone": row["account_phone"],
            "total_steps": row["total_steps"],
            "completed_steps": row["completed_steps"],
            "template_type": row["template_type"],
            "pain_point_id": row["pain_point_id"],
            "start_at": row["start_at"],
            "started_at": row["started_at"],
            "completed_at": row["completed_at"],
            "messages_sent": row["messages_sent"],
            "messages_replied": row["messages_replied"],
            "response_rate": row["response_rate"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def _row_to_step_dict(self, row: dict) -> dict:
        """Convert a database row to a step dictionary."""
        return {
            "id": row["id"],
            "sequence_id": row["sequence_id"],
            "step_order": row["step_order"],
            "name": row["name"],
            "message_type": row["message_type"],
            "delay_days": row["delay_days"],
            "delay_hours": row["delay_hours"],
            "template": row["template"],
            "personalization_vars": json.loads(row["personalization_vars"] or "{}"),
            "status": row["status"],
            "requires_approval": bool(row["requires_approval"]),
            "scheduled_at": row["scheduled_at"],
            "sent_at": row["sent_at"],
            "delivered_at": row["delivered_at"],
            "read_at": row["read_at"],
            "reply_message_id": row["reply_message_id"],
            "reply_text": row["reply_text"],
            "error_message": row["error_message"],
            "created_at": row["created_at"],
        }

    def _row_to_message_dict(self, row: dict) -> dict:
        """Convert a database row to a message dictionary."""
        return {
            "id": row["id"],
            "sequence_id": row["sequence_id"],
            "step_id": row["step_id"],
            "direction": row["direction"],
            "telegram_message_id": row["telegram_message_id"],
            "sender_phone": row["sender_phone"],
            "recipient_id": row["recipient_id"],
            "recipient_username": row["recipient_username"],
            "text": row["text"],
            "sent_at": row["sent_at"],
            "read_at": row["read_at"],
            "status": row["status"],
            "response_time_seconds": row["response_time_seconds"],
            "thread_length": row["thread_length"],
            "created_at": row["created_at"],
        }
