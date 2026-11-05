"""Deterministic fallback and line-item arithmetic verification."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any


TWO_PLACES = Decimal("0.01")


@dataclass
class FallbackResult:
    """Output of deterministic fallback and arithmetic verification."""

    payload: dict[str, Any]
    fallback_applied: bool
    discrepancy_flags: list[str] = field(default_factory=list)
    computed_line_items_sum: Decimal | None = None
    reported_total_amount: Decimal | None = None
    abs_difference: Decimal | None = None


def _to_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None


def _quantize_money(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def apply_deterministic_fallback(
    payload: dict[str, Any],
    *,
    confidence_score: float,
    min_confidence_score: float = 0.75,
    line_item_tolerance: Decimal | float | str = Decimal("0.01"),
) -> FallbackResult:
    """Verify and deterministically recover line-item math or flag discrepancies."""
    if not isinstance(payload, dict):
        raise TypeError(f"Expected dict payload, got {type(payload).__name__}")

    updated = deepcopy(payload)
    tolerance = Decimal(str(line_item_tolerance))
    flags: list[str] = []
    fallback_applied = False

    if confidence_score < min_confidence_score:
        flags.append("LOW_EXTRACTION_CONFIDENCE")

    raw_items = updated.get("line_items")
    computed_sum = Decimal("0.00")
    has_calculable_items = False

    if isinstance(raw_items, list) and len(raw_items) > 0:
        recomputed_items: list[Any] = []
        for item in raw_items:
            if not isinstance(item, dict):
                recomputed_items.append(item)
                continue

            item_copy = deepcopy(item)
            qty = _to_decimal(item_copy.get("quantity"))
            unit_price = _to_decimal(item_copy.get("unit_price"))
            line_total = _to_decimal(item_copy.get("line_total"))

            if qty is not None and unit_price is not None:
                expected_line_total = _quantize_money(qty * unit_price)
                if line_total is None:
                    item_copy["line_total"] = str(expected_line_total)
                    line_total = expected_line_total
                    fallback_applied = True
                    flags.append("RECOMPUTED_MISSING_LINE_TOTAL")
                elif abs(line_total - expected_line_total) > tolerance:
                    flags.append("LINE_ITEM_QTY_PRICE_MISMATCH")

            if line_total is not None:
                computed_sum += line_total
                has_calculable_items = True
            else:
                flags.append("MISSING_LINE_TOTAL")

            recomputed_items.append(item_copy)

        updated["line_items"] = recomputed_items
    else:
        flags.append("MISSING_LINE_ITEMS")

    computed_sum_q = _quantize_money(computed_sum) if has_calculable_items else None
    reported_total = _to_decimal(updated.get("total_amount"))
    abs_diff: Decimal | None = None

    if reported_total is None:
        if computed_sum_q is not None and not flags:
            updated["total_amount"] = str(computed_sum_q)
            reported_total = computed_sum_q
            fallback_applied = True
            flags.append("RECOMPUTED_MISSING_TOTAL_AMOUNT")
        else:
            flags.append("MISSING_TOTAL_AMOUNT")
    elif computed_sum_q is not None:
        abs_diff = _quantize_money(abs(reported_total - computed_sum_q))
        if abs_diff > tolerance:
            flags.append("TOTAL_LINE_ITEM_SUM_MISMATCH")

    return FallbackResult(
        payload=updated,
        fallback_applied=fallback_applied,
        discrepancy_flags=flags,
        computed_line_items_sum=computed_sum_q,
        reported_total_amount=reported_total,
        abs_difference=abs_diff,
    )
