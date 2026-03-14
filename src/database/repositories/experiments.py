"""Repository for A/B experiment data."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any


class ExperimentsRepository:
    """Repository for A/B experiment operations."""

    def __init__(self, db):
        self._db = db

    async def create_hypothesis(
        self,
        name: str,
        hypothesis_statement: str,
        target_audience: str,
        problem_statement: str,
        success_criteria: str,
        success_threshold: float = 0.0,
        description: str | None = None,
        estimated_duration_days: int = 14,
        estimated_sample_size: int = 100,
    ) -> dict:
        """Create a new hypothesis."""
        cur = await self._db.execute(
            """INSERT INTO hypotheses (
                name, description, hypothesis_statement, target_audience,
                problem_statement, success_criteria, success_threshold,
                estimated_duration_days, estimated_sample_size, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                name, description, hypothesis_statement, target_audience,
                problem_statement, success_criteria, success_threshold,
                estimated_duration_days, estimated_sample_size, "draft",
                datetime.now().isoformat()
            )
        )
        await self._db.commit()

        return await self.get_hypothesis_by_id(cur.lastrowid)

    async def get_hypothesis_by_id(self, hypothesis_id: int) -> dict | None:
        """Get a hypothesis by ID."""
        cur = await self._db.execute(
            "SELECT * FROM hypotheses WHERE id = ?",
            (hypothesis_id,)
        )
        row = await cur.fetchone()
        if not row:
            return None
        return self._row_to_hypothesis_dict(row)

    async def get_hypotheses(
        self,
        status: str | None = None,
        limit: int = 50,
    ) -> list[dict]:
        """Get hypotheses with filtering."""
        query = "SELECT * FROM hypotheses WHERE 1=1"
        params = []

        if status:
            query += " AND status = ?"
            params.append(status)

        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        cur = await self._db.execute(query, params)
        rows = await cur.fetchall()
        return [self._row_to_hypothesis_dict(row) for row in rows]

    async def update_hypothesis(
        self,
        hypothesis_id: int,
        **updates
    ) -> dict | None:
        """Update a hypothesis."""
        set_clauses = []
        values = []

        for key, value in updates.items():
            set_clauses.append(f"{key} = ?")
            values.append(value)

        values.append(hypothesis_id)

        await self._db.execute(
            f"UPDATE hypotheses SET {', '.join(set_clauses)} WHERE id = ?",
            values
        )
        await self._db.commit()

        return await self.get_hypothesis_by_id(hypothesis_id)

    async def create_experiment(
        self,
        name: str,
        hypothesis_id: int,
        experiment_type: str,
        min_sample_size: int = 50,
        max_sample_size: int = 500,
        channel_ids: list[int] | None = None,
        target_roles: list[str] | None = None,
        description: str | None = None,
        confidence_level: float = 0.95,
        minimum_detectable_effect: float = 0.1,
    ) -> dict:
        """Create a new experiment."""
        cur = await self._db.execute(
            """INSERT INTO experiments (
                name, hypothesis_id, description, experiment_type,
                channel_ids, target_roles, min_sample_size, max_sample_size,
                confidence_level, minimum_detectable_effect, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                name, hypothesis_id, description, experiment_type,
                json.dumps(channel_ids or []),
                json.dumps(target_roles or []),
                min_sample_size, max_sample_size,
                confidence_level, minimum_detectable_effect,
                "draft", datetime.now().isoformat(), datetime.now().isoformat()
            )
        )
        await self._db.commit()

        return await self.get_experiment_by_id(cur.lastrowid)

    async def get_experiment_by_id(self, experiment_id: int) -> dict | None:
        """Get an experiment by ID."""
        cur = await self._db.execute(
            "SELECT * FROM experiments WHERE id = ?",
            (experiment_id,)
        )
        row = await cur.fetchone()
        if not row:
            return None
        return self._row_to_experiment_dict(row)

    async def get_experiments(
        self,
        status: str | None = None,
        hypothesis_id: int | None = None,
        limit: int = 50,
    ) -> list[dict]:
        """Get experiments with filtering."""
        query = "SELECT * FROM experiments WHERE 1=1"
        params = []

        if status:
            query += " AND status = ?"
            params.append(status)

        if hypothesis_id:
            query += " AND hypothesis_id = ?"
            params.append(hypothesis_id)

        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        cur = await self._db.execute(query, params)
        rows = await cur.fetchall()
        return [self._row_to_experiment_dict(row) for row in rows]

    async def update_experiment(
        self,
        experiment_id: int,
        **updates
    ) -> dict | None:
        """Update an experiment."""
        set_clauses = []
        values = []

        for key, value in updates.items():
            if key in ["channel_ids", "target_roles"]:
                value = json.dumps(value)
            set_clauses.append(f"{key} = ?")
            values.append(value)

        set_clauses.append("updated_at = ?")
        values.append(datetime.now().isoformat())
        values.append(experiment_id)

        await self._db.execute(
            f"UPDATE experiments SET {', '.join(set_clauses)} WHERE id = ?",
            values
        )
        await self._db.commit()

        return await self.get_experiment_by_id(experiment_id)

    async def create_variant(
        self,
        experiment_id: int,
        name: str,
        variant_type: str = "A",
        is_control: bool = False,
        traffic_allocation: float = 0.5,
        config: dict | None = None,
        message_template: str | None = None,
        description: str | None = None,
    ) -> dict:
        """Create a new experiment variant."""
        cur = await self._db.execute(
            """INSERT INTO experiment_variants (
                experiment_id, name, description, variant_type, is_control,
                traffic_allocation, config, message_template, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                experiment_id, name, description, variant_type,
                1 if is_control else 0, traffic_allocation,
                json.dumps(config or {}), message_template,
                datetime.now().isoformat()
            )
        )
        await self._db.commit()

        return await self.get_variant_by_id(cur.lastrowid)

    async def get_variant_by_id(self, variant_id: int) -> dict | None:
        """Get a variant by ID."""
        cur = await self._db.execute(
            "SELECT * FROM experiment_variants WHERE id = ?",
            (variant_id,)
        )
        row = await cur.fetchone()
        if not row:
            return None
        return self._row_to_variant_dict(row)

    async def get_variants_for_experiment(self, experiment_id: int) -> list[dict]:
        """Get all variants for an experiment."""
        cur = await self._db.execute(
            "SELECT * FROM experiment_variants WHERE experiment_id = ? ORDER BY variant_type ASC",
            (experiment_id,)
        )
        rows = await cur.fetchall()
        return [self._row_to_variant_dict(row) for row in rows]

    async def update_variant(
        self,
        variant_id: int,
        **updates
    ) -> dict | None:
        """Update a variant."""
        set_clauses = []
        values = []

        for key, value in updates.items():
            if key == "config":
                value = json.dumps(value)
            if isinstance(value, bool):
                value = 1 if value else 0
            set_clauses.append(f"{key} = ?")
            values.append(value)

        values.append(variant_id)

        await self._db.execute(
            f"UPDATE experiment_variants SET {', '.join(set_clauses)} WHERE id = ?",
            values
        )
        await self._db.commit()

        return await self.get_variant_by_id(variant_id)

    async def increment_variant_metrics(
        self,
        variant_id: int,
        sample_increment: int = 0,
        conversion_increment: int = 0,
        response_increment: int = 0,
    ) -> dict | None:
        """Increment variant metrics and recalculate rates."""
        variant = await self.get_variant_by_id(variant_id)
        if not variant:
            return None

        new_sample = variant["sample_size"] + sample_increment
        new_conversions = variant["conversions"] + conversion_increment
        new_responses = variant["responses"] + response_increment

        conversion_rate = (new_conversions / new_sample * 100) if new_sample > 0 else 0.0
        response_rate = (new_responses / new_sample * 100) if new_sample > 0 else 0.0

        return await self.update_variant(
            variant_id,
            sample_size=new_sample,
            conversions=new_conversions,
            responses=new_responses,
            conversion_rate=conversion_rate,
            response_rate=response_rate,
        )

    async def log_event(
        self,
        experiment_id: int,
        event_type: str,
        variant_id: int | None = None,
        lead_id: int | None = None,
        sender_id: int | None = None,
        metadata: dict | None = None,
    ) -> int:
        """Log an experiment event."""
        cur = await self._db.execute(
            """INSERT INTO experiment_events (
                experiment_id, variant_id, event_type, lead_id, sender_id, metadata, occurred_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                experiment_id, variant_id, event_type, lead_id, sender_id,
                json.dumps(metadata or {}), datetime.now().isoformat()
            )
        )
        await self._db.commit()
        return cur.lastrowid

    async def get_events(
        self,
        experiment_id: int | None = None,
        variant_id: int | None = None,
        sender_id: int | None = None,
        event_type: str | None = None,
        limit: int = 100,
    ) -> list[dict]:
        """Get experiment events with filtering."""
        query = "SELECT * FROM experiment_events WHERE 1=1"
        params = []

        if experiment_id:
            query += " AND experiment_id = ?"
            params.append(experiment_id)

        if variant_id:
            query += " AND variant_id = ?"
            params.append(variant_id)

        if sender_id:
            query += " AND sender_id = ?"
            params.append(sender_id)

        if event_type:
            query += " AND event_type = ?"
            params.append(event_type)

        query += " ORDER BY occurred_at DESC LIMIT ?"
        params.append(limit)

        cur = await self._db.execute(query, params)
        rows = await cur.fetchall()
        return [
            {
                **dict(row),
                "metadata": json.loads(row["metadata"] or "{}"),
            }
            for row in rows
        ]

    async def get_experiment_summary(self, experiment_id: int) -> dict | None:
        """Get a summary of experiment with all variants and stats."""
        experiment = await self.get_experiment_by_id(experiment_id)
        if not experiment:
            return None

        variants = await self.get_variants_for_experiment(experiment_id)
        events = await self.get_events(experiment_id=experiment_id, limit=1000)

        # Calculate totals
        total_sample = sum(v["sample_size"] for v in variants)
        total_conversions = sum(v["conversions"] for v in variants)
        total_responses = sum(v["responses"] for v in variants)

        # Find winner
        winner = None
        if variants:
            winner = max(variants, key=lambda v: v["conversion_rate"])

        return {
            **experiment,
            "variants": variants,
            "total_sample_size": total_sample,
            "total_conversions": total_conversions,
            "total_responses": total_responses,
            "event_count": len(events),
            "winning_variant": winner,
        }

    def _row_to_hypothesis_dict(self, row: dict) -> dict:
        """Convert a database row to a hypothesis dictionary."""
        return {
            "id": row["id"],
            "name": row["name"],
            "description": row["description"],
            "hypothesis_statement": row["hypothesis_statement"],
            "target_audience": row["target_audience"],
            "problem_statement": row["problem_statement"],
            "status": row["status"],
            "success_criteria": row["success_criteria"],
            "success_threshold": row["success_threshold"],
            "estimated_duration_days": row["estimated_duration_days"],
            "estimated_sample_size": row["estimated_sample_size"],
            "created_at": row["created_at"],
            "started_at": row["started_at"],
            "completed_at": row["completed_at"],
        }

    def _row_to_experiment_dict(self, row: dict) -> dict:
        """Convert a database row to an experiment dictionary."""
        return {
            "id": row["id"],
            "hypothesis_id": row["hypothesis_id"],
            "name": row["name"],
            "description": row["description"],
            "experiment_type": row["experiment_type"],
            "status": row["status"],
            "channel_ids": json.loads(row["channel_ids"] or "[]"),
            "target_roles": json.loads(row["target_roles"] or "[]"),
            "min_sample_size": row["min_sample_size"],
            "max_sample_size": row["max_sample_size"],
            "confidence_level": row["confidence_level"],
            "minimum_detectable_effect": row["minimum_detectable_effect"],
            "start_at": row["start_at"],
            "started_at": row["started_at"],
            "completed_at": row["completed_at"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def _row_to_variant_dict(self, row: dict) -> dict:
        """Convert a database row to a variant dictionary."""
        return {
            "id": row["id"],
            "experiment_id": row["experiment_id"],
            "name": row["name"],
            "description": row["description"],
            "variant_type": row["variant_type"],
            "is_control": bool(row["is_control"]),
            "status": row["status"],
            "config": json.loads(row["config"] or "{}"),
            "message_template": row["message_template"],
            "traffic_allocation": row["traffic_allocation"],
            "sample_size": row["sample_size"],
            "conversions": row["conversions"],
            "conversion_rate": row["conversion_rate"],
            "responses": row["responses"],
            "response_rate": row["response_rate"],
            "p_value": row["p_value"],
            "confidence_interval": (
                json.loads(row["confidence_interval"])
                if row["confidence_interval"]
                else None
            ),
            "is_significant": bool(row["is_significant"]),
            "is_winner": bool(row["is_winner"]),
            "created_at": row["created_at"],
        }
