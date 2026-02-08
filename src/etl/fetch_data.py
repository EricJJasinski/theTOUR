"""
DataGolf API fetching functions.
Each function returns a pandas DataFrame or None if the request fails.
"""
import time
import requests
import pandas as pd
from io import StringIO
from typing import Optional, List

from .config import (
    API_KEY, BASE_URL, REQUEST_DELAY_SECONDS, 
    TOUR, SPORTSBOOK, MARKETS, logger
)


def _make_request(endpoint: str, params: dict) -> Optional[pd.DataFrame]:
    """Make a request to DataGolf API and return DataFrame."""
    params["key"] = API_KEY
    params["file_format"] = "csv"
    
    url = f"{BASE_URL}/{endpoint}"
    
    try:
        logger.debug(f"Fetching: {endpoint} with params: {params}")
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()
        
        # Parse CSV response
        df = pd.read_csv(StringIO(response.text))
        logger.info(f"Fetched {len(df)} rows from {endpoint}")
        
        # Rate limiting
        time.sleep(REQUEST_DELAY_SECONDS)
        
        return df
        
    except requests.exceptions.RequestException as e:
        logger.error(f"Request failed for {endpoint}: {e}")
        return None
    except pd.errors.EmptyDataError:
        logger.warning(f"Empty response from {endpoint}")
        return pd.DataFrame()


# =============================================================================
# General Use Endpoints
# =============================================================================

def fetch_player_list() -> Optional[pd.DataFrame]:
    """Fetch master player list with dg_id mapping."""
    return _make_request("get-player-list", {})


def fetch_schedule(season: int, tour: str = TOUR) -> Optional[pd.DataFrame]:
    """Fetch tournament schedule for a season."""
    return _make_request("get-schedule", {
        "tour": tour,
        "season": season
    })


def fetch_all_schedules(seasons: List[int], tour: str = TOUR) -> pd.DataFrame:
    """Fetch schedules for multiple seasons and combine."""
    all_schedules = []
    
    for season in seasons:
        logger.info(f"Fetching schedule for {season}...")
        df = fetch_schedule(season, tour)
        if df is not None and not df.empty:
            df["season"] = season
            all_schedules.append(df)
    
    if all_schedules:
        return pd.concat(all_schedules, ignore_index=True)
    return pd.DataFrame()


# =============================================================================
# Historical Predictions
# =============================================================================

def fetch_pre_tournament_archive(event_id: int, year: int) -> Optional[pd.DataFrame]:
    """Fetch archived pre-tournament predictions for a specific event."""
    df = _make_request("preds/pre-tournament-archive", {
        "event_id": event_id,
        "year": year,
        "odds_format": "percent"
    })
    
    if df is not None and not df.empty:
        df["event_id"] = event_id
        df["year"] = year
    
    return df


def fetch_pre_tournament_live(tour: str = TOUR) -> Optional[pd.DataFrame]:
    """Fetch current pre-tournament predictions (upcoming event context)."""
    return _make_request("preds/pre-tournament", {
        "tour": tour,
        "odds_format": "percent",
    })


# =============================================================================
# Historical Odds
# =============================================================================

def fetch_historical_odds(
    event_id: int, 
    year: int, 
    market: str,
    book: str = SPORTSBOOK,
    tour: str = TOUR
) -> Optional[pd.DataFrame]:
    """Fetch historical sportsbook odds for a specific event and market."""
    df = _make_request("historical-odds/outrights", {
        "tour": tour,
        "event_id": event_id,
        "year": year,
        "market": market,
        "book": book,
        "odds_format": "american"
    })
    
    return df


def fetch_all_odds_for_event(
    event_id: int, 
    year: int,
    markets: List[str] = MARKETS,
    book: str = SPORTSBOOK
) -> pd.DataFrame:
    """Fetch odds for all markets for a single event."""
    all_odds = []
    
    for market in markets:
        df = fetch_historical_odds(event_id, year, market, book)
        if df is not None and not df.empty:
            all_odds.append(df)
    
    if all_odds:
        return pd.concat(all_odds, ignore_index=True)
    return pd.DataFrame()


