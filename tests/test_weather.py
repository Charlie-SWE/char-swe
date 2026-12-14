from datetime import date, timedelta
from unittest.mock import Mock

import pytest

import src.services.weather as weather

# Fake geo data
PLACE_DATA = {
    "results": [
        {"admin1": "Georgia", "latitude": 33.9, "longitude": -83.4},
        {"admin1": "Ohio", "latitude": 39.3, "longitude": -82.1},
    ]
}

WEATHER_DATA = {
    "latitude": 39.3,
    "longitude": -82.1,
    "timezone": "America/New_York",
    "elevation": 200,
    "daily": {
        "time": ["2026-10-18"],
        "weather_code": [3],
        "temperature_2m_max": [61.7],
        "temperature_2m_min": [31.5],
        "precipitation_sum": [0.0],
        "wind_speed_10m_max": [10.1],
    },
}


# Builds a fake get request for testing
def fake_get(url, params, timeout):
    # Returns the right type of data
    data = WEATHER_DATA
    if url == weather.GEOCODE_URL:
        data = PLACE_DATA

    # Builds the mock
    response = Mock()
    response.json.return_value = data
    return response


def test_picks_right_state():
    # Create fake get
    original = weather.requests.get
    weather.requests.get = fake_get

    # Gets coordinates
    coords = weather.city_to_coordinates("Athens", "Ohio")
    weather.requests.get = original

    # Makes sure the coorinates are right
    assert coords["latitude"] == 39.3


def test_get_weather():
    # Make sthe fake get
    original = weather.requests.get
    weather.requests.get = fake_get

    # Makes the request
    result = weather.get_weather("Athens", "Ohio", date(2026, 10, 18))
    weather.requests.get = original

    # Checks if the result was right
    assert result["weather"][0]["max_temp"] == 61.7


# Makes sure start date cant be after end date
def test_end_before_start_raises():
    with pytest.raises(ValueError):
        weather.get_weather("Kent", "Ohio", date(2026, 10, 19), date(2026, 10, 18))


# Make sure we pick the right url
def test_pick_url():
    today = date.today()
    old = today - timedelta(days=365)
    far = today + timedelta(days=30)

    # Todays weather uses forecase
    assert weather.pick_url(today, today) == weather.FORECAST_URL

    # Old weather uses archive
    assert weather.pick_url(old, old) == weather.ARCHIVE_URL

    # Raises forecast doesn't go very far into the future
    with pytest.raises(ValueError):
        weather.pick_url(far, far)
