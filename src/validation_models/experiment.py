"""Hypothesis testing and A/B experiment models."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class ExperimentStatus(StrEnum):
    """Status of a hypothesis experiment."""
    DRAFT = "draft"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class ExperimentType(StrEnum):
    """Type of experiment."""
    MESSAGING = "messaging"  # Test different message variants
    PAIN_POINT = "pain_point"  # Test different pain point hypotheses
    OUTREACH = "outreach"  # Test different outreach methods
    PRICING = "pricing"  # Test price sensitivity
    FEATURE = "feature"  # Test feature interest


class VariantStatus(StrEnum):
    """Status of an experiment variant."""
    ACTIVE = "active"
    PAUSED = "paused"
    WON = "won"
    LOST = "lost"
    INCONCLUSIVE = "inconclusive"


class Hypothesis(BaseModel):
    """A business hypothesis to test."""
    id: int | None = None
    name: str
    description: str

    hypothesis_statement: str  # "I believe that [X] will result in [Y]"
    target_audience: str
    problem_statement: str

    status: ExperimentStatus = ExperimentStatus.DRAFT

    success_criteria: str
    success_threshold: float = 0.0  # e.g., 30% positive response rate

    estimated_duration_days: int = Field(ge=1, default=14)
    estimated_sample_size: int = Field(ge=1, default=100)

    created_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class Experiment(BaseModel):
    """An A/B experiment to validate a hypothesis."""
    id: int | None = None
    hypothesis_id: int | None = None
    name: str
    description: str | None = None

    experiment_type: ExperimentType
    status: ExperimentStatus = ExperimentStatus.DRAFT

    # Configuration
    channel_ids: list[int] = Field(default_factory=list)
    target_roles: list[str] = Field(default_factory=list)

    # Sample sizes per variant
    min_sample_size: int = Field(ge=1, default=50)
    max_sample_size: int = Field(ge=1, default=500)

    # Statistical settings
    confidence_level: float = Field(ge=0.0, le=1.0, default=0.95)  # 95%
    minimum_detectable_effect: float = Field(ge=0.0, default=0.1)  # 10%

    start_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None

    created_at: datetime | None = None
    updated_at: datetime | None = None


class ExperimentVariant(BaseModel):
    """A single variant in an A/B test."""
    id: int | None = None
    experiment_id: int | None = None
    name: str
    description: str | None = None

    variant_type: str = "A"  # "A", "B", "C", etc.
    is_control: bool = False

    status: VariantStatus = VariantStatus.ACTIVE

    # The variant content (depends on experiment type)
    config: dict[str, Any] = Field(default_factory=dict)
    message_template: str | None = None
    pain_point_keywords: list[str] = Field(default_factory=list)

    # Allocation
    traffic_allocation: float = Field(ge=0.0, le=1.0, default=0.5)  # 50% for A/B

    # Results
    sample_size: int = 0
    conversions: int = 0
    conversion_rate: float = 0.0
    responses: int = 0
    response_rate: float = 0.0

    # Statistical significance
    p_value: float | None = None
    confidence_interval: tuple[float, float] | None = None
    is_significant: bool = False
    is_winner: bool = False

    created_at: datetime | None = None


class ExperimentMetric(BaseModel):
    """A tracked metric for an experiment."""
    id: int | None = None
    experiment_id: int | None = None
    variant_id: int | None = None

    metric_name: str  # "response_rate", "conversion", "engagement", etc.
    metric_value: float = 0.0
    metric_count: int = 0

    recorded_at: datetime | None = None


class ExperimentEvent(BaseModel):
    """An event during experiment execution."""
    id: int | None = None
    experiment_id: int | None = None
    variant_id: int | None = None

    event_type: str  # "exposed", "clicked", "replied", "converted", etc.
    lead_id: int | None = None
    sender_id: int | None = None

    metadata: dict[str, Any] = Field(default_factory=dict)

    occurred_at: datetime | None = None


class ExperimentResult(BaseModel):
    """Aggregated experiment results."""
    experiment_id: int | None = None
    experiment_name: str

    status: ExperimentStatus
    total_sample_size: int = 0
    total_duration_hours: float = 0.0

    variants: list[ExperimentVariant] = Field(default_factory=list)

    winning_variant_id: int | None = None
    winner_confidence: float = 0.0

    recommendation: str = ""  # "BUILD", "DON'T_BUILD", "NEED_MORE_DATA"
    recommendation_reason: str = ""

    business_impact: str = ""
    next_steps: list[str] = Field(default_factory=list)

    generated_at: datetime | None = None


class ExperimentConfig(BaseModel):
    """Configuration for experiment system."""
    enabled: bool = True

    # Safety limits
    max_concurrent_experiments: int = Field(ge=1, default=5)
    max_variants_per_experiment: int = Field(ge=2, default=4)

    # Auto-stop conditions
    auto_stop_on_significance: bool = True
    auto_stop_minimum_sample: int = Field(ge=10, default=100)
    auto_stop_confidence_threshold: float = Field(ge=0.0, le=1.0, default=0.95)

    # Duration limits
    max_experiment_days: int = Field(ge=1, default=30)
    min_experiment_days: int = Field(ge=1, default=3)

    # Statistical defaults
    default_confidence_level: float = Field(ge=0.0, le=1.0, default=0.95)
    default_power: float = Field(ge=0.0, le=1.0, default=0.8)

    # Reporting
    report_interval_hours: int = Field(ge=1, default=24)
    auto_generate_report: bool = True
