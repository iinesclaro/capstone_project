""" The argument models the model fills in. The shape is here, rules in verify.py: a bound in the schema forces the model's answer to fit, a rule in code refuses it. """

import datetime
from typing import Literal

import pycountry

from pydantic import BaseModel, Field, field_validator, model_validator

# DEFINING OPTIONS 

ItemKind = Literal[
    "activity",
    "attraction",
    "restaurant",
    "transport",
    "other"
]

BookingType = Literal[
    "flight",
    "accommodation",
    "restaurant",
    "activity",
    "transport",
    "other"
]

CostSource = Literal[
    "estimated",
    "user"
]

COST_RULES = """ How the price of the item is calculated. If cost_source = 'user', the traveller gave the amount, put it in cost. If cost_source = 'estimated', give your approximation as a RANGE, with cost_low as the minimum value and cost_high as the maximum (never a single number); the code uses the mean cost. per_person says whether the prices are per traveller. A booking, when the item has one, takes priority over both: link it with booking_id """

# DEFINING SHARED SCHEMAS

class TripRef(BaseModel):
    """ Identifies an existing trip. """

    trip_id: int | None = Field(
        default = None,
        description = "ID of the trip (a whole number), if known."
    )

    trip_ref_destination: str | None = Field(
        default = None,
        description = "Destination of the trip, if its ID is unknown."
    )

    trip_ref_start_date: datetime.date | None = Field(
        default = None,
        description = "Start date of the trip, if needed to distinguish between trips."
    )

class BookingID(BaseModel):
    """ Identifies an existing booking. """

    booking_id: int = Field(
        description = "The ID of the booking, as returned by list_bookings")


def iso_4217(value: str | None) -> str | None:
    """ An ISO 4217 currency code in upper case. None passes: a field that may be left out. """
    if value is None:
        return None
    value = value.upper()
    if not pycountry.currencies.get(alpha_3=value):
        raise ValueError(f"Invalid ISO 4217 currency code: {value}")
    return value


class CurrencyFields(BaseModel):
    """ Defines and validates the currency used for trip-related amounts. """
    currency: str = Field(
        default = "EUR",
        description = "ISO 4217 currency code (e.g. EUR, USD, GBP)."
    )

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str | None) -> str | None:
        """ Normalizes and validates a currency code using the ISO 4217 standard. """
        return iso_4217(value)  # only UpdateTrip allows None: nothing to check
    
class LocationFields(BaseModel):
    """ Where a place is. """

    location: str | None = Field(
        default = None,
        description = "Name or full address of the actual place. "
            "For example, the name of an attraction, restaurant or hotel. "
            "Do not use only a general area when a specific place is known."
    )

    lat: float | None = Field(
        default = None,
        ge = -90,
        le = 90,
        description = "Latitude of the actual physical place represented by this itinerary item. "
            "You MUST provide this when reliable coordinates are available. "
            "Use web research to verify coordinates when web search is enabled. "
            "Never guess or use coordinates for a nearby place."
    )

    lon: float | None = Field(
        default = None,
        ge = -180,
        le = 180,
        description = "Longitude of the actual physical place represented by this itinerary item. "
            "You MUST provide this when reliable coordinates are available. "
            "Use web research to verify coordinates when web search is enabled. "
            "Never guess or use coordinates for a nearby place."
    )

    @field_validator("location")
    @classmethod
    def validate_location(cls, value: str | None) -> str | None:
        """ Removex surrounding whitespaces and rejects empty location values."""
        if value is not None:
            value = value.strip()
            if not value:
                raise ValueError("Location cannot be empty.")
        return value

    @model_validator(mode="after")
    def validate_coordinates(self):
        """ Ensures latitude and longitude are either both provided or both omitted. """
        if (self.lat is None) != (self.lon is None):
            raise ValueError(
                "Latitude and longitude must be provided together."
            )
        return self

class NoArguments(BaseModel):
    """ Represents a tool that does not require any input arguments. """
    pass

class ReadDocument(BaseModel):
    """ Defines the optional document name used when reading uploaded documents. """
    name: str | None = Field(
        None, description = "The document's name; leave out to list them all")


# TRIP SCHEMAS

