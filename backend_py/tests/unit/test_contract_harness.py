from __future__ import annotations

from tests.golden.test_contract import (
    _collect_diffs,
    _extract_static_request_instants,
)


def test_echoed_static_timestamp_passes_with_nonzero_day_offset() -> None:
    req_body = {
        "challengeActivity": {"lastCheckInAt": "2026-12-01T10:15:30Z"},
        "purchaseHistory": {"lastPurchaseAt": "2026-11-20T08:00:00.000Z"},
    }
    expected = {
        "challengeActivity": {"lastCheckInAt": "2026-12-01T10:15:30.000Z"},
        "purchaseHistory": {"lastPurchaseAt": "2026-11-20T08:00:00.000Z"},
    }
    actual = {
        "challengeActivity": {"lastCheckInAt": "2026-12-01T10:15:30.000Z"},
        "purchaseHistory": {"lastPurchaseAt": "2026-11-20T08:00:00.000Z"},
    }
    static_instants = _extract_static_request_instants(req_body, set())
    diffs: list[str] = []
    _collect_diffs(
        expected,
        actual,
        route_key="POST /api/mcp/user-summary",
        path="",
        status=200,
        delta_days=400,
        date_sensitive_fields=set(),
        allow_rules=[],
        diffs=diffs,
        static_request_instants=static_instants,
    )
    assert diffs == []


def test_wrong_echoed_timestamp_still_fails() -> None:
    req_body = {"lastCheckInAt": "2026-12-01T10:15:30Z"}
    expected = {"lastCheckInAt": "2026-12-01T10:15:30.000Z"}
    actual = {"lastCheckInAt": "2026-12-08T10:15:30.000Z"}
    static_instants = _extract_static_request_instants(req_body, set())
    diffs: list[str] = []
    _collect_diffs(
        expected,
        actual,
        route_key="POST /api/mcp/user-summary",
        path="",
        status=200,
        delta_days=7,
        date_sensitive_fields=set(),
        allow_rules=[],
        diffs=diffs,
        static_request_instants=static_instants,
    )
    assert len(diffs) == 1
    assert "node='2026-12-01T10:15:30.000Z'" in diffs[0]


def test_generated_non_echoed_timestamp_still_shifted_and_sensitive_excluded() -> None:
    req_body = {
        "consumedAt": "2026-12-01T10:15:30.000Z",
        "staticDateOnly": "2026-12-01",
    }
    expected = {
        "consumedAt": "2026-12-01T10:15:30.000Z",
        "serverTimestamp": "2026-12-19T08:00:00.000Z",
        "staticDateOnly": "2026-12-01",
    }
    actual = {
        "consumedAt": "2026-12-08T10:15:30.000Z",
        "serverTimestamp": "2026-12-26T08:00:00.000Z",
        "staticDateOnly": "2026-12-08",
    }
    sensitive = {"consumedAt"}
    static_instants = _extract_static_request_instants(req_body, sensitive)
    diffs: list[str] = []
    _collect_diffs(
        expected,
        actual,
        route_key="POST /api/nutrition/ingest",
        path="",
        status=201,
        delta_days=7,
        date_sensitive_fields=sensitive,
        allow_rules=[],
        diffs=diffs,
        static_request_instants=static_instants,
    )
    assert diffs == []


def test_mcp_protocol_version_not_day_shifted_and_mismatch_fails() -> None:
    expected = {"result": {"protocolVersion": "2024-11-05"}}
    diffs_ok: list[str] = []
    _collect_diffs(
        expected,
        {"result": {"protocolVersion": "2024-11-05"}},
        route_key="POST /mcp",
        path="",
        status=200,
        delta_days=400,
        date_sensitive_fields=set(),
        allow_rules=[],
        diffs=diffs_ok,
    )
    assert diffs_ok == []

    diffs_bad: list[str] = []
    _collect_diffs(
        expected,
        {"result": {"protocolVersion": "2024-12-15"}},
        route_key="POST /mcp",
        path="",
        status=200,
        delta_days=40,
        date_sensitive_fields=set(),
        allow_rules=[],
        diffs=diffs_bad,
    )
    assert len(diffs_bad) == 1
    assert "node='2024-11-05'" in diffs_bad[0]


