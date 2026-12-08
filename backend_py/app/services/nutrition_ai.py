from __future__ import annotations

import base64
import ipaddress
import json
import logging
import math
import socket
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import unquote, urlsplit, urlunsplit

import httpx

from app.core.config import Settings
from app.core.errors import AppError
from app.services.prompts import NUTRITION_PROMPT_VERSION, build_nutrition_prompt

logger = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 10 * 1024 * 1024
IMAGE_FETCH_TIMEOUT_SECONDS = 10.0

NutritionProviderUsed = Literal["gemini", "groq", "heuristic"]


@dataclass(frozen=True, slots=True)
class ValidatedImageTarget:
    """SSRF-validated HTTPS image URL with optional resolved/pinned global IP."""

    url: str
    hostname: str
    netloc: str
    path_and_query: str
    port: int | None = None
    pinned_ip: str | None = None


@dataclass(frozen=True, slots=True)
class EstimatedNutritionItem:
    name: str
    calories: int
    quantity: float | None = None
    unit: str | None = None
    protein_g: float | None = None
    carbs_g: float | None = None
    fat_g: float | None = None
    fiber_g: float | None = None
    sodium_mg: float | None = None
    sugar_g: float | None = None
    saturated_fat_g: float | None = None
    confidence: float | None = None


@dataclass(frozen=True, slots=True)
class NutritionEstimationResult:
    items: list[EstimatedNutritionItem]
    model_name: str
    provider: NutritionProviderUsed
    confidence: float
    raw_response: dict[str, Any]
    prompt_version: str


def _unwrap_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        return ip_obj.ipv4_mapped
    return ip_obj


def _is_vetted_global_ip(raw_ip: str) -> bool:
    bare = raw_ip.strip().strip("[]")
    try:
        parsed = _unwrap_ip(ipaddress.ip_address(bare))
    except ValueError:
        return False
    return (
        parsed.is_global
        and not parsed.is_private
        and not parsed.is_loopback
        and not parsed.is_link_local
        and not parsed.is_multicast
        and not parsed.is_reserved
        and not parsed.is_unspecified
    )


def _is_private_or_non_global_host_literal(host: str) -> bool:
    bare = host.strip().strip("[]").lower()
    if not bare or bare == "localhost" or bare.endswith(".localhost"):
        return True
    try:
        ipaddress.ip_address(bare)
    except ValueError:
        return False
    return not _is_vetted_global_ip(bare)


def _resolve_vetted_ip(hostname: str, port: int) -> str:
    try:
        addrinfo = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise AppError(400, "Image URL host is not allowed") from exc

    resolved_ips: list[str] = []
    for entry in addrinfo:
        sockaddr = entry[4]
        if not sockaddr:
            continue
        candidate_ip = str(sockaddr[0]).split("%", 1)[0]
        if not _is_vetted_global_ip(candidate_ip):
            raise AppError(400, "Image URL host is not allowed")
        resolved_ips.append(candidate_ip)

    if not resolved_ips:
        raise AppError(400, "Image URL host is not allowed")
    return resolved_ips[0]


def validate_allowed_image_url(raw_url: str, settings: Settings) -> ValidatedImageTarget:
    """Enforce F27 SSRF rules on meal image URLs."""
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise AppError(400, "Image URL must be a non-empty string")

    trimmed = raw_url.strip()
    try:
        parsed = urlsplit(trimmed)
    except ValueError as exc:
        raise AppError(400, "Invalid image URL") from exc

    if not parsed.scheme or not parsed.netloc:
        raise AppError(400, "Invalid image URL")

    if parsed.scheme.lower() != "https":
        raise AppError(400, "Image URL must use https")

    if parsed.username or parsed.password:
        raise AppError(400, "Image URL must not contain credentials")

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname or _is_private_or_non_global_host_literal(hostname):
        raise AppError(400, "Image URL host is not allowed")

    try:
        parsed_port = parsed.port
    except ValueError as exc:
        raise AppError(400, "Invalid image URL") from exc

    # Reject encoded or raw dot segments, backslashes, null bytes, or encoded slashes
    raw_path_portion = trimmed.split("?", 1)[0].split("#", 1)[0]
    for segment in raw_path_portion.split("/"):
        decoded = unquote(segment)
        if (
            segment in {".", ".."}
            or decoded in {".", ".."}
            or "\\" in decoded
            or "\0" in decoded
            or (decoded != segment and "/" in decoded)
        ):
            raise AppError(400, "Image URL path traversal is not allowed")

    normalized_url = urlunsplit(
        ("https", parsed.netloc, parsed.path, parsed.query, parsed.fragment)
    )
    path_and_query = parsed.path + (f"?{parsed.query}" if parsed.query else "")

    supabase_base_raw = settings.supabase_url.strip().rstrip("/")
    bucket = settings.supabase_storage_bucket.strip().strip("/")
    matches_supabase = False
    if supabase_base_raw and bucket:
        try:
            supa = urlsplit(supabase_base_raw)
        except ValueError:
            supa = None
        if (
            supa is not None
            and supa.scheme.lower() == "https"
            and supa.netloc.lower() == parsed.netloc.lower()
        ):
            base_path = supa.path.rstrip("/")
            required_prefix = f"{base_path}/storage/v1/object/public/{bucket}/"
            if not parsed.path.startswith(required_prefix) or len(parsed.path) <= len(required_prefix):
                raise AppError(400, "Image URL path is not allowed")
            matches_supabase = True

    pinned_ip: str | None = None
    if not matches_supabase:
        allowed_hosts = [h.lower() for h in settings.image_url_allowed_hosts]
        if hostname not in allowed_hosts:
            raise AppError(400, "Image URL host is not allowed")
        pinned_ip = _resolve_vetted_ip(hostname, parsed_port or 443)

    return ValidatedImageTarget(
        url=normalized_url,
        hostname=hostname,
        netloc=parsed.netloc,
        path_and_query=path_and_query,
        port=parsed_port,
        pinned_ip=pinned_ip,
    )


