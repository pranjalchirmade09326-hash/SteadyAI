from __future__ import annotations

from app.services.community import normalize_post_content, tokenize_summary_content


def test_normalize_post_content_collapses_whitespace() -> None:
    assert normalize_post_content("  Golden\n\t contract   post! ") == "Golden contract post!"


def test_tokenize_summary_content_strips_stop_words_and_short_tokens() -> None:
    tokens = tokenize_summary_content("The best 200 kcal pre-workout snack for today and our team!")
    assert "the" not in tokens
    assert "for" not in tokens
    assert "today" not in tokens
    assert "our" not in tokens
    assert "200" in tokens
    assert "kcal" in tokens
    assert "best" in tokens
    assert "workout" in tokens
