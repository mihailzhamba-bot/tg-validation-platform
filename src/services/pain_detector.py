"""Pain point detection service using LLM analysis.

This service analyzes messages to identify user problems, complaints,
and unmet needs that could indicate startup opportunities.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from src.config import load_config
from src.validation_models.pain_point import (
    PainCategory,
    PainSeverity,
    PainPoint,
    PainCluster,
    PainDetectionConfig,
    PainAnalysisResult,
)


class PainDetectorService:
    """Service for detecting and analyzing pain points in messages."""

    # Default keywords for pain detection
    DEFAULT_KEYWORDS = {
        "problem": [
            "проблема", "не работает", "сломалось", "баг", "ошибка", "глюк",
            "error", "issue", "bug", "broken", "doesn't work", "fail"
        ],
        "want": [
            "хочу", "нужен", "нужно", "желание", "не хватает", "жаль",
            "wish", "need", "want", "would like", "missing"
        ],
        "frustration": [
            "бесит", "заеб", "противно", "ужас", "пох", "говно",
            "hate", "annoying", "frustrating", "terrible", "sucks"
        ],
        "question": [
            "как", "почему", "зачем", "какой", "когда", "где",
            "how", "why", "what", "when", "where", "which"
        ],
        "money": [
            "дорого", "цена", "платить", "стоит", "купить", "расходы",
            "expensive", "price", "pay", "cost", "buy", "money"
        ],
        "time": [
            "долго", "медленно", "время", "ждать", "отнимает",
            "slow", "long", "time", "wait", "takes too long"
        ],
    }

    # Severity indicators
    SEVERITY_KEYWORDS = {
        PainSeverity.CRITICAL: [
            "критично", "критически", "невозможно работать", "поломан",
            "critical", "impossible", "broken", "blocking"
        ],
        PainSeverity.HIGH: [
            "очень", "ужасно", "бешен", "злой",
            "very", "terrible", "furious", "angry"
        ],
        PainSeverity.MEDIUM: [
            "неприятно", "неудобно", "странным",
            "uncomfortable", "weird", "inconvenient"
        ],
    }

    def __init__(self, db, agent_manager, config: PainDetectionConfig | None = None):
        self._db = db
        self._agent = agent_manager
        self._config = config or PainDetectionConfig()

    async def analyze_messages(
        self,
        messages: list[dict],
        channel_id: int | None = None,
    ) -> PainAnalysisResult:
        """Analyze a batch of messages for pain points."""
        detected_pains = []
        clusters = []

        for msg in messages:
            text = msg.get("text", "")
            if not text or len(text.strip()) < self._config.min_message_length:
                continue

            # Quick keyword check first
            if not self._contains_pain_keywords(text):
                continue

            # LLM analysis for detailed detection
            pain = await self._analyze_message_with_llm(msg, channel_id)
            if pain and pain.confidence >= self._config.min_confidence:
                detected_pains.append(pain)

        # Cluster similar pains
        clusters = await self._cluster_pain_points(detected_pains)

        # Generate summary and recommendations
        summary = self._generate_summary(detected_pains, clusters)
        recommendations = self._generate_recommendations(clusters)

        return PainAnalysisResult(
            pain_points=detected_pains,
            clusters=clusters,
            total_messages_analyzed=len(messages),
            summary=summary,
            recommendations=recommendations,
        )

    async def _analyze_message_with_llm(
        self,
        msg: dict,
        channel_id: int | None = None,
    ) -> PainPoint | None:
        """Use LLM to analyze a message for pain points."""
        text = msg.get("text", "")
        sender_id = msg.get("sender_id")
        sender_name = msg.get("sender_name")

        # Build analysis prompt
        prompt = f"""Analyze this message for pain points. A pain point is:
- A problem, frustration, or complaint
- An unmet need or desire
- Something that doesn't work well
- A workflow inefficiency

Message: "{text}"

