"""Budget calculation and Member 1/Member 4 schema adapters."""

from __future__ import annotations

import math
import re
from typing import Any

_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")
_COST_DISCLAIMER = (
    "Illustrative simulated estimate only; not an actual quote or bookable price."
)


class BudgetCalculationError(ValueError):
    """Raised when budget calculation inputs are missing or invalid."""


def _validate_non_negative_number(value: Any, name: str) -> float:
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(value)
        or value < 0
    ):
        raise BudgetCalculationError(f"{name} must be a finite number >= 0.")
    return float(value)


def _validate_currency(currency: str) -> str:
    if not isinstance(currency, str):
        raise BudgetCalculationError("currency must be a 3-letter ISO currency code.")
    normalized = currency.strip().upper()
    if not _CURRENCY_PATTERN.fullmatch(normalized):
        raise BudgetCalculationError("currency must be a 3-letter ISO currency code.")
    return normalized


def _extract_transport_cost(transport_options: Any) -> float:
    if isinstance(transport_options, dict):
        candidates = [transport_options]
    elif isinstance(transport_options, list) and transport_options:
        candidates = transport_options
    else:
        raise BudgetCalculationError(
            "transport_options must be a non-empty list of options or a transport dict."
        )

    costs: list[float] = []
    for opt in candidates:
        if not isinstance(opt, dict):
            raise BudgetCalculationError("Each transport option must be a dictionary.")
        raw_cost = opt.get("price") if opt.get("price") is not None else opt.get("estimated_cost")
        if raw_cost is None:
            continue
        costs.append(_validate_non_negative_number(raw_cost, "transport price"))

    if not costs:
        raise BudgetCalculationError(
            "transport_options must contain at least one valid price or estimated_cost."
        )
    return round(min(costs), 2)


def _extract_accommodation_cost(hotel_choice: Any, num_nights: int) -> float:
    if not isinstance(hotel_choice, dict) or not hotel_choice:
        raise BudgetCalculationError("hotel_choice must be a non-empty dictionary.")

    nightly = hotel_choice.get("price_per_night")
    if nightly is not None:
        rate = _validate_non_negative_number(nightly, "price_per_night")
        return round(rate * num_nights, 2)

    total = hotel_choice.get("total_cost")
    if total is None:
        total = hotel_choice.get("estimated_cost")
    if total is not None:
        return round(_validate_non_negative_number(total, "hotel total_cost"), 2)

    raise BudgetCalculationError(
        "hotel_choice must include 'price_per_night' or 'total_cost'."
    )


def calculate_budget(
    transport_options: list[dict[str, Any]] | dict[str, Any],
    hotel_choice: dict[str, Any],
    num_nights: int,
    daily_food_estimate: float,
    target_budget: float | None = None,
    currency: str = "INR",
    traveller_count: int = 1,
) -> dict[str, Any]:
    """Calculate trip costs and return a Member 4 budget_breakdown-compatible dict."""
    if not isinstance(num_nights, int) or isinstance(num_nights, bool) or num_nights < 1:
        raise BudgetCalculationError("num_nights must be an integer >= 1.")
    if (
        not isinstance(traveller_count, int)
        or isinstance(traveller_count, bool)
        or traveller_count < 1
    ):
        raise BudgetCalculationError("traveller_count must be an integer >= 1.")

    daily_food = _validate_non_negative_number(
        daily_food_estimate, "daily_food_estimate"
    )
    clean_currency = _validate_currency(currency)

    if target_budget is not None:
        validated_target = _validate_non_negative_number(target_budget, "target_budget")
        if validated_target <= 0:
            raise BudgetCalculationError("target_budget must be greater than zero.")
        target_val: float | None = round(validated_target, 2)
    else:
        target_val = None

    transport_cost = _extract_transport_cost(transport_options)
    accommodation_cost = _extract_accommodation_cost(hotel_choice, num_nights)
    food_cost = round(daily_food * num_nights * traveller_count, 2)
    estimated_total = round(transport_cost + accommodation_cost + food_cost, 2)

    if target_val is not None:
        diff = round(target_val - estimated_total, 2)
        within_budget: bool | None = diff >= 0
        remaining_budget: float | None = diff if diff >= 0 else 0.0
        over_budget_by: float | None = abs(diff) if diff < 0 else 0.0
    else:
        within_budget = None
        remaining_budget = None
        over_budget_by = None

    return {
        "target_budget": target_val,
        "estimated_total": estimated_total,
        "currency": clean_currency,
        "categories": {
            "Transport": transport_cost,
            "Accommodation": accommodation_cost,
            "Food": food_cost,
        },
        "transport_cost": transport_cost,
        "accommodation_cost": accommodation_cost,
        "food_cost": food_cost,
        "remaining_budget": remaining_budget,
        "over_budget_by": over_budget_by,
        "within_budget": within_budget,
        "is_simulated": True,
    }


def to_cost_estimate(budget_result: dict[str, Any]) -> dict[str, Any]:
    """Convert calculate_budget() output into Member 1's CostEstimate structure."""
    if not isinstance(budget_result, dict):
        raise BudgetCalculationError("budget_result must be a dictionary.")

    categories = budget_result.get("categories") or {}
    breakdown = {
        key.lower(): float(val)
        for key, val in categories.items()
        if val is not None
    }
    estimated_total = budget_result.get("estimated_total")
    subtotal = (
        round(float(estimated_total), 2)
        if estimated_total is not None
        else round(sum(breakdown.values()), 2)
    )

    return {
        "total_amount": subtotal,
        "subtotal_amount": subtotal,
        "currency": budget_result.get("currency"),
        "breakdown": breakdown,
        "is_partial": False,
        "is_simulated": bool(budget_result.get("is_simulated", True)),
        "disclaimer": _COST_DISCLAIMER,
        "budget_amount": budget_result.get("target_budget"),
        "within_budget": budget_result.get("within_budget"),
    }
