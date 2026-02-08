"""
Build the golf betting SQLite database from DataGolf API.
This is the main ETL orchestrator.

Usage:
    python -m src.etl.build_database
"""
import sqlite3
import pandas as pd
from datetime import datetime
from tqdm import tqdm
from typing import List, Tuple

from .config import DB_PATH, DATA_DIR, SEASONS, TOUR, MARKETS, SPORTSBOOK, logger
from .fetch_data import (
    fetch_player_list,
    fetch_all_schedules,
    fetch_pre_tournament_archive,
    fetch_all_odds_for_event,
    fetch_historical_rounds,
    fetch_historical_rankings,
    fetch_odds_event_list
)


def insert_or_ignore(df: pd.DataFrame, table: str, conn: sqlite3.Connection) -> int:
    """Insert DataFrame rows, ignoring duplicates on UNIQUE constraint violations."""
    if df.empty:
        return 0
    
    cols = df.columns.tolist()
    placeholders = ", ".join(["?" for _ in cols])
    col_names = ", ".join(cols)
    
    sql = f"INSERT OR IGNORE INTO {table} ({col_names}) VALUES ({placeholders})"
    
    cursor = conn.cursor()
    rows_before = cursor.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    
    cursor.executemany(sql, df.values.tolist())
    
    rows_after = cursor.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    
    return rows_after - rows_before


def create_tables(conn: sqlite3.Connection):
    """Create all database tables."""
    cursor = conn.cursor()
    
    # Tournaments table (event_id + season is unique, same event repeats yearly)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tournaments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER,
            event_name TEXT,
            tour TEXT,
            start_date TEXT,
            course TEXT,
            location TEXT,
            country TEXT,
            season INTEGER,
            status TEXT,
            winner_name TEXT,
            winner_dg_id INTEGER,
            UNIQUE(event_id, season)
        )
    """)
    
    # Players table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS players (
            dg_id INTEGER PRIMARY KEY,
            player_name TEXT,
            country TEXT,
            country_code TEXT,
            amateur INTEGER
        )
    """)
    
    # DG Predictions table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS dg_predictions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER,
            year INTEGER,
            dg_id INTEGER,
            player_name TEXT,
            make_cut_prob REAL,
            top_20_prob REAL,
            top_10_prob REAL,
            top_5_prob REAL,
            win_prob REAL,
            FOREIGN KEY (event_id) REFERENCES tournaments(event_id),
            FOREIGN KEY (dg_id) REFERENCES players(dg_id),
            UNIQUE(event_id, year, dg_id)
        )
    """)
    
    # Market Odds table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS market_odds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER,
            year INTEGER,
            dg_id INTEGER,
            player_name TEXT,
            market TEXT,
            book TEXT,
            open_odds REAL,
            open_time TEXT,
            close_odds REAL,
            close_time TEXT,
            outcome TEXT,
            bet_outcome INTEGER,
            FOREIGN KEY (event_id) REFERENCES tournaments(event_id),
            FOREIGN KEY (dg_id) REFERENCES players(dg_id),
            UNIQUE(event_id, year, dg_id, market, book)
        )
    """)
    
    # Results table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER,
            year INTEGER,
            dg_id INTEGER,
            player_name TEXT,
            finish_position TEXT,
            finish_numeric INTEGER,
            total_strokes INTEGER,
            rounds_played INTEGER,
            sg_total REAL,
            sg_ott REAL,
            sg_app REAL,
            sg_arg REAL,
            sg_putt REAL,
            FOREIGN KEY (event_id) REFERENCES tournaments(event_id),
            FOREIGN KEY (dg_id) REFERENCES players(dg_id),
            UNIQUE(event_id, year, dg_id)
        )
    """)
    
    # Rankings table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS rankings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            snapshot_date TEXT,
            dg_id INTEGER,
            player_name TEXT,
            dg_rank INTEGER,
            skill_estimate REAL,
            FOREIGN KEY (dg_id) REFERENCES players(dg_id),
            UNIQUE(snapshot_date, dg_id)
        )
    """)
    
    # Create indexes for common queries
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_predictions_event ON dg_predictions(event_id, year)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_odds_event ON market_odds(event_id, year)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_results_event ON results(event_id, year)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_rankings_date ON rankings(snapshot_date)")
    
    conn.commit()
    logger.info("Created all tables and indexes")


