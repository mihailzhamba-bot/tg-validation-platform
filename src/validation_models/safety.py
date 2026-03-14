"""Safety guardrails for outreach automation."""

from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class SafetyLevel(StrEnum):
    """Safety restriction levels."""
    CONSERVATIVE = "conservative"  # Maximum safety, manual approval required
    MODERATE = "moderate"  # Balanced automation
    AGGRESSIVE = "aggressive"  # Maximum automation, higher risk


class ApprovalStatus(StrEnum):
    """Approval status for messages."""
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    AUTO_APPROVED = "auto_approved"
    AUTO_REJECTED = "auto_rejected"


class RiskLevel(StrEnum):
    """Risk level for an action."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class SafetyLimit(BaseModel):
    """A safety limit configuration."""
    limit_type: str  # "messages_per_hour", "messages_per_day", "new_contacts_per_day"
    max_value: int
    current_value: int = 0
    reset_at: datetime | None = None
    window_start: datetime | None = None


class RateLimitState(BaseModel):
    """Current state of rate limiting."""
    account_phone: str

    # Per-hour limits
    messages_last_hour: int = 0
    messages_last_hour_window: datetime | None = None

    # Per-day limits
    messages_today: int = 0
    messages_today_window: datetime | None = None

    # Per-channel limits
    channel_message_counts: dict[int, int] = Field(default_factory=dict)
    channel_last_message: dict[int, datetime] = Field(default_factory=dict)

    # Tracking for cooldowns
    last_message_at: datetime | None = None
    last_new_contact_at: datetime | None = None

    # Flood wait handling
    flood_wait_until: datetime | None = None
    flood_waits_today: int = 0

    updated_at: datetime | None = None


class SafetyCheck(BaseModel):
    """Result of a safety check."""
    is_allowed: bool
    risk_level: RiskLevel
    rejection_reason: str | None = None

    requires_approval: bool = False
    suggested_delay_seconds: int | None = None

    warnings: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MessageSafetyReport(BaseModel):
    """Safety analysis of a message before sending."""
    message_text: str
    target_channel_id: int | None = None
    target_user_id: int | None = None

    # Spam detection
    spam_probability: float = Field(ge=0.0, le=1.0, default=0.0)
    spam_triggers: list[str] = Field(default_factory=list)

    # Duplicate detection
    is_duplicate: bool = False
    duplicate_similarity: float = Field(ge=0.0, le=1.0, default=0.0)
    similar_messages_count: int = 0

    # Pattern detection
    contains_url: bool = False
    contains_phone: bool = False
    contains_email: bool = False
    all_caps_ratio: float = 0.0
    emoji_count: int = 0

    # Overall assessment
    approval_status: ApprovalStatus = ApprovalStatus.PENDING
    recommended_action: str = "approve"  # "approve", "reject", "review"

    checked_at: datetime | None = None


class AccountWarmupState(BaseModel):
    """Warmup progress for a new account."""
    account_phone: str
    is_warmed_up: bool = False
    warmup_start_date: datetime | None = None
    warmup_days_elapsed: int = 0
    warmup_days_required: int = Field(ge=1, default=7)

    # Daily message allowances during warmup
    day_1_limit: int = Field(ge=0, default=5)
    day_2_limit: int = Field(ge=0, default=10)
    day_3_limit: int = Field(ge=0, default=15)
    day_4_limit: int = Field(ge=0, default=20)
    day_5_limit: int = Field(ge=0, default=30)
    day_6_limit: int = Field(ge=0, default=40)
    day_7_plus_limit: int = Field(ge=0, default=50)

    current_day_limit: int = Field(ge=0, default=5)
    messages_sent_today: int = 0

    # Tracking
    warmup_complete: bool = False
    violations: list[str] = Field(default_factory=list)

    updated_at: datetime | None = None

    def get_current_limit(self) -> int:
        """Get the daily message limit for current warmup day."""
        if self.warmup_complete or self.is_warmed_up:
            return self.day_7_plus_limit

        day = min(self.warmup_days_elapsed, 7)
        limits = [
            self.day_1_limit,
            self.day_2_limit,
            self.day_3_limit,
            self.day_4_limit,
            self.day_5_limit,
            self.day_6_limit,
            self.day_7_plus_limit,
        ]
        return limits[min(day - 1, len(limits) - 1)]


class SafetyConfig(BaseModel):
    """Overall safety configuration."""
    enabled: bool = True
    safety_level: SafetyLevel = SafetyLevel.MODERATE

    # Rate limits
    max_messages_per_hour: int = Field(ge=1, default=10)
    max_messages_per_day: int = Field(ge=1, default=50)
    max_messages_per_channel_per_hour: int = Field(ge=1, default=3)
    max_messages_per_channel_per_day: int = Field(ge=1, default=10)

    # Delays
    min_delay_between_messages_sec: int = Field(ge=30, default=300)  # 5 min
    min_delay_between_channels_sec: int = Field(ge=30, default=60)
    random_delay_range_sec: tuple[int, int] = (0, 60)

    # New contacts
    max_new_contacts_per_day: int = Field(ge=1, default=20)
    max_new_contacts_per_hour: int = Field(ge=1, default=5)
    min_delay_before_new_contact_sec: int = Field(ge=60, default=600)  # 10 min

    # Flood wait handling
    max_flood_waits_per_day: int = Field(ge=1, default=3)
    flood_wait_multiplier: float = Field(ge=1.0, default=1.5)

    # Approval thresholds
    auto_approve_below_score: float = Field(ge=0.0, default=30.0)
    require_approval_above_score: float = Field(ge=0.0, default=70.0)
    always_approve_first_message: bool = True
    always_approve_new_leads: bool = True

    # Spam detection
    spam_threshold: float = Field(ge=0.0, le=1.0, default=0.7)
    duplicate_threshold: float = Field(ge=0.0, le=1.0, default=0.85)
    max_similar_messages_per_day: int = Field(ge=1, default=5)

    # Content safety
    max_url_per_message: int = Field(ge=0, default=2)
    max_mentions_per_message: int = Field(ge=0, default=5)
    max_emoji_per_message: int = Field(ge=0, default=5)
    max_caps_ratio: float = Field(ge=0.0, le=1.0, default=0.5)

    # Account warmup
    warmup_enabled: bool = True
    warmup_days_required: int = Field(ge=1, default=7)
    warmup_strict_mode: bool = False  # If true, block during warmup violations

    # Time windows
    active_hours_start: int = Field(ge=0, le=23, default=9)  # 9 AM
    active_hours_end: int = Field(ge=0, le=23, default=21)  # 9 PM
    timezone: str = "UTC"
    respect_timezone: bool = False

    # Blackout periods (don't send during these times)
    blackout_dates: list[datetime] = Field(default_factory=list)
    blackout_weekdays: list[int] = Field(default_factory=list)  # 0=Monday, 6=Sunday

    # Human-in-the-loop
    enable_human_review: bool = True
    review_sample_rate: float = Field(ge=0.0, le=1.0, default=0.1)  # 10% random review
    review_high_risk_only: bool = True


class SafetyEvent(BaseModel):
    """A logged safety event."""
    id: int | None = None
    event_type: str  # "limit_exceeded", "spam_detected", "approval_required", etc.
    severity: RiskLevel

    account_phone: str | None = None
    channel_id: int | None = None
    target_user_id: int | None = None

    description: str
    details: dict[str, Any] = Field(default_factory=dict)

    action_taken: str  # "blocked", "approved", "escalated", "logged"
    action_by: str | None = None  # "system", "user:<name>", etc.

    created_at: datetime | None = None


class SafetyMetrics(BaseModel):
    """Aggregated safety metrics."""
    account_phone: str
    period_start: datetime
    period_end: datetime

    # Counters
    total_messages_attempted: int = 0
    total_messages_sent: int = 0
    total_messages_blocked: int = 0

    # Safety events
    spam_blocks: int = 0
    limit_blocks: int = 0
    approval_requests: int = 0
    auto_approvals: int = 0
    manual_approvals: int = 0
    rejections: int = 0

    # Rate limit hits
    rate_limit_hits: int = 0
    flood_wait_count: int = 0

    # Quality metrics
    avg_spam_score: float = 0.0
    avg_duplicate_score: float = 0.0

    # Violations
    policy_violations: int = 0
    safety_level_changes: int = 0
