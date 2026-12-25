"""Operator commands.

Usage (inside the api container)::

    python -m app.cli seed                       # demo account and sample documents
    python -m app.cli seed --email me@example.com --wait 0

The seed password comes from ``--password``, else ``SEED_DEMO_PASSWORD``, else a random
one is generated and printed once.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

from redis.asyncio import Redis

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import Database
from app.services.email import LoggingEmailSender
from app.services.ingestion.queue import CeleryIngestionQueue
from app.services.progress import RedisProgressBroker
from app.services.seed import DEFAULT_EMAIL, DEFAULT_WORKSPACE, DemoSeeder, SeedOptions
from app.services.storage import build_storage


async def seed(options: SeedOptions) -> list[str]:
    """Create the demo content with the real storage, queue and progress broker."""
    settings = get_settings()
    database = Database.from_settings(settings, pooled=False)
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        seeder = DemoSeeder(
            database.session,
            settings,
            storage=build_storage(settings),
            ingestion_queue=CeleryIngestionQueue(),
            broker=RedisProgressBroker(redis),
            email_sender=LoggingEmailSender(reveal_links=False),
        )
        report = await seeder.run(options)
        return report.lines()
    finally:
        await redis.aclose()
        await database.dispose()


def main(argv: list[str] | None = None) -> int:
    """Entry point for ``python -m app.cli``."""
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)

    seed_cmd = commands.add_parser("seed", help="create a demo account with sample data")
    seed_cmd.add_argument("--email", default=DEFAULT_EMAIL)
    seed_cmd.add_argument("--password", help="default: $SEED_DEMO_PASSWORD or a random one")
    seed_cmd.add_argument("--name", default="Demo User", help="the account's full name")
    seed_cmd.add_argument("--workspace", default=DEFAULT_WORKSPACE)
    seed_cmd.add_argument(
        "--wait",
        type=float,
        default=900,
        metavar="SECONDS",
        help="how long to wait for the documents to be processed (0 = don't wait)",
    )

    args = parser.parse_args(argv)
    configure_logging("INFO", json_logs=False)
    try:
        options = SeedOptions(
            email=args.email,
            password=args.password or os.getenv("SEED_DEMO_PASSWORD") or None,
            full_name=args.name,
            workspace_name=args.workspace,
            wait_seconds=max(args.wait, 0),
        )
        print("\n".join(asyncio.run(seed(options))))
    except (LookupError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
