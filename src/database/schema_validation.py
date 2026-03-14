"""Database schema extensions for startup validation features.

These tables support:
- Pain point detection and clustering
- Lead qualification and scoring
- Outreach sequences and tracking
- A/B hypothesis testing
- Safety guardrails and rate limiting
"""

VALIDATION_SCHEMA_SQL = """
-- ============================================================
-- PAIN POINT DETECTION
-- ============================================================

CREATE TABLE IF NOT EXISTS pain_points (
    id INTEGER PRIMARY KEY,
    message_id INTEGER,
    channel_id INTEGER,
    sender_id INTEGER,
    sender_name TEXT,

    pain_text TEXT NOT NULL,
    category TEXT NOT NULL,
    severity TEXT NOT NULL,
    confidence REAL DEFAULT 0.5,

    keywords TEXT,  -- JSON array
    context_snippet TEXT,

    cluster_id INTEGER,
    is_repeated INTEGER DEFAULT 0,
    repeat_count INTEGER DEFAULT 1,

    detected_at TEXT DEFAULT (datetime('now')),
    validated_at TEXT,
    is_validated INTEGER DEFAULT 0,

    FOREIGN KEY (message_id) REFERENCES messages(id),
    FOREIGN KEY (channel_id) REFERENCES channels(channel_id)
);

CREATE INDEX IF NOT EXISTS idx_pain_points_sender
    ON pain_points(sender_id);
CREATE INDEX IF NOT EXISTS idx_pain_points_cluster
    ON pain_points(cluster_id);
CREATE INDEX IF NOT EXISTS idx_pain_points_severity
    ON pain_points(severity);
CREATE INDEX IF NOT EXISTS idx_pain_points_detected
    ON pain_points(detected_at);


CREATE TABLE IF NOT EXISTS pain_clusters (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    category TEXT NOT NULL,
    avg_severity TEXT NOT NULL,
    pain_count INTEGER DEFAULT 0,
    unique_users INTEGER DEFAULT 0,
    unique_channels INTEGER DEFAULT 0,

    trend_direction TEXT DEFAULT 'stable',
    trend_change_percent REAL DEFAULT 0.0,

    first_seen_at TEXT,
    last_seen_at TEXT,

    related_keywords TEXT,  -- JSON array
    suggested_solutions TEXT,  -- JSON array
    market_potential_score REAL DEFAULT 0.0,

    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_pain_clusters_category
    ON pain_clusters(category);
CREATE INDEX IF NOT EXISTS idx_pain_clusters_potential
    ON pain_clusters(market_potential_score);


-- ============================================================
-- LEAD QUALIFICATION
-- ============================================================

CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY,
    sender_id INTEGER UNIQUE,
    sender_name TEXT,
    username TEXT,

    role TEXT DEFAULT 'unknown',
    role_confidence REAL DEFAULT 0.5,
    budget_authority TEXT DEFAULT 'unknown',

    fit_score REAL DEFAULT 0.0,
    pain_score REAL DEFAULT 0.0,
    activity_score REAL DEFAULT 0.0,
    intent_score REAL DEFAULT 0.0,
    overall_score REAL DEFAULT 0.0,

    status TEXT DEFAULT 'cold',

    pain_points TEXT,  -- JSON array
    pain_count INTEGER DEFAULT 0,
    last_pain_at TEXT,

    channels_active TEXT,  -- JSON array
    channels_active_count INTEGER DEFAULT 0,
    total_messages INTEGER DEFAULT 0,
    avg_messages_per_day REAL DEFAULT 0.0,

    first_seen_at TEXT,
    last_seen_at TEXT,
    last_contacted_at TEXT,
    next_follow_up_at TEXT,

    source_channels TEXT,  -- JSON array
    source_channel_count INTEGER DEFAULT 0,

    notes TEXT,
    tags TEXT,  -- JSON array

    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_leads_sender
    ON leads(sender_id);
CREATE INDEX IF NOT EXISTS idx_leads_status
    ON leads(status);
CREATE INDEX IF NOT EXISTS idx_leads_overall_score
    ON leads(overall_score);
CREATE INDEX IF NOT EXISTS idx_leads_role
    ON leads(role);


CREATE TABLE IF NOT EXISTS lead_enrichment (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER,
    sender_id INTEGER,

    is_technical INTEGER DEFAULT 0,
    is_business INTEGER DEFAULT 0,
    is_decision_maker INTEGER DEFAULT 0,

    communication_style TEXT DEFAULT 'neutral',
    language TEXT DEFAULT 'ru',

    active_hours TEXT,  -- JSON array
    active_days TEXT,  -- JSON array
    avg_response_time_hours REAL,

    mentions_others INTEGER DEFAULT 0,
    asked_questions INTEGER DEFAULT 0,
    shared_problems INTEGER DEFAULT 0,
    shared_solutions INTEGER DEFAULT 0,

    enriched_at TEXT DEFAULT (datetime('now')),

    FOREIGN KEY (lead_id) REFERENCES leads(id),
    UNIQUE(lead_id)
);

CREATE INDEX IF NOT EXISTS idx_lead_enrichment_sender
    ON lead_enrichment(sender_id);


-- ============================================================
-- OUTREACH SEQUENCES
-- ============================================================

CREATE TABLE IF NOT EXISTS outreach_sequences (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    status TEXT DEFAULT 'draft',

    target_lead_id INTEGER,
    target_sender_id INTEGER,
    target_channel_id INTEGER,
    account_phone TEXT,

    total_steps INTEGER DEFAULT 0,
    completed_steps INTEGER DEFAULT 0,

    template_type TEXT DEFAULT 'customer_dev',
    pain_point_id INTEGER,

    start_at TEXT,
    started_at TEXT,
    completed_at TEXT,

    messages_sent INTEGER DEFAULT 0,
    messages_replied INTEGER DEFAULT 0,
    response_rate REAL DEFAULT 0.0,

    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_outreach_sequences_status
    ON outreach_sequences(status);
CREATE INDEX IF NOT EXISTS idx_outreach_sequences_lead
    ON outreach_sequences(target_lead_id);
CREATE INDEX IF NOT EXISTS idx_outreach_sequences_account
    ON outreach_sequences(account_phone);


CREATE TABLE IF NOT EXISTS outreach_steps (
    id INTEGER PRIMARY KEY,
    sequence_id INTEGER,
    step_order INTEGER DEFAULT 0,

    name TEXT NOT NULL,
    message_type TEXT NOT NULL,
    delay_days INTEGER DEFAULT 0,
    delay_hours INTEGER DEFAULT 0,

    template TEXT NOT NULL,
    personalization_vars TEXT,  -- JSON

    status TEXT DEFAULT 'pending',
    requires_approval INTEGER DEFAULT 0,

    scheduled_at TEXT,
    sent_at TEXT,
    delivered_at TEXT,
    read_at TEXT,

    reply_message_id INTEGER,
    reply_text TEXT,

    error_message TEXT,

    created_at TEXT DEFAULT (datetime('now')),

    FOREIGN KEY (sequence_id) REFERENCES outreach_sequences(id)
);

CREATE INDEX IF NOT EXISTS idx_outreach_steps_sequence
    ON outreach_steps(sequence_id);
CREATE INDEX IF NOT EXISTS idx_outreach_steps_status
    ON outreach_steps(status);
CREATE INDEX IF NOT EXISTS idx_outreach_steps_scheduled
    ON outreach_steps(scheduled_at);


CREATE TABLE IF NOT EXISTS outreach_templates (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    category TEXT DEFAULT 'customer_dev',

    steps TEXT,  -- JSON array of step configs

    is_active INTEGER DEFAULT 1,
    use_count INTEGER DEFAULT 0,

    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);


CREATE TABLE IF NOT EXISTS outreach_messages (
    id INTEGER PRIMARY KEY,
    sequence_id INTEGER,
    step_id INTEGER,

    direction TEXT DEFAULT 'outbound',
    telegram_message_id INTEGER,

    sender_phone TEXT,
    recipient_id INTEGER,
    recipient_username TEXT,

    text TEXT NOT NULL,
    sent_at TEXT,
    read_at TEXT,

    status TEXT DEFAULT 'pending',

    response_time_seconds INTEGER,
    thread_length INTEGER DEFAULT 0,

    created_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_outreach_messages_sequence
    ON outreach_messages(sequence_id);
CREATE INDEX IF NOT EXISTS idx_outreach_messages_recipient
    ON outreach_messages(recipient_id);


-- ============================================================
-- A/B EXPERIMENTS
-- ============================================================

CREATE TABLE IF NOT EXISTS hypotheses (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,

    hypothesis_statement TEXT NOT NULL,
    target_audience TEXT NOT NULL,
    problem_statement TEXT NOT NULL,

    status TEXT DEFAULT 'draft',

    success_criteria TEXT NOT NULL,
    success_threshold REAL DEFAULT 0.0,

    estimated_duration_days INTEGER DEFAULT 14,
    estimated_sample_size INTEGER DEFAULT 100,

    created_at TEXT DEFAULT (datetime('now')),
    started_at TEXT,
    completed_at TEXT
);


CREATE TABLE IF NOT EXISTS experiments (
    id INTEGER PRIMARY KEY,
    hypothesis_id INTEGER,
    name TEXT NOT NULL,
    description TEXT,

    experiment_type TEXT NOT NULL,
    status TEXT DEFAULT 'draft',

    channel_ids TEXT,  -- JSON array
    target_roles TEXT,  -- JSON array

    min_sample_size INTEGER DEFAULT 50,
    max_sample_size INTEGER DEFAULT 500,

    confidence_level REAL DEFAULT 0.95,
    minimum_detectable_effect REAL DEFAULT 0.1,

    start_at TEXT,
    started_at TEXT,
    completed_at TEXT,

    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now')),

    FOREIGN KEY (hypothesis_id) REFERENCES hypotheses(id)
);

CREATE INDEX IF NOT EXISTS idx_experiments_status
    ON experiments(status);
CREATE INDEX IF NOT EXISTS idx_experiments_hypothesis
    ON experiments(hypothesis_id);


CREATE TABLE IF NOT EXISTS experiment_variants (
    id INTEGER PRIMARY KEY,
    experiment_id INTEGER,
    name TEXT NOT NULL,
    description TEXT,

    variant_type TEXT DEFAULT 'A',
    is_control INTEGER DEFAULT 0,

    status TEXT DEFAULT 'active',

    config TEXT,  -- JSON
    message_template TEXT,
    pain_point_keywords TEXT,  -- JSON array

    traffic_allocation REAL DEFAULT 0.5,

    sample_size INTEGER DEFAULT 0,
    conversions INTEGER DEFAULT 0,
    conversion_rate REAL DEFAULT 0.0,
    responses INTEGER DEFAULT 0,
    response_rate REAL DEFAULT 0.0,

    p_value REAL,
    confidence_interval TEXT,  -- JSON array [lower, upper]
    is_significant INTEGER DEFAULT 0,
    is_winner INTEGER DEFAULT 0,

    created_at TEXT DEFAULT (datetime('now')),

    FOREIGN KEY (experiment_id) REFERENCES experiments(id)
);

CREATE INDEX IF NOT EXISTS idx_experiment_variants_experiment
    ON experiment_variants(experiment_id);


CREATE TABLE IF NOT EXISTS experiment_events (
    id INTEGER PRIMARY KEY,
    experiment_id INTEGER,
    variant_id INTEGER,

    event_type TEXT NOT NULL,
    lead_id INTEGER,
    sender_id INTEGER,

    metadata TEXT,  -- JSON

    occurred_at TEXT DEFAULT (datetime('now')),

    FOREIGN KEY (experiment_id) REFERENCES experiments(id),
    FOREIGN KEY (variant_id) REFERENCES experiment_variants(id)
);

CREATE INDEX IF NOT EXISTS idx_experiment_events_experiment
    ON experiment_events(experiment_id);
CREATE INDEX IF NOT EXISTS idx_experiment_events_sender
    ON experiment_events(sender_id);


-- ============================================================
-- SAFETY & RATE LIMITING
-- ============================================================

CREATE TABLE IF NOT EXISTS safety_config (
    id INTEGER PRIMARY KEY,
    enabled INTEGER DEFAULT 1,
    safety_level TEXT DEFAULT 'moderate',

    max_messages_per_hour INTEGER DEFAULT 10,
    max_messages_per_day INTEGER DEFAULT 50,
    max_messages_per_channel_per_hour INTEGER DEFAULT 3,
    max_messages_per_channel_per_day INTEGER DEFAULT 10,

    min_delay_between_messages_sec INTEGER DEFAULT 300,
    min_delay_between_channels_sec INTEGER DEFAULT 60,

    max_new_contacts_per_day INTEGER DEFAULT 20,
    max_new_contacts_per_hour INTEGER DEFAULT 5,

    spam_threshold REAL DEFAULT 0.7,
    duplicate_threshold REAL DEFAULT 0.85,

    warmup_enabled INTEGER DEFAULT 1,
    warmup_days_required INTEGER DEFAULT 7,

    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);


CREATE TABLE IF NOT EXISTS rate_limit_state (
    id INTEGER PRIMARY KEY,
    account_phone TEXT NOT NULL UNIQUE,

    messages_last_hour INTEGER DEFAULT 0,
    messages_last_hour_window TEXT,

    messages_today INTEGER DEFAULT 0,
    messages_today_window TEXT,

    channel_message_counts TEXT,  -- JSON {channel_id: count}
    channel_last_message TEXT,  -- JSON {channel_id: timestamp}

    last_message_at TEXT,
    last_new_contact_at TEXT,

    flood_wait_until TEXT,
    flood_waits_today INTEGER DEFAULT 0,

    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_rate_limit_account
    ON rate_limit_state(account_phone);


CREATE TABLE IF NOT EXISTS account_warmup (
    id INTEGER PRIMARY KEY,
    account_phone TEXT NOT NULL UNIQUE,

    is_warmed_up INTEGER DEFAULT 0,
    warmup_start_date TEXT,
    warmup_days_elapsed INTEGER DEFAULT 0,
    warmup_days_required INTEGER DEFAULT 7,

    day_1_limit INTEGER DEFAULT 5,
    day_2_limit INTEGER DEFAULT 10,
    day_3_limit INTEGER DEFAULT 15,
    day_4_limit INTEGER DEFAULT 20,
    day_5_limit INTEGER DEFAULT 30,
    day_6_limit INTEGER DEFAULT 40,
    day_7_plus_limit INTEGER DEFAULT 50,

    current_day_limit INTEGER DEFAULT 5,
    messages_sent_today INTEGER DEFAULT 0,

    warmup_complete INTEGER DEFAULT 0,
    violations TEXT,  -- JSON array

    updated_at TEXT DEFAULT (datetime('now'))
);


CREATE TABLE IF NOT EXISTS safety_events (
    id INTEGER PRIMARY KEY,
    event_type TEXT NOT NULL,
    severity TEXT NOT NULL,

    account_phone TEXT,
    channel_id INTEGER,
    target_user_id INTEGER,

    description TEXT NOT NULL,
    details TEXT,  -- JSON

    action_taken TEXT NOT NULL,
    action_by TEXT,

    created_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_safety_events_type
    ON safety_events(event_type);
CREATE INDEX IF NOT EXISTS idx_safety_events_account
    ON safety_events(account_phone);
CREATE INDEX IF NOT EXISTS idx_safety_events_created
    ON safety_events(created_at);


CREATE TABLE IF NOT EXISTS message_approval_queue (
    id INTEGER PRIMARY KEY,
    message_text TEXT NOT NULL,
    target_channel_id INTEGER,
    target_user_id INTEGER,

    account_phone TEXT,
    sequence_id INTEGER,
    step_id INTEGER,

    spam_probability REAL DEFAULT 0.0,
    duplicate_probability REAL DEFAULT 0.0,
    risk_level TEXT DEFAULT 'medium',

    approval_status TEXT DEFAULT 'pending',

    suggested_action TEXT,
    rejection_reason TEXT,

    reviewed_by TEXT,
    reviewed_at TEXT,

    created_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_approval_queue_status
    ON message_approval_queue(approval_status);
CREATE INDEX IF NOT EXISTS idx_approval_queue_created
    ON message_approval_queue(created_at);
"""


def get_validation_schema() -> str:
    """Return the validation schema SQL."""
    return VALIDATION_SCHEMA_SQL