def load_players(conn: sqlite3.Connection):
    """Load player master data."""
    logger.info("Loading player list...")
    df = fetch_player_list()
    
    if df is None or df.empty:
        logger.error("Failed to fetch player list")
        return
    
    # Rename columns to match schema
    df = df.rename(columns={
        "player_name": "player_name",
        "dg_id": "dg_id",
        "country": "country",
        "country_code": "country_code",
        "amateur": "amateur"
    })
    
    df.to_sql("players", conn, if_exists="replace", index=False)
    logger.info(f"Loaded {len(df)} players")


def load_tournaments(conn: sqlite3.Connection):
    """Load tournament data from odds event list enriched with schedule metadata."""
    logger.info("Loading tournaments from historical odds event list...")
    
    # Use historical odds event list as primary source (has 2019-present)
    df = fetch_odds_event_list(TOUR)
    
    if df is None or df.empty:
        logger.error("Failed to fetch historical odds event list")
        return None
    
    # Filter to our target years
    df = df[df["calendar_year"].isin(SEASONS)].copy()
    
    # Rename columns to match schema
    df = df.rename(columns={
        "calendar_year": "season"
    })

    # Try to enrich with schedule metadata (start_date/status/course/etc).
    logger.info("Enriching tournaments with schedule metadata...")
    schedule = fetch_all_schedules(SEASONS, TOUR)
    schedule_enriched = pd.DataFrame()
    if schedule is not None and not schedule.empty:
        schedule = schedule.copy()

        # Normalize season column
        if "season" not in schedule.columns:
            if "calendar_year" in schedule.columns:
                schedule["season"] = schedule["calendar_year"]
            elif "year" in schedule.columns:
                schedule["season"] = schedule["year"]

        # Normalize optional metadata columns
        def first_existing(cols, fallback=None):
            for c in cols:
                if c in schedule.columns:
                    return c
            return fallback

        status_col = first_existing(["status", "event_status", "tournament_status"])
        completed_col = first_existing(["event_completed", "completed"])
        start_col = first_existing(["start_date", "event_start_date", "date"])
        course_col = first_existing(["course", "course_name"])
        location_col = first_existing(["location", "city"])
        country_col = first_existing(["country", "country_code"])
        winner_name_col = first_existing(["winner_name", "winner"])
        winner_id_col = first_existing(["winner_dg_id", "winner_id", "winner_dg"])
        event_name_col = first_existing(["event_name", "tournament_name"], "event_name")

        if "event_id" in schedule.columns and "season" in schedule.columns:
            schedule_enriched = pd.DataFrame({
                "event_id": schedule["event_id"],
                "season": schedule["season"],
                "event_name_sched": schedule[event_name_col] if event_name_col in schedule.columns else None,
                "start_date": schedule[start_col] if start_col else None,
                "course": schedule[course_col] if course_col else None,
                "location": schedule[location_col] if location_col else None,
                "country": schedule[country_col] if country_col else None,
                "winner_name": schedule[winner_name_col] if winner_name_col else None,
                "winner_dg_id": schedule[winner_id_col] if winner_id_col else None,
            })

            if status_col:
                schedule_enriched["status"] = schedule[status_col].astype(str).str.lower()
            elif completed_col:
                schedule_enriched["status"] = schedule[completed_col].apply(
                    lambda v: "completed" if bool(v) else "scheduled"
                )
            else:
                schedule_enriched["status"] = None

            schedule_enriched = schedule_enriched.drop_duplicates(subset=["event_id", "season"])

    # Merge odds-based events with schedule metadata when available.
    if not schedule_enriched.empty:
        df = df.merge(
            schedule_enriched,
            on=["event_id", "season"],
            how="left"
        )
    else:
        for col in ["event_name_sched", "start_date", "course", "location", "country", "status", "winner_name", "winner_dg_id"]:
            if col not in df.columns:
                df[col] = None

    # Fill in required columns
    df["tour"] = TOUR
    if "event_name_sched" in df.columns:
        df["event_name"] = df["event_name_sched"].fillna(df["event_name"])
    df["start_date"] = df["start_date"] if "start_date" in df.columns else None
    df["course"] = df["course"] if "course" in df.columns else None
    df["location"] = df["location"] if "location" in df.columns else None
    df["country"] = df["country"] if "country" in df.columns else None
    df["status"] = df["status"].fillna("completed")
    df["winner_name"] = df["winner_name"] if "winner_name" in df.columns else None
    df["winner_dg_id"] = df["winner_dg_id"] if "winner_dg_id" in df.columns else None
    
    # Select columns
    tournaments = df[[
        "event_id", "event_name", "tour", "start_date", "course",
        "location", "country", "season", "status", "winner_name", "winner_dg_id"
    ]].copy()
    
    # Remove duplicates (keep first occurrence)
    tournaments = tournaments.drop_duplicates(subset=["event_id", "season"])
    
    tournaments.to_sql("tournaments", conn, if_exists="replace", index=False)
    logger.info(f"Loaded {len(tournaments)} tournaments")
    
    return tournaments


