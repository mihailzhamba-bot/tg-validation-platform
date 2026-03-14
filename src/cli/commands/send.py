"""CLI command for sending messages to Telegram channels/chats."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from src.cli import runtime
from src.services.message_send_service import MessageSendService


def run(args: argparse.Namespace) -> None:
    """Send a message to a Telegram channel or chat.

    Usage:
        python -m src.main send <channel_id> <message>
        python -m src.main send <channel_id> <message> --reply-to <msg_id>
    """
    if len(args.remaining) < 2:
        print("Usage: send <channel_id> <message_text> [--reply-to MSG_ID]")
        print("Example: send -1001234567890 'Hello, world!'")
        sys.exit(1)

    try:
        channel_id = int(args.remaining[0])
    except ValueError:
        print(f"Error: channel_id must be an integer, got '{args.remaining[0]}'")
        sys.exit(1)

    message_text = args.remaining[1]

    async def _run() -> None:
        config, db = await runtime.init_db(args.config)
        _, pool = await runtime.init_pool(config, db)

        if not pool.clients:
            logging.error("No connected accounts. Run 'serve' and add accounts via web UI.")
            await db.close()
            sys.exit(1)

        try:
            service = MessageSendService(pool)

            # Get available phones
            phones = await service.get_available_phones()
            if not phones:
                print("Error: No active accounts found")
                sys.exit(1)

            phone = phones[0]
            print(f"Using account: {phone}")
            print(f"Sending to channel: {channel_id}")
            print(f"Message: {message_text[:100]}{'...' if len(message_text) > 100 else ''}")

            message_id = await service.send_message(
                phone=phone,
                target_dialog_id=channel_id,
                text=message_text,
                reply_to=args.reply_to,
            )

            print(f"\n✓ Message sent successfully!")
            print(f"  Message ID: {message_id}")
            print(f"  Channel: {channel_id}")

        except Exception as e:
            logging.exception("Failed to send message")
            print(f"Error: {e}")
            sys.exit(1)
        finally:
            await pool.disconnect_all()
            await db.close()

    asyncio.run(_run())


def install_parser(parser: argparse.ArgumentParser) -> None:
    """Install the send command parser."""
    parser.add_argument(
        "remaining",
        nargs=argparse.REMAINDER,
        help="channel_id and message text",
    )
    parser.add_argument(
        "--reply-to",
        type=int,
        default=None,
        help="Message ID to reply to",
    )
    parser.set_defaults(run=run)
