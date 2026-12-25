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
