"""CLI commands for startup validation platform."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta


def validation(args) -> None:
    """Entry point for validation subcommands."""
    if not args.validation_action:
        from src.cli.parser import build_parser
        parser = build_parser()
        parser.parse_args(["validation", "--help"])

    handlers = {
        "analyze-pains": run_analyze_pains,
        "score-leads": run_score_leads,
        "safety-status": run_safety_status,
        "report": run_report,
    }

    handler = handlers.get(args.validation_action)
    if handler:
        handler(args)
    else:
        from src.cli.parser import build_parser
        parser = build_parser()
        parser.parse_args(["validation", "--help"])


def run_analyze_pains(args) -> None:
    """Analyze messages for pain points using LLM."""
    from src.cli import runtime

    async def _run() -> None:
        config, db = await runtime.init_db(args.config)
        _, agent_manager = await runtime.init_pool(config, db)

        try:
            # Get messages
            date_from = (datetime.now() - timedelta(days=args.days)).isoformat()

            if args.channel_id:
                messages = [
                    dict(m)
                    async for m in db.execute_fetchall(
                        """SELECT * FROM messages
                        WHERE channel_id = ? AND date >= ?
                        ORDER BY date DESC LIMIT ?""",
                        (args.channel_id, date_from, args.limit),
                    )
                ]
            else:
                messages = [
                    dict(m)
                    async for m in db.execute_fetchall(
                        """SELECT * FROM messages
                        WHERE date >= ?
                        ORDER BY date DESC LIMIT ?""",
                        (date_from, args.limit),
                    )
                ]

            if not messages:
                print("No messages found for the given criteria.")
                return

            print(f"Analyzing {len(messages)} messages...")

            # Import detector
            from src.services.pain_detector import PainDetectorService

            detector = PainDetectorService(db, agent_manager)  # db is facade, detector will use db.db

            # Analyze
            result = await detector.analyze_messages(messages, args.channel_id)

            # Output results
            print(f"\n=== Pain Point Analysis Results ===")
            print(f"Messages analyzed: {result.total_messages_analyzed}")
            print(f"Pain points found: {len(result.pain_points)}")
            print(f"Clusters identified: {len(result.clusters)}")

            if result.clusters:
                print(f"\n--- Top Pain Clusters ---")
                for i, cluster in enumerate(result.clusters[:5], 1):
                    print(f"{i}. {cluster.name}")
                    print(f"   Category: {cluster.category}")
                    print(f"   Affected users: {cluster.unique_users}")
                    print(f"   Occurrences: {cluster.pain_count}")
                    print(f"   Severity: {cluster.avg_severity}")

            if result.recommendations:
                print(f"\n--- Recommendations ---")
                for rec in result.recommendations:
                    print(f"  • {rec}")

            # Save if requested
            if args.save:
                saved_ids = await detector.save_pain_points(result.pain_points)
                print(f"\nSaved {len(saved_ids)} pain points to database.")

        finally:
            await db.close()

    asyncio.run(_run())


def run_score_leads(args) -> None:
    """Score and qualify leads from recent messages."""
    from src.cli import runtime

    async def _run() -> None:
        config, db = await runtime.init_db(args.config)
        _, agent_manager = await runtime.init_pool(config, db)

        try:
            from src.services.lead_scoring import LeadScoringService

            date_from = (datetime.now() - timedelta(days=args.days)).isoformat()

            # Get active senders
            senders = [
                dict(m)
                async for m in db.execute_fetchall(
                    """SELECT sender_id, sender_name, COUNT(*) as msg_count
                    FROM messages
                    WHERE date >= ? AND sender_id IS NOT NULL
                    GROUP BY sender_id
                    HAVING msg_count >= ?
                    ORDER BY msg_count DESC
                    LIMIT 500""",
                    (date_from, args.min_messages),
                )
            ]

            if not senders:
                print("No qualifying senders found.")
                return

            print(f"Scoring {len(senders)} potential leads...")

            scorer = LeadScoringService(db, agent_manager)

            hot_leads = []
            for sender in senders:
                sender_id = sender["sender_id"]

                # Get messages for this sender
                messages = [
                    dict(m)
                    async for m in db.execute_fetchall(
                        """SELECT * FROM messages
                        WHERE sender_id = ? AND date >= ?
                        ORDER BY date DESC""",
                        (sender_id, date_from),
                    )
                ]

                # Score the lead
                lead = await scorer.score_lead(
                    sender_id=sender_id,
                    sender_name=sender.get("sender_name"),
                    messages=messages,
                )

                if lead.status.value == "hot":
                    hot_leads.append(lead)

                print(
                    f"  {sender['sender_name'] or 'Unknown'}: {lead.overall_score:.0f} ({lead.status.value})"
                )

            print(f"\n=== Summary ===")
            print(f"Total leads scored: {len(senders)}")
            print(f"Hot leads: {len(hot_leads)}")

            if hot_leads:
                print(f"\n--- Top Hot Leads ---")
                for lead in sorted(hot_leads, key=lambda l: l.overall_score, reverse=True)[:10]:
                    print(f"  • {lead.sender_name or 'Unknown'}: {lead.overall_score:.0f}")

        finally:
            await db.close()

    asyncio.run(_run())


def run_safety_status(args) -> None:
    """Show current safety and rate limiting status."""
    from src.cli import runtime

    async def _run() -> None:
        config, db = await runtime.init_db(args.config)

        try:
            from src.services.safety import SafetyService

            safety = SafetyService(db.db)  # Pass raw connection
            await safety.initialize()

            summary = await safety.get_safety_summary(account_phone=args.account)

            print("=== Safety & Rate Limiting Status ===\n")

            print(f"Configuration:")
            cfg = summary["config"]
            print(f"  Safety level: {cfg['safety_level']}")
            print(f"  Max messages/hour: {cfg['max_messages_per_hour']}")
            print(f"  Max messages/day: {cfg['max_messages_per_day']}")
            print(f"  Min delay: {cfg['min_delay_between_messages_sec']}s")
            print(f"  Spam threshold: {cfg['spam_threshold']}")
            print(f"  Warmup enabled: {cfg['warmup_enabled']}")

            print(f"\nRecent events (last 50):")
            if summary["events_by_type"]:
                for event_type, count in summary["events_by_type"].items():
                    print(f"  {event_type}: {count}")
            else:
                print("  No recent events")

            print(f"\nPending approvals: {summary['pending_approvals']}")

            # Get rate limit states
            from src.database.repositories.safety import SafetyRepository
            repo = SafetyRepository(db)

            rate_states = await repo.get_rate_limit_state(args.account) if args.account else None
            if rate_states:
                print(f"\nRate limit state for {args.account}:")
                print(f"  Messages this hour: {rate_states['messages_last_hour']}")
                print(f"  Messages today: {rate_states['messages_today']}")
                print(f"  Flood waits today: {rate_states['flood_waits_today']}")

            warmup = await repo.get_warmup_state(args.account) if args.account else None
            if warmup:
                print(f"\nWarmup state for {args.account}:")
                print(f"  Warmed up: {warmup['is_warmed_up']}")
                print(f"  Days elapsed: {warmup['warmup_days_elapsed']}/{warmup['warmup_days_required']}")
                print(f"  Daily limit: {warmup['current_day_limit']}")
                print(f"  Messages today: {warmup['messages_sent_today']}")

        finally:
            await db.close()

    asyncio.run(_run())


def run_report(args) -> None:
    """Generate a validation report."""
    from src.cli import runtime

    async def _run() -> None:
        config, db = await runtime.init_db(args.config)

        try:
            print(f"=== Startup Validation Report ({args.days} days) ===\n")

            from src.database.repositories.leads import LeadsRepository
            from src.database.repositories.pain_points import PainPointsRepository
            from src.database.repositories.outreach import OutreachRepository

            leads_repo = LeadsRepository(db.db)
            pains_repo = PainPointsRepository(db.db)
            outreach_repo = OutreachRepository(db.db)

            # Lead stats
            lead_stats = await leads_repo.get_lead_stats()
            print(f"Leads:")
            print(f"  Total: {lead_stats['total_leads']}")
            if lead_stats.get("by_status"):
                for status, data in lead_stats["by_status"].items():
                    print(f"  {status.title()}: {data['count']} (avg score: {data['avg_score']})")

            # Pain stats
            pain_stats = await pains_repo.get_pain_stats(days=args.days)
            print(f"\nPain Points:")
            print(f"  Total: {pain_stats['total_pain_points']}")
            print(f"  Users affected: {pain_stats['total_users_affected']}")

            # Top pains
            top_pains = await pains_repo.get_top_pains(days=args.days, limit=5)
            print(f"\n  Top Pain Points:")
            for i, pain in enumerate(top_pains, 1):
                print(f"    {i}. {pain['pain_text'][:60]}...")
                print(f"       {pain['unique_users']} users, {pain['occurrences']} occurrences")

            # Outreach stats
            sequences = await outreach_repo.get_sequences(status="running", limit=1000)
            print(f"\nOutreach:")
            print(f"  Active sequences: {len(sequences)}")

            total_sent = sum(s.get("messages_sent", 0) for s in sequences)
            total_replied = sum(s.get("messages_replied", 0) for s in sequences)
            response_rate = (total_replied / total_sent * 100) if total_sent > 0 else 0

            print(f"  Messages sent: {total_sent}")
            print(f"  Replies: {total_replied}")
            print(f"  Response rate: {response_rate:.1f}%")

            # Recommendation
            print(f"\n=== Recommendation ===")
            hot_count = lead_stats["by_status"].get("hot", {}).get("count", 0)
            if hot_count > 10:
                print("  ACTION: Start outreach to hot leads!")
            elif pain_stats["total_pain_points"] > 50:
                print("  ACTION: Strong signal detected. Consider testing a solution.")
            else:
                print("  INFO: Collect more data or expand channel coverage.")

        finally:
            await db.close()

    asyncio.run(_run())
