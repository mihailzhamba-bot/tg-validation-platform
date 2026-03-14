"""Repository for lead qualification data."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any


class LeadsRepository:
    """Repository for lead qualification operations."""

    def __init__(self, db):
        self._db = db

    async def get_lead_by_sender_id(self, sender_id: int) -> dict | None:
        """Get a lead by their Telegram sender ID."""
        cur = await self._db.execute(
            """SELECT * FROM leads WHERE sender_id = ?""",
            (sender_id,)
        )
        row = await cur.fetchone()
        if not row:
            return None

        return self._row_to_lead_dict(row)

    async def get_lead(self, lead_id: int) -> dict | None:
        """Get a lead by ID."""
        cur = await self._db.execute(
            """SELECT * FROM leads WHERE id = ?""",
            (lead_id,)
        )
        row = await cur.fetchone()
        if not row:
            return None

        return self._row_to_lead_dict(row)

    async def get_leads(
        self,
        status: str | None = None,
        role: str | None = None,
        min_score: float | None = None,
        max_score: float | None = None,
        channel_id: int | None = None,
        limit: int = 100,
        offset: int = 0,
        sort_by: str = "overall_score",
        sort_order: str = "desc",
    ) -> list[dict]:
        """Get leads with filtering and pagination."""
        query = "SELECT * FROM leads WHERE 1=1"
        params = []

        if status:
            query += " AND status = ?"
            params.append(status)

        if role:
            query += " AND role = ?"
            params.append(role)

        if min_score is not None:
            query += " AND overall_score >= ?"
            params.append(min_score)

        if max_score is not None:
            query += " AND overall_score <= ?"
            params.append(max_score)

        if channel_id:
            query += " AND json_array_length(source_channels) > 0"
            # Additional filtering would happen in application layer
            # or we'd need a more complex JSON query

        # Sorting
        sort_column = sort_by if sort_by in ["overall_score", "pain_score", "activity_score", "last_seen_at"] else "overall_score"
        sort_dir = "DESC" if sort_order == "desc" else "ASC"
        query += f" ORDER BY {sort_column} {sort_dir}"

        query += " LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        cur = await self._db.execute(query, params)
        rows = await cur.fetchall()
        return [self._row_to_lead_dict(row) for row in rows]

    async def get_hot_leads(self, limit: int = 20) -> list[dict]:
        """Get hot leads (score >= 80)."""
        return await self.get_leads(
            status="hot",
            min_score=80.0,
            limit=limit,
            sort_by="overall_score",
            sort_order="desc"
        )

    async def create_or_update_lead(
        self,
        sender_id: int,
        sender_name: str | None = None,
        username: str | None = None,
        **updates
    ) -> dict:
        """Create a new lead or update existing one."""
        existing = await self.get_lead_by_sender_id(sender_id)

        now = datetime.now().isoformat()

        if existing:
            # Update existing
            set_clauses = []
            values = []

            for key, value in updates.items():
                if key in ["pain_points", "channels_active", "source_channels", "tags"]:
                    if isinstance(value, list):
                        value = json.dumps(value)
                set_clauses.append(f"{key} = ?")
                values.append(value)

            set_clauses.append("updated_at = ?")
            values.append(now)
            values.append(sender_id)

            await self._db.execute(
                f"UPDATE leads SET {', '.join(set_clauses)} WHERE sender_id = ?",
                values
            )
            await self._db.commit()

            return await self.get_lead_by_sender_id(sender_id)
        else:
            # Create new
            await self._db.execute(
                """INSERT INTO leads (
                    sender_id, sender_name, username, role, role_confidence,
                    budget_authority, fit_score, pain_score, activity_score,
                    intent_score, overall_score, status, pain_points, pain_count,
                    channels_active, channels_active_count, total_messages,
                    avg_messages_per_day, first_seen_at, last_seen_at,
                    source_channels, source_channel_count, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    sender_id,
                    sender_name,
                    username,
                    updates.get("role", "unknown"),
                    updates.get("role_confidence", 0.5),
                    updates.get("budget_authority", "unknown"),
                    updates.get("fit_score", 0.0),
                    updates.get("pain_score", 0.0),
                    updates.get("activity_score", 0.0),
                    updates.get("intent_score", 0.0),
                    updates.get("overall_score", 0.0),
                    updates.get("status", "cold"),
                    json.dumps(updates.get("pain_points", [])),
                    updates.get("pain_count", 0),
                    json.dumps(updates.get("channels_active", [])),
                    updates.get("channels_active_count", 0),
                    updates.get("total_messages", 0),
                    updates.get("avg_messages_per_day", 0.0),
                    updates.get("first_seen_at", now),
                    updates.get("last_seen_at", now),
                    json.dumps(updates.get("source_channels", [])),
                    updates.get("source_channel_count", 0),
                    now,
                    now,
                )
            )
            await self._db.commit()

            return await self.get_lead_by_sender_id(sender_id)

    async def update_lead_score(
        self,
        sender_id: int,
        fit_score: float | None = None,
        pain_score: float | None = None,
        activity_score: float | None = None,
        intent_score: float | None = None,
    ) -> dict:
        """Update lead scores and recalculate overall score."""
        lead = await self.get_lead_by_sender_id(sender_id)
        if not lead:
            return None

        # Update individual scores
        if fit_score is not None:
            lead["fit_score"] = fit_score
        if pain_score is not None:
            lead["pain_score"] = pain_score
        if activity_score is not None:
            lead["activity_score"] = activity_score
        if intent_score is not None:
            lead["intent_score"] = intent_score

        # Calculate overall score (weighted average)
        # Weights: fit=0.3, pain=0.3, activity=0.2, intent=0.2
        overall = (
            lead["fit_score"] * 0.3 +
            lead["pain_score"] * 0.3 +
            lead["activity_score"] * 0.2 +
            lead["intent_score"] * 0.2
        )

        # Update status based on score
        if overall >= 80:
            status = "hot"
        elif overall >= 50:
            status = "warm"
        else:
            status = "cold"

        await self._db.execute(
            """UPDATE leads SET
                fit_score = ?, pain_score = ?, activity_score = ?,
                intent_score = ?, overall_score = ?, status = ?,
                updated_at = ?
            WHERE sender_id = ?""",
            (
                lead["fit_score"], lead["pain_score"], lead["activity_score"],
                lead["intent_score"], overall, status, datetime.now().isoformat(),
                sender_id
            )
        )
        await self._db.commit()

        return await self.get_lead_by_sender_id(sender_id)

    async def add_pain_point_to_lead(
        self,
        sender_id: int,
        pain_text: str,
        channel_id: int | None = None,
    ) -> dict:
        """Add a pain point to a lead's profile."""
        lead = await self.get_lead_by_sender_id(sender_id)
        if not lead:
            return None

        pain_points = json.loads(lead.get("pain_points") or "[]")
        pain_points.append(pain_text)

        channels = json.loads(lead.get("channels_active") or "[]")
        if channel_id and channel_id not in channels:
            channels.append(channel_id)

        await self._db.execute(
            """UPDATE leads SET
                pain_points = ?, pain_count = ?, last_pain_at = ?,
                channels_active = ?, channels_active_count = ?,
                updated_at = ?
            WHERE sender_id = ?""",
            (
                json.dumps(pain_points),
                len(pain_points),
                datetime.now().isoformat(),
                json.dumps(channels),
                len(channels),
                datetime.now().isoformat(),
                sender_id
            )
        )
        await self._db.commit()

        return await self.get_lead_by_sender_id(sender_id)

    async def update_lead_activity(
        self,
        sender_id: int,
        channel_id: int,
        message_count: int = 1,
    ) -> dict:
        """Update lead activity metrics."""
        lead = await self.get_lead_by_sender_id(sender_id)
        if not lead:
            return None

        total_msgs = lead["total_messages"] + message_count

        channels = json.loads(lead.get("channels_active") or "[]")
        if channel_id not in channels:
            channels.append(channel_id)

        source_channels = json.loads(lead.get("source_channels") or "[]")
        if channel_id not in source_channels:
            source_channels.append(channel_id)

        await self._db.execute(
            """UPDATE leads SET
                total_messages = ?, channels_active = ?,
                channels_active_count = ?, source_channels = ?,
                source_channel_count = ?, last_seen_at = ?,
                updated_at = ?
            WHERE sender_id = ?""",
            (
                total_msgs,
                json.dumps(channels),
                len(channels),
                json.dumps(source_channels),
                len(source_channels),
                datetime.now().isoformat(),
                datetime.now().isoformat(),
                sender_id
            )
        )
        await self._db.commit()

        return await self.get_lead_by_sender_id(sender_id)

    async def update_lead_status(
        self,
        sender_id: int,
        status: str,
        next_follow_up_at: str | None = None,
    ) -> dict:
        """Update lead status."""
        set_clauses = ["status = ?", "updated_at = ?"]
        values = [status, datetime.now().isoformat()]

        if next_follow_up_at:
            set_clauses.append("next_follow_up_at = ?")
            values.append(next_follow_up_at)

        if status == "contacted":
            set_clauses.append("last_contacted_at = ?")
            values.append(datetime.now().isoformat())

        values.append(sender_id)

        await self._db.execute(
            f"UPDATE leads SET {', '.join(set_clauses)} WHERE sender_id = ?",
            values
        )
        await self._db.commit()

        return await self.get_lead_by_sender_id(sender_id)

    async def get_leads_due_follow_up(self, limit: int = 50) -> list[dict]:
        """Get leads that are due for follow-up."""
        now = datetime.now().isoformat()
        cur = await self._db.execute(
            """SELECT * FROM leads
            WHERE next_follow_up_at IS NOT NULL
                AND next_follow_up_at <= ?
                AND status NOT IN ('converted', 'disqualified')
            ORDER BY next_follow_up_at ASC
            LIMIT ?""",
            (now, limit)
        )
        rows = await cur.fetchall()
        return [self._row_to_lead_dict(row) for row in rows]

    async def get_lead_stats(self) -> dict:
        """Get aggregated lead statistics."""
        cur = await self._db.execute(
            """SELECT
                status,
                COUNT(*) as count,
                AVG(overall_score) as avg_score
            FROM leads
            GROUP BY status"""
        )
        by_status = {row["status"]: {"count": row["count"], "avg_score": round(row["avg_score"] or 0, 1)} for row in await cur.fetchall()}

        cur = await self._db.execute(
            """SELECT
                role,
                COUNT(*) as count
            FROM leads
            GROUP BY role"""
        )
        by_role = {row["role"]: row["count"] for row in await cur.fetchall()}

        cur = await self._db.execute("SELECT COUNT(*) as total FROM leads")
        total = (await cur.fetchone())["total"]

        return {
            "total_leads": total,
            "by_status": by_status,
            "by_role": by_role,
        }

    def _row_to_lead_dict(self, row: dict) -> dict:
        """Convert a database row to a lead dictionary."""
        return {
            "id": row["id"],
            "sender_id": row["sender_id"],
            "sender_name": row["sender_name"],
            "username": row["username"],
            "role": row["role"],
            "role_confidence": row["role_confidence"],
            "budget_authority": row["budget_authority"],
            "fit_score": row["fit_score"],
            "pain_score": row["pain_score"],
            "activity_score": row["activity_score"],
            "intent_score": row["intent_score"],
            "overall_score": row["overall_score"],
            "status": row["status"],
            "pain_points": json.loads(row["pain_points"] or "[]"),
            "pain_count": row["pain_count"],
            "last_pain_at": row["last_pain_at"],
            "channels_active": json.loads(row["channels_active"] or "[]"),
            "channels_active_count": row["channels_active_count"],
            "total_messages": row["total_messages"],
            "avg_messages_per_day": row["avg_messages_per_day"],
            "first_seen_at": row["first_seen_at"],
            "last_seen_at": row["last_seen_at"],
            "last_contacted_at": row["last_contacted_at"],
            "next_follow_up_at": row["next_follow_up_at"],
            "source_channels": json.loads(row["source_channels"] or "[]"),
            "source_channel_count": row["source_channel_count"],
            "notes": row["notes"],
            "tags": json.loads(row["tags"] or "[]"),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
