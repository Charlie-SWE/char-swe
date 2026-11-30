import sqlite3
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

DB_PATH = Path("gaffer.db")
ERROR_LOG_PATH = Path("weather_errors.txt")
LOCATION_COL = "location"  # Change to "stadium_location" if your Teams table uses that

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

REQUEST_DELAY_SEC = 0.25  # ~240 req/min max, well under the 600/min limit
MAX_RETRIES = 4

# Maps 2-letter US state & Canadian province codes to (Open-Meteo admin1 name, countryCode)
REGION_MAP = {
    "AL": ("Alabama", "US"), "AK": ("Alaska", "US"), "AZ": ("Arizona", "US"),
    "AR": ("Arkansas", "US"), "CA": ("California", "US"), "CO": ("Colorado", "US"),
    "CT": ("Connecticut", "US"), "DE": ("Delaware", "US"), "DC": ("District of Columbia", "US"),
    "FL": ("Florida", "US"), "GA": ("Georgia", "US"), "HI": ("Hawaii", "US"),
    "ID": ("Idaho", "US"), "IL": ("Illinois", "US"), "IN": ("Indiana", "US"),
    "IA": ("Iowa", "US"), "KS": ("Kansas", "US"), "KY": ("Kentucky", "US"),
    "LA": ("Louisiana", "US"), "ME": ("Maine", "US"), "MD": ("Maryland", "US"),
    "MA": ("Massachusetts", "US"), "MI": ("Michigan", "US"), "MN": ("Minnesota", "US"),
    "MS": ("Mississippi", "US"), "MO": ("Missouri", "US"), "MT": ("Montana", "US"),
    "NE": ("Nebraska", "US"), "NV": ("Nevada", "US"), "NH": ("New Hampshire", "US"),
    "NJ": ("New Jersey", "US"), "NM": ("New Mexico", "US"), "NY": ("New York", "US"),
    "NC": ("North Carolina", "US"), "ND": ("North Dakota", "US"), "OH": ("Ohio", "US"),
    "OK": ("Oklahoma", "US"), "OR": ("Oregon", "US"), "PA": ("Pennsylvania", "US"),
    "RI": ("Rhode Island", "US"), "SC": ("South Carolina", "US"), "SD": ("South Dakota", "US"),
    "TN": ("Tennessee", "US"), "TX": ("Texas", "US"), "UT": ("Utah", "US"),
    "VT": ("Vermont", "US"), "VA": ("Virginia", "US"), "WA": ("Washington", "US"),
    "WV": ("West Virginia", "US"), "WI": ("Wisconsin", "US"), "WY": ("Wyoming", "US"),
    "PR": ("Puerto Rico", "PR"),
    # Canadian provinces
    "AB": ("Alberta", "CA"), "BC": ("British Columbia", "CA"), "MB": ("Manitoba", "CA"),
    "NB": ("New Brunswick", "CA"), "NL": ("Newfoundland and Labrador", "CA"),
    "NS": ("Nova Scotia", "CA"), "ON": ("Ontario", "CA"), "PE": ("Prince Edward Island", "CA"),
    "QC": ("Quebec", "CA"), "SK": ("Saskatchewan", "CA"),
}

session = requests.Session()


def request_with_backoff(url: str, params: dict) -> dict:
    """Sends a GET request with polite throttling and exponential backoff on 429/5xx."""
    for attempt in range(MAX_RETRIES):
        time.sleep(REQUEST_DELAY_SEC)
        try:
            resp = session.get(url, params=params, timeout=15)
            if resp.status_code == 429 or resp.status_code >= 500:
                wait = 2 ** (attempt + 1)
                print(f"  [Rate limit / Server {resp.status_code}] Sleeping {wait}s...")
                time.sleep(wait)
                continue
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            if attempt == MAX_RETRIES - 1:
                raise RuntimeError(f"Request failed after {MAX_RETRIES} attempts: {exc}") from exc
            time.sleep(2 ** (attempt + 1))
    raise RuntimeError(f"Exhausted retries for {url}")


def ensure_weather_columns(cur: sqlite3.Cursor) -> None:
    """Adds temp_max, temp_min, precip_in, and wind_mph to Games if missing."""
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='Games'")
    if not cur.fetchone():
        raise RuntimeError(f"Table 'Games' does not exist in {DB_PATH}.")

    cur.execute("PRAGMA table_info(Games)")
    existing = {row[1] for row in cur.fetchall()}

    for col in ("temp_max", "temp_min", "precip_in", "wind_mph"):
        if col not in existing:
            cur.execute(f"ALTER TABLE Games ADD COLUMN {col} REAL")


def parse_location(loc_str: str) -> tuple[str, str, str]:
    """Parses 'City, ST' into (city, full_region_name, country_code)."""
    parts = [p.strip() for p in loc_str.split(",")]
    if len(parts) < 2:
        raise ValueError(f"Expected 'City, ST' format, got: '{loc_str}'")

    city = parts[0]
    region_raw = parts[-1].upper()

    if region_raw in REGION_MAP:
        full_region, country_code = REGION_MAP[region_raw]
        return city, full_region, country_code

    # Fallback if full state name was already stored (e.g., "Kent, Ohio")
    return city, parts[-1], "US"


