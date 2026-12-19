from __future__ import annotations

import re
from typing import Any

from app.agents.prompts import (
    EDUCATOR_LESSON_SYSTEM_PROMPT,
    EDUCATOR_MYTH_SYSTEM_PROMPT,
    build_lesson_prompt,
    build_myth_correction_prompt,
)
from app.services.llm import LlmClient, LlmError, extract_json_object

MAX_WORDS = 250
DISCLAIMER = (
    "Disclaimer: This is general educational information, not medical advice. "
    "For diagnosis or treatment, consult a licensed clinician."
)
_DISCLAIMER_RE = re.compile(re.escape(DISCLAIMER) + r"$")
_HTTP_URL_RE = re.compile(r"^https?://")


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def count_words(text: str) -> int:
    normalized = _normalize_text(text)
    return len(normalized.split(" ")) if normalized else 0


def truncate_to_words(text: str, max_words: int) -> str:
    """Truncate text over max_words with trailing '...' (fixes Node inverted condition, DIVERGENCES #7)."""
    normalized = _normalize_text(text)
    if not normalized:
        return normalized
    words = normalized.split(" ")
    if len(words) > max_words:
        return " ".join(words[:max_words]) + "..."
    return normalized


def enforce_constraints(content: str) -> tuple[str, int]:
    core = _normalize_text(content)
    core_without_disclaimer = _DISCLAIMER_RE.sub("", core).strip()
    available_words = max(40, MAX_WORDS - count_words(DISCLAIMER))
    trimmed_core = truncate_to_words(core_without_disclaimer, available_words)
    combined = _normalize_text(f"{trimmed_core} {DISCLAIMER}")
    return truncate_to_words(combined, MAX_WORDS), min(count_words(combined), MAX_WORDS)


def build_evidence_basis(user_question: str, thread_context: str | None = None) -> list[str]:
    text = f"{user_question} {thread_context or ''}".lower()
    items: list[str] = []
    if re.search(r"(sleep|rest|recover)", text):
        items.append("sleep regularity and recovery principles")
    if re.search(r"(protein|diet|meal|nutrition|calorie)", text):
        items.append("basic sports nutrition and energy balance principles")
    if re.search(r"(strength|muscle|workout|training|exercise)", text):
        items.append("progressive overload and training consistency principles")
    if re.search(r"(habit|routine|motivation|consisten)", text):
        items.append("behavior-change consistency and cue-based habit formation")
    if not items:
        items.append("general evidence-based health behavior and coaching principles")
    return items[:3]


def sanitize_non_confrontational(text: str) -> str:
    out = re.sub(r"\byou are wrong\b", "this may be incomplete", text, flags=re.IGNORECASE)
    out = re.sub(r"\bthat is wrong\b", "that may be incomplete", out, flags=re.IGNORECASE)
    out = re.sub(r"\bmyth\b", "common misconception", out, flags=re.IGNORECASE)
    return re.sub(r"\bfalse\b", "not well-supported", out, flags=re.IGNORECASE)


def citation_pool_for(text: str) -> list[dict[str, str]]:
    normalized = text.lower()
    citations: list[dict[str, str]] = []
    if re.search(r"(protein|nutrition|calorie|diet|meal)", normalized):
        citations.extend(
            [
                {
                    "title": "ISSN Position Stand: Diets and Body Composition",
                    "url": "https://pubmed.ncbi.nlm.nih.gov/28642676/",
                },
                {"title": "Dietary Guidelines for Americans", "url": "https://www.dietaryguidelines.gov/"},
            ]
        )
    if re.search(r"(strength|muscle|training|exercise|workout)", normalized):
        citations.extend(
            [
                {
                    "title": "ACSM Position Stand on Progression Models in Resistance Training",
                    "url": "https://pubmed.ncbi.nlm.nih.gov/19204579/",
                },
                {
                    "title": "WHO Physical Activity Guidelines",
                    "url": "https://www.who.int/publications/i/item/9789240015128",
                },
            ]
        )
    if re.search(r"(sleep|recovery|rest)", normalized):
        citations.append({"title": "CDC Sleep and Sleep Disorders", "url": "https://www.cdc.gov/sleep/"})
    if not citations:
        citations.extend(
            [
                {"title": "WHO Fact Sheets", "url": "https://www.who.int/news-room/fact-sheets"},
                {"title": "CDC Healthy Living", "url": "https://www.cdc.gov/healthy-weight-growth/"},
            ]
        )
    return citations[:3]


