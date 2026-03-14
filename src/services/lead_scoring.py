"""Lead qualification and scoring service.

This service analyzes user activity and behavior to identify
and qualify potential customers for startup validation.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from src.config import load_config
from src.validation_models.lead import (
    Lead,
    LeadRole,
    LeadStatus,
    BudgetAuthority,
    LeadScoringConfig,
    LeadEnrichment,
)


class LeadScoringService:
    """Service for scoring and qualifying leads."""

    # Role detection patterns
    ROLE_PATTERNS = {
        LeadRole.FOUNDER: [
            r"founder", r"co-founder", r"сооснователь", r"основатель",
            r"ceo", r"cto", r"started my", r"launching my", r"my startup",
            r"running a", r"own business", r"entrepreneur"
        ],
        LeadRole.CTO: [
            r"cto", r"tech lead", r"engineering manager", r"head of engineering",
            r"техлид", r"тех. директор", r"главный разработчик"
        ],
        LeadRole.DEVELOPER: [
            r"developer", r"programmer", r"engineer", r"coder",
            r"разработчик", r"программист", r"инженер", r"dev"
        ],
        LeadRole.PM: [
            r"product manager", r"pm", r"product owner",
            r"продакт", r"product"
        ],
        LeadRole.MARKETER: [
            r"marketer", r"marketing", r"growth", r"seo",
            r"маркетолог", r"смо", r"smm"
        ],
        LeadRole.BUSINESS_OWNER: [
            r"business owner", r"owner", r"proprietor",
            r"владелец", r"собственник"
        ],
        LeadRole.FREELANCER: [
            r"freelance", r"freelancer", r"self-employed",
            r"фриланс", r"фрилансер"
        ],
        LeadRole.STUDENT: [
            r"student", r"studying", r"university", r"college",
            r"студент", r"учусь"
        ],
    }

    # Budget authority indicators
    BUDGET_INDICATORS = {
        BudgetAuthority.HIGH: [
            r"i decide", r"i approve", r"my budget", r"i manage budget",
            r"решаю", r"утверждаю", r"наш бюджет", r"можем выделить"
        ],
        BudgetAuthority.MEDIUM: [
            r"we use", r"my team uses", r"we recommend",
            r"мы используем", r"рекомендую", r"можно попробовать"
        ],
        BudgetAuthority.LOW: [
            r"need to ask", r"need approval", r"my boss",
            r"надо спросить", r"нужно согласовать", r"начальник"
        ],
    }

    # Intent signals (buying intent)
    INTENT_KEYWORDS = [
        "купить", "оплатить", "цена", "сколько стоит", "заказать", "подписка",
        "buy", "pay", "price", "cost", "purchase", "subscribe",
        "интеграция", "api", "документация", "docs", "integration",
        "демо", "пробный", "trial", "demo", "test",
    ]

    def __init__(self, db, agent_manager, config: LeadScoringConfig | None = None):
        self._db = db
        self._agent = agent_manager
        self._config = config or LeadScoringConfig()

    async def score_lead(
        self,
        sender_id: int,
        sender_name: str | None = None,
        messages: list[dict] | None = None,
        pain_points: list[dict] | None = None,
    ) -> Lead:
        """Calculate comprehensive lead score for a user."""
        # Get or create lead
        from src.database.repositories.leads import LeadsRepository
        repo = LeadsRepository(self._db)

        existing = await repo.get_lead_by_sender_id(sender_id)

        # Analyze messages for role and intent
        if messages:
            role_data = await self._detect_role(messages)
            enrichment = await self._enrich_lead_data(messages)
        else:
            role_data = {"role": LeadRole.UNKNOWN, "confidence": 0.3}
            enrichment = None

        # Calculate scores
        fit_score = await self._calculate_fit_score(role_data["role"], messages, pain_points)
        pain_score = await self._calculate_pain_score(pain_points or [])
        activity_score = await self._calculate_activity_score(messages or [])
        intent_score = await self._calculate_intent_score(messages or [])

        # Overall score (weighted)
        overall = (
            fit_score * self._config.fit_weight +
            pain_score * self._config.pain_weight +
            activity_score * self._config.activity_weight +
            intent_score * self._config.intent_weight
        )

        # Determine status
        if overall >= self._config.hot_threshold:
            status = LeadStatus.HOT
        elif overall >= self._config.warm_threshold:
            status = LeadStatus.WARM
        else:
            status = LeadStatus.COLD

        # Create or update lead
        lead_data = {
            "sender_id": sender_id,
            "sender_name": sender_name,
            "role": role_data["role"].value,
            "role_confidence": role_data["confidence"],
            "fit_score": round(fit_score, 1),
            "pain_score": round(pain_score, 1),
            "activity_score": round(activity_score, 1),
            "intent_score": round(intent_score, 1),
            "overall_score": round(overall, 1),
            "status": status.value,
        }

        if pain_points:
            lead_data["pain_points"] = [p.get("pain_text", "") for p in pain_points]
            lead_data["pain_count"] = len(pain_points)

        if messages:
            # Extract channel info
            channels = list(set(m.get("channel_id") for m in messages if m.get("channel_id")))
            lead_data["channels_active"] = channels
            lead_data["channels_active_count"] = len(channels)
            lead_data["total_messages"] = len(messages)
            lead_data["source_channels"] = channels
            lead_data["source_channel_count"] = len(channels)

        lead = await repo.create_or_update_lead(**lead_data)

        return Lead(**lead)

    async def _detect_role(self, messages: list[dict]) -> dict[str, Any]:
        """Detect user role from message content."""
        # Aggregate all message text
        all_text = " ".join(m.get("text", "") for m in messages).lower()

        role_scores: dict[LeadRole, float] = defaultdict(float)

        # Score each role pattern
        for role, patterns in self.ROLE_PATTERNS.items():
            for pattern in patterns:
                matches = len(re.findall(pattern, all_text, re.IGNORECASE))
                if matches:
                    role_scores[role] += matches * 0.5

        # Find best match
        if not role_scores:
            return {"role": LeadRole.UNKNOWN, "confidence": 0.3}

        best_role = max(role_scores.items(), key=lambda x: x[1])
        confidence = min(1.0, best_role[1] / len(messages) * 2)  # More messages = higher confidence

        return {"role": best_role[0], "confidence": round(confidence, 2)}

    async def _enrich_lead_data(self, messages: list[dict]) -> LeadEnrichment:
        """Extract additional enrichment data from messages."""
        all_text = " ".join(m.get("text", "") for m in messages)

        # Detect technical vs business
        is_technical = any(
            word in all_text.lower()
            for word in ["code", "api", "dev", "код", "разраб", "тех", "backend", "frontend"]
        )
        is_business = any(
            word in all_text.lower()
            for word in ["business", "revenue", "sales", "clients", "бизнес", "продажи", "клиенты"]
        )

        # Communication style
        question_ratio = sum(1 for m in messages if "?" in m.get("text", "")) / len(messages)
        if question_ratio > 0.5:
            comm_style = "inquisitive"
        elif any(word in all_text.lower() for word in [":)", ";)", "lol", "хаха"]):
            comm_style = "casual"
        elif any(word in all_text.lower() for word in ["please", "thanks", "спасибо", "пожалуйста"]):
            comm_style = "formal"
        else:
            comm_style = "neutral"

        # Language detection (simplified)
        ru_chars = sum(1 for c in all_text if 1040 <= ord(c) <= 1103)  # Cyrillic range
        en_chars = sum(1 for c in all_text if 97 <= ord(c.lower()) <= 122)  # a-z
        total_chars = ru_chars + en_chars

        if total_chars > 0:
            if ru_chars / total_chars > 0.7:
                language = "ru"
            elif en_chars / total_chars > 0.7:
                language = "en"
            else:
                language = "mixed"
        else:
            language = "unknown"

        # Behavioral patterns
        mentions_others = any(
            word in all_text.lower()
            for word in ["we", "our team", "my team", "мы", "наша команда", "наша"]
        )
        asked_questions = question_ratio > 0.3
        shared_problems = any(
            word in all_text.lower()
            for word in ["problem", "issue", "не работает", "проблема"]
        )

        return LeadEnrichment(
            is_technical=is_technical,
            is_business=is_business,
            is_decision_maker=not is_technical and is_business,
            communication_style=comm_style,
            language=language,
            mentions_others=mentions_others,
            asked_questions=asked_questions,
            shared_problems=shared_problems,
            enriched_at=datetime.now().isoformat(),
        )

    async def _calculate_fit_score(
        self,
        role: LeadRole,
        messages: list[dict] | None,
        pain_points: list[dict] | None,
    ) -> float:
        """Calculate fit score based on role and relevance."""
        # Base score from role weight
        role_weight = self._config.role_weights.get(role.value, 0.3)
        base_score = role_weight * 100

        # Boost for pain points in target categories
        if pain_points:
            unique_pains = len(set(p.get("pain_text", "") for p in pain_points))
            pain_boost = min(20, unique_pains * 5)
            base_score += pain_boost

        # Activity boost
        if messages:
            msg_count = len(messages)
            if msg_count >= 50:
                base_score += 10
            elif msg_count >= 20:
                base_score += 5

        return min(100, base_score)

    async def _calculate_pain_score(self, pain_points: list[dict]) -> float:
        """Calculate pain score based on detected pain points."""
        if not pain_points:
            return 0.0

        score = 0.0

        # Count pain points
        pain_count = len(pain_points)
        score += min(40, pain_count * 10)

        # Severity multiplier
        severity_mult = {"low": 1, "medium": 2, "high": 3, "critical": 4}
        for pain in pain_points:
            sev = pain.get("severity", "medium").lower()
            score += severity_mult.get(sev, 2) * 5

        # Recurring pain boost
        unique_pains = len(set(p.get("pain_text", "") for p in pain_points))
        if pain_count > unique_pains:
            score += (pain_count - unique_pains) * 3  # Bonus for repeated pains

        return min(100, score)

    async def _calculate_activity_score(self, messages: list[dict]) -> float:
        """Calculate activity score based on user engagement."""
        if not messages:
            return 0.0

        now = datetime.now()
        recent_window = timedelta(days=self._config.activity_window_days)

        # Recent messages (within window)
        recent = []
        for msg in messages:
            msg_date = msg.get("date")
            if isinstance(msg_date, str):
                msg_date = datetime.fromisoformat(msg_date)
            if msg_date and (now - msg_date) <= recent_window:
                recent.append(msg)

        # Base score from message count
        msg_count = len(messages)
        recent_count = len(recent)

        score = min(50, msg_count * 2)  # Up to 50 for total messages
        score += min(50, recent_count * 5)  # Up to 50 for recent activity

        # Recency bonus
        if recent:
            last_msg = max(recent, key=lambda m: m.get("date", ""))
            last_date = last_msg.get("date")
            if isinstance(last_date, str):
                last_date = datetime.fromisoformat(last_date)

            days_since = (now - last_date).days if last_date else 999
            if days_since <= 1:
                score += 10
            elif days_since <= 7:
                score += 5

        return min(100, score)

    async def _calculate_intent_score(self, messages: list[dict]) -> float:
        """Calculate intent score based on buying signals."""
        if not messages:
            return 0.0

        all_text = " ".join(m.get("text", "") for m in messages).lower()

        # Check for intent keywords
        intent_hits = sum(1 for kw in self.INTENT_KEYWORDS if kw in all_text)
        score = min(50, intent_hits * 10)

        # Question boost (shows engagement)
        question_count = sum(1 for m in messages if "?" in m.get("text", ""))
        score += min(30, question_count * 5)

        # Solution seeking
        solution_keywords = ["how to", "how do i", "как", "решение", "fix", "help"]
        solution_hits = sum(1 for kw in solution_keywords if kw in all_text)
        score += min(20, solution_hits * 5)

        return min(100, score)

    async def get_hot_leads(self, limit: int = 20) -> list[Lead]:
        """Get current hot leads."""
        from src.database.repositories.leads import LeadsRepository

        repo = LeadsRepository(self._db)
        hot_dicts = await repo.get_hot_leads(limit=limit)
        return [Lead(**lead) for lead in hot_dicts]

    async def update_lead_from_message(
        self,
        sender_id: int,
        sender_name: str | None,
        message: dict,
        channel_id: int,
    ) -> Lead:
        """Update a lead when a new message is collected."""
        from src.database.repositories.leads import LeadsRepository

        repo = LeadsRepository(self._db)

        # Update activity
        await repo.update_lead_activity(sender_id, channel_id, message_count=1)

        # Check for pain keywords
        text = message.get("text", "").lower()
        has_pain = any(kw in text for kw in [
            "проблема", "не работает", "хочу", "нужен",
            "problem", "doesn't work", "need", "want"
        ])

        if has_pain:
            await repo.add_pain_point_to_lead(
                sender_id,
                message.get("text", "")[:200],
                channel_id
            )

        return await self.score_lead(sender_id, sender_name)

    async def get_leads_due_follow_up(self, limit: int = 50) -> list[Lead]:
        """Get leads that are due for follow-up."""
        from src.database.repositories.leads import LeadsRepository

        repo = LeadsRepository(self._db)
        due_dicts = await repo.get_leads_due_follow_up(limit=limit)
        return [Lead(**lead) for lead in due_dicts]

    async def schedule_follow_up(
        self,
        sender_id: int,
        days_from_now: int = 3,
    ) -> Lead:
        """Schedule a follow-up for a lead."""
        from src.database.repositories.leads import LeadsRepository

        repo = LeadsRepository(self._db)

        follow_up_date = datetime.now() + timedelta(days=days_from_now)
        lead_dict = await repo.update_lead_status(
            sender_id,
            status="warm",
            next_follow_up_at=follow_up_date.isoformat(),
        )

        return Lead(**lead_dict) if lead_dict else None

    async def get_lead_stats(self) -> dict:
        """Get aggregated lead statistics."""
        from src.database.repositories.leads import LeadsRepository

        repo = LeadsRepository(self._db)
        return await repo.get_lead_stats()
