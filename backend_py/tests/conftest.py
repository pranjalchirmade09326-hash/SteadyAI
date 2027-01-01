from __future__ import annotations

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--contract-day-offset",
        action="store",
        type=int,
        default=0,
        help="Test-only day offset applied to contract harness seed date, replay date, and app clock.",
    )


@pytest.fixture(scope="module")
def contract_day_offset(request: pytest.FixtureRequest) -> int:
    return int(request.config.getoption("--contract-day-offset"))
