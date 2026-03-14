"""Repository for safety and rate limiting data."""

from __future__ import annotations

import json
from datetime import datetime

from aiosqlite import Cursor


class SafetyRepository:
    """Repository for safety and rate limiting operations."""

    def __init__(self, db):
        self._db = db

    async def get_rate_limit_state(self, account_phone: str) -> dict | None:
        """Get current rate limit state for an account."""
        cur = await self._db.execute(
            "SELECT * FROM rate_limit_state WHERE account_phone = ?",
            (account_phone,)
        )
        row = await cur.fetchone()
        if not row:
            return None

        return {
            "account_phone": row["account_phone"],
            "messages_last_hour": row["messages_last_hour"],
            "messages_last_hour_window": row["messages_last_hour_window"],
            "messages_today": row["messages_today"],
            "messages_today_window": row["messages_today_window"],
            "channel_message_counts": json.loads(row["channel_message_counts"] or "{}"),
            "channel_last_message": json.loads(row["channel_last_message"] or "{}"),
            "last_message_at": row["last_message_at"],
            "last_new_contact_at": row["last_new_contact_at"],
            "flood_wait_until": row["flood_wait_until"],
            "flood_waits_today": row["flood_waits_today"],
        }

    async def create_rate_limit_state(self, account_phone: str) -> dict:
        """Create a new rate limit state for an account."""
        now = datetime.now().isoformat()
        await self._db.execute(
            """INSERT INTO rate_limit_state (
                account_phone, messages_last_hour_window, messages_today_window, updated_at
            ) VALUES (?, ?, ?, ?)""",
            (account_phone, now, now, now)
        )
        await self._db.commit()
        return await self.get_rate_limit_state(account_phone)

    async def update_rate_limit_state(
        self,
        account_phone: str,
        **updates
    ) -> None:
        """Update rate limit state fields."""
        current = await self.get_rate_limit_state(account_phone)
        if not current:
            await self.create_rate_limit_state(account_phone)
            current = await self.get_rate_limit_state(account_phone)

        # Update JSON fields
        channel_counts = current.get("channel_message_counts", {})
        channel_last = current.get("channel_last_message", {})

        if "channel_id" in updates:
            ch_id = updates.pop("channel_id")
            channel_counts[str(ch_id)] = channel_counts.get(str(ch_id), 0) + 1
            channel_last[str(ch_id)] = datetime.now().isoformat()

        set_clauses = []
        values = []

        for key, value in updates.items():
            if key == "channel_message_counts":
                continue
            set_clauses.append(f"{key} = ?")
            values.append(value)

        set_clauses.append("channel_message_counts = ?")
        values.append(json.dumps(channel_counts))
        set_clauses.append("channel_last_message = ?")
        values.append(json.dumps(channel_last))
        set_clauses.append("updated_at = ?")
        values.append(datetime.now().isoformat())

        values.append(account_phone)

        await self._db.execute(
            f"UPDATE rate_limit_state SET {', '.join(set_clauses)} WHERE account_phone = ?",
            values
        )
        await self._db.commit()

    async def get_warmup_state(self, account_phone: str) -> dict | None:
        """Get warmup state for an account."""
        cur = await self._db.execute(
            "SELECT * FROM account_warmup WHERE account_phone = ?",
            (account_phone,)
        )
        row = await cur.fetchone()
        if not row:
            return None

        return {
            "account_phone": row["account_phone"],
            "is_warmed_up": bool(row["is_warmed_up"]),
            "warmup_start_date": row["warmup_start_date"],
            "warmup_days_elapsed": row["warmup_days_elapsed"],
            "warmup_days_required": row["warmup_days_required"],
            "day_1_limit": row["day_1_limit"],
            "day_2_limit": row["day_2_limit"],
            "day_3_limit": row["day_3_limit"],
            "day_4_limit": row["day_4_limit"],
            "day_5_limit": row["day_5_limit"],
            "day_6_limit": row["day_6_limit"],
            "day_7_plus_limit": row["day_7_plus_limit"],
            "current_day_limit": row["current_day_limit"],
            "messages_sent_today": row["messages_sent_today"],
            "warmup_complete": bool(row["warmup_complete"]),
            "violations": json.loads(row["violations"] or "[]"),
        }

    async def create_warmup_state(self, account_phone: str, days_required: int = 7) -> dict:
        """Create a new warmup state for an account."""
        now = datetime.now().isoformat()
        await self._db.execute(
            """INSERT INTO account_warmup (
                account_phone, warmup_start_date, warmup_days_required,
                current_day_limit, updated_at
            ) VALUES (?, ?, ?, 5, ?)""",
            (account_phone, now, days_required, now)
        )
        await self._db.commit()
        return await self.get_warmup_state(account_phone)

    async def update_warmup_state(
        self,
        account_phone: str,
        **updates
    ) -> None:
        """Update warmup state fields."""
        set_clauses = []
        values = []

        for key, value in updates.items():
            if key == "violations" and isinstance(value, list):
                value = json.dumps(value)
            set_clauses.append(f"{key} = ?")
            values.append(value)

        set_clauses.append("updated_at = ?")
        values.append(datetime.now().isoformat())
        values.append(account_phone)

        await self._db.execute(
            f"UPDATE account_warmup SET {', '.join(set_clauses)} WHERE account_phone = ?",
            values
        )
        await self._db.commit()

    async def increment_warmup_messages(self, account_phone: str) -> dict:
        """Increment messages sent today for warmup tracking."""
        state = await self.get_warmup_state(account_phone)
        if not state:
            state = await self.create_warmup_state(account_phone)

        new_count = state["messages_sent_today"] + 1
        await self.update_warmup_state(
            account_phone,
            messages_sent_today=new_count
        )
        return await self.get_warmup_state(account_phone)

    async def reset_warmup_daily_counters(self, account_phone: str) -> dict:
        """Reset daily counters and increment warmup day if needed."""
        state = await self.get_warmup_state(account_phone)
        if not state:
            return await self.create_warmup_state(account_phone)

        updates = {
            "messages_sent_today": 0,
        }

        # Increment warmup day if not complete
        if not state["warmup_complete"]:
            new_day = state["warmup_days_elapsed"] + 1
            if new_day >= state["warmup_days_required"]:
                updates["warmup_complete"] = 1
                updates["is_warmed_up"] = 1
                updates["warmup_days_elapsed"] = state["warmup_days_required"]
            else:
                updates["warmup_days_elapsed"] = new_day

                # Update daily limit based on warmup day
                limits = [
                    state["day_1_limit"],
                    state["day_2_limit"],
                    state["day_3_limit"],
                    state["day_4_limit"],
                    state["day_5_limit"],
                    state["day_6_limit"],
                    state["day_7_plus_limit"],
                ]
                day_idx = min(new_day, len(limits)) - 1
                updates["current_day_limit"] = limits[day_idx]

        await self.update_warmup_state(account_phone, **updates)
        return await self.get_warmup_state(account_phone)

    async def log_safety_event(
        self,
        event_type: str,
        severity: str,
        description: str,
        account_phone: str | None = None,
        channel_id: int | None = None,
        target_user_id: int | None = None,
        details: dict | None = None,
        action_taken: str = "logged",
        action_by: str | None = None,
    ) -> int:
        """Log a safety event."""
        cur = await self._db.execute(
            """INSERT INTO safety_events (
                event_type, severity, account_phone, channel_id, target_user_id,
                description, details, action_taken, action_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                event_type, severity, account_phone, channel_id, target_user_id,
                description, json.dumps(details or {}), action_taken, action_by,
                datetime.now().isoformat()
            )
        )
        await self._db.commit()
        return cur.lastrowid

    async def get_recent_safety_events(
        self,
        account_phone: str | None = None,
        limit: int = 50
    ) -> list[dict]:
        """Get recent safety events."""
        if account_phone:
            cur = await self._db.execute(
                """SELECT * FROM safety_events
                WHERE account_phone = ?
                ORDER BY created_at DESC LIMIT ?""",
                (account_phone, limit)
            )
        else:
            cur = await self._db.execute(
                """SELECT * FROM safety_events
                ORDER BY created_at DESC LIMIT ?""",
                (limit,)
            )

        rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def get_safety_config(self) -> dict:
        """Get the current safety configuration."""
        cur = await self._db.execute("SELECT * FROM safety_config WHERE id = 1")
        row = await cur.fetchone()

        if not row:
            # Create default config
            await self._db.execute(
                """INSERT INTO safety_config (id) VALUES (1)"""
            )
            await self._db.commit()
            cur = await self._db.execute("SELECT * FROM safety_config WHERE id = 1")
            row = await cur.fetchone()

        return dict(row)

    async def update_safety_config(self, **updates) -> None:
        """Update safety configuration."""
        set_clauses = [f"{k} = ?" for k in updates.keys()]
        values = list(updates.values())
        values.append(datetime.now().isoformat())  # updated_at
        values.append(1)  # id

        await self._db.execute(
            f"UPDATE safety_config SET {', '.join(set_clauses)}, updated_at = ? WHERE id = ?",
            values
        )
        await self._db.commit()

    async def create_approval_queue_item(
        self,
        message_text: str,
        target_channel_id: int | None = None,
        target_user_id: int | None = None,
        account_phone: str | None = None,
        sequence_id: int | None = None,
        step_id: int | None = None,
        spam_probability: float = 0.0,
        duplicate_probability: float = 0.0,
        risk_level: str = "medium",
    ) -> int:
        """Add a message to the approval queue."""
        cur = await self._db.execute(
            """INSERT INTO message_approval_queue (
                message_text, target_channel_id, target_user_id, account_phone,
                sequence_id, step_id, spam_probability, duplicate_probability, risk_level
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                message_text, target_channel_id, target_user_id, account_phone,
                sequence_id, step_id, spam_probability, duplicate_probability, risk_level
            )
        )
        await self._db.commit()
        return cur.lastrowid

    async def get_pending_approvals(self, limit: int = 20) -> list[dict]:
        """Get pending approval queue items."""
        cur = await self._db.execute(
            """SELECT * FROM message_approval_queue
            WHERE approval_status = 'pending'
            ORDER BY created_at ASC LIMIT ?""",
            (limit,)
        )
        rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def update_approval_status(
        self,
        queue_id: int,
        status: str,
        reviewed_by: str | None = None,
        rejection_reason: str | None = None,
    ) -> None:
        """Update approval status for a queued message."""
        await self._db.execute(
            """UPDATE message_approval_queue
            SET approval_status = ?, reviewed_by = ?, reviewed_at = ?, rejection_reason = ?
            WHERE id = ?""",
            (status, reviewed_by, datetime.now().isoformat(), rejection_reason, queue_id)
        )
        await self._db.commit()

    async def get_safety_metrics(
        self,
        account_phone: str,
        period_start: str,
        period_end: str,
    ) -> dict:
        """Get aggregated safety metrics for an account and period."""
        # Get events
        cur = await self._db.execute(
            """SELECT
                event_type,
                COUNT(*) as count
            FROM safety_events
            WHERE account_phone = ?
                AND created_at >= ?
                AND created_at <= ?
            GROUP BY event_type""",
            (account_phone, period_start, period_end)
        )
        event_counts = {row["event_type"]: row["count"] for row in await cur.fetchall()}

        return {
            "account_phone": account_phone,
            "period_start": period_start,
            "period_end": period_end,
            "total_events": sum(event_counts.values()),
            "event_counts": event_counts,
        }
