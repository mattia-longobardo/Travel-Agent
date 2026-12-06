import json

import pytest

from app.agent.price import parse_price
from app.agent.providers import fli, kiwi, lastminute, octotrip, trivago


def test_european_decimal_comma():
    assert parse_price("266,54 €") == 266.54


def test_european_thousands_dot_and_decimal_comma():
    assert parse_price("1.266,54 €") == 1266.54


def test_plain_dot_decimal():
    assert parse_price("266.54") == 266.54


def test_numeric_passthrough():
    assert parse_price(266.54) == 266.54
    assert parse_price(266) == 266.0


def test_unparseable_and_none():
    assert parse_price(None) is None
    assert parse_price("") is None
    assert parse_price("n/d") is None



@pytest.mark.parametrize("raw, expected", [
    ("1.040€", 1040.0),        # it thousands, no decimals (trivago)
    ("€1,040", 1040.0),        # en thousands
    ("2.345,50 €", 2345.5),    # it thousands + decimals
    ("1,040.50", 1040.5),      # en thousands + decimals
    ("999 €", 999.0),
    ("1.234.567", 1234567.0),  # repeated separator = thousands
    ("1,234,567.89", 1234567.89),
    ("8.5", 8.5),              # one separator, not 3 digits after = decimal
    ("0,500", 0.5),            # leading 0 is never a thousands group
    ("1234.567", 1234.567),    # integer part > 3 digits = decimal
    ("-1.040", -1040.0),
])
def test_localized_formats(raw, expected):
    assert parse_price(raw) == expected


def test_trivago_stay_over_999():
    raw = json.dumps({"accommodations": [{"accommodation_name": "H", "hotel_rating": 4,
                                          "deals": [{"price_per_stay": "1.040€", "currency": "EUR"}]}]})
    assert trivago.normalize_stays(raw, adults=2)[0]["price_per_person"] == 520.0


def test_kiwi_price_over_999():
    raw = json.dumps({"currency": "EUR", "itineraries": [{"price": "€1,040"}]})
    assert kiwi.normalize_flights(raw, adults=2)[0]["price_per_person"] == 520.0


def test_fli_price_over_999():
    raw = json.dumps({"success": True, "flights": [{"price": "1.040", "currency": "EUR", "legs": []}]})
    assert fli.normalize_flights(raw, 2, "MXP", "BCN", None)[0]["price_per_person"] == 520.0


def test_octotrip_price_over_999():
    raw = json.dumps({"results": [{"price": "1,040.50", "price_per_day": "148,64 €", "currency": "EUR",
                                   "booking_url": "https://octotrip.app/x"}]})
    car = octotrip.cheapest_car(raw)
    assert (car["price_total"], car["price_per_day"]) == (1040.5, 148.64)


def test_lastminute_prices_over_999():
    hotels = json.dumps({"currency": "EUR", "hotels": [{"name": "H", "price_total": "2.345,50 €"}]})
    assert lastminute.normalize_hotels(hotels, adults=1)[0]["price_per_person"] == 2345.5
    packages = json.dumps({"currency": "EUR", "products_summary": [{"price_total": "1.040 €"}]})
    assert lastminute.normalize_packages(packages, adults=2)[0]["price_per_person"] == 520.0
