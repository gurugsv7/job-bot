"""
main.py — Simplified Job Scraper & AI Scorer

CLI flags:
  --sites       linkedin | naukri | all  (default: all)
  --limit       max jobs to process per site (default: 100)

Usage:
  python -m job_bot.main --sites all --limit 50
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

from loguru import logger

from job_bot import config
from job_bot.config import load_resume
from job_bot.core.browser import BrowserManager, SessionExpiredError
from job_bot.core import ai_helper
from job_bot.notifier import send_telegram_results

# Scrapers
from job_bot.scrapers.linkedin import LinkedInScraper
from job_bot.scrapers.naukri import NaukriScraper


# ──────────────────────────────────────────────────────────────────
#  Logging setup
# ──────────────────────────────────────────────────────────────────
logger.remove()
logger.add(
    sys.stderr,
    level="INFO",
    format="<green>{time:HH:mm:ss}</green> | <level>{level:8s}</level> | {message}",
)
logger.add(
    config.BASE_DIR / "bot.log",
    level="DEBUG",
    rotation="5 MB",
    retention="7 days",
    format="{time:YYYY-MM-DD HH:mm:ss} | {level:8s} | {name}:{function}:{line} | {message}",
)


# ──────────────────────────────────────────────────────────────────
#  CLI argument parser
# ──────────────────────────────────────────────────────────────────
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Job Scraper & AI Scorer",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--sites",
        choices=["linkedin", "naukri", "all"],
        default="all",
        help="Which site(s) to target (default: all)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Max jobs to process per site (default: 100)",
    )
    return parser.parse_args()


# ──────────────────────────────────────────────────────────────────
#  Filtering & Scoring
# ──────────────────────────────────────────────────────────────────
def should_skip_job(job: dict, preferences: dict) -> tuple[bool, str]:
    """
    Return (should_skip, reason) if the job should be skipped.
    """
    company = (job.get("company") or "").lower()
    title = (job.get("title") or "").lower()

    # Blacklist companies
    for bl in preferences.get("blacklist_companies", []):
        if bl.lower() in company:
            return (True, f"blacklisted company: {bl}")

    # Blacklist keywords
    for bk in preferences.get("blacklist_keywords", []):
        if bk.lower() in title:
            return (True, f"blacklisted keyword: {bk}")

    return (False, "")


async def score_and_filter_jobs(
    raw_jobs: list[dict],
    resume: dict,
    min_score: int = 50,
) -> tuple[list[dict], list[dict]]:
    """
    Score each job with AI and separate into passed/failed lists.
    Returns: (passed_jobs, failed_jobs)
    """
    passed = []
    failed = []
    preferences = resume.get("job_preferences", {})

    for job in raw_jobs:
        # Check basic filters first
        should_skip, skip_reason = should_skip_job(job, preferences)
        if should_skip:
            failed.append({**job, "skip_reason": skip_reason, "ai_score": 0})
            continue

        # Score with AI
        try:
            logger.info("Scoring: {} at {}", job.get("title"), job.get("company"))
            score_result = await ai_helper.score_job(
                job_id=job.get("job_id", ""),
                job_description=job.get("description", ""),
                resume=resume,
                job_title=job.get("title", ""),
            )
            ai_score = score_result.get("score", 0)
            reasoning = score_result.get("reasoning", "")
        except Exception as exc:
            logger.warning("Failed to score job {}: {}", job.get("job_id"), exc)
            ai_score = 0
            reasoning = str(exc)

        job_with_score = {**job, "ai_score": ai_score, "reasoning": reasoning}

        if ai_score >= min_score:
            passed.append(job_with_score)
        else:
            failed.append(job_with_score)

    return passed, failed


# ──────────────────────────────────────────────────────────────────
#  Results export
# ──────────────────────────────────────────────────────────────────
def save_results(all_jobs: list[dict], all_failed: list[dict]) -> Path:
    """Save results to JSON file with timestamp."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    results_dir = config.BASE_DIR / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    output_file = results_dir / f"jobs_{timestamp}.json"
    results = {
        "timestamp": datetime.now().isoformat(),
        "best_matches": sorted(all_jobs, key=lambda x: x.get("ai_score", 0), reverse=True),
        "total_scraped": len(all_jobs) + len(all_failed),
        "total_passed": len(all_jobs),
        "total_failed": len(all_failed),
    }

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    logger.info("Results saved to {}", output_file)
    return output_file


# ──────────────────────────────────────────────────────────────────
#  Main orchestration
# ──────────────────────────────────────────────────────────────────
async def run(args: argparse.Namespace) -> None:
    """Scrape jobs, score them with AI, and save results."""
    # 1. Load config + resume
    resume = load_resume()
    preferences = resume.get("job_preferences", {})
    min_score = preferences.get("minimum_score", 50)

    all_jobs = []
    all_failed = []

    # 2. Launch browser
    async with BrowserManager() as browser:
        sites_to_scrape: list[str] = []
        if args.sites in ("linkedin", "all"):
            sites_to_scrape.append("linkedin")
        if args.sites in ("naukri", "all"):
            sites_to_scrape.append("naukri")

        for site in sites_to_scrape:
            logger.info("═══ Scraping {} ═══", site.upper())
            try:
                if site == "linkedin":
                    scraper = LinkedInScraper(browser, resume)
                else:
                    scraper = NaukriScraper(browser, resume)

                raw_jobs = await scraper.scrape()
                logger.info("✓ Got {} raw jobs from {}", len(raw_jobs), site)

                # Score jobs
                logger.info("═══ Scoring jobs ═══")
                passed, failed = await score_and_filter_jobs(
                    raw_jobs, resume, min_score=min_score
                )
                all_jobs.extend(passed)
                all_failed.extend(failed)

                logger.info("✓ {} jobs passed minimum score ({})", len(passed), min_score)

            except SessionExpiredError as exc:
                logger.error("Session expired on {}: {}", site, exc)
                logger.info("👉 Please log in manually in the browser window.")
                logger.info("   After logging in, press ENTER to continue...")
                await asyncio.get_event_loop().run_in_executor(None, input)
                logger.info("Retrying {}...", site)
                try:
                    scraper = (
                        LinkedInScraper(browser, resume)
                        if site == "linkedin"
                        else NaukriScraper(browser, resume)
                    )
                    raw_jobs = await scraper.scrape()
                    passed, failed = await score_and_filter_jobs(
                        raw_jobs, resume, min_score=min_score
                    )
                    all_jobs.extend(passed)
                    all_failed.extend(failed)
                except Exception as retry_exc:
                    logger.error("Retry failed: {}", retry_exc)
                    continue
            except Exception as exc:
                logger.error("Scraping {} failed: {}", site, exc)
                continue

    # 3. Save and notify
    if all_jobs or all_failed:
        output_file = save_results(all_jobs, all_failed)
        await send_telegram_results(all_jobs, all_failed, output_file)
    else:
        logger.warning("No jobs scraped or scored.")


# ──────────────────────────────────────────────────────────────────
#  Entry point
# ──────────────────────────────────────────────────────────────────
def main() -> None:
    args = parse_args()
    logger.info("Starting Job Scraper & AI Scorer")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
