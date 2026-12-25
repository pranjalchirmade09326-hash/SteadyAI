from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
from typing import TextIO

from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_session_factory
from app.services.notification_adapters import (
    NotificationDispatcher,
    build_default_dispatcher,
    is_real_notification_sender_configured,
)
from app.services.reminder_worker import WorkerTickStats, format_tick_summary, run_reminder_tick

logger = logging.getLogger(__name__)


class WorkerConfigError(RuntimeError):
    """Raised when the worker refuses to start due to unsafe runtime configuration."""


def _parse_positive_float(raw: str | None, default: float) -> float:
    if not raw or not raw.strip():
        return default
    try:
        parsed = float(raw.strip())
    except ValueError:
        return default
    return parsed if parsed > 0 else default


def _parse_batch_size(raw: str | None, default: int) -> int:
    if not raw or not raw.strip():
        return default
    try:
        parsed = int(raw.strip())
    except ValueError:
        return default
    return min(max(parsed, 1), 1000)


async def run_worker_loop(
    *,
    once: bool = False,
    poll_interval_seconds: float = 60.0,
    batch_size: int = 100,
    dispatcher: NotificationDispatcher | None = None,
    stop_event: asyncio.Event | None = None,
    settings: Settings | None = None,
) -> WorkerTickStats:
    """Execute one (--once) or continuous poll ticks with graceful shutdown cleanup."""
    active_settings = settings if settings is not None else get_settings()
    if (
        active_settings.app_env == "production"
        and dispatcher is None
        and not is_real_notification_sender_configured(active_settings)
    ):
        raise WorkerConfigError(
            "Refusing to start reminder worker in production without a real notification sender configured"
        )
    eff_stop = stop_event or asyncio.Event()
    eff_dispatcher = dispatcher or build_default_dispatcher(active_settings)
    session_factory = get_session_factory()
    last_stats = WorkerTickStats()

    try:
        while True:
            last_stats = await run_reminder_tick(
                session_factory,
                dispatcher=eff_dispatcher,
                batch_size=batch_size,
            )
            logger.info("Reminder worker tick completed: %s", format_tick_summary(last_stats))
            if once or eff_stop.is_set():
                break
            try:
                await asyncio.wait_for(eff_stop.wait(), timeout=max(0.1, poll_interval_seconds))
                break
            except TimeoutError:
                continue
    finally:
        await dispose_engine()

    return last_stats


def _install_signal_handlers(stop_event: asyncio.Event) -> None:
    def _handle_stop(_signum: int, _frame: object) -> None:
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_stop)
    sigterm = getattr(signal, "SIGTERM", None)
    if sigterm is not None:
        signal.signal(sigterm, _handle_stop)


def main(argv: list[str] | None = None, *, stream: TextIO | None = None) -> int:
    del stream
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    parser = argparse.ArgumentParser(description="SteadyAI standalone timezone-aware reminder worker.")
    parser.add_argument("--once", action="store_true", help="Run a single reminder tick and exit.")
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=_parse_positive_float(os.environ.get("WORKER_POLL_INTERVAL_SECONDS"), 60.0),
        help="Seconds between poll ticks when running continuously (default: 60).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=_parse_batch_size(os.environ.get("WORKER_BATCH_SIZE"), 100),
        help="Maximum candidate users scanned per DB page (default: 100).",
    )
    args = parser.parse_args(argv)

    stop_event = asyncio.Event()
    _install_signal_handlers(stop_event)

    poll_s = args.poll_interval if args.poll_interval > 0 else 60.0
    batch_n = min(max(int(args.batch_size), 1), 1000)

    try:
        asyncio.run(
            run_worker_loop(
                once=bool(args.once),
                poll_interval_seconds=poll_s,
                batch_size=batch_n,
                stop_event=stop_event,
            )
        )
    except WorkerConfigError as exc:
        logger.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