def geocode_location(loc_str: str, cache: dict) -> tuple[float, float]:
    """Converts 'City, ST' to (lat, lon) using Open-Meteo Geocoding API with caching."""
    if loc_str in cache:
        return cache[loc_str]

    city, full_region, country_code = parse_location(loc_str)
    data = request_with_backoff(
        GEOCODE_URL,
        params={"name": city, "count": 100, "countryCode": country_code},
    )

    for r in data.get("results", []):
        admin1 = r.get("admin1", "")
        if admin1 and admin1.casefold() == full_region.casefold():
            coords = (r["latitude"], r["longitude"])
            cache[loc_str] = coords
            return coords

    raise ValueError(f"Geocoding found no match for '{loc_str}' ({city}, {full_region})")


def fetch_daily_weather(lat: float, lon: float, start_d: date, end_d: date, url: str) -> dict[str, dict]:
    """Fetches daily weather for a date range and returns { 'yyyy-mm-dd': {...} }."""
    data = request_with_backoff(
        url,
        params={
            "latitude": lat,
            "longitude": lon,
            "start_date": start_d.isoformat(),
            "end_date": end_d.isoformat(),
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max",
            "temperature_unit": "fahrenheit",
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "auto",
        },
    )

    daily = data.get("daily", {})
    dates = daily.get("time", [])
    result = {}
    for i, d_str in enumerate(dates):
        result[d_str] = {
            "temp_max": daily["temperature_2m_max"][i],
            "temp_min": daily["temperature_2m_min"][i],
            "precip_in": daily["precipitation_sum"][i],
            "wind_mph": daily["wind_speed_10m_max"][i],
        }
    return result


def populate_weather():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    ensure_weather_columns(cur)
    conn.commit()

    # Pull all games that don't have weather populated yet
    cur.execute(f"""
        SELECT g.game_id, g.game_date, g.home_team_id, t.team_name, t.{LOCATION_COL}
        FROM Games g
        LEFT JOIN Teams t ON g.home_team_id = t.team_id
        WHERE g.temp_max IS NULL
    """)
    rows = cur.fetchall()

    if not rows:
        print("All games already have weather data.")
        conn.close()
        return

    today = date.today()
    archive_cutoff = today - timedelta(days=5)
    forecast_limit = today + timedelta(days=16)

    errors = []
    # Group games by location so we batch API calls per venue
    by_location = defaultdict(list)

    for game_id, game_date_str, home_team_id, team_name, loc_str in rows:
        if not loc_str or not loc_str.strip():
            errors.append(f"game_id={game_id} (team_id={home_team_id}, {team_name}): Missing location in Teams")
            continue

        try:
            g_date = datetime.strptime(game_date_str.strip(), "%Y-%m-%d").date()
        except (ValueError, AttributeError):
            errors.append(f"game_id={game_id}: Invalid game_date '{game_date_str}'")
            continue

        if g_date > forecast_limit:
            errors.append(f"game_id={game_id} ({game_date_str}): Date is >16 days in the future")
            continue

        by_location[loc_str.strip()].append((game_id, g_date, game_date_str.strip()))

    geocode_cache = {}
    updated_count = 0

    print(f"Processing {len(rows)} games across {len(by_location)} unique locations...")

    for idx, (loc_str, games) in enumerate(by_location.items(), start=1):
        try:
            lat, lon = geocode_location(loc_str, geocode_cache)
        except Exception as exc:
            for game_id, _, _ in games:
                errors.append(f"game_id={game_id} ({loc_str}): {exc}")
            continue

        # Split dates into archive (>5 days ago) vs forecast (last 5 days to +16 days)
        archive_games = [g for g in games if g[1] < archive_cutoff]
        forecast_games = [g for g in games if g[1] >= archive_cutoff]

        weather_by_date = {}

        if archive_games:
            min_d = min(g[1] for g in archive_games)
            max_d = max(g[1] for g in archive_games)
            try:
                weather_by_date.update(fetch_daily_weather(lat, lon, min_d, max_d, ARCHIVE_URL))
            except Exception as exc:
                for game_id, _, d_str in archive_games:
                    errors.append(f"game_id={game_id} ({loc_str}, {d_str}): Archive API error - {exc}")

        if forecast_games:
            min_d = min(g[1] for g in forecast_games)
            max_d = max(g[1] for g in forecast_games)
            try:
                weather_by_date.update(fetch_daily_weather(lat, lon, min_d, max_d, FORECAST_URL))
            except Exception as exc:
                for game_id, _, d_str in forecast_games:
                    errors.append(f"game_id={game_id} ({loc_str}, {d_str}): Forecast API error - {exc}")

        for game_id, _, d_str in games:
            w = weather_by_date.get(d_str)
            if not w or w["temp_max"] is None:
                errors.append(f"game_id={game_id} ({loc_str}, {d_str}): No weather data returned")
                continue

            cur.execute(
                """
                UPDATE Games
                SET temp_max = ?, temp_min = ?, precip_in = ?, wind_mph = ?
                WHERE game_id = ?
                """,
                (w["temp_max"], w["temp_min"], w["precip_in"], w["wind_mph"], game_id),
            )
            updated_count += 1

        # Commit after every location so progress is saved if interrupted
        conn.commit()
        if idx % 25 == 0 or idx == len(by_location):
            print(f"  Completed {idx}/{len(by_location)} locations ({updated_count} games updated)")

    conn.close()

    print(f"\nDone! Updated {updated_count} games. Encountered {len(errors)} issues.")
    if errors:
        ERROR_LOG_PATH.write_text("\n".join(errors) + "\n", encoding="utf-8")
        print(f"Full error list written to {ERROR_LOG_PATH}")
        print("\nFirst 15 issues:")
        for line in errors[:15]:
            print(f"  - {line}")


if __name__ == "__main__":
    populate_weather()