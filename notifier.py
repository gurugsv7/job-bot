"""
notifier.py — Telegram notifications for job results.

Sends best job matches via Telegram with direct links to apply.
"""

from __future__ import annotations

from pathlib import Path
from loguru import logger

from job_bot import config


async def send_telegram_results(
    passed_jobs: list[dict],
    failed_jobs: list[dict],
    results_file: Path,
) -> None:
    """
    Send best job matches via Telegram with direct links to apply.
    
    Args:
        passed_jobs: Jobs that met minimum score threshold
        failed_jobs: Jobs that didn't meet threshold or were filtered
        results_file: Path to JSON results file
    """
    if not config.TELEGRAM_BOT_TOKEN or not config.TELEGRAM_CHAT_ID:
        logger.info("Telegram not configured — skipping notification")
        return

    try:
        from telegram import Bot
    except ImportError:
        logger.warning("python-telegram-bot not installed — skipping Telegram")
        return

    # Sort passed jobs by score
    sorted_jobs = sorted(passed_jobs, key=lambda x: x.get("ai_score", 0), reverse=True)
    top_jobs = sorted_jobs[:10]  # Show top 10

    # Build message
    message = _format_results_message(top_jobs, passed_jobs, failed_jobs)

    try:
        bot = Bot(token=config.TELEGRAM_BOT_TOKEN)
        await bot.send_message(
            chat_id=config.TELEGRAM_CHAT_ID,
            text=message,
            parse_mode="HTML",
        )
        logger.info("✓ Telegram notification sent with {} top jobs", len(top_jobs))
    except Exception as exc:
        logger.error("Failed to send Telegram message: {}", exc)


def _format_results_message(top_jobs: list[dict], all_passed: list[dict], all_failed: list[dict]) -> str:
    """Build the HTML-formatted results message."""
    lines = [
        "<b>🔍 Job Scraping & AI Scoring Results</b>",
        "",
        f"✅ Best Matches: <b>{len(all_passed)} jobs</b>",
        f"❌ Filtered Out: <b>{len(all_failed)} jobs</b>",
        f"📊 Total Scraped: <b>{len(all_passed) + len(all_failed)} jobs</b>",
        "",
        "<b>🏆 Top 10 Best Matches:</b>",
    ]

    for i, job in enumerate(top_jobs, 1):
        title = job.get("title", "N/A")
        company = job.get("company", "N/A")
        score = job.get("ai_score", 0)
        url = job.get("url", "#")
        source = job.get("source", "unknown")

        lines.append(
            f"\n{i}. <a href='{url}'><b>{title}</b></a>"
        )
        lines.append(f"   🏢 {company} | ⭐ Score: {score}/100 | 🔗 {source.upper()}")

    lines.extend([
        "",
        "<b>👉 Click on job titles above to open and apply</b>",
    ])

    return "\n".join(lines)
