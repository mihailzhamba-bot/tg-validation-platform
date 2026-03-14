"""Pain point detection models for startup validation."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class PainCategory(StrEnum):
    """Categories of pain points."""
    TECHNICAL = "technical"
    MONEY = "money"
    TIME = "time"
    UX = "ux"
    SUPPORT = "support"
    INTEGRATION = "integration"
    PERFORMANCE = "performance"
    FEATURE = "feature"
    OTHER = "other"


class PainSeverity(StrEnum):
    """Severity levels for pain points."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class PainPoint(BaseModel):
    """A detected pain point from user messages."""
    id: int | None = None
    message_id: int | None = None
    channel_id: int | None = None
    sender_id: int | None = None
    sender_name: str | None = None

    pain_text: str
    category: PainCategory
    severity: PainSeverity
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)

    keywords: list[str] = Field(default_factory=list)
    context_snippet: str | None = None

    cluster_id: int | None = None
    is_repeated: bool = False
    repeat_count: int = 1

    detected_at: datetime | None = None
    validated_at: datetime | None = None
    is_validated: bool = False


class PainCluster(BaseModel):
    """A cluster of similar pain points."""
    id: int | None = None
    name: str
    description: str
    category: PainCategory
    avg_severity: PainSeverity
    pain_count: int = 0
    unique_users: int = 0
    unique_channels: int = 0

    trend_direction: str = "stable"  # "rising", "falling", "stable"
    trend_change_percent: float = 0.0

    first_seen_at: datetime | None = None
    last_seen_at: datetime | None = None

    related_keywords: list[str] = Field(default_factory=list)
    suggested_solutions: list[str] = Field(default_factory=list)
    market_potential_score: float = Field(ge=0.0, le=10.0, default=0.0)


class PainDetectionConfig(BaseModel):
    """Configuration for pain point detection."""
    enabled: bool = True
    min_confidence: float = Field(ge=0.0, le=1.0, default=0.6)
    min_severity: PainSeverity = PainSeverity.MEDIUM

    keywords: dict[str, list[str]] = Field(default_factory=lambda: {
        "problem": ["проблема", "не работает", "сломалось", "баг", "error", "issue"],
        "want": ["хочу", "нужен", "нужно", "желание", "wish", "need", "want"],
        "frustration": ["бесит", "заеб*ло", "противно", "ужас", "hate", "annoying"],
        "question": ["как", "почему", "зачем", "какой", "how", "why", "what"],
        "money": ["дорого", "цена", "платить", "expensive", "price", "pay"],
        "time": ["долго", "медленно", "время", "slow", "long", "time"],
    })

    cluster_similarity_threshold: float = Field(ge=0.0, le=1.0, default=0.7)
    trend_window_days: int = Field(ge=1, default=7)

    analyze_replies: bool = True
    analyze_threads: bool = True
    min_message_length: int = Field(ge=10, default=20)


class PainAnalysisRequest(BaseModel):
    """Request to analyze messages for pain points."""
    channel_ids: list[int] | None = None
    sender_ids: list[int] | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    limit: int = Field(ge=1, le=10000, default=1000)
    config: PainDetectionConfig | None = None


class PainAnalysisResult(BaseModel):
    """Result of pain point analysis."""
    pain_points: list[PainPoint]
    clusters: list[PainCluster]
    total_messages_analyzed: int
    summary: str
    recommendations: list[str]
