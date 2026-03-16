"""
core/ai_helper.py — Google Gemini API integration for job scoring.

Uses Gemini API (free tier available):
- 60 requests/minute
- 1,500 requests/day
- Perfect for job scraping workloads

Get free API key at: https://aistudio.google.com/app/apikey
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import google.genai as genai
from loguru import logger

from job_bot import config

# ── Client init (Google Gemini) ────────────────────────────────────
def _init_gemini() -> None:
    """Initialize Gemini API with the API key."""
    if not config.GEMINI_API_KEY:
        raise ValueError(
            "GEMINI_API_KEY not set in .env. "
            "Get a free key at: https://aistudio.google.com/app/apikey"
        )
    genai.configure(api_key=config.GEMINI_API_KEY)


_gemini_initialized = False


def _ensure_gemini() -> None:
    """Ensure Gemini is initialized before use."""
    global _gemini_initialized
    if not _gemini_initialized:
        _init_gemini()
        _gemini_initialized = True



# ── In-memory caches ──────────────────────────────────────────────
_score_cache: dict[str, dict] = {}         # keyed by job_id


# ──────────────────────────────────────────────────────────────────
#  Job Scoring with Gemini
# ──────────────────────────────────────────────────────────────────

async def score_job(
    job_id: str,
    job_description: str,
    resume: dict[str, Any],
    job_title: str = ""
) -> dict[str, Any]:
    """
    Score how well the resume matches the job (0-100) using Gemini.
    
    Returns: {"score": int, "reasoning": str}
    """
    if job_id in _score_cache:
        return _score_cache[job_id]

    try:
        _ensure_gemini()
        
        system_prompt = (
            "You are an experienced technical recruiter evaluating resume-job fit. "
            "Score from 0-100 based on skills match, experience level, and requirements alignment. "
            "Respond with ONLY valid JSON: {\"score\": <int 0-100>, \"reasoning\": \"<1-2 sentences>\"}"
        )

        user_prompt = (
            f"Job Title: {job_title}\n\n"
            f"Job Description:\n{job_description[:2000]}\n\n"
            f"Candidate Resume:\n{json.dumps(resume, indent=2)[:2000]}"
        )

        model = genai.GenerativeModel("gemini-pro")
        
        # Use run_in_executor to make it truly async
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: model.generate_content(
                f"{system_prompt}\n\n{user_prompt}",
                generation_config=genai.types.GenerationConfig(
                    temperature=0.7,
                    max_output_tokens=200,
                ),
            )
        )

        raw = response.text or ""
        raw = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        
        if not raw:
            raise ValueError("Empty AI response")
        
        result = json.loads(raw)
        
        # Ensure score is between 0-100
        score = max(0, min(100, result.get("score", 0)))
        result["score"] = score
        
        _score_cache[job_id] = result
        logger.info("✓ Scored {} — Score: {} | {}", job_id, score, result.get("reasoning", "")[:60])
        return result

    except Exception as exc:
        logger.warning("❌ Scoring failed for {}: {}", job_id, exc)
        return {"score": 0, "reasoning": f"Scoring error: {str(exc)[:50]}"}


# ──────────────────────────────────────────────────────────────────
#  (Unused - kept for reference)
# ──────────────────────────────────────────────────────────────────

async def generate_cover_letter(
    job_id: str,
    job_title: str,
    company: str,
    job_description: str,
    resume: dict[str, Any],
) -> str:
    """Generate a cover letter using Gemini. (Not used in current version)"""
    logger.warning("generate_cover_letter is deprecated in simplified version")
    return ""


async def map_field(label_text: str, resume: dict[str, Any]) -> str:
    """Map form field to resume value. (Not used in current version)"""
    logger.warning("map_field is deprecated in simplified version")
    return ""


async def answer_question(question_text: str, resume: dict[str, Any]) -> str:
    """Answer screening question. (Not used in current version)"""
    logger.warning("answer_question is deprecated in simplified version")
    return ""