def validate_allowed_image_urls(image_urls: object, settings: Settings) -> list[ValidatedImageTarget]:
    """Validate optional list of image URLs, returning typed targets."""
    if image_urls is None:
        return []
    if not isinstance(image_urls, list):
        raise AppError(400, "imageUrls must be an array")
    targets: list[ValidatedImageTarget] = []
    for item in image_urls:
        if not isinstance(item, str):
            raise AppError(400, "Each imageUrl must be a string")
        targets.append(validate_allowed_image_url(item, settings))
    return targets


def _clamp_confidence(value: float | None) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    return max(0.0, min(1.0, value))


def _as_optional_float(val: object) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    fval = float(val)
    return fval if math.isfinite(fval) else None


def _as_optional_str(val: object) -> str | None:
    return val if isinstance(val, str) else None


def normalize_nutrition_items(raw_items: object) -> list[EstimatedNutritionItem]:
    """Normalize provider JSON items into clean EstimatedNutritionItem records."""
    if not isinstance(raw_items, list):
        return []

    normalized: list[EstimatedNutritionItem] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        raw_name = item.get("name")
        name = raw_name.strip() if isinstance(raw_name, str) else ""
        raw_calories = item.get("calories")
        if isinstance(raw_calories, bool) or not isinstance(raw_calories, (int, float, str)):
            continue
        try:
            calories_num = float(raw_calories)
        except ValueError:
            continue
        if not name or not math.isfinite(calories_num):
            continue

        normalized.append(
            EstimatedNutritionItem(
                name=name,
                quantity=_as_optional_float(item.get("quantity")),
                unit=_as_optional_str(item.get("unit")),
                calories=max(0, round(calories_num)),
                protein_g=_as_optional_float(item.get("proteinG")),
                carbs_g=_as_optional_float(item.get("carbsG")),
                fat_g=_as_optional_float(item.get("fatG")),
                fiber_g=_as_optional_float(item.get("fiberG")),
                sodium_mg=_as_optional_float(item.get("sodiumMg")),
                sugar_g=_as_optional_float(item.get("sugarG")),
                saturated_fat_g=_as_optional_float(item.get("saturatedFatG")),
                confidence=_clamp_confidence(_as_optional_float(item.get("confidence"))),
            )
        )
    return normalized


def extract_json_object(text: str) -> dict[str, Any]:
    """Parse raw JSON text cleanly, tolerating surrounding prose by slicing outer braces."""
    trimmed = text.strip()
    parsed: object
    try:
        parsed = json.loads(trimmed)
    except json.JSONDecodeError as exc:
        start = trimmed.find("{")
        end = trimmed.rfind("}")
        if start >= 0 and end > start:
            try:
                parsed = json.loads(trimmed[start : end + 1])
            except json.JSONDecodeError as inner_exc:
                raise ValueError("Model output is not valid JSON") from inner_exc
        else:
            raise ValueError("Model output is not valid JSON") from exc

    if not isinstance(parsed, dict):
        raise TypeError("Model output JSON root must be an object")
    return parsed