Respond in JSON format:
{{
    "is_pain_point": true/false,
    "pain_text": "brief quote or summary",
    "category": "technical|money|time|ux|support|integration|performance|feature|other",
    "severity": "low|medium|high|critical",
    "confidence": 0.0-1.0,
    "keywords": ["relevant", "keywords"],
    "explanation": "brief explanation"
}}
"""

        try:
            response = await self._agent.run_query(prompt)
            response_text = response.get("response", str(response))

            # Extract JSON from response
            json_match = re.search(r'\{[^{}]*\}', response_text, re.DOTALL)
            if not json_match:
                return None

            result = json.loads(json_match.group())

            if not result.get("is_pain_point"):
                return None

            # Map severity to enum
            severity_str = result.get("severity", "medium").lower()
            severity = self._map_severity(severity_str, text)

            # Map category
            category_str = result.get("category", "other").lower()
            category = self._map_category(category_str)

            return PainPoint(
                message_id=msg.get("id"),
                channel_id=channel_id or msg.get("channel_id"),
                sender_id=sender_id,
                sender_name=sender_name,
                pain_text=result.get("pain_text", text[:200]),
                category=category,
                severity=severity,
                confidence=min(1.0, max(0.0, result.get("confidence", 0.5))),
                keywords=result.get("keywords", []),
                context_snippet=text[:300],
                detected_at=datetime.now().isoformat(),
            )

        except Exception as e:
            # Fallback to rule-based detection
            return self._rule_based_detection(msg, channel_id)

    def _rule_based_detection(
        self,
        msg: dict,
        channel_id: int | None = None,
    ) -> PainPoint | None:
        """Fallback rule-based pain detection."""
        text = msg.get("text", "").lower()
        if not text:
            return None

        if not self._contains_pain_keywords(text):
            return None

        # Determine category based on keywords
        category = PainCategory.OTHER
        for key, words in self.DEFAULT_KEYWORDS.items():
            if any(w in text for w in words):
                if key == "money":
                    category = PainCategory.MONEY
                elif key == "time":
                    category = PainCategory.TIME
                elif key == "problem":
                    category = PainCategory.TECHNICAL
                break

        # Determine severity
        severity = PainSeverity.MEDIUM
        for sev, keywords in self.SEVERITY_KEYWORDS.items():
            if any(kw in text for kw in keywords):
                severity = sev
                break

        # Extract pain text (first sentence or up to 200 chars)
        pain_text = msg.get("text", "")[:200]
        first_period = pain_text.find(". ")
        if first_period > 50:
            pain_text = pain_text[:first_period + 1]

        return PainPoint(
            message_id=msg.get("id"),
            channel_id=channel_id or msg.get("channel_id"),
            sender_id=msg.get("sender_id"),
            sender_name=msg.get("sender_name"),
            pain_text=pain_text,
            category=category,
            severity=severity,
            confidence=0.6,  # Lower confidence for rule-based
            keywords=[kw for cat_words in self.DEFAULT_KEYWORDS.values() for kw in cat_words if kw in text],
            context_snippet=msg.get("text", "")[:300],
            detected_at=datetime.now().isoformat(),
        )

    def _contains_pain_keywords(self, text: str) -> bool:
        """Quick check if text contains any pain keywords."""
        text_lower = text.lower()
        for words in self.DEFAULT_KEYWORDS.values():
            if any(w in text_lower for w in words):
                return True
        return False

    def _map_severity(self, severity_str: str, text: str) -> PainSeverity:
        """Map severity string to enum with context awareness."""
        severity_str = severity_str.lower()

        # Check for stronger indicators in text
        text_lower = text.lower()
        for sev, keywords in self.SEVERITY_KEYWORDS.items():
            if any(kw in text_lower for kw in keywords):
                return sev

        # Map from LLM response
        mapping = {
            "critical": PainSeverity.CRITICAL,
            "high": PainSeverity.HIGH,
            "medium": PainSeverity.MEDIUM,
            "low": PainSeverity.LOW,
        }
        return mapping.get(severity_str, PainSeverity.MEDIUM)

    def _map_category(self, category_str: str) -> PainCategory:
        """Map category string to enum."""
        mapping = {
            "technical": PainCategory.TECHNICAL,
            "money": PainCategory.MONEY,
            "time": PainCategory.TIME,
            "ux": PainCategory.UX,
            "support": PainCategory.SUPPORT,
            "integration": PainCategory.INTEGRATION,
            "performance": PainCategory.PERFORMANCE,
            "feature": PainCategory.FEATURE,
            "other": PainCategory.OTHER,
        }
        return mapping.get(category_str, PainCategory.OTHER)

    async def _cluster_pain_points(self, pains: list[PainPoint]) -> list[PainCluster]:
        """Group similar pain points into clusters."""
        if not pains:
            return []

        # Group by category first
        by_category: dict[PainCategory, list[PainPoint]] = defaultdict(list)
        for pain in pains:
            by_category[pain.category].append(pain)

        clusters = []

        # Create clusters within each category
        for category, category_pains in by_category.items():
            # Simple clustering by keyword overlap
            clustered = set()
            group_num = 0

            for i, pain in enumerate(category_pains):
                if i in clustered:
                    continue

                # Find similar pains
                similar = [pain]
                clustered.add(i)

                for j, other in enumerate(category_pains):
                    if j <= i or j in clustered:
                        continue

                    similarity = self._calculate_similarity(pain, other)
                    if similarity >= self._config.cluster_similarity_threshold:
                        similar.append(other)
                        clustered.add(j)

                # Create cluster if multiple pains or high severity
                if len(similar) >= 2 or any(p.severity in [PainSeverity.HIGH, PainSeverity.CRITICAL] for p in similar):
                    # Determine cluster name from most common keywords
                    all_keywords = []
                    for p in similar:
                        all_keywords.extend(p.keywords)

                    keyword_counts: dict[str, int] = defaultdict(int)
                    for kw in all_keywords:
                        keyword_counts[kw] += 1

                    top_keywords = sorted(keyword_counts.items(), key=lambda x: -x[1])[:3]
                    name = " & ".join(k[0] for k in top_keywords) if top_keywords else f"{category.value} issues"

                    # Calculate avg severity
                    severity_order = [PainSeverity.LOW, PainSeverity.MEDIUM, PainSeverity.HIGH, PainSeverity.CRITICAL]
                    avg_severity_idx = sum(severity_order.index(p.severity) for p in similar) // len(similar)
                    avg_severity = severity_order[min(avg_severity_idx, len(severity_order) - 1)]

                    clusters.append(PainCluster(
                        name=name,
                        description=f"Cluster of {len(similar)} related {category.value} pain points",
                        category=category,
                        avg_severity=avg_severity.value,
                        pain_count=len(similar),
                        unique_users=len(set(p.sender_id for p in similar if p.sender_id)),
                        unique_channels=len(set(p.channel_id for p in similar if p.channel_id)),
                        related_keywords=list(set(all_keywords)),
                        first_seen_at=min(p.detected_at for p in similar if p.detected_at),
                        last_seen_at=max(p.detected_at for p in similar if p.detected_at),
                    ))

        return clusters

    def _calculate_similarity(self, pain1: PainPoint, pain2: PainPoint) -> float:
        """Calculate similarity between two pain points."""
        # Text similarity (word overlap)
        words1 = set(re.findall(r'\w+', pain1.pain_text.lower()))
        words2 = set(re.findall(r'\w+', pain2.pain_text.lower()))

        if not words1 or not words2:
            return 0.0

        intersection = words1 & words2
        union = words1 | words2

        text_sim = len(intersection) / len(union) if union else 0.0

        # Keyword overlap
        kw1 = set(pain1.keywords)
        kw2 = set(pain2.keywords)
        kw_sim = len(kw1 & kw2) / len(kw1 | kw2) if (kw1 | kw2) else 0.0

        # Combined
        return text_sim * 0.7 + kw_sim * 0.3

    def _generate_summary(self, pains: list[PainPoint], clusters: list[PainCluster]) -> str:
        """Generate a summary of the pain analysis."""
        if not pains:
            return "No significant pain points detected."

        # Count by category
        by_cat: dict[str, int] = defaultdict(int)
        by_sev: dict[str, int] = defaultdict(int)

        for pain in pains:
            by_cat[pain.category.value] += 1
            by_sev[pain.severity.value] += 1

        parts = [
            f"Analyzed messages and found {len(pains)} pain points.",
        ]

        if by_cat:
            top_cat = max(by_cat.items(), key=lambda x: x[1])
            parts.append(f"Most common category: {top_cat[0]} ({top_cat[1]} mentions).")

        if by_sev:
            high_count = by_sev.get("high", 0) + by_sev.get("critical", 0)
            if high_count > 0:
                parts.append(f"High-severity pains: {high_count}.")

        if clusters:
            parts.append(f"Identified {len(clusters)} pain clusters affecting {sum(c.unique_users for c in clusters)} unique users.")

        return " ".join(parts)

    def _generate_recommendations(self, clusters: list[PainCluster]) -> list[str]:
        """Generate recommendations based on pain point analysis."""
        recommendations = []

        if not clusters:
            return recommendations

        # Sort by market potential (unique users * severity)
        def potential_score(c: PainCluster) -> float:
            severity_mult = {
                "low": 1, "medium": 2, "high": 3, "critical": 4
            }
            return c.unique_users * severity_mult.get(c.avg_severity, 2)

        top_clusters = sorted(clusters, key=potential_score, reverse=True)[:5]

        for i, cluster in enumerate(top_clusters, 1):
            rec = f"{i}. {cluster.name}: {cluster.unique_users} users affected"
            if cluster.unique_users >= 5:
                rec += " (HIGH OPPORTUNITY)"
            recommendations.append(rec)

        # General recommendations
        if any(c.avg_severity in ["high", "critical"] for c in clusters):
            recommendations.append("\nPriority: Address critical and high-severity pain points first.")

        return recommendations

    async def save_pain_points(self, pains: list[PainPoint]) -> list[int]:
        """Save detected pain points to database."""
        from src.database.repositories.pain_points import PainPointsRepository

        repo = PainPointsRepository(self._db)
        saved_ids = []

        for pain in pains:
            saved = await repo.create_pain_point(
                pain_text=pain.pain_text,
                category=pain.category.value,
                severity=pain.severity.value,
                confidence=pain.confidence,
                message_id=pain.message_id,
                channel_id=pain.channel_id,
                sender_id=pain.sender_id,
                sender_name=pain.sender_name,
                keywords=pain.keywords,
                context_snippet=pain.context_snippet,
            )
            if saved:
                saved_ids.append(saved["id"])

        return saved_ids

    async def get_top_pains_by_period(
        self,
        days: int = 7,
        min_unique_users: int = 2,
        limit: int = 20,
    ) -> list[dict]:
        """Get top pain points for a time period."""
        from src.database.repositories.pain_points import PainPointsRepository

        repo = PainPointsRepository(self._db)
        return await repo.get_top_pains(
            days=days,
            min_unique_users=min_unique_users,
            limit=limit,
        )
