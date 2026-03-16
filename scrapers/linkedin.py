"""
scrapers/linkedin.py — LinkedIn job search scraper.

Navigates to LinkedIn Jobs, applies search filters derived from
``resume.json → job_preferences``, scrolls infinite-scroll panels,
and extracts job card data.

IMPORTANT:  The first run must be done with the browser visible so
you can log in manually.  The persistent browser context will keep
your session for subsequent runs.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote_plus

from loguru import logger
from playwright.async_api import Page, TimeoutError as PwTimeout

from job_bot.core.browser import (
    BrowserManager,
    SessionExpiredError,
    human_delay,
    random_scroll,
)
from job_bot.scrapers.base_scraper import BaseScraper


class LinkedInScraper(BaseScraper):
    SOURCE = "linkedin"

    def __init__(self, browser: BrowserManager, resume: dict[str, Any]) -> None:
        super().__init__(browser, resume)

    # ──────────────────────────────────────────────────────────────
    #  Main scrape flow
    # ──────────────────────────────────────────────────────────────
    # LinkedIn shows 25 results per page
    JOBS_PER_PAGE = 25
    MAX_PAGES_PER_SEARCH = 1  # 1 page per combo (last 3 days won't have many results)

    async def scrape(self) -> list[dict[str, Any]]:
        """Run the full scraping flow for LinkedIn — prioritize Easy Apply jobs first."""
        page = await self.browser.get_page()
        try:
            # 1. Session check
            if not await self.check_session(page):
                raise SessionExpiredError(
                    "LinkedIn session expired — please log in manually in the persistent browser."
                )

            all_jobs: list[dict[str, Any]] = []
            seen_ids: set[str] = set()  # de-dup across searches
            titles = self.preferences.get("titles", ["Software Engineer"])
            locations = self.preferences.get("locations", ["Remote"])
            total_combos = len(titles) * len(locations)
            combo_idx = 0
            MAX_TOTAL_JOBS = 20  # hard cap for testing

            # 1. First, scrape all Easy Apply jobs for all combos
            for title in titles:
                if len(all_jobs) >= MAX_TOTAL_JOBS:
                    break
                for loc in locations:
                    if len(all_jobs) >= MAX_TOTAL_JOBS:
                        break
                    combo_idx += 1
                    logger.info("[EasyApply {}/{}] '{}' in '{}'", combo_idx, total_combos, title, loc)
                    url = self._build_search_url(title, loc, easy_apply=True)
                    try:
                        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
                        await human_delay(1, 2)  # fast delay
                    except Exception as exc:
                        logger.warning("Failed to load Easy Apply search: {}", exc)
                        continue
                    await self._scroll_job_list(page)
                    jobs = await self._extract_jobs(page)
                    new_count = 0
                    for job in jobs:
                        if job["job_id"] not in seen_ids:
                            seen_ids.add(job["job_id"])
                            all_jobs.append(job)
                            new_count += 1
                    if new_count > 0:
                        logger.info("  +{} new Easy Apply jobs (total: {})", new_count, len(all_jobs))
                    await human_delay(1, 3)  # short delay between combos

            # 2. Then, scrape all normal jobs for all combos (skip jobs already seen)
            combo_idx = 0
            for title in titles:
                if len(all_jobs) >= MAX_TOTAL_JOBS:
                    break
                for loc in locations:
                    if len(all_jobs) >= MAX_TOTAL_JOBS:
                        break
                    combo_idx += 1
                    logger.info("[Normal {}/{}] '{}' in '{}'", combo_idx, total_combos, title, loc)
                    url = self._build_search_url(title, loc, easy_apply=False)
                    try:
                        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
                        await human_delay(1, 2)  # fast delay
                    except Exception as exc:
                        logger.warning("Failed to load normal search: {}", exc)
                        continue
                    await self._scroll_job_list(page)
                    jobs = await self._extract_jobs(page)
                    new_count = 0
                    for job in jobs:
                        if job["job_id"] not in seen_ids:
                            seen_ids.add(job["job_id"])
                            all_jobs.append(job)
                            new_count += 1
                    if new_count > 0:
                        logger.info("  +{} new normal jobs (total: {})", new_count, len(all_jobs))
                    await human_delay(1, 3)  # short delay between combos

            logger.info("LinkedIn scrape complete — {} unique jobs from {} combos", len(all_jobs), total_combos)
            return all_jobs
        finally:
            pass  # Do not close the page; main orchestration handles it

    # ──────────────────────────────────────────────────────────────
    #  Session check
    # ──────────────────────────────────────────────────────────────
    async def check_session(self, page: Page) -> bool:
        """Navigate to LinkedIn and verify we're logged in.
        If not logged in, wait for the user to complete manual login
        (Google Sign-In, email/password, or any other method)."""
        await page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded", timeout=30_000)
        await human_delay(2, 4)

        # Check if already logged in (redirected to feed/jobs)
        if not self._is_login_page(page.url):
            return True

        logger.info("👉 Not logged in to LinkedIn. Please log in now in the browser window.")
        logger.info("   (Use 'Sign in with Google', email/password, or any method you prefer)")
        logger.info("   Waiting up to 5 minutes for login to complete...")

        # Poll every 3 seconds — check both URL change and page elements
        import time
        deadline = time.time() + 300  # 5 minutes
        while time.time() < deadline:
            await human_delay(2, 3)
            try:
                current_url = page.url
                # Check if URL moved away from login pages
                if not self._is_login_page(current_url):
                    logger.info("✓ LinkedIn login detected (URL: {})! Continuing...", current_url[:60])
                    await human_delay(2, 4)
                    return True

                # Also check if logged-in elements appeared on the page
                # (handles cases where URL doesn't change immediately)
                logged_in = await page.locator(
                    ".global-nav, .feed-identity-module, img.global-nav__me-photo, "
                    ".search-global-typeahead, [data-control-name='nav.homepage']"
                ).count()
                if logged_in > 0:
                    logger.info("✓ LinkedIn login detected (nav elements found)! Continuing...")
                    await human_delay(2, 4)
                    return True
            except Exception:
                # Page might be navigating, ignore transient errors
                continue

        logger.error("Login timed out after 5 minutes.")
        return False

    @staticmethod
    def _is_login_page(url: str) -> bool:
        """Return True if the URL looks like a LinkedIn login/auth page."""
        login_indicators = ["/login", "/authwall", "/uas/", "/checkpoint/"]
        return any(ind in url for ind in login_indicators)

    # ──────────────────────────────────────────────────────────────
    #  Build search URL
    # ──────────────────────────────────────────────────────────────
    def _build_search_url(self, title: str, location: str, start: int = 0, easy_apply: bool = False) -> str:
        """
        Construct a LinkedIn job search URL with filters.

        f_TPR=r604800 → date posted: past 7 days
        start         → pagination offset (0, 25, 50, ...)
        easy_apply    → only show Easy Apply jobs
        """
        keywords = quote_plus(title)
        loc = quote_plus(location)
        url = (
            f"https://www.linkedin.com/jobs/search/"
            f"?keywords={keywords}&location={loc}"
            f"&f_TPR=r604800"  # past 7 days
            f"&sortBy=DD"      # most recent
        )
        if easy_apply:
            url += "&f_AL=true"  # Easy Apply filter
        if start > 0:
            url += f"&start={start}"
        return url

    # ──────────────────────────────────────────────────────────────
    #  Scroll job list panel until no new cards appear
    # ──────────────────────────────────────────────────────────────
    async def _scroll_job_list(self, page: Page, max_scrolls: int = 10) -> None:
        """Scroll the left-hand job list container to load all results."""
        # Try multiple selectors — prefer logged-in selectors
        card_selectors = [
            "[data-job-id]",  # Logged-in (most reliable)
            "li[data-job-id]",
            ".job-card-container",
            ".jobs-search-results__list-item",
            ".base-card",  # Public/logged-out fallback
        ]
        
        # Find which selector works
        working_selector = None
        for sel in card_selectors:
            count = await page.locator(sel).count()
            if count > 0:
                working_selector = sel
                logger.info("Using selector '{}' (found {} cards)", sel, count)
                break
        
        if not working_selector:
            logger.warning("No job card selectors found any cards")
            return
        
        prev_count = 0
        for i in range(max_scrolls):
            cards = await page.locator(working_selector).count()
            if cards == prev_count and i > 2:
                logger.info("No new cards after scroll {} (total {})", i, cards)
                break
            prev_count = cards

            # Scroll the panel (not the window)
            await page.evaluate(
                """
                const el = document.querySelector('.jobs-search-results-list') || 
                          document.querySelector('[data-test-job-search-results-list]') ||
                          document.querySelector('ul');
                if (el) el.scrollTop += 600;
                """
            )
            await human_delay(0.5, 1.5)

            # Click "See more jobs" button if present (avoid strict mode violation)
            see_more = page.locator("button.infinite-scroller__show-more-button")
            if await see_more.count() > 0 and await see_more.first.is_visible():
                try:
                    await see_more.first.click()
                    await human_delay(0.5, 1.5)
                except Exception:
                    pass  # Button might have disappeared

        total = await page.locator(working_selector).count()
        logger.info("Finished scrolling — {} job cards loaded", total)

    # ──────────────────────────────────────────────────────────────
    #  Extract job cards from the page
    # ──────────────────────────────────────────────────────────────
    async def _extract_jobs(self, page: Page) -> list[dict[str, Any]]:
        """Parse visible job cards into a list of job dicts."""
        jobs: list[dict[str, Any]] = []
        
        # DEBUG: Log page state
        page_url = page.url
        page_title = await page.title()
        logger.info("📄 Extracting from: {} ({})", page_url[:80], page_title[:60])
        
        # Check if we're on the jobs search page
        if "linkedin.com" not in page_url:
            logger.error("❌ Not on LinkedIn! URL: {}", page_url)
            return []
        
        # Try multiple selectors to find job cards — prefer logged-in selectors
        card_selectors = [
            "[data-job-id]",  # Logged-in job cards (most reliable)
            "li[data-job-id]",  # List items with job ID
            ".job-card-container",  # Legacy selector
            ".jobs-search-results__list-item",  # Alternative
            ".base-card",  # Public/logged-out fallback
        ]
        
        cards = None
        for sel in card_selectors:
            count = await page.locator(sel).count()
            if count > 0:
                cards = page.locator(sel)
                logger.info("✓ Using selector '{}' (found {} cards)", sel, count)
                break
        
        if cards is None:
            logger.warning("❌ No job card selectors found any cards")
            return []
        
        count = await cards.count()
        max_per_page = 20
        for i in range(min(count, max_per_page)):
            try:
                card = cards.nth(i)

                # Title - try multiple selectors (logged-in + public)
                title_el = card.locator(
                    ".job-card-list__title--link span, .job-card-list__title, "
                    "[data-test-job-card-title], .base-search-card__title, "
                    ".base-card__full-link, h3.base-search-card__title, "
                    "a.base-card__full-link, h3, a span"
                )
                title = ""
                if await title_el.count() > 0:
                    title = (await title_el.first.inner_text()).strip()

                # Company - try multiple selectors (logged-in + public)
                company_el = card.locator(
                    ".artdeco-entity-lockup__subtitle span, "
                    ".job-card-container__primary-description, "
                    "[data-test-company-name], .base-search-card__subtitle, "
                    "h4.base-search-card__subtitle, h4 a, h4"
                )
                company = ""
                if await company_el.count() > 0:
                    company = (await company_el.first.inner_text()).strip()

                # Location - try multiple selectors (logged-in + public)
                loc_el = card.locator(
                    ".artdeco-entity-lockup__caption span, "
                    ".job-card-container__metadata-wrapper li, "
                    "[data-test-location], .job-search-card__location, "
                    "span.job-search-card__location"
                )
                location = ""
                if await loc_el.count() > 0:
                    location = (await loc_el.first.inner_text()).strip()

                # Job URL / ID
                job_id = None
                url = ""
                
                # Try data attribute first
                job_id_attr = await card.get_attribute("data-job-id")
                if job_id_attr:
                    job_id = job_id_attr.strip()
                    url = f"https://www.linkedin.com/jobs/view/{job_id}/"
                else:
                    # Fallback to finding link href
                    link_el = card.locator("a[href*='/jobs/view/'], a[href*='/jobs/']")
                    if await link_el.count() > 0:
                        href = await link_el.first.get_attribute("href") or ""
                        job_id_match = re.search(r"/jobs/view/(\d+)", href)
                        if job_id_match:
                            job_id = job_id_match.group(1)
                            url = f"https://www.linkedin.com/jobs/view/{job_id}/"
                        else:
                            job_id = f"unknown_{i}"
                            url = href
                    else:
                        job_id = f"unknown_{i}"

                # Easy Apply badge
                easy_badge = card.locator(".job-card-container__apply-method, span:has-text('Easy Apply'), [data-test-easy-apply]")
                easy_apply = await easy_badge.count() > 0

                if not title or not company:
                    logger.debug("Skipping incomplete job card {}: title='{}', company='{}'", i, title, company)
                    continue

                jobs.append({
                    "source": self.SOURCE,
                    "job_id": job_id,
                    "title": title,
                    "company": company,
                    "location": location,
                    "url": url,
                    "easy_apply": easy_apply,
                    "description": None,  # fetched later if needed
                })
                logger.info("Extracted job {}: {} at {}", job_id, title, company)
            except Exception as exc:
                logger.warning("Failed to parse card {}: {}", i, exc)
                continue

        logger.info("Extracted {} jobs from page", len(jobs))
        return jobs

    # ──────────────────────────────────────────────────────────────
    #  Get job description from detail panel
    # ──────────────────────────────────────────────────────────────
    async def get_job_description(self, page: Page, job_url: str) -> str:
        """Navigate to a job detail page and extract the description text."""
        try:
            # Go to the job detail page if not already there
            if page.url != job_url:
                await page.goto(job_url, wait_until="domcontentloaded", timeout=30000)
                await human_delay(1.5, 3.0)

            # Wait for the job description element
            await page.wait_for_selector("#job-details, .jobs-box__html-content", timeout=10000)
            desc_el = page.locator("#job-details, .jobs-box__html-content")
            if await desc_el.count() > 0:
                desc = await desc_el.first.inner_text()
                return desc.strip()
            else:
                logger.warning("No job description element found for {}", job_url)
                return ""
        except Exception as exc:
            logger.warning("Failed to extract job description for {}: {}", job_url, exc)
            return ""
