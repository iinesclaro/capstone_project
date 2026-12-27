import unittest
from datetime import date

from pydantic import ValidationError

from capstone_project.schemas import (
    CreateBooking,
    CreateTrip,
    CurrencyFields,
    UpdateBooking,
    UpdateTrip,
)

BOOKING = {
    "type": "flight",
    "title": "TP1234 Porto - Lisbon",
    "start_date": date(2027, 3, 10),
    "cost": 89.4,
}

TRIP = {
    "trip_destination": "Lisbon",
    "start_date": date(2027, 3, 10),
    "end_date": date(2027, 3, 13),
}


class TestCurrencyValidation(unittest.TestCase):

    # THE TRIP'S CURRENCY: every amount in the plan is in it

    # 1. testing valid currencies
    def test_valid_currencies(self):
        currencies = ["EUR", "USD", "GBP", "JPY", "CHF"]

        for currency in currencies:
            with self.subTest(currency = currency):
                model = CurrencyFields(currency = currency)
                self.assertEqual(model.currency, currency)

    # 2. testing invalid currencies
    def test_invalid_currencies(self):
        currencies = ["ABC", "EURO", "INVALID", "123", ""]

        for currency in currencies:
            with self.subTest(currency = currency):
                with self.assertRaises(ValidationError):
                    CurrencyFields(currency = currency)

    # 3. testing if it normalizes lower case currencies
    def test_lowercase_currency(self):
        model = CurrencyFields(currency = "eur")
        self.assertEqual(model.currency, "EUR")

    # 4. testing if it recognizes as equal lower case and upper case currencies
    def test_mixed_case_currency(self):
        model = CurrencyFields(currency = "uSd")
        self.assertEqual(model.currency, "USD")

    # 5. testing if it puts the default currency to EUR
    def test_default_currency(self):
        model = CurrencyFields()
        self.assertEqual(model.currency, "EUR")

    # 6. testing that the trip's currency is validated and defaults to EUR
    def test_trip_currency(self):
        self.assertEqual(CreateTrip(**TRIP).currency, "EUR")
        self.assertEqual(CreateTrip(**TRIP, currency = "gbp").currency, "GBP")
        with self.assertRaises(ValidationError):
            CreateTrip(**TRIP, currency = "INVALID")

    # 7. testing that updating a trip leaves the currency alone unless one is given
    def test_update_trip_currency_is_optional(self):
        self.assertIsNone(UpdateTrip().currency)
        self.assertEqual(UpdateTrip(currency = "usd").currency, "USD")
        with self.assertRaises(ValidationError):
            UpdateTrip(currency = "INVALID")

    # A BOOKING HAS NO CURRENCY OF ITS OWN: its cost is in the trip's currency

    # 8. testing that a booking has no currency field
    def test_booking_has_no_currency_field(self):
        self.assertNotIn("currency", CreateBooking.model_fields)
        self.assertNotIn("currency", UpdateBooking.model_fields)

    # 9. testing that a currency sent with a booking is ignored, not stored
    def test_booking_ignores_a_currency_it_is_given(self):
        booking = CreateBooking(**BOOKING, currency = "USD")

        self.assertNotIn("currency", booking.model_dump())

if __name__ == "__main__":
    unittest.main(verbosity = 2)
