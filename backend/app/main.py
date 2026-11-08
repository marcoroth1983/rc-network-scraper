"""FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

# Ensure app-level loggers emit INFO and above.
# basicConfig adds a StreamHandler to the root logger (no-op if already configured).
# The app logger level must also be set — uvicorn only configures its own loggers.
logging.basicConfig(level=logging.WARNING)
logging.getLogger("app").setLevel(logging.INFO)

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth import router as auth_router
from app.api.routes import router
from app.api.notifications import router as notifications_router
from app.config import settings
from app.notifications.log_plugin import LogPlugin
from app.notifications.registry import notification_registry
from app.notifications.web_push_plugin import WebPushPlugin
from app.analysis.job import run_analysis_job
from app.analysis import model_cascade
from app.scrape_runner import start_update_job, start_recheck_job
from app.scraper.ebay_orchestrator import run_ebay_fetch

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Run startup and shutdown logic."""
    from app.db import init_db
    await init_db()
    logger.info("Database initialised")

    # Seed LLM cascade table from env if empty (first boot / fresh DB)
    try:
        await model_cascade.seed_if_empty()
    except Exception as exc:
        logger.warning("model_cascade seed failed: %s", exc)

    # Register notification plugins — guard against hot-reload duplicates
    if not notification_registry._plugins:
        notification_registry.register(LogPlugin())

    if settings.web_push_enabled and not any(
        isinstance(p, WebPushPlugin) for p in notification_registry._plugins
    ):
        notification_registry.register(WebPushPlugin())
        logger.info("web_push.plugin: registered")

    # Create a fresh scheduler per lifespan cycle — avoids stale state on hot-reload.
    # update job: crawl overview pages every 30 minutes (Phase 1 only).
    # recheck job: sold-recheck + cleanup every 1 hour (Phase 2+3).
    # Neither job fires immediately on startup — first run after the interval elapses.
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        start_update_job,
        trigger="interval",
        minutes=30,
        id="auto_update",
        replace_existing=True,
    )
    scheduler.add_job(
        run_ebay_fetch,
        "interval",
        minutes=30,
        id="auto_ebay_fetch",
        next_run_time=datetime.now(timezone.utc) + timedelta(minutes=3),
        replace_existing=True,
    )
    scheduler.add_job(
        start_recheck_job,
        trigger="interval",
        hours=1,
        id="auto_recheck",
        replace_existing=True,
    )
    scheduler.add_job(
        run_analysis_job,
        trigger="interval",
        minutes=2,
        id="auto_analysis",
        replace_existing=True,
    )
    scheduler.add_job(
        model_cascade.refresh_job,
        trigger="interval",
        hours=settings.LLM_CASCADE_REFRESH_HOURS,
        id="llm_cascade_refresh",
        next_run_time=datetime.now(timezone.utc),  # run once on boot with live data
        replace_existing=True,
    )
    from app.notifications import fav_sweep
    scheduler.add_job(
        fav_sweep.run_fav_status_sweep,
        trigger="interval",
        minutes=settings.FAV_SWEEP_INTERVAL_MIN,
        id="fav_status_sweep",
        replace_existing=True,
    )

    scheduler.start()
    app.state.scheduler = scheduler
    logger.info(
        "Scheduler started — update every 30min, recheck every 1h, "
        "analysis every 2min, llm_cascade_refresh every %gh, "
        "ebay_fetch every 30min",
        settings.LLM_CASCADE_REFRESH_HOURS,
    )

    yield

    scheduler.shutdown(wait=False)
    logger.info("Scheduler stopped")


app = FastAPI(title="RC-Markt Scout", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix="/api")
app.include_router(router)  # existing business router — unchanged
app.include_router(notifications_router, prefix="/api")


@app.get("/health")
async def health() -> dict[str, str]:
    """Health check endpoint."""
    return {"status": "ok"}
