import datetime
from typing import Literal

import pycountry

from pydantic import BaseModel, Field

BookingType = Literal[
    "flight",
    "accommodation",
    "restaurant",
    "activity",
    "transport",
    "other"
]

BookingStatus = Literal[
    "planned",
    "confirmed"
]

class CreateTrip(BaseModel):
    destination: str = Field(
        description = "City the user wants to visit.")
    
    start_date : datetime.date = Field(
        description = "Departure date.")
    
    end_date : datetime.date = Field(
        description = "Return date or last day of the trip.")
    
    budget: float | None = Field(
        default = None, 
        description = "Total budget for the trip. ")
    
    currency: str = Field(
        default = "EUR",
        description = "ISO 4217 currency code for the trip budget (e.g. EUR, USD, GBP)."
    )

    travelers: int = Field(
        default = 1,
        description = "Number of people travelling."
    )

class CreateBooking(BaseModel):
    trip_id: str = Field(
        description = "ID of the trip associated with this booking."
    )

    booking_type: BookingType = Field(
        description = "Type of travel booking."
    )

    name: str = Field(
        description = "Name of the airline, hotel, restaurant, activity, etc."
    )

    booking_date: datetime.date = Field(
        description = "Date of the booking or scheduled activity."
    )

    cost: float | None = Field(
        default = None,
        description = "Total booking cost, if known."
    )

    currency: str = Field(
            default = "EUR",
            description = "ISO 4217 currency code for the cost (e.g. EUR, USD, GBP)."
        )

    status: BookingStatus = Field(
        default = "planned",
        description = "Current booking status."
    )

    confirmation_number: str | None = Field(
        default = None,
        description = "Booking confirmation reference, if available."
    )

class SearchAttractions(BaseModel):
    destination: str = Field(
        description = "City or location where attractions should be found."
    )

    interests: list[str] = Field(
        default_factory = list,
        description = "User interests, such as museums, architecture or nature."
    )

    date: datetime.date | None = Field(
        default = None,
        description = "Date of the planned visit, if known."
    )

    budget: float | None = Field(
        default = None,
        description = "Maximum price per person, if specified"
    )

    currency: str = Field(
                default = "EUR",
                description = "ISO 4217 currency code for the price per person (e.g. EUR, USD, GBP)."
            )

class SearchRestaurants(BaseModel):
    
    destination: str = Field(
            description = "City or location where restaurants should be found."
        )
    
    date: datetime.date | None = Field(
            default = None,
            description = "Date for the meal, if known."
        )
    
    meal: Literal["breakfast", "lunch", "dinner"] | None = None

    cuisine: list[str] = Field(default_factory = list, description = "Type of cuisine of the restaurant.")

    max_price_per_person: float | None = None
    
    currency: str = Field(
                    default = "EUR",
                    description = "ISO 4217 currency code for the price per person (e.g. EUR, USD, GBP)."
                )
    
def check_trip(trip: CreateTrip, today: datetime.date) -> list[str]:
    """Validate the business rules for creating a trip."""

    problems = []

    if trip.end_date < trip.start_date:
        problems.append("end date is before start date")

    if trip.budget is not None and trip.budget <= 0:
        problems.append("budget must be positive")

    if trip.travelers <= 0:
        problems.append("number of travelers must be positive")

    if not pycountry.currencies.get(alpha_3 = trip.currency.upper()):
        problems.append(f"invalid currency code: {trip.currency}")

    if trip.start_date < today:
        problems.append("trip start date is in the past")

    return problems

def check_booking(booking: CreateBooking) -> list[str]:
    """Validate the business rules for creating a booking."""

    problems = []

    if booking.cost is not None and booking.cost < 0:
        problems.append("booking cost cannot be negative")

    if not booking.trip_id.strip():
        problems.append("trip ID cannot be empty")

    if not booking.name.strip():
        problems.append("booking name cannot be empty")

    if not pycountry.currencies.get(alpha_3 = booking.currency.upper()):
            problems.append(f"invalid currency code: {booking.currency}")

    return problems