async def fetch_image_inline_data(
    target: ValidatedImageTarget,
    *,
    http_client: httpx.AsyncClient,
) -> dict[str, str]:
    """Download validated image bytes (no redirects, 10 MB cap, 10 s timeout) as base64."""
    request_url = target.url
    headers: dict[str, str] = {}
    extensions: dict[str, Any] = {}

    if target.pinned_ip is not None:
        host_part = f"[{target.pinned_ip}]" if ":" in target.pinned_ip else target.pinned_ip
        port_part = f":{target.port}" if target.port else ""
        request_url = f"https://{host_part}{port_part}{target.path_and_query}"
        headers["Host"] = target.netloc
        extensions["sni_hostname"] = target.hostname

    async with http_client.stream(
        "GET",
        request_url,
        headers=headers,
        extensions=extensions,
        follow_redirects=False,
        timeout=IMAGE_FETCH_TIMEOUT_SECONDS,
    ) as resp:
        if 300 <= resp.status_code < 400:
            raise ValueError("Image URL redirects are not allowed")
        if resp.status_code < 200 or resp.status_code >= 300:
            raise ValueError(f"Failed to fetch image from URL: {target.url}")

        raw_ct = resp.headers.get("content-type")
        mime_type = raw_ct.split(";", 1)[0].strip().lower() if raw_ct else "image/jpeg"
        if not mime_type.startswith("image/"):
            raise ValueError("Image URL did not return an image content-type")

        cl_header = resp.headers.get("content-length")
        if cl_header is not None:
            try:
                declared = int(cl_header)
            except ValueError:
                declared = 0
            if declared > MAX_IMAGE_BYTES:
                raise ValueError("Image exceeds maximum allowed size of 10 MB")

        chunks: list[bytes] = []
        total_bytes = 0
        async for chunk in resp.aiter_bytes():
            if not chunk:
                continue
            total_bytes += len(chunk)
            if total_bytes > MAX_IMAGE_BYTES:
                raise ValueError("Image exceeds maximum allowed size of 10 MB")
            chunks.append(chunk)

    raw_bytes = b"".join(chunks)
    return {
        "mime_type": mime_type,
        "data": base64.b64encode(raw_bytes).decode("ascii"),
    }


async def estimate_with_gemini(
    raw_text: str,
    image_targets: list[ValidatedImageTarget],
    *,
    settings: Settings,
    http_client: httpx.AsyncClient,
) -> NutritionEstimationResult:
    """Call Gemini generateContent passing x-goog-api-key in header (not URL query)."""
    api_key = settings.gemini_api_key.strip()
    if not api_key:
        raise ValueError("GEMINI_API_KEY is required for Gemini provider")

    image_urls = [t.url for t in image_targets]
    prompt = build_nutrition_prompt(raw_text, image_urls)
    parts: list[dict[str, Any]] = [{"text": prompt}]
    for target in image_targets:
        inline_data = await fetch_image_inline_data(target, http_client=http_client)
        parts.append({"inline_data": inline_data})

    timeout_s = max(settings.llm_timeout_ms / 1000.0, 0.1)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent"
    response = await http_client.post(
        url,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        json={
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.2,
            },
        },
        timeout=timeout_s,
    )
    if response.status_code < 200 or response.status_code >= 300:
        raise ValueError(f"Gemini API error: {response.status_code} {response.text}")

    raw = response.json()
    if not isinstance(raw, dict):
        raise TypeError("Gemini API returned unexpected JSON root")
    candidates = raw.get("candidates")
    output_text = "{}"
    if isinstance(candidates, list) and candidates:
        cand0 = candidates[0]
        if isinstance(cand0, dict):
            content = cand0.get("content")
            if isinstance(content, dict):
                model_parts = content.get("parts")
                if isinstance(model_parts, list) and model_parts and isinstance(model_parts[0], dict):
                    maybe_text = model_parts[0].get("text")
                    if isinstance(maybe_text, str):
                        output_text = maybe_text

    parsed = extract_json_object(output_text)
    items = normalize_nutrition_items(parsed.get("items"))
    conf_raw = _as_optional_float(parsed.get("overallConfidence"))
    overall_confidence = _clamp_confidence(conf_raw if conf_raw is not None else 0.5)
    assert overall_confidence is not None

    return NutritionEstimationResult(
        items=items,
        model_name=settings.gemini_model,
        provider="gemini",
        confidence=overall_confidence,
        raw_response=raw,
        prompt_version=NUTRITION_PROMPT_VERSION,
    )


