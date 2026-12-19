from __future__ import annotations

import math
import re
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.core.errors import AppError
from app.core.timeutil import utc_now

_BLOCKED_HEALTH_KEYS = frozenset({"rawHealthData", "healthData", "healthRecords", "biometrics"})


def _has_raw_health_data_fields(value: Any) -> bool:
    if isinstance(value, dict):
        if any(key in _BLOCKED_HEALTH_KEYS for key in value):
            return True
        return any(_has_raw_health_data_fields(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_raw_health_data_fields(item) for item in value)
    return False


def _safe_text(value: Any) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    normalized = re.sub(r"\s+", " ", value).strip()
    return normalized if normalized else None


def _safe_array(values: Any) -> list[str]:
    if not isinstance(values, list) or not values:
        return []
    cleaned = [
        re.sub(r"\s+", " ", v).strip().lower()
        for v in values
        if isinstance(v, str)
    ]
    non_empty = [v for v in cleaned if v]
    # Matches Node src/mcp/userSummary.ts: slice(0, 20) BEFORE sort().
    return sorted(non_empty[:20])


def _safe_count(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or math.isnan(value):
        return 0
    return max(0, math.floor(value))


def _safe_money_cents(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or math.isnan(value):
        return 0
    return max(0, math.floor(value + 0.5))


def _safe_iso(value: Any) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _safe_rate(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    quantized = (Decimal(numerator) / Decimal(denominator)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return float(quantized)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def generate_mcp_user_summary(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate and build a PII-/biometric-free MCP user summary matching Node mcp-user-summary.service.ts."""
    if _has_raw_health_data_fields(payload):
        raise AppError(400, "Raw health data is not allowed in MCP summary input")

    profile = _as_dict(payload.get("profile"))
    challenge = _as_dict(payload.get("challengeActivity"))
    community = _as_dict(payload.get("communityEngagement"))
    purchases = _as_dict(payload.get("purchaseHistory"))

    total_check_ins = _safe_count(challenge.get("totalCheckIns"))
    completed_check_ins = _safe_count(challenge.get("completedCheckIns"))
    partial_check_ins = _safe_count(challenge.get("partialCheckIns"))
    skipped_check_ins = _safe_count(challenge.get("skippedCheckIns"))

    total_purchases = _safe_count(purchases.get("totalPurchases"))
    total_spent_cents = _safe_money_cents(purchases.get("totalSpentCents"))
    avg_order = math.floor(total_spent_cents / total_purchases + 0.5) if total_purchases > 0 else 0

    raw_top_ids = purchases.get("topProductIds")
    top_ids = [str(item) for item in raw_top_ids if item][:10] if isinstance(raw_top_ids, list) else []

    return {
        "schemaVersion": "v1",
        "generatedAt": utc_now().isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "userId": profile["userId"],
        "profile": {
            "onboardingCompleted": bool(profile.get("onboardingCompleted")),
            "primaryGoal": _safe_text(profile.get("primaryGoal")),
            "experienceLevel": _safe_text(profile.get("experienceLevel")),
            "dietaryPreferences": _safe_array(profile.get("dietaryPreferences")),
            "timeAvailability": _safe_text(profile.get("timeAvailability")),
        },
        "challengeActivity": {
            "activeChallengeId": _safe_text(challenge.get("activeChallengeId")),
            "participationStatus": _safe_text(challenge.get("participationStatus")),
            "checkIns": {
                "total": total_check_ins,
                "completed": completed_check_ins,
                "partial": partial_check_ins,
                "skipped": skipped_check_ins,
                "completionRate": _safe_rate(completed_check_ins, total_check_ins),
                "lastCheckInAt": _safe_iso(challenge.get("lastCheckInAt")),
            },
        },
        "communityEngagement": {
            "postsCount": _safe_count(community.get("postsCount")),
            "reactionsGivenCount": _safe_count(community.get("reactionsGivenCount")),
            "reactionsReceivedCount": _safe_count(community.get("reactionsReceivedCount")),
            "lastPostAt": _safe_iso(community.get("lastPostAt")),
        },
        "purchaseHistory": {
            "totalPurchases": total_purchases,
            "totalSpentCents": total_spent_cents,
            "averageOrderValueCents": avg_order,
            "lastPurchaseAt": _safe_iso(purchases.get("lastPurchaseAt")),
            "topProductIds": top_ids,
        },
        "safety": {"piiIncluded": False, "rawHealthDataIncluded": False},
    }
