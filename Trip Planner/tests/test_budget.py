"""Unit tests for Phase 4 budget calculation."""

import unittest

from travel_tools.budget import (
    BudgetCalculationError,
    calculate_budget,
    to_cost_estimate,
)


class TestBudgetCalculation(unittest.TestCase):
    def test_calculate_budget_within_budget(self) -> None:
        transport_options = [
            {"mode": "Flight", "price": 4500.0},
            {"mode": "Train", "price": 1200.0},
        ]
        hotel_choice = {"name": "Sample Stay", "price_per_night": 2500.0}

        result = calculate_budget(
            transport_options=transport_options,
            hotel_choice=hotel_choice,
            num_nights=3,
            daily_food_estimate=800.0,
            target_budget=15000.0,
            currency="inr",
            traveller_count=1,
        )

        self.assertEqual(result["currency"], "INR")
        self.assertEqual(result["transport_cost"], 1200.0)
        self.assertEqual(result["accommodation_cost"], 7500.0)
        self.assertEqual(result["food_cost"], 2400.0)
        self.assertEqual(result["estimated_total"], 11100.0)
        self.assertTrue(result["within_budget"])
        self.assertEqual(result["remaining_budget"], 3900.0)
        self.assertEqual(result["over_budget_by"], 0.0)
        self.assertEqual(
            result["categories"],
            {"Transport": 1200.0, "Accommodation": 7500.0, "Food": 2400.0},
        )

    def test_calculate_budget_over_budget(self) -> None:
        result = calculate_budget(
            transport_options=[{"mode": "Flight", "estimated_cost": 8000.0}],
            hotel_choice={"name": "Sample Resort", "total_cost": 10000.0},
            num_nights=2,
            daily_food_estimate=1000.0,
            target_budget=15000.0,
            currency="INR",
            traveller_count=2,
        )
        # 8000 + 10000 + (1000 * 2 * 2) = 22000
        self.assertEqual(result["estimated_total"], 22000.0)
        self.assertFalse(result["within_budget"])
        self.assertEqual(result["remaining_budget"], 0.0)
        self.assertEqual(result["over_budget_by"], 7000.0)

    def test_validation_rejects_missing_and_invalid_values(self) -> None:
        valid_transport = [{"mode": "Train", "price": 1000.0}]
        valid_hotel = {"name": "Stay", "price_per_night": 2000.0}

        with self.assertRaises(BudgetCalculationError):
            calculate_budget([], valid_hotel, 2, 500.0)
        with self.assertRaises(BudgetCalculationError):
            calculate_budget(valid_transport, {}, 2, 500.0)
        with self.assertRaises(BudgetCalculationError):
            calculate_budget(valid_transport, valid_hotel, -1, 500.0)
        with self.assertRaises(BudgetCalculationError):
            calculate_budget(valid_transport, valid_hotel, 0, 500.0)
        with self.assertRaises(BudgetCalculationError):
            calculate_budget(valid_transport, valid_hotel, 2, -100.0)
        with self.assertRaises(BudgetCalculationError):
            calculate_budget(valid_transport, valid_hotel, 2, 500.0, currency="INVALID")

    def test_to_cost_estimate_matches_member1_schema(self) -> None:
        budget_result = calculate_budget(
            transport_options=[{"mode": "Train", "price": 1500.0}],
            hotel_choice={"name": "Stay", "price_per_night": 2000.0},
            num_nights=2,
            daily_food_estimate=500.0,
            target_budget=10000.0,
            currency="USD",
        )
        estimate = to_cost_estimate(budget_result)
        self.assertEqual(estimate["total_amount"], 6500.0)
        self.assertEqual(estimate["subtotal_amount"], 6500.0)
        self.assertEqual(estimate["currency"], "USD")
        self.assertEqual(
            estimate["breakdown"],
            {"transport": 1500.0, "accommodation": 4000.0, "food": 1000.0},
        )
        self.assertFalse(estimate["is_partial"])
        self.assertTrue(estimate["is_simulated"])
        self.assertEqual(estimate["budget_amount"], 10000.0)
        self.assertTrue(estimate["within_budget"])
        self.assertIn("disclaimer", estimate)


if __name__ == "__main__":
    unittest.main()