def get_events_to_process(conn: sqlite3.Connection) -> List[Tuple[int, int, str]]:
    """Get list of (event_id, year, start_date) for all events."""
    cursor = conn.cursor()
    cursor.execute("""
        SELECT DISTINCT event_id, season, start_date 
        FROM tournaments 
        ORDER BY season, event_id
    """)
    return cursor.fetchall()


def load_predictions_for_event(conn: sqlite3.Connection, event_id: int, year: int):
    """Load DG predictions for a single event."""
    df = fetch_pre_tournament_archive(event_id, year)
    
    if df is None or df.empty:
        logger.debug(f"No predictions for event {event_id} ({year})")
        return 0
    
    # Map columns
    records = df.rename(columns={
        "dg_id": "dg_id",
        "player_name": "player_name",
        "make_cut": "make_cut_prob",
        "top_20": "top_20_prob",
        "top_10": "top_10_prob",
        "top_5": "top_5_prob",
        "win": "win_prob"
    })
    
    # Select relevant columns (they may vary)
    cols = ["event_id", "year", "dg_id", "player_name"]
    for prob_col in ["make_cut_prob", "top_20_prob", "top_10_prob", "top_5_prob", "win_prob"]:
        if prob_col in records.columns:
            cols.append(prob_col)
    
    records = records[cols].copy()

    # Force identifiers from the requested event context.
    # Some API responses include stale/misaligned year values.
    records["event_id"] = event_id
    records["year"] = year
    
    # Insert with conflict handling (ignore duplicates)
    inserted = insert_or_ignore(records, "dg_predictions", conn)
    
    return inserted


def load_odds_for_event(conn: sqlite3.Connection, event_id: int, year: int):
    """Load historical odds for a single event (all markets)."""
    df = fetch_all_odds_for_event(event_id, year, MARKETS, SPORTSBOOK)
    
    if df.empty:
        logger.debug(f"No odds for event {event_id} ({year})")
        return 0
    
    # Map columns
    records = df.rename(columns={
        "dg_id": "dg_id",
        "player_name": "player_name",
        "market": "market",
        "book": "book",
        "open_odds": "open_odds",
        "open_time": "open_time",
        "close_odds": "close_odds",
        "close_time": "close_time",
        "outcome": "outcome",
        "bet_outcome_numeric": "bet_outcome"
    })
    
    # Force identifiers from the requested event context.
    # Some API responses include stale/misaligned year values.
    records["event_id"] = event_id
    records["year"] = year
    
    cols = ["event_id", "year", "dg_id", "player_name", "market", "book",
            "open_odds", "open_time", "close_odds", "close_time", "outcome", "bet_outcome"]
    
    # Only include columns that exist
    cols = [c for c in cols if c in records.columns]
    records = records[cols].copy()
    
    inserted = insert_or_ignore(records, "market_odds", conn)
    
    return inserted


def load_results_for_event(conn: sqlite3.Connection, event_id: int, year: int):
    """Load tournament results for a single event."""
    df = fetch_historical_rounds(event_id, year, TOUR)
    
    if df is None or df.empty:
        logger.debug(f"No results for event {event_id} ({year})")
        return 0
    
    # Aggregate round-level data to player-level
    # Group by player, get final finish position and aggregate SG
    player_results = df.groupby("dg_id").agg({
        "player_name": "first",
        "fin_text": "first",  # Final finish position
        "round_score": "sum",
        "round_num": "count",  # Number of rounds
        "sg_total": "mean",
        "sg_ott": "mean",
        "sg_app": "mean",
        "sg_arg": "mean",
        "sg_putt": "mean"
    }).reset_index()
    
    # Parse numeric finish from fin_text (e.g., "T5" -> 5, "1" -> 1)
    def parse_finish(fin_text):
        if pd.isna(fin_text):
            return None
        try:
            # Remove leading T for ties
            clean = str(fin_text).lstrip("T")
            return int(clean)
        except:
            return None
    
    player_results["finish_numeric"] = player_results["fin_text"].apply(parse_finish)
    
    # Rename and select columns
    records = player_results.rename(columns={
        "fin_text": "finish_position",
        "round_score": "total_strokes",
        "round_num": "rounds_played"
    })
    
    records["event_id"] = event_id
    records["year"] = year
    
    cols = ["event_id", "year", "dg_id", "player_name", "finish_position", 
            "finish_numeric", "total_strokes", "rounds_played",
            "sg_total", "sg_ott", "sg_app", "sg_arg", "sg_putt"]
    
    cols = [c for c in cols if c in records.columns]
    records = records[cols].copy()
    
    inserted = insert_or_ignore(records, "results", conn)
    
    return inserted


