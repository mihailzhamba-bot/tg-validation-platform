"""Lead qualification models for startup validation."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from .pain_point import PainPoint


class LeadRole(StrEnum):
    """Detected role of a potential lead."""
    FOUNDER = "founder"
    CTO = "cto"
    DEVELOPER = "developer"
    PM = "pm"
    MARKETER = "marketer"
    DESIGNER = "designer"
    BUSINESS_OWNER = "business_owner"
    FREELANCER = "freelancer"
    STUDENT = "student"
    HOBBYIST = "hobbyist"
    UNKNOWN = "unknown"


class LeadStatus(StrEnum):
    """Qualification status of a lead."""
    COLD = "cold"
    WARM = "warm"
    HOT = "hot"
    QUALIFIED = "qualified"
    CONTACTED = "contacted"
    CONVERTED = "converted"
    DISQUALIFIED = "disqualified"


class BudgetAuthority(StrEnum):
    """Detected budget authority."""
    NONE = "none"
    LOW = "low"  # Can influence decision
    MEDIUM = "medium"  # Can recommend
    HIGH = "high"  # Decision maker
    UNKNOWN = "unknown"


class Lead(BaseModel):
    """A qualified potential customer."""
    id: int | None = None
    sender_id: int | None = None
    sender_name: str | None = None
    username: str | None = None

    role: LeadRole = LeadRole.UNKNOWN
    role_confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    budget_authority: BudgetAuthority = BudgetAuthority.UNKNOWN

    fit_score: float = Field(ge=0.0, le=100.0, default=0.0)
    pain_score: float = Field(ge=0.0, le=100.0, default=0.0)
    activity_score: float = Field(ge=0.0, le=100.0, default=0.0)
    intent_score: float = Field(ge=0.0, le=100.0, default=0.0)
    overall_score: float = Field(ge=0.0, le=100.0, default=0.0)

    status: LeadStatus = LeadStatus.COLD

    pain_points: list[str] = Field(default_factory=list)
    pain_count: int = 0
    last_pain_at: datetime | None = None

    channels_active: list[int] = Field(default_factory=list)
    channels_active_count: int = 0
    total_messages: int = 0
    avg_messages_per_day: float = 0.0

    first_seen_at: datetime | None = None
    last_seen_at: datetime | None = None
    last_contacted_at: datetime | None = None
    next_follow_up_at: datetime | None = None

    source_channels: list[int] = Field(default_factory=list)
    source_channel_count: int = 0

    notes: str | None = None
    tags: list[str] = Field(default_factory=list)

    created_at: datetime | None = None
    updated_at: datetime | None = None


class LeadScoringConfig(BaseModel):
    """Configuration for lead scoring."""
    enabled: bool = True

    # Role weights (how much each role is worth)
    role_weights: dict[str, float] = Field(default_factory=lambda: {
        "founder": 1.0,
        "cto": 0.9,
        "business_owner": 0.9,
        "pm": 0.7,
        "developer": 0.6,
        "marketer": 0.6,
        "designer": 0.5,
        "freelancer": 0.4,
        "student": 0.2,
        "hobbyist": 0.1,
        "unknown": 0.3,
    })

    # Score weights
    fit_weight: float = Field(ge=0.0, le=1.0, default=0.3)
    pain_weight: float = Field(ge=0.0, le=1.0, default=0.3)
    activity_weight: float = Field(ge=0.0, le=1.0, default=0.2)
    intent_weight: float = Field(ge=0.0, le=1.0, default=0.2)

    # Thresholds
    hot_threshold: float = Field(ge=0.0, le=100.0, default=80.0)
    warm_threshold: float = Field(ge=0.0, le=100.0, default=50.0)
    qualified_threshold: float = Field(ge=0.0, le=100.0, default=70.0)

    # Activity scoring
    min_messages_for_activity: int = Field(ge=1, default=5)
    activity_window_days: int = Field(ge=1, default=30)

    # Intent signals
    intent_keywords: list[str] = Field(default_factory=lambda: [
        "купить", "оплатить", "цена", "сколько стоит", "заказать",
        "buy", "pay", "price", "purchase", "subscribe",
        "интеграция", "api", "документация", "docs",
        "демо", "пробный", "trial", "demo",
    ])


class LeadEnrichment(BaseModel):
    """Enriched data about a lead."""
    lead_id: int | None = None
    sender_id: int | None = None

    # Detected patterns
    is_technical: bool = False
    is_business: bool = False
    is_decision_maker: bool = False

    # Communication style
    communication_style: str = "neutral"  # "formal", "casual", "technical", "emotional"
    language: str = "ru"  # "ru", "en", "mixed"

    # Time patterns
    active_hours: list[int] = Field(default_factory=list)  # Hours when most active
    active_days: list[int] = Field(default_factory=list)  # Days of week
    avg_response_time_hours: float | None = None

    # Relationship data
    mentions_others: bool = False
    asked_questions: bool = False
    shared_problems: bool = False
    shared_solutions: bool = False

    enriched_at: datetime | None = None


class LeadListFilter(BaseModel):
    """Filter for listing leads."""
    status: LeadStatus | None = None
    role: LeadRole | None = None
    min_score: float | None = None
    max_score: float | None = None
    has_pain_points: bool | None = None
    channel_id: int | None = None
    limit: int = Field(ge=1, le=1000, default=100)
    offset: int = Field(ge=0, default=0)
    sort_by: str = "overall_score"  # "overall_score", "pain_score", "activity_score", "last_seen_at"
    sort_order: str = "desc"  # "asc", "desc"
