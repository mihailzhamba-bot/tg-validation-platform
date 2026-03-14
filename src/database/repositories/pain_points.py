"""Repository for pain point detection data."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any


class PainPointsRepository:
    """Repository for pain point detection operations."""

    def __init__(self, db):
        self._db = db

    async def create_pain_point(
        self,
        pain_text: str,
        category: str,
        severity: str,
        confidence: float = 0.5,
        message_id: int | None = None,
        channel_id: int | None = None,
        sender_id: int | None = None,
        sender_name: str | None = None,
        keywords: list[str] | None = None,
        context_snippet: str | None = None,
    ) -> dict:
        """Create a new pain point."""
        cur = await self._db.execute(
            """INSERT INTO pain_points (
                pain_text, category, severity, confidence, message_id,
                channel_id, sender_id, sender_name, keywords, context_snippet, detected_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                pain_text, category, severity, confidence, message_id,
                channel_id, sender_id, sender_name,
                json.dumps(keywords or []), context_snippet, datetime.now().isoformat()
            )
        )
        await self._db.commit()

        return await self.get_pain_point_by_id(cur.lastrowid)

    async def get_pain_point_by_id(self, pain_id: int) -> dict | None:
        """Get a pain point by ID."""
        cur = await self._db.execute(
            "SELECT * FROM pain_points WHERE id = ?",
            (pain_id,)
        )
        row = await cur.fetchone()
        if not row:
            return None
        return self._row_to_pain_dict(row)

    async def get_pain_points(
        self,
        sender_id: int | None = None,
        channel_id: int | None = None,
        category: str | None = None,
        severity: str | None = None,
        cluster_id: int | None = None,
        min_confidence: float | None = None,
        is_validated: bool | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict]:
        """Get pain points with filtering."""
        query = "SELECT * FROM pain_points WHERE 1=1"
        params = []

        if sender_id:
            query += " AND sender_id = ?"
            params.append(sender_id)

        if channel_id:
            query += " AND channel_id = ?"
            params.append(channel_id)

        if category:
            query += " AND category = ?"
            params.append(category)

        if severity:
            query += " AND severity = ?"
            params.append(severity)

        if cluster_id:
            query += " AND cluster_id = ?"
            params.append(cluster_id)

        if min_confidence:
            query += " AND confidence >= ?"
            params.append(min_confidence)

        if is_validated is not None:
            query += " AND is_validated = ?"
            params.append(1 if is_validated else 0)

        if date_from:
            query += " AND detected_at >= ?"
            params.append(date_from)

        if date_to:
            query += " AND detected_at <= ?"
            params.append(date_to)

        query += " ORDER BY detected_at DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        cur = await self._db.execute(query, params)
        rows = await cur.fetchall()
        return [self._row_to_pain_dict(row) for row in rows]

    async def get_pain_points_by_sender(self, sender_id: int, limit: int = 50) -> list[dict]:
        """Get all pain points for a specific sender."""
        return await self.get_pain_points(sender_id=sender_id, limit=limit)

    async def update_pain_point(
        self,
        pain_id: int,
        **updates
    ) -> dict | None:
        """Update a pain point."""
        set_clauses = []
        values = []

        for key, value in updates.items():
            if key == "keywords":
                value = json.dumps(value)
            set_clauses.append(f"{key} = ?")
            values.append(value)

        if not set_clauses:
            return await self.get_pain_point_by_id(pain_id)

        values.append(pain_id)

        await self._db.execute(
            f"UPDATE pain_points SET {', '.join(set_clauses)} WHERE id = ?",
            values
        )
        await self._db.commit()

        return await self.get_pain_point_by_id(pain_id)

    async def validate_pain_point(self, pain_id: int, is_validated: bool = True) -> dict | None:
        """Mark a pain point as validated."""
        return await self.update_pain_point(
            pain_id,
            is_validated=is_validated,
            validated_at=datetime.now().isoformat()
        )

    async def assign_to_cluster(
        self,
        pain_id: int,
        cluster_id: int,
        is_repeated: bool = False,
        repeat_count: int = 1
    ) -> dict | None:
        """Assign a pain point to a cluster."""
        return await self.update_pain_point(
            pain_id,
            cluster_id=cluster_id,
            is_repeated=is_repeated,
            repeat_count=repeat_count
        )

    async def create_cluster(
        self,
        name: str,
        description: str,
        category: str,
        avg_severity: str,
        related_keywords: list[str] | None = None,
        suggested_solutions: list[str] | None = None,
    ) -> dict:
        """Create a new pain cluster."""
        now = datetime.now().isoformat()
        cur = await self._db.execute(
            """INSERT INTO pain_clusters (
                name, description, category, avg_severity,
                related_keywords, suggested_solutions, first_seen_at, last_seen_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                name, description, category, avg_severity,
                json.dumps(related_keywords or []),
                json.dumps(suggested_solutions or []),
                now, now
            )
        )
        await self._db.commit()

        return await self.get_cluster_by_id(cur.lastrowid)

    async def get_cluster_by_id(self, cluster_id: int) -> dict | None:
        """Get a cluster by ID."""
        cur = await self._db.execute(
            "SELECT * FROM pain_clusters WHERE id = ?",
            (cluster_id,)
        )
        row = await cur.fetchone()
        if not row:
            return None
        return self._row_to_cluster_dict(row)

    async def get_clusters(
        self,
        category: str | None = None,
        min_pain_count: int | None = None,
        min_potential_score: float | None = None,
        limit: int = 50,
    ) -> list[dict]:
        """Get clusters with filtering."""
        query = "SELECT * FROM pain_clusters WHERE 1=1"
        params = []

        if category:
            query += " AND category = ?"
            params.append(category)

        if min_pain_count:
            query += " AND pain_count >= ?"
            params.append(min_pain_count)

        if min_potential_score:
            query += " AND market_potential_score >= ?"
            params.append(min_potential_score)

        query += " ORDER BY market_potential_score DESC, pain_count DESC LIMIT ?"
        params.append(limit)

        cur = await self._db.execute(query, params)
        rows = await cur.fetchall()
        return [self._row_to_cluster_dict(row) for row in rows]

    async def update_cluster(
        self,
        cluster_id: int,
        **updates
    ) -> dict | None:
        """Update a cluster."""
        set_clauses = []
        values = []

        for key, value in updates.items():
            if key in ["related_keywords", "suggested_solutions"]:
                value = json.dumps(value)
            set_clauses.append(f"{key} = ?")
            values.append(value)

        set_clauses.append("updated_at = ?")
        values.append(datetime.now().isoformat())
        values.append(cluster_id)

        await self._db.execute(
            f"UPDATE pain_clusters SET {', '.join(set_clauses)} WHERE id = ?",
            values
        )
        await self._db.commit()

        return await self.get_cluster_by_id(cluster_id)

    async def update_cluster_stats(self, cluster_id: int) -> dict | None:
        """Recalculate cluster statistics from its pain points."""
        # Get all pain points for this cluster
        pains = await self.get_pain_points(cluster_id=cluster_id)

        if not pains:
            return await self.get_cluster_by_id(cluster_id)

        # Calculate stats
        unique_users = len(set(p["sender_id"] for p in pains if p["sender_id"]))
        unique_channels = len(set(p["channel_id"] for p in pains if p["channel_id"]))
        total_count = len(pains)

        # Calculate trend (compare recent vs older)
        now = datetime.now()
        recent = [p for p in pains if p["detected_at"] and
                  (now - datetime.fromisoformat(p["detected_at"])).days <= 7]
        older_count = total_count - len(recent)

        trend = "stable"
        trend_change = 0.0
        if older_count > 0:
            recent_rate = len(recent) / 7
            older_rate = older_count / 30  # Assume 30 days for older
            if recent_rate > older_rate * 1.2:
                trend = "rising"
                trend_change = ((recent_rate - older_rate) / older_rate) * 100 if older_rate > 0 else 100
            elif recent_rate < older_rate * 0.8:
                trend = "falling"
                trend_change = ((older_rate - recent_rate) / older_rate) * 100 if older_rate > 0 else 0

        return await self.update_cluster(
            cluster_id,
            pain_count=total_count,
            unique_users=unique_users,
            unique_channels=unique_channels,
            trend_direction=trend,
            trend_change_percent=round(trend_change, 1),
            last_seen_at=datetime.now().isoformat()
        )

    async def get_top_pains(
        self,
        days: int = 7,
        min_unique_users: int = 2,
        limit: int = 20
    ) -> list[dict]:
        """Get top pain points by frequency and uniqueness."""
        since = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        since = since.replace(day=since.day - days)

        # Group by pain text similarity (simplified - exact match)
        cur = await self._db.execute(
            """SELECT
                pain_text, category, severity, COUNT(*) as count,
                COUNT(DISTINCT sender_id) as unique_users,
                AVG(confidence) as avg_confidence
            FROM pain_points
            WHERE detected_at >= ?
            GROUP BY pain_text, category, severity
            HAVING unique_users >= ?
            ORDER BY unique_users DESC, count DESC
            LIMIT ?""",
            (since.isoformat(), min_unique_users, limit)
        )

        rows = await cur.fetchall()
        return [
            {
                "pain_text": row["pain_text"],
                "category": row["category"],
                "severity": row["severity"],
                "occurrences": row["count"],
                "unique_users": row["unique_users"],
                "avg_confidence": round(row["avg_confidence"], 2),
            }
            for row in rows
        ]

    async def get_pain_stats(
        self,
        channel_id: int | None = None,
        days: int = 30
    ) -> dict:
        """Get aggregated pain statistics."""
        since = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        since = since.replace(day=since.day - days)

        query = "SELECT category, severity, COUNT(*) as count FROM pain_points WHERE detected_at >= ?"
        params = [since.isoformat()]

        if channel_id:
            query += " AND channel_id = ?"
            params.append(channel_id)

        query += " GROUP BY category, severity"

        cur = await self._db.execute(query, params)
        by_category = {f"{row['category']}_{row['severity']}": row["count"] for row in await cur.fetchall()}

        cur = await self._db.execute(
            """SELECT COUNT(DISTINCT sender_id) as total_users
            FROM pain_points WHERE detected_at >= ?""",
            (since.isoformat(),)
        )
        total_users = (await cur.fetchone())["total_users"]

        cur = await self._db.execute(
            """SELECT COUNT(*) as total FROM pain_points WHERE detected_at >= ?""",
            (since.isoformat(),)
        )
        total_pains = (await cur.fetchone())["total"]

        return {
            "period_days": days,
            "total_pain_points": total_pains,
            "total_users_affected": total_users,
            "by_category_severity": by_category,
        }

    def _row_to_pain_dict(self, row: dict) -> dict:
        """Convert a database row to a pain point dictionary."""
        return {
            "id": row["id"],
            "message_id": row["message_id"],
            "channel_id": row["channel_id"],
            "sender_id": row["sender_id"],
            "sender_name": row["sender_name"],
            "pain_text": row["pain_text"],
            "category": row["category"],
            "severity": row["severity"],
            "confidence": row["confidence"],
            "keywords": json.loads(row["keywords"] or "[]"),
            "context_snippet": row["context_snippet"],
            "cluster_id": row["cluster_id"],
            "is_repeated": bool(row["is_repeated"]),
            "repeat_count": row["repeat_count"],
            "detected_at": row["detected_at"],
            "validated_at": row["validated_at"],
            "is_validated": bool(row["is_validated"]),
        }

    def _row_to_cluster_dict(self, row: dict) -> dict:
        """Convert a database row to a cluster dictionary."""
        return {
            "id": row["id"],
            "name": row["name"],
            "description": row["description"],
            "category": row["category"],
            "avg_severity": row["avg_severity"],
            "pain_count": row["pain_count"],
            "unique_users": row["unique_users"],
            "unique_channels": row["unique_channels"],
            "trend_direction": row["trend_direction"],
            "trend_change_percent": row["trend_change_percent"],
            "first_seen_at": row["first_seen_at"],
            "last_seen_at": row["last_seen_at"],
            "related_keywords": json.loads(row["related_keywords"] or "[]"),
            "suggested_solutions": json.loads(row["suggested_solutions"] or "[]"),
            "market_potential_score": row["market_potential_score"],
        }