def load_rankings_for_date(conn: sqlite3.Connection, date: str):
    """Load DG rankings snapshot for a specific date."""
    df = fetch_historical_rankings(date)
    
    if df is None or df.empty:
        logger.debug(f"No rankings for date {date}")
        return 0
    
    # Rename columns
    records = df.rename(columns={
        "datagolf_rank": "dg_rank",
        "dg_skill_estimate": "skill_estimate"
    })
    
    if "snapshot_date" not in records.columns:
        records["snapshot_date"] = date
    
    cols = ["snapshot_date", "dg_id", "player_name", "dg_rank", "skill_estimate"]
    cols = [c for c in cols if c in records.columns]
    records = records[cols].copy()
    
    inserted = insert_or_ignore(records, "rankings", conn)
    
    return inserted


def build_database():
    """Main ETL function to build the complete database."""
    logger.info("=" * 60)
    logger.info("Starting Golf Betting Database Build")
    logger.info("=" * 60)
    
    # Ensure data directory exists
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    
    # Connect to database
    conn = sqlite3.connect(DB_PATH)
    
    try:
        # Step 1: Create tables
        logger.info("\n[1/6] Creating tables...")
        create_tables(conn)
        
        # Step 2: Load players
        logger.info("\n[2/6] Loading players...")
        load_players(conn)
        
        # Step 3: Load tournaments
        logger.info("\n[3/6] Loading tournaments...")
        tournaments = load_tournaments(conn)
        
        # Get completed events to process
        events = get_events_to_process(conn)
        logger.info(f"Found {len(events)} completed events to process")
        
        # Step 4: Load predictions for each event
        logger.info("\n[4/6] Loading DG predictions...")
        pred_count = 0
        for event_id, year, start_date in tqdm(events, desc="Predictions"):
            try:
                pred_count += load_predictions_for_event(conn, event_id, year)
            except Exception as e:
                logger.warning(f"Error loading predictions for event {event_id}: {e}")
        conn.commit()
        logger.info(f"Loaded {pred_count} prediction records")
        
        # Step 5: Load odds for each event
        logger.info("\n[5/6] Loading historical odds...")
        odds_count = 0
        for event_id, year, start_date in tqdm(events, desc="Odds"):
            try:
                odds_count += load_odds_for_event(conn, event_id, year)
            except Exception as e:
                logger.warning(f"Error loading odds for event {event_id}: {e}")
        conn.commit()
        logger.info(f"Loaded {odds_count} odds records")
        
        # Step 6: Load results for each event
        logger.info("\n[6/6] Loading results...")
        results_count = 0
        for event_id, year, start_date in tqdm(events, desc="Results"):
            try:
                results_count += load_results_for_event(conn, event_id, year)
            except Exception as e:
                logger.warning(f"Error loading results for event {event_id}: {e}")
        conn.commit()
        logger.info(f"Loaded {results_count} result records")
        
        # Skip rankings for now - API returns 404 for historical dates
        # TODO: Re-enable when we find correct endpoint/parameters
        logger.info("\n[Skipped] Rankings snapshots - API not available for historical dates")
        rankings_count = 0
        
        # Summary
        logger.info("\n" + "=" * 60)
        logger.info("DATABASE BUILD COMPLETE")
        logger.info("=" * 60)
        
        cursor = conn.cursor()
        for table in ["players", "tournaments", "dg_predictions", "market_odds", "results", "rankings"]:
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            count = cursor.fetchone()[0]
            logger.info(f"  {table}: {count:,} rows")
        
        logger.info(f"\nDatabase saved to: {DB_PATH}")
        
    finally:
        conn.close()


if __name__ == "__main__":
    build_database()