# =============================================================================
# Historical Results
# =============================================================================

def fetch_historical_rounds(
    event_id: int, 
    year: int, 
    tour: str = TOUR
) -> Optional[pd.DataFrame]:
    """Fetch historical round-level results for an event."""
    df = _make_request("historical-raw-data/rounds", {
        "tour": tour,
        "event_id": event_id,
        "year": year
    })
    
    return df


def fetch_live_leaderboard(
    event_id: int,
    year: int,
    tour: str = TOUR
) -> Optional[pd.DataFrame]:
    """
    Fetch round-level data used to derive leaderboard context for live-board views.

    This currently uses the same DataGolf rounds feed as historical results and
    applies transformation downstream to produce leaderboard fields.
    """
    return fetch_historical_rounds(event_id, year, tour)


def fetch_in_play(tour: str = TOUR) -> Optional[pd.DataFrame]:
    """Fetch live in-play probabilities for active tournament context."""
    return _make_request("preds/in-play", {
        "tour": tour,
        "odds_format": "percent",
    })


def fetch_live_tournament_stats(tour: str = TOUR, stats: str = "summary") -> Optional[pd.DataFrame]:
    """Fetch live tournament stats feed (optional enrichment surface)."""
    return _make_request("preds/live-tournament-stats", {
        "tour": tour,
        "stats": stats,
    })


# =============================================================================
# Historical Rankings
# =============================================================================

def fetch_historical_rankings(date: str) -> Optional[pd.DataFrame]:
    """
    Fetch DG rankings as of a specific date.
    
    Args:
        date: Date string in YYYY-MM-DD format
    """
    df = _make_request("historical-dg-rankings", {
        "date": date
    })
    
    if df is not None and not df.empty:
        df["snapshot_date"] = date
    
    return df


# =============================================================================
# Event Lists (for discovering available data)
# =============================================================================

def fetch_odds_event_list(tour: str = TOUR) -> Optional[pd.DataFrame]:
    """Fetch list of events that have historical odds data."""
    return _make_request("historical-odds/event-list", {"tour": tour})


def fetch_field_updates(tour: str = TOUR) -> Optional[pd.DataFrame]:
    """Fetch active field updates including WD/status context."""
    return _make_request("field-updates", {"tour": tour})


def fetch_betting_tools_outrights(
    market: str,
    tour: str = TOUR,
    odds_format: str = "american",
) -> Optional[pd.DataFrame]:
    """Fetch live outright market feed from DataGolf betting tools."""
    return _make_request("betting-tools/outrights", {
        "tour": tour,
        "market": market,
        "odds_format": odds_format,
    })


def fetch_all_betting_tools_outrights(
    markets: List[str] = MARKETS,
    tour: str = TOUR,
    odds_format: str = "american",
) -> pd.DataFrame:
    """Fetch betting-tools outrights for all configured markets."""
    all_rows = []
    for market in markets:
        df = fetch_betting_tools_outrights(market=market, tour=tour, odds_format=odds_format)
        if df is not None and not df.empty:
            if "market" not in df.columns:
                df = df.copy()
                df["market"] = market
            all_rows.append(df)
    if all_rows:
        return pd.concat(all_rows, ignore_index=True)
    return pd.DataFrame()


def fetch_raw_data_event_list(tour: str = TOUR) -> Optional[pd.DataFrame]:
    """Fetch list of events that have historical raw data."""
    return _make_request("historical-raw-data/event-list", {"tour": tour})


# =============================================================================
# Testing
# =============================================================================

if __name__ == "__main__":
    # Quick test of API connectivity
    print("Testing DataGolf API connection...")
    
    players = fetch_player_list()
    if players is not None:
        print(f"✓ Player list: {len(players)} players")
    
    schedule = fetch_schedule(2024)
    if schedule is not None:
        print(f"✓ 2024 schedule: {len(schedule)} events")
        print(f"  Sample event_ids: {schedule['event_id'].head(3).tolist()}")
