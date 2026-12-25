"""Celery application.

Start a worker with::

    celery -A app.workers.celery_app worker -Q ingestion --concurrency 2 --loglevel INFO
"""

from __future__ import annotations

from typing import Any

from celery import Celery
from celery.signals import setup_logging

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.services.ingestion.queue import INGESTION_QUEUE


def create_celery(settings: Settings) -> Celery:
    """Configure Celery for long, at-least-once jobs."""
    app = Celery("documind", broker=settings.broker_url, include=["app.workers.tasks"])
    app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        task_default_queue=INGESTION_QUEUE,
        task_ignore_result=True,
        # Ack after the task finishes, so a crashed worker's job is redelivered.
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        # One job at a time per process: ingestion is long and memory-hungry.
        worker_prefetch_multiplier=1,
        task_soft_time_limit=25 * 60,
        task_time_limit=30 * 60,
        broker_connection_retry_on_startup=True,
        worker_hijack_root_logger=False,
    )
    return app


@setup_logging.connect
def _configure_worker_logging(**_: Any) -> None:
    """Use the app's JSON logging instead of Celery's default handlers."""
    settings = get_settings()
    configure_logging(settings.log_level, json_logs=settings.log_json)


celery_app = create_celery(get_settings())
