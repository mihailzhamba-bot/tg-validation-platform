"""Safety guardrails service for outreach automation.

This service provides rate limiting, spam detection, message approval,
and account warmup to prevent account bans during outreach.
"""

from __future__ import annotations

import random
import re
from datetime import datetime, timedelta
from typing import Any

from src.config import load_config
from src.validation_models.safety import (
    SafetyCheck,
    SafetyConfig,
    SafetyLevel,
    RiskLevel,
    ApprovalStatus,
    MessageSafetyReport,
    RateLimitState,
    AccountWarmupState,
    SafetyEvent,
)


class SafetyService:
    """Service for enforcing safety guardrails during outreach."""

    def __init__(self, db, config: SafetyConfig | None = None):
        self._db = db
        self._config = config or SafetyConfig()
        self._rate_limits: dict[str, RateLimitState] = {}
        self._warmup_states: dict[str, AccountWarmupState] = {}

    async def initialize(self) -> None:
        """Initialize the safety service, loading existing states from DB."""
        # Load safety config from DB
        from src.database.repositories.safety import SafetyRepository
        repo = SafetyRepository(self._db)
        db_config = await repo.get_safety_config()
        if db_config:
            self._config = SafetyConfig(**db_config)

    async def check_can_send(
        self,
        account_phone: str,
        channel_id: int | None = None,
        is_new_contact: bool = False,
    ) -> SafetyCheck:
        """Check if a message can be sent based on rate limits and safety rules."""
        from src.database.repositories.safety import SafetyRepository

        repo = SafetyRepository(self._db)
        state = await repo.get_rate_limit_state(account_phone)

        if not state:
            state = await repo.create_rate_limit_state(account_phone)

        now = datetime.now()
        warnings = []
        rejection_reason = None
        requires_approval = False
        suggested_delay = None
        risk_level = RiskLevel.LOW

        # Check warmup status
        warmup = await repo.get_warmup_state(account_phone)
        if warmup and self._config.warmup_enabled:
            warmup_obj = AccountWarmupState(**warmup)
            if not warmup_obj.is_warmed_up:
                daily_limit = warmup_obj.get_current_limit()
                messages_today = warmup_obj.messages_sent_today
                if messages_today >= daily_limit:
                    return SafetyCheck(
                        is_allowed=False,
                        risk_level=RiskLevel.HIGH,
                        rejection_reason=f"Warmup daily limit reached ({messages_today}/{daily_limit})",
                        requires_approval=True,
                    )

        # Check flood wait
        if state.get("flood_wait_until"):
            flood_until = datetime.fromisoformat(state["flood_wait_until"])
            if now < flood_until:
                return SafetyCheck(
                    is_allowed=False,
                    risk_level=RiskLevel.CRITICAL,
                    rejection_reason=f"Account in flood wait until {flood_until.isoformat()}",
                    suggested_delay_seconds=int((flood_until - now).total_seconds()) + 60,
                )

        # Check hourly limit
        hour_window = state.get("messages_last_hour_window")
        if hour_window:
            hour_window_dt = datetime.fromisoformat(hour_window)
            if (now - hour_window_dt).total_seconds() > 3600:
                # Reset hour counter
                state["messages_last_hour"] = 0
                state["messages_last_hour_window"] = now.isoformat()

        if state.get("messages_last_hour", 0) >= self._config.max_messages_per_hour:
            return SafetyCheck(
                is_allowed=False,
                risk_level=RiskLevel.HIGH,
                rejection_reason=f"Hourly message limit reached ({self._config.max_messages_per_hour}/hour)",
                suggested_delay_seconds=3600,
            )

        # Check daily limit
        day_window = state.get("messages_today_window")
        if day_window:
            day_window_dt = datetime.fromisoformat(day_window)
            if (now - day_window_dt).days >= 1:
                # Reset day counter
                state["messages_today"] = 0
                state["messages_today_window"] = now.isoformat()

        if state.get("messages_today", 0) >= self._config.max_messages_per_day:
            return SafetyCheck(
                is_allowed=False,
                risk_level=RiskLevel.HIGH,
                rejection_reason=f"Daily message limit reached ({self._config.max_messages_per_day}/day)",
                suggested_delay_seconds=86400,
            )

        # Check channel-specific limits
        if channel_id:
            channel_counts = state.get("channel_message_counts", {})
            ch_key = str(channel_id)

            # Check per-hour per-channel
            if ch_key in channel_counts:
                # Simplified - in real implementation would track per-channel hour windows
                if channel_counts[ch_key] >= self._config.max_messages_per_channel_per_hour:
                    warnings.append(f"High volume to channel {channel_id}")
                    risk_level = RiskLevel.MEDIUM

        # Check new contact limits
        if is_new_contact:
            last_new = state.get("last_new_contact_at")
            if last_new:
                last_new_dt = datetime.fromisoformat(last_new)
                elapsed = (now - last_new_dt).total_seconds()
                if elapsed < self._config.min_delay_before_new_contact_sec:
                    return SafetyCheck(
                        is_allowed=False,
                        risk_level=RiskLevel.MEDIUM,
                        rejection_reason=f"Too soon since last new contact ({int(elapsed)}s < {self._config.min_delay_before_new_contact_sec}s)",
                        suggested_delay_seconds=self._config.min_delay_before_new_contact_sec - int(elapsed),
                    )

        # Check if recent message was sent too quickly
        last_msg = state.get("last_message_at")
        if last_msg:
            last_msg_dt = datetime.fromisoformat(last_msg)
            elapsed = (now - last_msg_dt).total_seconds()
            min_delay = self._config.min_delay_between_messages_sec

            # Add random jitter
            min_delay += random.randint(*self._config.random_delay_range)

            if elapsed < min_delay:
                suggested_delay = min_delay - elapsed
                if self._config.safety_level == SafetyLevel.CONSERVATIVE:
                    return SafetyCheck(
                        is_allowed=False,
                        risk_level=RiskLevel.LOW,
                        rejection_reason=f"Minimum delay not reached ({elapsed:.1f}s < {min_delay}s)",
                        suggested_delay_seconds=int(suggested_delay),
                    )
                else:
                    warnings.append(f"Minimum delay recommended: {int(suggested_delay)}s")

        # Check approval requirements
        if self._config.always_approve_first_message:
            requires_approval = True

        # Determine final risk level
        if warnings and risk_level == RiskLevel.LOW:
            risk_level = RiskLevel.MEDIUM

        return SafetyCheck(
            is_allowed=True,
            risk_level=risk_level,
            warnings=warnings,
            requires_approval=requires_approval,
            suggested_delay_seconds=suggested_delay,
        )

    async def analyze_message_safety(
        self,
        message_text: str,
        target_channel_id: int | None = None,
        account_phone: str | None = None,
    ) -> MessageSafetyReport:
        """Analyze a message for spam, duplicates, and safety issues."""
        report = MessageSafetyReport(
            message_text=message_text,
            target_channel_id=target_channel_id,
            checked_at=datetime.now().isoformat(),
        )

        # Check for URLs
        url_pattern = r'https?://[^\s<>"]+|www\.[^\s<>"]+'
        report.contains_url = bool(re.search(url_pattern, message_text))
        if report.contains_url:
            url_count = len(re.findall(url_pattern, message_text))
            if url_count > self._config.max_url_per_message:
                report.spam_triggers.append(f"Too many URLs ({url_count})")

        # Check for phone numbers
        phone_pattern = r'[\+]?[(]?[0-9]{3}[)]?[-\s\.]?[0-9]{3}[-\s\.]?[0-9]{4,6}'
        report.contains_phone = bool(re.search(phone_pattern, message_text))

        # Check for email
        email_pattern = r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}'
        report.contains_email = bool(re.search(email_pattern, message_text))

        # Check CAPS ratio
        if len(message_text) > 0:
            caps = sum(1 for c in message_text if c.isupper())
            report.all_caps_ratio = caps / len(message_text)
            if report.all_caps_ratio > self._config.max_caps_ratio:
                report.spam_triggers.append(f"Too many caps ({report.all_caps_ratio:.1%})")

        # Count emojis (simplified)
        emoji_pattern = r'[\U0001F600-\U0001F64F\U0001F300-\U0001F5FF\U0001F680-\U0001F6FF\U0001F1E0-\U0001F1FF]'
        report.emoji_count = len(re.findall(emoji_pattern, message_text))
        if report.emoji_count > self._config.max_emoji_per_message:
            report.spam_triggers.append(f"Too many emojis ({report.emoji_count})")

        # Calculate spam probability
        spam_score = 0.0
        if report.spam_triggers:
            spam_score = min(0.9, len(report.spam_triggers) * 0.3)
        if report.contains_url and report.contains_phone:
            spam_score += 0.2
        if report.all_caps_ratio > 0.5:
            spam_score += 0.3

        report.spam_probability = min(1.0, spam_score)

        # Check for duplicates (simplified - would need full message history)
        # In production, this would use vector similarity or fuzzy matching
        from src.database.repositories.safety import SafetyRepository
        repo = SafetyRepository(self._db)

        # Check approval queue for similar recent messages
        recent_queue = await repo.get_pending_approvals(limit=20)
        similar = []
        for item in recent_queue:
            if item["message_text"] and self._text_similarity(message_text, item["message_text"]) > self._config.duplicate_threshold:
                similar.append(item)

        report.similar_messages_count = len(similar)
        if similar:
            best_match = max(similar, key=lambda s: self._text_similarity(message_text, s["message_text"]))
            report.duplicate_similarity = self._text_similarity(message_text, best_match["message_text"])
            report.is_duplicate = report.duplicate_similarity > self._config.duplicate_threshold
            if report.is_duplicate:
                report.spam_triggers.append(f"Duplicate message ({report.duplicate_similarity:.1%})")

        # Determine risk level and approval status
        if report.spam_probability >= self._config.spam_threshold:
            report.risk_level = RiskLevel.HIGH
            report.approval_status = ApprovalStatus.AUTO_REJECTED
            report.rejection_reason = f"Spam probability too high ({report.spam_probability:.1%})"
        elif report.is_duplicate:
            report.risk_level = RiskLevel.MEDIUM
            report.approval_status = ApprovalStatus.PENDING
            report.rejection_reason = "Duplicate message detected"
        elif report.spam_triggers:
            report.risk_level = RiskLevel.MEDIUM
            report.approval_status = ApprovalStatus.PENDING
        else:
            report.risk_level = RiskLevel.LOW
            report.approval_status = ApprovalStatus.AUTO_APPROVED
            report.recommended_action = "approve"

        return report

    def _text_similarity(self, text1: str, text2: str) -> float:
        """Calculate simple text similarity using word overlap."""
        if not text1 or not text2:
            return 0.0

        words1 = set(re.findall(r'\w+', text1.lower()))
        words2 = set(re.findall(r'\w+', text2.lower()))

        if not words1 or not words2:
            return 0.0

        intersection = words1 & words2
        union = words1 | words2

        return len(intersection) / len(union) if union else 0.0

    async def record_message_sent(
        self,
        account_phone: str,
        channel_id: int | None = None,
        is_new_contact: bool = False,
        telegram_message_id: int | None = None,
    ) -> None:
        """Record that a message was sent for rate limit tracking."""
        from src.database.repositories.safety import SafetyRepository

        repo = SafetyRepository(self._db)

        # Get current state
        state = await repo.get_rate_limit_state(account_phone)
        now = datetime.now().isoformat()

        updates = {
            "messages_last_hour": (state.get("messages_last_hour", 0) + 1),
            "messages_today": (state.get("messages_today", 0) + 1),
            "last_message_at": now,
        }

        if is_new_contact:
            updates["last_new_contact_at"] = now

        if channel_id:
            updates["channel_id"] = channel_id

        await repo.update_rate_limit_state(account_phone, **updates)

        # Update warmup if applicable
        warmup = await repo.get_warmup_state(account_phone)
        if warmup and self._config.warmup_enabled:
            await repo.increment_warmup_messages(account_phone)

    async def log_safety_event(
        self,
        event_type: str,
        severity: RiskLevel,
        description: str,
        account_phone: str | None = None,
        details: dict | None = None,
        action_taken: str = "logged",
    ) -> int:
        """Log a safety event."""
        from src.database.repositories.safety import SafetyRepository

        repo = SafetyRepository(self._db)
        return await repo.log_safety_event(
            event_type=event_type,
            severity=severity.value,
            description=description,
            account_phone=account_phone,
            details=details,
            action_taken=action_taken,
        )

    async def get_warmup_state(self, account_phone: str) -> AccountWarmupState:
        """Get the warmup state for an account."""
        from src.database.repositories.safety import SafetyRepository

        repo = SafetyRepository(self._db)
        warmup = await repo.get_warmup_state(account_phone)

        if not warmup:
            # Create new warmup state
            warmup = await repo.create_warmup_state(
                account_phone,
                days_required=self._config.warmup_days_required
            )

        return AccountWarmupState(**warmup)

    async def reset_daily_counters(self) -> None:
        """Reset all daily counters (should be run daily)."""
        from src.database.repositories.safety import SafetyRepository

        repo = SafetyRepository(self._db)

        # Get all accounts with rate limit state
        cur = await self._db.execute("SELECT account_phone FROM rate_limit_state")
        rows = await cur.fetchall()

        for row in rows:
            phone = row["account_phone"]
            await repo.update_rate_limit_state(
                phone,
                messages_today=0,
                messages_today_window=datetime.now().isoformat(),
            )

            # Also reset warmup daily
            await repo.reset_warmup_daily_counters(phone)

    async def get_safety_summary(self, account_phone: str | None = None) -> dict:
        """Get a summary of safety status."""
        from src.database.repositories.safety import SafetyRepository

        repo = SafetyRepository(self._db)

        recent_events = await repo.get_recent_safety_events(
            account_phone=account_phone,
            limit=50
        )

        # Count by type
        by_type: dict[str, int] = {}
        for event in recent_events:
            et = event["event_type"]
            by_type[et] = by_type.get(et, 0) + 1

        # Get pending approvals
        pending = await repo.get_pending_approvals(limit=20)

        return {
            "account_phone": account_phone,
            "recent_events_count": len(recent_events),
            "events_by_type": by_type,
            "pending_approvals": len(pending),
            "config": self._config.model_dump(),
        }

    @property
    def config(self) -> SafetyConfig:
        """Get the current safety configuration."""
        return self._config

    async def update_config(self, **updates) -> SafetyConfig:
        """Update safety configuration."""
        from src.database.repositories.safety import SafetyRepository

        # Update local config
        current = self._config.model_dump()
        current.update(updates)
        self._config = SafetyConfig(**current)

        # Persist to DB
        repo = SafetyRepository(self._db)
        await repo.update_safety_config(**updates)

        return self._config
