
import unittest
from datetime import date

from pydantic import ValidationError

from capstone_project.schemas import CurrencyFields, CreateBooking

class TestCurrencyValidation(unittest.TestCase):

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

    # 6. testing if the booking schema accepts valid currencies
    def test_booking_valid_currency(self):
        booking = CreateBooking(
            type = "accommodation",
            title = "The Plaza hotel",
            start_date = date.today(),
            cost= 120,
            currency = "USD"
        )

        self.assertEqual(booking.currency, "USD")

    # 7. testing if the booking schema rejects invalid currencies
    def test_booking_invalid_currency(self):
        with self.assertRaises(ValidationError):
            CreateBooking(
                booking_type = "accommodation",
                name = "The Plaza hotel",
                booking_date = date.today(),
                currency = "INVALID"
            )

    # 8. testing if the booking schema uses EUR by default
    def test_booking_default_currency(self):
        booking = CreateBooking(
            type = "accommodation",
            title = "The Plaza hotel",
            start_date = date.today(),
            cost= 120
        )

        self.assertEqual(booking.currency, "EUR")


if __name__ == "__main__":
    unittest.main(verbosity = 2)
