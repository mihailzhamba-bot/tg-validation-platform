"""Outreach sequence models for customer development."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class OutreachStatus(StrEnum):
    """Status of an outreach sequence."""
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class MessageStatus(StrEnum):
    """Status of an individual outreach message."""
    PENDING = "pending"
    APPROVED = "approved"
    SENT = "sent"
    DELIVERED = "delivered"
    READ = "read"
    REPLIED = "replied"
    FAILED = "failed"
    SKIPPED = "skipped"


class MessageType(StrEnum):
    """Type of outreach message."""
    INTRO = "intro"
    FOLLOW_UP = "follow_up"
    QUESTION = "question"
    OFFER = "offer"
    CLOSING = "closing"
    VALUE_ADD = "value_add"
    REENGAGEMENT = "reengagement"


class OutreachSequence(BaseModel):
    """A multi-step outreach sequence."""
    id: int | None = None
    name: str
    description: str | None = None
    status: OutreachStatus = OutreachStatus.DRAFT

    target_lead_id: int | None = None
    target_sender_id: int | None = None
    target_channel_id: int | None = None
    account_phone: str | None = None  # Which account sends this

    total_steps: int = 0
    completed_steps: int = 0

    template_type: str = "customer_dev"  # "customer_dev", "sales", "feedback"
    pain_point_id: int | None = None

    start_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None

    # Metrics
    messages_sent: int = 0
    messages_replied: int = 0
    response_rate: float = 0.0

    created_at: datetime | None = None
    updated_at: datetime | None = None


class OutreachStep(BaseModel):
    """A single step in an outreach sequence."""
    id: int | None = None
    sequence_id: int | None = None
    step_order: int = 0

    name: str
    message_type: MessageType
    delay_days: int = Field(ge=0, default=0)
    delay_hours: int = Field(ge=0, default=0)

    template: str
    personalization_vars: dict[str, str] = Field(default_factory=dict)

    status: MessageStatus = MessageStatus.PENDING
    requires_approval: bool = False

    scheduled_at: datetime | None = None
    sent_at: datetime | None = None
    delivered_at: datetime | None = None
    read_at: datetime | None = None

    reply_message_id: int | None = None
    reply_text: str | None = None

    error_message: str | None = None


class OutreachTemplate(BaseModel):
    """Reusable outreach template."""
    id: int | None = None
    name: str
    description: str | None = None
    category: str = "customer_dev"

    steps: list[dict[str, Any]] = Field(default_factory=list)

    is_active: bool = True
    use_count: int = 0

    created_at: datetime | None = None
    updated_at: datetime | None = None


class OutreachConfig(BaseModel):
    """Configuration for outreach system."""
    enabled: bool = True

    # Safety limits
    max_messages_per_hour: int = Field(ge=1, default=10)
    max_messages_per_day: int = Field(ge=1, default=50)
    min_delay_between_messages_sec: int = Field(ge=60, default=300)  # 5 min

    # Approval settings
    require_approval_first_message: bool = True
    require_approval_new_leads: bool = False
    auto_approve_follow_ups: bool = True
    approval_threshold_score: float = Field(ge=0.0, le=100.0, default=50.0)

    # Default sequences
    default_intro_template: str = "default_intro"
    default_follow_up_days: list[int] = Field(default_factory=lambda: [3, 7, 14])

    # A/B testing
    enable_ab_testing: bool = True
    ab_test_sample_size: int = Field(ge=2, default=50)  # Min leads per variant

    # Reply handling
    auto_reply_enabled: bool = False
    auto_reply_rules: list[dict[str, Any]] = Field(default_factory=list)


class OutreachMessage(BaseModel):
    """An actual sent/received message in outreach."""
    id: int | None = None
    sequence_id: int | None = None
    step_id: int | None = None

    direction: str = "outbound"  # "outbound", "inbound"
    telegram_message_id: int | None = None

    sender_phone: str | None = None
    recipient_id: int | None = None
    recipient_username: str | None = None

    text: str
    sent_at: datetime | None = None
    read_at: datetime | None = None

    status: MessageStatus = MessageStatus.PENDING

    # Analytics
    response_time_seconds: int | None = None
    thread_length: int = 0

    created_at: datetime | None = None


# Default templates
DEFAULT_OUTREACH_TEMPLATES = {
    "customer_discovery_3step": {
        "name": "Customer Discovery (3 steps)",
        "description": "Standard customer development sequence",
        "steps": [
            {
                "order": 0,
                "name": "Introduction",
                "type": "intro",
                "delay_days": 0,
                "template": "Привет! Noticed ты упомянул {pain_point} в {channel}. Я изучаю эту тему — не мог бы ты рассказать подробнее?",
            },
            {
                "order": 1,
                "name": "Follow-up",
                "type": "follow_up",
                "delay_days": 3,
                "template": "Привет! Удалось ли решить проблему с {pain_point}? Хотел бы понять детали для исследования.",
            },
            {
                "order": 2,
                "name": "Call to action",
                "type": "closing",
                "delay_days": 7,
                "template": "Спасибо за ответы! Если у тебя будет 15 минут, хотел бы задать пару вопросов по телефону. Можем?",
            },
        ],
    },
    "problem_validation": {
        "name": "Problem Validation",
        "description": "Deep dive into specific problem",
        "steps": [
            {
                "order": 0,
                "name": "Problem inquiry",
                "type": "question",
                "delay_days": 0,
                "template": "Привет! Вижу у тебя была проблема с {pain_point}. Как часто это возникает? Критично ли для работы?",
            },
            {
                "order": 1,
                "name": "Solution exploration",
                "type": "question",
                "delay_days": 2,
                "template": "А что ты пробовал для решения? Что сработало, а что нет?",
            },
            {
                "order": 2,
                "name": "Willingness to pay",
                "type": "offer",
                "delay_days": 5,
                "template": "Если бы было готовое решение за {price}, интересало бы?",
            },
        ],
    },
}