def test_checkout_sibling_order_id_equality_enforced() -> None:
    expected = {
        "orderId": "11111111-1111-4111-8111-111111111111",
        "items": [
            {"orderId": "11111111-1111-4111-8111-111111111111"},
            {"orderId": "11111111-1111-4111-8111-111111111111"},
        ],
    }
    actual_ok = {
        "orderId": "22222222-2222-4222-8222-222222222222",
        "items": [
            {"orderId": "22222222-2222-4222-8222-222222222222"},
            {"orderId": "22222222-2222-4222-8222-222222222222"},
        ],
    }
    diffs_ok: list[str] = []
    _collect_diffs(
        expected,
        actual_ok,
        route_key="POST /api/store/checkout",
        path="",
        status=201,
        delta_days=0,
        date_sensitive_fields=set(),
        allow_rules=[],
        diffs=diffs_ok,
    )
    assert diffs_ok == []

    actual_bad = {
        "orderId": "22222222-2222-4222-8222-222222222222",
        "items": [
            {"orderId": "22222222-2222-4222-8222-222222222222"},
            {"orderId": "33333333-3333-4333-8333-333333333333"},
        ],
    }
    diffs_bad: list[str] = []
    _collect_diffs(
        expected,
        actual_bad,
        route_key="POST /api/store/checkout",
        path="",
        status=201,
        delta_days=0,
        date_sensitive_fields=set(),
        allow_rules=[],
        diffs=diffs_bad,
    )
    assert len(diffs_bad) == 1
    assert "sibling orderId mismatch" in diffs_bad[0]


def test_echoed_conversation_id_requires_exact_match() -> None:
    req_cid = "6b000000-0000-4000-8000-000000000001"
    diffs_ok: list[str] = []
    _collect_diffs(
        {"conversationId": req_cid},
        {"conversationId": req_cid},
        route_key="POST /api/assistant/message",
        path="",
        status=200,
        delta_days=0,
        date_sensitive_fields=set(),
        allow_rules=[],
        diffs=diffs_ok,
        request_conversation_id=req_cid,
    )
    assert diffs_ok == []

    diffs_bad: list[str] = []
    _collect_diffs(
        {"conversationId": req_cid},
        {"conversationId": "99999999-9999-4999-8999-999999999999"},
        route_key="POST /api/assistant/message",
        path="",
        status=200,
        delta_days=0,
        date_sensitive_fields=set(),
        allow_rules=[],
        diffs=diffs_bad,
        request_conversation_id=req_cid,
    )
    assert len(diffs_bad) == 1
    assert "conversationId: value mismatch" in diffs_bad[0]

    # Fresh generated conversation (no UUID in requestBody) still allows new valid UUID
    diffs_new: list[str] = []
    _collect_diffs(
        {"conversationId": req_cid},
        {"conversationId": "99999999-9999-4999-8999-999999999999"},
        route_key="POST /api/assistant/message",
        path="",
        status=200,
        delta_days=0,
        date_sensitive_fields=set(),
        allow_rules=[],
        diffs=diffs_new,
        request_conversation_id=None,
    )
    assert diffs_new == []


def test_allowed_diff_rule_fixture_order_scoping() -> None:
    rules = [
        {
            "path": "reply",
            "status": 200,
            "fixture_order": 342,
            "divergences_item": 7,
            "expected_python": "fixed-342",
        }
    ]
    diffs_match: list[str] = []
    _collect_diffs(
        {"reply": "node-342"},
        {"reply": "fixed-342"},
        route_key="POST /api/assistant/message",
        path="",
        status=200,
        delta_days=0,
        date_sensitive_fields=set(),
        allow_rules=rules,
        diffs=diffs_match,
        fixture_order=342,
    )
    assert diffs_match == []

    diffs_wrong_fixture: list[str] = []
    _collect_diffs(
        {"reply": "node-342"},
        {"reply": "fixed-342"},
        route_key="POST /api/assistant/message",
        path="",
        status=200,
        delta_days=0,
        date_sensitive_fields=set(),
        allow_rules=rules,
        diffs=diffs_wrong_fixture,
        fixture_order=343,
    )
    assert len(diffs_wrong_fixture) == 1
    assert "reply: value mismatch" in diffs_wrong_fixture[0]