async def estimate_with_groq(
    raw_text: str,
    image_targets: list[ValidatedImageTarget],
    *,
    settings: Settings,
    http_client: httpx.AsyncClient,
) -> NutritionEstimationResult:
    """Call Groq OpenAI-compatible chat completions with JSON mode."""
    api_key = settings.groq_api_key.strip()
    if not api_key:
        raise ValueError("GROQ_API_KEY is required for Groq provider")

    image_urls = [t.url for t in image_targets]
    prompt = build_nutrition_prompt(raw_text, image_urls)
    content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    for url in image_urls:
        content.append({"type": "image_url", "image_url": {"url": url}})

    timeout_s = max(settings.llm_timeout_ms / 1000.0, 0.1)
    response = await http_client.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        json={
            "model": settings.groq_model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": content}],
        },
        timeout=timeout_s,
    )
    if response.status_code < 200 or response.status_code >= 300:
        raise ValueError(f"Groq API error: {response.status_code} {response.text}")

    raw = response.json()
    if not isinstance(raw, dict):
        raise TypeError("Groq API returned unexpected JSON root")
    choices = raw.get("choices")
    output_text = "{}"
    if isinstance(choices, list) and choices:
        c0 = choices[0]
        if isinstance(c0, dict):
            msg = c0.get("message")
            if isinstance(msg, dict) and isinstance(msg.get("content"), str):
                output_text = msg["content"]

    parsed = extract_json_object(output_text)
    items = normalize_nutrition_items(parsed.get("items"))
    conf_raw = _as_optional_float(parsed.get("overallConfidence"))
    overall_confidence = _clamp_confidence(conf_raw if conf_raw is not None else 0.5)
    assert overall_confidence is not None

    return NutritionEstimationResult(
        items=items,
        model_name=settings.groq_model,
        provider="groq",
        confidence=overall_confidence,
        raw_response=raw,
        prompt_version=NUTRITION_PROMPT_VERSION,
    )


_HEURISTICS: tuple[tuple[str, int, float, float, float], ...] = (
    ("rice", 200, 4.0, 45.0, 1.0),
    ("chicken", 250, 35.0, 0.0, 10.0),
    ("egg", 78, 6.0, 1.0, 5.0),
    ("banana", 105, 1.0, 27.0, 0.4),
    ("apple", 95, 0.5, 25.0, 0.3),
    ("salad", 120, 3.0, 10.0, 8.0),
)


def estimate_with_heuristics(raw_text: str) -> NutritionEstimationResult:
    """Deterministic keyword fallback estimation matching Node nutrition-ai.service.ts."""
    normalized = raw_text.strip().lower()
    if not normalized:
        return NutritionEstimationResult(
            items=[],
            model_name="heuristic-fallback",
            provider="heuristic",
            confidence=0.0,
            raw_response={"source": "heuristic", "reason": "empty-input"},
            prompt_version="nutrition-v1",
        )

    matches = [row for row in _HEURISTICS if row[0] in normalized]
    if not matches:
        return NutritionEstimationResult(
            items=[
                EstimatedNutritionItem(
                    name=raw_text[:120],
                    calories=250,
                    protein_g=10.0,
                    carbs_g=30.0,
                    fat_g=8.0,
                    confidence=0.35,
                )
            ],
            model_name="heuristic-fallback",
            provider="heuristic",
            confidence=0.35,
            raw_response={"source": "heuristic", "matched": False},
            prompt_version="nutrition-v1",
        )

    return NutritionEstimationResult(
        items=[
            EstimatedNutritionItem(
                name=kw,
                calories=cal,
                protein_g=pro,
                carbs_g=carb,
                fat_g=fat,
                confidence=0.6,
            )
            for kw, cal, pro, carb, fat in matches
        ],
        model_name="heuristic-fallback",
        provider="heuristic",
        confidence=0.6,
        raw_response={"source": "heuristic", "matched": True, "count": len(matches)},
        prompt_version="nutrition-v1",
    )


async def estimate_nutrition(
    raw_text: str,
    image_targets: list[ValidatedImageTarget],
    *,
    settings: Settings,
    http_client: httpx.AsyncClient,
) -> NutritionEstimationResult:
    """Estimate nutrition items using configured provider with deterministic heuristic fallback."""
    try:
        if settings.nutrition_ai_provider == "groq":
            return await estimate_with_groq(raw_text, image_targets, settings=settings, http_client=http_client)
        return await estimate_with_gemini(raw_text, image_targets, settings=settings, http_client=http_client)
    except (httpx.HTTPError, OSError, ValueError, TypeError, KeyError, RuntimeError, AppError) as exc:
        logger.warning(
            "Nutrition estimation via %s failed; falling back to heuristics: %s",
            settings.nutrition_ai_provider,
            exc,
        )
        fallback = estimate_with_heuristics(raw_text)
        raw_with_error = dict(fallback.raw_response)
        raw_with_error["providerError"] = str(exc)
        return NutritionEstimationResult(
            items=fallback.items,
            model_name=fallback.model_name,
            provider=fallback.provider,
            confidence=fallback.confidence,
            raw_response=raw_with_error,
            prompt_version=fallback.prompt_version,
        )