def _build_fallback_lesson(user_question: str, thread_context: str | None, evidence_basis: list[str]) -> str:
    question = _normalize_text(user_question)
    context = _normalize_text(thread_context or "")
    parts = [
        f'You asked: "{question}".',
        f"Context considered: {context}." if context else "",
        "A practical evidence-based approach is to pick one small action you can repeat daily, measure it, and adjust weekly.",
        "Focus first on consistency before intensity: repeated moderate effort usually produces better long-term results than short bursts of extreme effort.",
        "Use a simple loop: plan one action, complete it, log the result, and review patterns every 7 days.",
        f"Evidence lens: {', '.join(evidence_basis)}.",
    ]
    return " ".join(part for part in parts if part)


def _build_fallback_myth_correction(community_post_text: str, thread_context: str | None) -> dict[str, Any]:
    citations = citation_pool_for(f"{community_post_text} {thread_context or ''}")
    suggested_correction = sanitize_non_confrontational(
        "Thanks for sharing this perspective. A gentle clarification is that results usually come from "
        "consistent habits, progressive training, and overall nutrition patterns rather than one single rule."
    )
    context = sanitize_non_confrontational(
        f'Community context: "{_normalize_text(community_post_text)}". '
        "A supportive response can acknowledge effort first, then offer practical evidence-aligned guidance "
        "and invite discussion."
    )
    return {
        "suggestedCorrection": suggested_correction,
        "context": context,
        "citations": citations,
        "disclaimer": DISCLAIMER,
        "provider": "fallback",
    }


def _get_str(value: Any, fallback: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return fallback


async def generate_educator_lesson(
    *,
    user_question: str,
    thread_context: str | None = None,
    llm_client: LlmClient,
) -> dict[str, Any]:
    evidence_basis = build_evidence_basis(user_question, thread_context)
    fallback_core = _build_fallback_lesson(user_question, thread_context, evidence_basis)
    try:
        response = await llm_client.generate_text(
            prompt=build_lesson_prompt(user_question=user_question, thread_context=thread_context),
            system_prompt=EDUCATOR_LESSON_SYSTEM_PROMPT,
            temperature=0.1,
            max_output_tokens=700,
        )
        lesson, word_count = enforce_constraints(response)
        provider = "llm"
    except LlmError:
        lesson, word_count = enforce_constraints(fallback_core)
        provider = "fallback"

    return {
        "lesson": lesson,
        "wordCount": word_count,
        "disclaimer": DISCLAIMER,
        "evidenceBasis": evidence_basis,
        "provider": provider,
    }


async def generate_myth_correction(
    *,
    community_post_text: str,
    thread_context: str | None = None,
    llm_client: LlmClient,
) -> dict[str, Any]:
    fallback = _build_fallback_myth_correction(community_post_text, thread_context)
    try:
        response = await llm_client.generate_text(
            prompt=build_myth_correction_prompt(
                community_post_text=community_post_text,
                thread_context=thread_context,
            ),
            system_prompt=EDUCATOR_MYTH_SYSTEM_PROMPT,
            temperature=0.15,
            max_output_tokens=500,
        )
        parsed = extract_json_object(response)
        suggested_correction = sanitize_non_confrontational(
            _get_str(parsed.get("suggestedCorrection"), fallback["suggestedCorrection"])
        )
        context = sanitize_non_confrontational(_get_str(parsed.get("context"), fallback["context"]))
        raw_citations = parsed.get("citations")
        citations: list[dict[str, str]] = []
        if isinstance(raw_citations, list):
            for item in raw_citations:
                if not isinstance(item, dict):
                    continue
                title = _get_str(item.get("title"), "")
                url = _get_str(item.get("url"), "")
                if title and _HTTP_URL_RE.match(url):
                    citations.append({"title": title, "url": url})
                if len(citations) >= 3:
                    break
        return {
            "suggestedCorrection": suggested_correction,
            "context": context,
            "citations": citations if citations else fallback["citations"],
            "disclaimer": DISCLAIMER,
            "provider": "llm",
        }
    except LlmError:
        return fallback
