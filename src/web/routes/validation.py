"""Web routes for startup validation platform dashboard."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from fastapi import Request
from starlette.datastructures import URL

from src.config import get_config
from src.web.panel_auth import require_auth


# Template helpers
def render_with_context(template_name: str, context: dict[str, Any]) -> str:
    """Render template with validation-specific context."""
    from src.web.app import get_templates

    templates = get_templates()
    return templates.TemplateResponse(template_name, context)


def get_base_context(request: Request) -> dict[str, Any]:
    """Get base template context."""
    config = get_config()
    validation_config = config.get("validation", {})

    return {
        "request": request,
        "config": config,
        "validation": validation_config,
        "enabled": validation_config.get("enabled", False),
    }


@require_auth
async def validation_overview(request: Request) -> str:
    """Main validation dashboard overview."""
    from src.database import Database

    db: Database = request.app.state.db
    context = get_base_context(request)

    # Get stats
    from src.database.repositories.leads import LeadsRepository
    from src.database.repositories.pain_points import PainPointsRepository
    from src.database.repositories.outreach import OutreachRepository
    from src.database.repositories.experiments import ExperimentsRepository

    leads_repo = LeadsRepository(db.db)
    pains_repo = PainPointsRepository(db.db)
    outreach_repo = OutreachRepository(db.db)
    experiments_repo = ExperimentsRepository(db.db)

    # Lead stats
    lead_stats = await leads_repo.get_lead_stats()
    context["lead_stats"] = lead_stats

    # Pain stats (last 30 days)
    pain_stats = await pains_repo.get_pain_stats(days=30)
    context["pain_stats"] = pain_stats

    # Top pains
    top_pains = await pains_repo.get_top_pains(days=7, limit=10)
    context["top_pains"] = top_pains

    # Outreach stats
    active_sequences = await outreach_repo.get_sequences(status="running", limit=100)
    context["active_sequences"] = len(active_sequences)

    # Experiments
    active_experiments = await experiments_repo.get_experiments(status="running", limit=100)
    context["active_experiments"] = len(active_experiments)

    # Safety summary
    from src.services.safety import SafetyService
    safety = SafetyService(db.db)
    await safety.initialize()
    summary = await safety.get_safety_summary()
    context["safety_summary"] = summary

    return render_with_context("validation/overview.html", context)


@require_auth
async def leads_page(request: Request) -> str:
    """Leads management page."""
    from src.database import Database

    db: Database = request.app.state.db
    context = get_base_context(request)

    # Get filters from query params
    status = request.query_params.get("status")
    role = request.query_params.get("role")
    min_score = request.query_params.get("min_score")
    limit = int(request.query_params.get("limit", 50))

    from src.database.repositories.leads import LeadsRepository
    repo = LeadsRepository(db.db)

    leads_data = await repo.get_leads(
        status=status,
        role=role,
        min_score=float(min_score) if min_score else None,
        limit=limit,
        sort_by="overall_score",
        sort_order="desc",
    )

    context["leads"] = leads_data
    context["filters"] = {"status": status, "role": role, "min_score": min_score}

    return render_with_context("validation/leads.html", context)


@require_auth
async def lead_detail(request: Request) -> str:
    """Lead detail page."""
    from src.database import Database

    db: Database = request.app.state.db
    context = get_base_context(request)

    lead_id = int(request.path_params["lead_id"])

    from src.database.repositories.leads import LeadsRepository
    repo = LeadsRepository(db.db)

    lead = await repo.get_lead(lead_id)
    if not lead:
        return render_with_context("error.html", {
            **context,
            "error": "Lead not found",
        })

    context["lead"] = lead

    # Get related messages
    messages = await db.execute_fetchall(
        """SELECT * FROM messages
        WHERE sender_id = ?
        ORDER BY date DESC
        LIMIT 20""",
        (lead["sender_id"],)
    )
    context["messages"] = [dict(m) for m in messages]

    # Get pain points
    from src.database.repositories.pain_points import PainPointsRepository
    pains_repo = PainPointsRepository(db.db)
    pains = await pains_repo.get_pain_points(sender_id=lead["sender_id"], limit=20)
    context["pain_points"] = pains

    # Get outreach sequences
    from src.database.repositories.outreach import OutreachRepository
    outreach_repo = OutreachRepository(db.db)
    sequences = await outreach_repo.get_sequences(target_lead_id=lead_id, limit=10)
    context["sequences"] = sequences

    return render_with_context("validation/lead_detail.html", context)


@require_auth
async def pains_page(request: Request) -> str:
    """Pain points analysis page."""
    from src.database import Database

    db: Database = request.app.state.db
    context = get_base_context(request)

    # Get filters
    category = request.query_params.get("category")
    severity = request.query_params.get("severity")
    days = int(request.query_params.get("days", 7))
    limit = int(request.query_params.get("limit", 100))

    from src.database.repositories.pain_points import PainPointsRepository
    repo = PainPointsRepository(db.db)

    date_from = (datetime.now() - timedelta(days=days)).isoformat()

    pains = await repo.get_pain_points(
        category=category,
        severity=severity,
        date_from=date_from,
        limit=limit,
    )

    context["pain_points"] = pains
    context["filters"] = {"category": category, "severity": severity, "days": days}

    # Get clusters
    clusters = await repo.get_clusters(min_pain_count=2, limit=20)
    context["clusters"] = clusters

    # Get stats
    stats = await repo.get_pain_stats(days=days)
    context["stats"] = stats

    return render_with_context("validation/pains.html", context)


@require_auth
async def outreach_page(request: Request) -> str:
    """Outreach sequences management page."""
    from src.database import Database

    db: Database = request.app.state.db
    context = get_base_context(request)

    # Get filters
    status = request.query_params.get("status", "running")

    from src.database.repositories.outreach import OutreachRepository
    repo = OutreachRepository(db.db)

    sequences = await repo.get_sequences(status=status, limit=100)
    context["sequences"] = sequences
    context["status_filter"] = status

    # Get templates
    templates = await repo.get_templates()
    context["templates"] = templates

    return render_with_context("validation/outreach.html", context)


@require_auth
async def sequence_detail(request: Request) -> str:
    """Outreach sequence detail page."""
    from src.database import Database

    db: Database = request.app.state.db
    context = get_base_context(request)

    sequence_id = int(request.path_params["sequence_id"])

    from src.database.repositories.outreach import OutreachRepository
    repo = OutreachRepository(db.db)

    seq_status = await repo.get_sequence_status(sequence_id)
    context["sequence"] = seq_status

    return render_with_context("validation/sequence_detail.html", context)


@require_auth
async def experiments_page(request: Request) -> str:
    """A/B experiments management page."""
    from src.database import Database

    db: Database = request.app.state.db
    context = get_base_context(request)

    # Get filters
    status = request.query_params.get("status", "running")

    from src.database.repositories.experiments import ExperimentsRepository
    repo = ExperimentsRepository(db.db)

    experiments = await repo.get_experiments(status=status, limit=50)

    # Enrich with variant data
    for exp in experiments:
        variants = await repo.get_variants_for_experiment(exp["id"])
        exp["variants"] = variants

    context["experiments"] = experiments
    context["status_filter"] = status

    return render_with_context("validation/experiments.html", context)


@require_auth
async def safety_page(request: Request) -> str:
    """Safety and rate limiting status page."""
    from src.database import Database

    db: Database = request.app.state.db
    context = get_base_context(request)

    from src.services.safety import SafetyService
    from src.database.repositories.safety import SafetyRepository

    safety = SafetyService(db.db)
    await safety.initialize()
    repo = SafetyRepository(db.db)

    # Get config
    context["safety_config"] = safety.config

    # Get recent events
    events = await repo.get_recent_safety_events(limit=100)
    context["recent_events"] = events

    # Get pending approvals
    pending = await repo.get_pending_approvals(limit=50)
    context["pending_approvals"] = pending

    # Get rate limit states
    cur = await db.execute("SELECT * FROM rate_limit_state")
    rate_states = [dict(r) async for r in cur]
    context["rate_limit_states"] = rate_states

    # Get warmup states
    cur = await db.execute("SELECT * FROM account_warmup")
    warmup_states = [dict(r) async for r in cur]
    context["warmup_states"] = warmup_states

    return render_with_context("validation/safety.html", context)


@require_auth
async def analytics_page(request: Request) -> str:
    """Analytics dashboard with charts and insights."""
    from src.database import Database

    db: Database = request.app.state.db
    context = get_base_context(request)

    # Time range
    days = int(request.query_params.get("days", 30))
    date_from = (datetime.now() - timedelta(days=days)).isoformat()

    from src.database.repositories.leads import LeadsRepository
    from src.database.repositories.pain_points import PainPointsRepository

    leads_repo = LeadsRepository(db.db)
    pains_repo = PainPointsRepository(db.db)

    # Lead trends (by status)
    cur = await db.execute(
        """SELECT status, DATE(created_at) as day, COUNT(*) as count
        FROM leads
        WHERE created_at >= ?
        GROUP BY status, day
        ORDER BY day DESC""",
        (date_from,)
    )
    lead_trends = [dict(r) async for r in cur]
    context["lead_trends"] = lead_trends

    # Pain trends (by category)
    cur = await db.execute(
        """SELECT category, DATE(detected_at) as day, COUNT(*) as count
        FROM pain_points
        WHERE detected_at >= ?
        GROUP BY category, day
        ORDER BY day DESC""",
        (date_from,)
    )
    pain_trends = [dict(r) async for r in cur]
    context["pain_trends"] = pain_trends

    # Top channels by lead quality
    cur = await db.execute(
        """SELECT
            c.channel_id, c.title,
            COUNT(DISTINCT l.sender_id) as lead_count,
            AVG(l.overall_score) as avg_score
        FROM leads l
        JOIN channels c ON json_each(l.source_channels) = c.channel_id
        GROUP BY c.channel_id
        ORDER BY avg_score DESC
        LIMIT 20"""
    )
    top_channels = [dict(r) async for r in cur]
    context["top_channels"] = top_channels

    # Outreach performance
    from src.database.repositories.outreach import OutreachRepository
    outreach_repo = OutreachRepository(db.db)

    sequences = await outreach_repo.get_sequences(limit=1000)
    total_sent = sum(s.get("messages_sent", 0) for s in sequences)
    total_replied = sum(s.get("messages_replied", 0) for s in sequences)
    response_rate = (total_replied / total_sent * 100) if total_sent > 0 else 0

    context["outreach_metrics"] = {
        "total_sequences": len(sequences),
        "total_messages_sent": total_sent,
        "total_replies": total_replied,
        "response_rate": round(response_rate, 1),
    }

    context["days"] = days

    return render_with_context("validation/analytics.html", context)


# Register routes
def register_validation_routes(app):
    """Register all validation platform routes."""
    # Page routes
    app.add_route("/validation", validation_overview, methods=["GET"])
    app.add_route("/validation/leads", leads_page, methods=["GET"])
    app.add_route("/validation/leads/{lead_id:int}", lead_detail, methods=["GET"])
    app.add_route("/validation/pains", pains_page, methods=["GET"])
    app.add_route("/validation/outreach", outreach_page, methods=["GET"])
    app.add_route("/validation/outreach/{sequence_id:int}", sequence_detail, methods=["GET"])
    app.add_route("/validation/experiments", experiments_page, methods=["GET"])
    app.add_route("/validation/safety", safety_page, methods=["GET"])
    app.add_route("/validation/analytics", analytics_page, methods=["GET"])

    # Register API routes
    from src.web.routes.validation_api import register_validation_api_routes
    register_validation_api_routes(app)


# Route name to URL helpers
def url_for(request: Request, route_name: str, **params) -> str:
    """Generate URL for a validation route."""
    base = "/validation"
    routes = {
        "overview": f"{base}",
        "leads": f"{base}/leads",
        "lead_detail": f"{base}/leads/{{lead_id}}",
        "pains": f"{base}/pains",
        "outreach": f"{base}/outreach",
        "sequence_detail": f"{base}/outreach/{{sequence_id}}",
        "experiments": f"{base}/experiments",
        "safety": f"{base}/safety",
        "analytics": f"{base}/analytics",
    }

    url_template = routes.get(route_name, f"{base}")
    for key, value in params.items():
        url_template = url_template.replace(f"{{{key}}}", str(value))

    query = "&".join(f"{k}={v}" for k, v in params.items() if f"{{{k}}}" not in routes.get(route_name, ""))
    if query:
        url_template += f"?{query}"

    return url_template
