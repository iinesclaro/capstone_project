""" The argument models the model fills in. The shape is here, rules in verify.py: a bound in the schema forces the model's answer to fit, a rule in code refuses it. """

import datetime
from typing import Literal

import pycountry

from pydantic import BaseModel, Field, field_validator

# DEFINING OPTIONS 

ItemType = Literal[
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

class TripID(BaseModel):
    """ Identifies an existing trip. """

    trip_id: str | None = Field(
        default = None,
        description = "ID of the trip, if known."
    )

    destination: str | None = Field(
        default = None,
        description = "Destination of the trip, if its ID is unknown."
    )

    start_date: datetime.date | None = Field(
        default = None,
        description = "Start date of the trip, if needed to distinguish between trips."
    )


class BookingID(BaseModel):
    """ Identifies an existing booking. """

    booking_id: str | None = Field(
        default = None,
        description = "ID of the booking, if known."
    )

    trip_id: str | None = Field(
        default = None,
        description = "ID of the trip associated with the booking, if known."
    )

    name: str | None = Field(
        default = None,
        description = "Name of the airline, hotel, restaurant, activity, etc."
    )

    booking_date: datetime.date | None = Field(
        default = None,
        description = "Date of the booking, if needed to distinguish between bookings."
    )

    booking_type: BookingType | None = Field(
        default = None,
        description = "Type of booking, if known."
    )

class ItemID(BaseModel):
    """ Identifies an existing itinerary item. """

    item_id: str | None = Field(
        default = None,
        description = "ID of the itinerary item, if known."
    )

    trip_id: str | None = Field(
        default = None,
        description = "ID of the trip containing the item, if known."
    )

    title: str | None = Field(
        default = None,
        description = "Name or description of the itinerary item."
    )

    day: datetime.date | None = Field(
        default = None,
        description = "Date of the itinerary item, if needed to distinguish between items."
    )

    item_type: ItemType | None = Field(
        default = None,
        description = "Type of itinerary item, if known."
    )


class CurrencyFields(BaseModel):
    currency: str = Field(
        default = "EUR",
        description = "ISO 4217 currency code (e.g. EUR, USD, GBP)."
    )

    @field_validator("currency") # run this whenever we are validating currency
    @classmethod # this method belongs to the class
    def validate_currency(cls, value):
        value = value.upper() # converting the currency to uppercase to normalize it

        if not pycountry.currencies.get(alpha_3 = value): # alpha_3 -> 3 letter code
            raise ValueError(f"Invalid ISO 4217 currency code: {value}")

        return value

class CostFields(CurrencyFields):
    """ Cost information for an itinerary item. """

    cost_source: CostSource | None = Field(
        default = None,
        description = COST_RULES
    )

    cost: float | None = Field(
        default = None,
        description = "Exact cost provided by the user."
    )

    cost_low: float | None = Field(
        default = None,
        description = "Minimum estimated price."
    )

    cost_high: float | None = Field(
        default = None,
        description = "Maximum estimated price."
    )

    per_person: bool | None = Field(
        default = None,
        description = "Whether the prices are per traveller."
    )

class LocationFields(BaseModel):
    """ Geographical information about a place. """

    location: str | None = Field(
        default = None,
        description = "Address or name of the geographical location."
    )

    latitude: float | None = Field(
        default = None,
        ge = -90,
        le = 90,
        description = "Latitude of the location, between -90 and 90."
    )

    longitude: float | None = Field(
        default = None,
        ge = -180,
        le = 180,
        description = "Longitude of the location, between -180 and 180."
    )

class NoArguments():
    pass

# TRIP SCHEMAS

class CreateTrip(CurrencyFields):
    """ Creates a Trip. """

    destination: str = Field(
        description = "City the user wants to visit.")
    
    start_date : datetime.date = Field(
        description = "Departure date.")
    
    end_date : datetime.date = Field(
        description = "Return date or last day of the trip.")
    
    budget: float | None = Field(
        default = None, 
        description = "Total budget for the trip, if specified.")

    travelers: int = Field(
        default = 1,
        description = "Number of people travelling."
    )

    preferences : str | None = Field(
        default = None,
        description = "Interests and preferences, in a sentence.")

class GetTrip(TripID):
    pass

class UpdateTrip(CurrencyFields, TripID):
    """ Fields to update in an existing trip. """

    destination: str | None = None
    start_date: datetime.date | None = None
    end_date: datetime.date | None = None
    budget: float | None = None
    currency: str | None = None
    travelers: int | None = None
    preferences: str | None = None

class ListTrips(BaseModel):
    destination: str | None = Field(
        default = None,
        description = "Filter trips by destination, if specified."
    )

class DeleteTrip(TripID):
    pass

# ITINERARY SCHEMAS

class ItineraryItem(CostFields, LocationFields):
    """ Itinerary item. """

    title: str | None = None

    item_type: ItemType | None = None

    day: datetime.date | None = None

    start_time: str | None = Field(
        default = None,
        description = "Start time in HH:MM format, 24-hour clock."
    )

    end_time: str | None = Field(
        default = None,
        description = "End time in HH:MM format, 24-hour clock."
    )

    cost_source: CostSource | None = Field(
        default = None,
        description = (
            "Whether the cost was supplied by the user or estimated. "
            "User-provided costs use cost. Estimated costs use cost_low "
            "and cost_high."
        )
    )
    
    booking_id: str | None = Field(
        default = None,
        description = "ID of the associated booking, if applicable."
    )

    notes: str | None = None


class AddItem(ItineraryItem):
    title: str
    item_type: ItemType
    day: datetime.date


class ModifyItem(ItineraryItem, ItemID):
    pass


class RemoveItem(ItemID):
    pass

class GetItinerary(TripID):
    pass


class UpdateItinerary(CurrencyFields, TripID):
    add: list[AddItem] = Field(
        default_factory = list,
        description = "Items to add to the itinerary."
    )

    modify: list[ModifyItem] = Field(
        default_factory = list,
        description = "Existing items to modify."
    )

    remove: list[RemoveItem] = Field(
        default_factory = list,
        description = "Existing items to remove."
    )

# BOOKING SCHEMAS

class CreateBooking(CurrencyFields, TripID, LocationFields):
    """ Creates a Booking. """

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

    confirmation_number: str | None = Field(
        default = None,
        description = "Booking confirmation reference, if available."
    )

class GetBooking(BookingID):
    pass

class UpdateBooking(CurrencyFields, BookingID, LocationFields):
    """ Fields to update in an existing booking. """

    booking_type: BookingType | None = None
    name: str | None = None
    booking_date: datetime.date | None = None
    cost: float | None = None
    currency: str | None = None
    confirmation_number: str | None = None

class ListBookings(BaseModel):
    trip_id: str | None = Field(
        default = None,
        description = "Filter bookings by trip. If omitted, retrieve bookings from all trips."
    )
    booking_type: BookingType | None = None


class DeleteBooking(BookingID):
    pass

# SEARCH SCHEMAS

class SearchDocuments(BaseModel):
    query: str = Field(
        description = "What information to look for in the traveller's documents."
    )

class SearchAttractions(CurrencyFields):
    destination: str
    interests: list[str] = Field(default_factory=list)
    date: datetime.date | None = None
    min_price_per_person: float | None = None
    max_price_per_person: float | None = None


class SearchRestaurants(CurrencyFields):
    destination: str
    date: datetime.date | None = None
    meal: Literal["breakfast", "lunch", "dinner"] | None = None
    cuisine: list[str] = Field(default_factory=list)
    min_price_per_person: float | None = None
    max_price_per_person: float | None = None

# EXTRACTION SCHEMAS

class ExtractBooking(CurrencyFields, LocationFields):
    booking_type: BookingType | None = None
    name: str | None = None
    booking_date: datetime.date | None = None
    cost: float | None = None
    currency: str | None = None
    confirmation_number: str | None = None

# WHAT CLAUDE SHOULD RETURN IN THE SEARCHES

class EstimatedPrice(CurrencyFields):
    min_price: float | None = None
    max_price: float | None = None
    per_person: bool = True

class TravelInfo(BaseModel):
    origin: str
    destination: str
    travel_mode: Literal[
        "walking",
        "public_transport",
        "driving"
    ]
    duration_minutes: int
    distance_km: float | None = None
    source_url: str | None = None
    checked_at: datetime.datetime