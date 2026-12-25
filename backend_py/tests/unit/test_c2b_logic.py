from __future__ import annotations

import uuid

import pytest

from app.core.errors import AppError
from app.services.store import (
    validate_add_cart_payload,
    validate_add_wishlist_payload,
    validate_checkout_payload,
    validate_update_cart_payload,
)


def test_validate_add_cart_payload() -> None:
    pid = "90000000-0000-4000-8000-000000000001"
    assert validate_add_cart_payload({"productId": pid}) == (uuid.UUID(pid), 1)
    assert validate_add_cart_payload({"productId": pid, "quantity": None}) == (uuid.UUID(pid), 1)
    assert validate_add_cart_payload({"productId": pid, "quantity": 20, "priceCents": 1}) == (
        uuid.UUID(pid),
        20,
    )

    for bad in (
        None,
        "not-a-dict",
        {},
        {"productId": None},
        {"productId": 123},
        {"productId": "not-a-uuid"},
        {"productId": pid, "quantity": 0},
        {"productId": pid, "quantity": 21},
        {"productId": pid, "quantity": -1},
        {"productId": pid, "quantity": 1.5},
        {"productId": pid, "quantity": "2"},
        {"productId": pid, "quantity": True},
    ):
        with pytest.raises(AppError) as exc:
            validate_add_cart_payload(bad)
        assert exc.value.status == 400


def test_validate_update_cart_payload() -> None:
    assert validate_update_cart_payload({"quantity": 1}) == 1
    assert validate_update_cart_payload({"quantity": 20, "extra": True}) == 20
    for bad in (None, {}, {"quantity": None}, {"quantity": 0}, {"quantity": 21}, {"quantity": -1}, {"quantity": 1.5}, {"quantity": "2"}, {"quantity": True}):
        with pytest.raises(AppError) as exc:
            validate_update_cart_payload(bad)
        assert exc.value.status == 400


def test_validate_add_wishlist_payload() -> None:
    pid = "90000000-0000-4000-8000-000000000001"
    assert validate_add_wishlist_payload({"productId": pid}) == uuid.UUID(pid)
    for bad in (
        None,
        {},
        {"productId": None},
        {"productId": 123},
        {"productId": "not-a-uuid"},
        {"productId": "90000000-0000-0000-8000-000000000001"},  # version 0
        {"productId": "90000000-0000-9000-8000-000000000001"},  # version 9
        {"productId": "90000000-0000-4000-7000-000000000001"},  # variant 7
    ):
        with pytest.raises(AppError) as exc:
            validate_add_wishlist_payload(bad)
        assert exc.value.status == 400
        assert exc.value.error == "A valid productId is required."


def test_validate_checkout_payload() -> None:
    base = {
        "customerName": "  Jane Doe  ",
        "customerEmail": "  JANE@Example.COM  ",
        "deliveryAddress": "  100 Main St  ",
        "deliveryCity": "  Austin  ",
        "deliveryPostalCode": "  78701  ",
        "deliveryCountry": "  US  ",
        "totalCents": 1,
    }
    parsed = validate_checkout_payload(base)
    assert parsed == {
        "customerName": "Jane Doe",
        "customerEmail": "jane@example.com",
        "deliveryAddress": "100 Main St",
        "deliveryCity": "Austin",
        "deliveryPostalCode": "78701",
        "deliveryCountry": "US",
    }
    max_ok = {k: ("x" * 160) for k in ("customerName", "deliveryAddress", "deliveryCity", "deliveryPostalCode", "deliveryCountry")}
    max_ok["customerEmail"] = ("a" * 148) + "@example.com"
    assert len(validate_checkout_payload(max_ok)["customerEmail"]) == 160

    for key in ("customerName", "customerEmail", "deliveryAddress", "deliveryCity", "deliveryPostalCode", "deliveryCountry"):
        missing = {k: v for k, v in base.items() if k != key}
        with pytest.raises(AppError) as exc:
            validate_checkout_payload(missing)
        assert exc.value.status == 400
        with pytest.raises(AppError):
            validate_checkout_payload({**base, key: "   "})
        with pytest.raises(AppError):
            validate_checkout_payload({**base, key: "x" * 161})
        with pytest.raises(AppError):
            validate_checkout_payload({**base, key: None})
        with pytest.raises(AppError):
            validate_checkout_payload({**base, key: 123})

    with pytest.raises(AppError) as exc_email:
        validate_checkout_payload({**base, "customerEmail": "not-an-email"})
    assert exc_email.value.status == 400
    assert exc_email.value.error == "Enter a valid email address."
