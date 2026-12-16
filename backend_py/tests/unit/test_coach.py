from __future__ import annotations

from app.services.coach import derive_review_category, get_initials


def test_get_initials_matches_node_rules() -> None:
    assert get_initials(None) == "MB"
    assert get_initials("") == "MB"
    assert get_initials("   ") == "MB"
    assert get_initials("alex") == "AL"
    assert get_initials("Seed Member Two") == "ST"
    assert get_initials("  Jordan   Lee  ") == "JL"


def test_derive_review_category() -> None:
    assert derive_review_category(None) == "WEEKLY_CHECKIN"
    assert derive_review_category("Deadlift form check") == "FORM_CHECK"
    assert derive_review_category("Missed weekend logs") == "MISSED_LOGS"
    assert derive_review_category("Calorie target review") == "WEEKLY_CHECKIN"