class CreateTrip(CurrencyFields):
    """ Creates a Trip and its itinerary. """

    trip_destination: str = Field(
        description = "City the user wants to visit.")
    
    start_date : datetime.date = Field(
        description = "Departure date.")
    
    end_date : datetime.date = Field(
        description = "Return date or last day of the trip.")
    
    budget: float | None = Field(
        default = None, 
        description = "Total budget for the trip, if specified.")

    travellers: int = Field(
        default = 1,
        description = "Number of people travelling."
    )

    preferences : str | None = Field(
        default = None,
        description = "Interests and preferences, in a sentence.")

class UpdateTrip(CurrencyFields, TripRef):
    """ Fields to update in an existing trip. """

    trip_destination: str | None = None
    start_date: datetime.date | None = None
    end_date: datetime.date | None = None
    budget: float | None = None
    travellers: int | None = None
    currency: str | None = None
    preferences: str | None = None


# ITINERARY SCHEMAS

class Operation(LocationFields):

    """ One change to the active itinerary: add an item, modify one by id, or remove one by id. """

    op: Literal["add", "modify", "remove"]
    id: int | None = Field(None, description = "The item's id: needed to modify or remove")
    title: str | None = Field(None, description = "What it is, in a few words")
    kind: ItemKind | None = None
    day: datetime.date | None = None
    start: str | None = Field(None, description = "Start time, HH:MM, 24 hours")
    end: str | None = Field(None, description = "End time, HH:MM, 24 hours")
    opens: str | None = Field(None, description = "Opening time that day, HH:MM, if known")
    closes: str | None = Field(None, description = "Closing time that day, HH:MM, if known")
    cost_source: CostSource | None = Field(None, description = COST_RULES)
    cost: float | None = Field(None, description = "The traveller's own figure (cost_source 'user')")
    cost_low: float | None = None
    cost_high: float | None = None
    per_person: bool | None = None
    booking_id: int | None = Field(None, description = "The booking this item is, if it has one")
    travel_minutes_from_previous: int | None = Field(
    default = None,
    ge = 0,
    description = (
        "Estimated travel time in minutes from the preceding itinerary "
        "item on the same day. None for the first item of the day."
    )
)
    notes: str | None = None

class UpdateItinerary(TripRef):
    """ Defines the operations used to update a trip's itinerary. """
    operations: list[Operation] = Field(
        description = "The changes, applied together or not at all."
    )

# BOOKING SCHEMAS

CLOCK = r"^([01]\d|2[0-3]):[0-5]\d$"
TIME_RULE = ("HH:MM, only if the traveller or their document states it. Otherwise leave it out: never guess a time.")

class CreateBooking(TripRef, LocationFields):
    """ Records a booking the traveller has made. It does not book anything. The cost is in the trip's currency. """

    type: BookingType = Field(
        description = "Type of travel booking."
    )

    title: str = Field(
        description = "Name of the airline, hotel, restaurant, activity, etc."
    )

    start_date: datetime.date = Field(
        description = "Check-in, departure or reservation date")
    
    end_date: datetime.date | None = Field(
        default = None, 
        description = "Check-out or arrival date, if any")

    start_time: str | None = Field(
        None, pattern = CLOCK, description = "Check-in, departure or reservation time. " + TIME_RULE)

    end_time: str | None = Field(
        None, pattern = CLOCK, description = "Check-out or arrival time. " + TIME_RULE)
    
    cost: float = Field(description = "The price paid, in the trip's currency. Never convert: if the price is in another currency, ask the traveller for the amount in the trip's currency.")

    reference: str | None = Field(None, description = "Confirmation number")

    source_doc: str | None = Field(None, description = "The uploaded document the booking is from")

    notes: str | None = None


class UpdateBooking(BookingID, LocationFields):
    """ Fields to update in an existing booking. """

    title: str | None = None
    start_date: datetime.date | None = None
    end_date: datetime.date | None = None
    start_time: str | None = Field(None, pattern = CLOCK, description = TIME_RULE)
    end_time: str | None = Field(None, pattern = CLOCK, description = TIME_RULE)
    cost: float | None = None
    reference: str | None = None
    source_doc: str | None = None
    notes: str | None = None


class ListBookings(TripRef):
    """ Defines the arguments for listing bookings, optionally filtered by type. """
    type: BookingType | None = Field(
        default = None,
        description = "Filter bookings by type, if specified."
    )