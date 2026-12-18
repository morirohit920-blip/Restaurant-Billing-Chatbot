from decimal import Decimal

import pytest

from billing import (OrderItem, calculate_bill, parse_tip,
                     validate_email, validate_phone)


def test_no_discount_below_threshold():
    bill = calculate_bill([OrderItem("burger", 2)])  # 240
    assert bill.subtotal == Decimal("240.00")
    assert bill.discount == Decimal("0.00")
    assert bill.tax == Decimal("24.00")
    assert bill.grand_total == Decimal("264.00")


def test_discount_at_threshold():
    bill = calculate_bill([OrderItem("pizza", 2)])  # 500
    assert bill.discount == Decimal("25.00")
    assert bill.tax == Decimal("47.50")
    assert bill.grand_total == Decimal("522.50")


def test_percentage_tip_uses_discounted_amount():
    bill = calculate_bill([OrderItem("pizza", 2)], "10%")
    assert bill.tip == Decimal("47.50")


def test_flat_tip():
    assert calculate_bill([OrderItem("tea", 1)], "20").tip == Decimal("20.00")


def test_hundred_percent_tip_is_percent_not_flat():
    # Regression: the original code treated 100% (1.0) as a flat Rs 1 tip.
    assert parse_tip("100%", Decimal("200")) == Decimal("200.00")


@pytest.mark.parametrize("bad", ["abc", "-5", "150%", "%"])
def test_invalid_tips(bad):
    with pytest.raises(ValueError):
        parse_tip(bad, Decimal("100"))


def test_empty_tip_is_zero():
    assert parse_tip("", Decimal("100")) == Decimal("0.00")


def test_validators():
    assert validate_phone("+91 98765-43210")
    assert not validate_phone("12345")
    assert validate_email("a@b.com")
    assert not validate_email("a@b")
