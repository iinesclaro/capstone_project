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

    # A CONVERTED PRICE: the original currency is validated, the rest is checked in verify.py

    # 10. testing valid original currencies
    def test_valid_original_currencies(self):
        currencies = ["USD", "GBP", "JPY", "CHF"]

        for currency in currencies:
            with self.subTest(currency = currency):
                booking = CreateBooking(**BOOKING, original_currency = currency)
                self.assertEqual(booking.original_currency, currency)

    # 11. testing invalid original currencies
    def test_invalid_original_currencies(self):
        currencies = ["ABC", "EURO", "INVALID", "123", ""]

        for currency in currencies:
            with self.subTest(currency = currency):
                with self.assertRaises(ValidationError):
                    CreateBooking(**BOOKING, original_currency = currency)

    # 12. testing if it normalizes a lower case original currency
    def test_lowercase_original_currency(self):
        booking = CreateBooking(**BOOKING, original_currency = "gbp")
        self.assertEqual(booking.original_currency, "GBP")

    # 13. testing that a booking in the trip's currency has no conversion fields
    def test_conversion_fields_are_optional(self):
        booking = CreateBooking(**BOOKING)

        self.assertIsNone(booking.original_amount)
        self.assertIsNone(booking.original_currency)
        self.assertIsNone(booking.exchange_rate)

    # 14. testing that the original amount and the rate must be sensible numbers
    def test_original_amount_and_rate_bounds(self):
        with self.assertRaises(ValidationError):
            CreateBooking(**BOOKING, original_amount = -1)
        with self.assertRaises(ValidationError):
            CreateBooking(**BOOKING, exchange_rate = 0)
        with self.assertRaises(ValidationError):
            CreateBooking(**BOOKING, exchange_rate = -1.2)

    # 15. testing that a booking update can carry the conversion fields too
    def test_update_booking_original_currency(self):
        self.assertIsNone(UpdateBooking(booking_id = 1).original_currency)
        self.assertEqual(UpdateBooking(booking_id = 1, original_currency = "usd").original_currency, "USD")
        with self.assertRaises(ValidationError):
            UpdateBooking(booking_id = 1, original_currency = "INVALID")


if __name__ == "__main__":
    unittest.main(verbosity = 2)
