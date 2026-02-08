"""
Build the golf betting SQLite database from DataGolf API.
This is the main ETL orchestrator.

Usage:
    python -m src.etl.build_database
"""
import sqlite3
import pandas as pd
from datetime import datetime, timezone
from tqdm import tqdm
from typing import List, Optional, Tuple

from .config import DB_PATH, DATA_DIR, SEASONS, TOUR, MARKETS, SPORTSBOOK, logger
from .fetch_data import (
    fetch_player_list,
    fetch_all_schedules,
    fetch_pre_tournament_archive,
    fetch_pre_tournament_live,
    fetch_in_play,
    fetch_all_odds_for_event,
    fetch_all_betting_tools_outrights,
    fetch_field_updates,
    fetch_live_leaderboard,
    fetch_historical_rounds,
    fetch_historical_rankings,
    fetch_odds_event_list
)

ACTIVE_STATUSES = {"active", "in_progress", "live", "ongoing"}
COMPLETED_STATUSES = {"completed", "final", "finished"}
PROB_COLS = ["make_cut_prob", "top_20_prob", "top_10_prob", "top_5_prob", "win_prob"]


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


def upsert_dg_predictions(conn: sqlite3.Connection, records: pd.DataFrame) -> int:
    """Upsert prediction rows keyed on (event_id, year, dg_id)."""
    if records.empty:
        return 0

    cols = ["event_id", "year", "dg_id", "player_name", *PROB_COLS]
    for col in cols:
        if col not in records.columns:
            records[col] = None
    records = records[cols].copy()

    rows_before = conn.execute("SELECT COUNT(*) FROM dg_predictions").fetchone()[0]
    conn.executemany(
        """
        INSERT INTO dg_predictions (
            event_id, year, dg_id, player_name,
            make_cut_prob, top_20_prob, top_10_prob, top_5_prob, win_prob
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(event_id, year, dg_id) DO UPDATE SET
            player_name = excluded.player_name,
            make_cut_prob = COALESCE(excluded.make_cut_prob, dg_predictions.make_cut_prob),
            top_20_prob = COALESCE(excluded.top_20_prob, dg_predictions.top_20_prob),
            top_10_prob = COALESCE(excluded.top_10_prob, dg_predictions.top_10_prob),
            top_5_prob = COALESCE(excluded.top_5_prob, dg_predictions.top_5_prob),
            win_prob = COALESCE(excluded.win_prob, dg_predictions.win_prob)
        """,
        records.values.tolist(),
    )
    rows_after = conn.execute("SELECT COUNT(*) FROM dg_predictions").fetchone()[0]
    return rows_after - rows_before


def upsert_market_odds(conn: sqlite3.Connection, records: pd.DataFrame) -> int:
    """Upsert market odds rows keyed on (event_id, year, dg_id, market, book)."""
    if records.empty:
        return 0

    cols = [
        "event_id",
        "year",
        "dg_id",
        "player_name",
        "market",
        "book",
        "open_odds",
        "open_time",
        "close_odds",
        "close_time",
        "outcome",
        "bet_outcome",
    ]
    for col in cols:
        if col not in records.columns:
            records[col] = None
    records = records[cols].copy()

    rows_before = conn.execute("SELECT COUNT(*) FROM market_odds").fetchone()[0]
    conn.executemany(
        """
        INSERT INTO market_odds (
            event_id, year, dg_id, player_name, market, book,
            open_odds, open_time, close_odds, close_time, outcome, bet_outcome
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(event_id, year, dg_id, market, book) DO UPDATE SET
            player_name = excluded.player_name,
            open_odds = COALESCE(excluded.open_odds, market_odds.open_odds),
            open_time = COALESCE(excluded.open_time, market_odds.open_time),
            close_odds = COALESCE(excluded.close_odds, market_odds.close_odds),
            close_time = COALESCE(excluded.close_time, market_odds.close_time),
            outcome = COALESCE(excluded.outcome, market_odds.outcome),
            bet_outcome = COALESCE(excluded.bet_outcome, market_odds.bet_outcome)
        """,
        records.values.tolist(),
    )
    rows_after = conn.execute("SELECT COUNT(*) FROM market_odds").fetchone()[0]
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

    # Live leaderboard context table (event/player keyed snapshot)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS live_leaderboard (
            event_id INTEGER NOT NULL,
            year INTEGER NOT NULL,
            dg_id INTEGER NOT NULL,
            player_name TEXT,
            leaderboard_position TEXT,
            leaderboard_score_to_par TEXT,
            leaderboard_round_status TEXT,
            rounds_played INTEGER,
            source_ts TEXT NOT NULL,
            PRIMARY KEY (event_id, year, dg_id)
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
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_odds_event_market_player ON market_odds(event_id, year, market, dg_id, book)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_results_event ON results(event_id, year)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_live_leaderboard_event ON live_leaderboard(event_id, year)")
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
    """
    Load tournaments using both historical-odds events and live schedule events.

    Historical odds coverage can lag for active/upcoming events; schedule-only
    events are included so refresh jobs can ingest live feeds for current weeks.
    """
    logger.info("Loading tournaments from odds event list + live schedule...")

    def first_existing(frame: pd.DataFrame, cols, fallback=None):
        for c in cols:
            if c in frame.columns:
                return c
        return fallback

    # Historical odds event list (strong backfill coverage)
    odds_df = fetch_odds_event_list(TOUR)
    if odds_df is None:
        odds_df = pd.DataFrame()
    if not odds_df.empty:
        odds_df = odds_df.copy()
        if "calendar_year" in odds_df.columns:
            odds_df = odds_df.rename(columns={"calendar_year": "season"})
        odds_df = odds_df[odds_df["season"].isin(SEASONS)].copy()
        odds_df = odds_df[["event_id", "season", "event_name"]].drop_duplicates()
        odds_df["tour"] = TOUR

    # Live schedule (current/upcoming coverage)
    schedule = fetch_all_schedules(SEASONS, TOUR)
    schedule_df = pd.DataFrame()
    if schedule is not None and not schedule.empty:
        schedule = schedule.copy()
        if "season" not in schedule.columns:
            if "calendar_year" in schedule.columns:
                schedule["season"] = schedule["calendar_year"]
            elif "year" in schedule.columns:
                schedule["season"] = schedule["year"]

        schedule = schedule[schedule["season"].isin(SEASONS)].copy()

        status_col = first_existing(schedule, ["status", "event_status", "tournament_status"])
        completed_col = first_existing(schedule, ["event_completed", "completed"])
        start_col = first_existing(schedule, ["start_date", "event_start_date", "date"])
        course_col = first_existing(schedule, ["course", "course_name"])
        location_col = first_existing(schedule, ["location", "city"])
        country_col = first_existing(schedule, ["country", "country_code"])
        winner_name_col = first_existing(schedule, ["winner_name", "winner"])
        winner_id_col = first_existing(schedule, ["winner_dg_id", "winner_id", "winner_dg"])
        event_name_col = first_existing(schedule, ["event_name", "tournament_name"], "event_name")
        tour_col = first_existing(schedule, ["tour"])

        schedule_df = pd.DataFrame({
            "event_id": schedule["event_id"],
            "season": schedule["season"],
            "event_name": schedule[event_name_col] if event_name_col in schedule.columns else None,
            "tour": schedule[tour_col] if tour_col else TOUR,
            "start_date": schedule[start_col] if start_col else None,
            "course": schedule[course_col] if course_col else None,
            "location": schedule[location_col] if location_col else None,
            "country": schedule[country_col] if country_col else None,
            "winner_name": schedule[winner_name_col] if winner_name_col else None,
            "winner_dg_id": schedule[winner_id_col] if winner_id_col else None,
        })

        if status_col:
            schedule_df["status"] = schedule[status_col].astype(str).str.lower().str.strip()
        elif completed_col:
            schedule_df["status"] = schedule[completed_col].apply(
                lambda v: "completed" if bool(v) else "scheduled"
            )
        else:
            schedule_df["status"] = None

        schedule_df = schedule_df.drop_duplicates(subset=["event_id", "season"])

    if odds_df.empty and schedule_df.empty:
        logger.error("Failed to load tournaments from both odds event list and schedule")
        return None

    if odds_df.empty:
        merged = schedule_df.copy()
    elif schedule_df.empty:
        merged = odds_df.copy()
        merged["start_date"] = None
        merged["course"] = None
        merged["location"] = None
        merged["country"] = None
        merged["status"] = None
        merged["winner_name"] = None
        merged["winner_dg_id"] = None
    else:
        merged = odds_df.merge(
            schedule_df,
            on=["event_id", "season"],
            how="outer",
            suffixes=("_odds", "_sched"),
        )
        merged["event_name"] = merged["event_name_sched"].fillna(merged["event_name_odds"])
        merged["tour"] = merged["tour_sched"].fillna(merged["tour_odds"]).fillna(TOUR)

    current_year = datetime.now().year
    if "status" not in merged.columns:
        merged["status"] = None
    merged["status"] = merged["status"].astype("string")
    missing_status = merged["status"].isna() | (merged["status"].str.strip() == "")
    merged.loc[missing_status & (merged["season"] >= current_year), "status"] = "scheduled"
    merged.loc[missing_status & (merged["season"] < current_year), "status"] = "completed"
    merged["status"] = merged["status"].fillna("scheduled").astype(str).str.lower().str.strip()

    for col in ["start_date", "course", "location", "country", "winner_name", "winner_dg_id"]:
        if col not in merged.columns:
            merged[col] = None

    tournaments = merged[[
        "event_id",
        "event_name",
        "tour",
        "start_date",
        "course",
        "location",
        "country",
        "season",
        "status",
        "winner_name",
        "winner_dg_id",
    ]].copy()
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


def get_priority_live_events(conn: sqlite3.Connection, target_years: set[int]) -> list[dict]:
    """
    Return active events and one nearest upcoming event for live feed ingestion.
    """
    query = """
        SELECT event_id, season, event_name, start_date, status
        FROM tournaments
        WHERE season IN ({years})
        ORDER BY season, event_id
    """.format(years=",".join([str(int(y)) for y in sorted(target_years)]))

    events = pd.read_sql_query(query, conn)
    if events.empty:
        return []

    events["status_norm"] = events["status"].astype(str).str.lower().str.strip()
    events["start_date_ts"] = pd.to_datetime(events["start_date"], errors="coerce", utc=True)
    today = pd.Timestamp.now(tz="UTC").normalize()

    selected: list[dict] = []
    active = events[events["status_norm"].isin(ACTIVE_STATUSES)].copy()
    if active.empty:
        # Some schedule snapshots lag status updates and still label the
        # current tournament as "upcoming". Use a short date window fallback.
        recent_start = today - pd.Timedelta(days=6)
        likely_active = events[
            (~events["status_norm"].isin(COMPLETED_STATUSES))
            & events["start_date_ts"].notna()
            & (events["start_date_ts"] <= today + pd.Timedelta(days=1))
            & (events["start_date_ts"] >= recent_start)
        ].copy()
        if not likely_active.empty:
            active = likely_active.sort_values(["start_date_ts", "season", "event_id"], ascending=[False, True, True])

    if not active.empty:
        active = active.sort_values(["start_date_ts", "season", "event_id"], na_position="last")
        for _, row in active.iterrows():
            selected.append({
                "event_id": int(row["event_id"]),
                "year": int(row["season"]),
                "event_name": str(row.get("event_name") or ""),
                "status": str(row.get("status_norm") or ""),
                "mode": "active",
            })

    upcoming = events[
        (~events["status_norm"].isin(COMPLETED_STATUSES))
        & events["start_date_ts"].notna()
        & (events["start_date_ts"] >= today)
    ].sort_values(["start_date_ts", "season", "event_id"])
    if not upcoming.empty and not selected:
        next_row = upcoming.iloc[0]
        key = (int(next_row["event_id"]), int(next_row["season"]))
        selected.append({
            "event_id": key[0],
            "year": key[1],
            "event_name": str(next_row.get("event_name") or ""),
            "status": str(next_row.get("status_norm") or ""),
            "mode": "upcoming",
        })

    return selected


def _as_float(value):
    try:
        n = float(value)
        if pd.isna(n):
            return None
        return n
    except Exception:
        return None


def _american_to_prob(odds):
    n = _as_float(odds)
    if n is None or n == 0:
        return None
    if n > 0:
        return 100.0 / (n + 100.0)
    return abs(n) / (abs(n) + 100.0)


def _prob_to_american(prob):
    p = _as_float(prob)
    if p is None or p <= 0 or p >= 1:
        return None
    if p >= 0.5:
        return -round((100.0 * p) / (1.0 - p))
    return round((100.0 * (1.0 - p)) / p)


def load_live_predictions_for_event(
    conn: sqlite3.Connection,
    event_id: int,
    year: int,
    mode: str,
    expected_event_name: str = "",
) -> int:
    """
    Ingest live prediction feed for active/upcoming events into dg_predictions.
    """
    if mode == "active":
        df = fetch_in_play(TOUR)
    else:
        df = fetch_pre_tournament_live(TOUR)

    if df is None or df.empty:
        logger.info(f"No live prediction feed for event {event_id} ({year}) [{mode}]")
        return 0

    if "event_name" in df.columns and expected_event_name:
        names = {str(v).strip().lower() for v in df["event_name"].dropna().unique()}
        if names and expected_event_name.strip().lower() not in names:
            logger.info(
                f"Skipping live predictions for event {event_id} ({year}) - feed appears to target {sorted(names)[:2]}"
            )
            return 0

    records = df.rename(columns={
        "make_cut": "make_cut_prob",
        "top_20": "top_20_prob",
        "top_10": "top_10_prob",
        "top_5": "top_5_prob",
        "win": "win_prob",
    }).copy()
    if "dg_id" not in records.columns:
        logger.warning(f"Live prediction feed missing dg_id for event {event_id} ({year})")
        return 0

    if "player_name" not in records.columns:
        records["player_name"] = None

    records["event_id"] = int(event_id)
    records["year"] = int(year)
    cols = ["event_id", "year", "dg_id", "player_name", *[c for c in PROB_COLS if c in records.columns]]
    records = records[cols].copy()
    inserted = upsert_dg_predictions(conn, records)
    logger.info(f"Live predictions upserted for event {event_id} ({year}) [{mode}]: {len(records):,} rows")
    return inserted


def _extract_live_odds_value(row: pd.Series) -> Optional[float]:
    explicit = ["odds", "american_odds", "best_odds", "line", "price", "market_odds"]
    for c in explicit:
        if c in row.index:
            n = _as_float(row[c])
            if n is not None:
                return n

    # Prefer sportsbook-specific columns for canonical DraftKings, then fallback.
    dk_cols = [c for c in row.index if "draftkings" in c.lower() and "odds" in c.lower()]
    for c in dk_cols:
        n = _as_float(row[c])
        if n is not None:
            return n

    generic = [c for c in row.index if "odds" in c.lower()]
    for c in generic:
        n = _as_float(row[c])
        if n is not None:
            return n
    return None


def load_live_odds_for_event(
    conn: sqlite3.Connection,
    event_id: int,
    year: int,
    mode: str,
    expected_event_name: str = "",
) -> int:
    """
    Ingest live betting-tools odds into market_odds for active/upcoming events.
    """
    raw = fetch_all_betting_tools_outrights(markets=MARKETS, tour=TOUR, odds_format="american")
    if raw is None or raw.empty:
        logger.info(f"No betting-tools odds feed for event {event_id} ({year}) [{mode}]")
        return 0

    if "event_name" in raw.columns and expected_event_name:
        names = {str(v).strip().lower() for v in raw["event_name"].dropna().unique()}
        if names and expected_event_name.strip().lower() not in names:
            logger.info(
                f"Skipping live odds for event {event_id} ({year}) - feed appears to target {sorted(names)[:2]}"
            )
            return 0

    df = raw.copy()
    if "market" not in df.columns:
        logger.warning("betting-tools/outrights response missing market column")
        return 0
    if "dg_id" not in df.columns:
        logger.warning("betting-tools/outrights response missing dg_id column")
        return 0

    if "player_name" not in df.columns:
        df["player_name"] = None

    now_ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    rows = []
    for _, row in df.iterrows():
        market = str(row.get("market", "")).strip().lower()
        if market not in MARKETS:
            continue
        odds_val = _extract_live_odds_value(row)
        if odds_val is None:
            continue
        rows.append({
            "event_id": int(event_id),
            "year": int(year),
            "dg_id": int(row["dg_id"]),
            "player_name": row.get("player_name"),
            "market": market,
            "book": SPORTSBOOK,
            "open_odds": None,
            "open_time": None,
            "close_odds": odds_val,
            "close_time": now_ts,
            "outcome": row.get("outcome"),
            "bet_outcome": None,
        })

    records = pd.DataFrame(rows)
    if records.empty:
        logger.info(
            f"Live odds parse produced 0 rows for event {event_id} ({year}) [{mode}], "
            "falling back to fair-odds from live prediction probabilities."
        )
        preds = pd.read_sql_query(
            """
            SELECT dg_id, player_name, win_prob, top_5_prob, top_10_prob, top_20_prob, make_cut_prob
            FROM dg_predictions
            WHERE event_id = ? AND year = ?
            """,
            conn,
            params=[int(event_id), int(year)],
        )
        if preds.empty:
            return 0

        prob_col_for_market = {
            "win": "win_prob",
            "top_5": "top_5_prob",
            "top_10": "top_10_prob",
            "top_20": "top_20_prob",
            "make_cut": "make_cut_prob",
        }
        synth_rows = []
        for _, row in preds.iterrows():
            dg_id = _as_float(row.get("dg_id"))
            if dg_id is None:
                continue
            for market, prob_col in prob_col_for_market.items():
                odds_val = _prob_to_american(row.get(prob_col))
                if odds_val is None:
                    continue
                synth_rows.append({
                    "event_id": int(event_id),
                    "year": int(year),
                    "dg_id": int(dg_id),
                    "player_name": row.get("player_name"),
                    "market": market,
                    "book": SPORTSBOOK,
                    "open_odds": None,
                    "open_time": None,
                    "close_odds": float(odds_val),
                    "close_time": now_ts,
                    "outcome": None,
                    "bet_outcome": None,
                })
        records = pd.DataFrame(synth_rows)
        if records.empty:
            return 0

    inserted = upsert_market_odds(conn, records)
    logger.info(f"Live odds upserted for event {event_id} ({year}) [{mode}]: {len(records):,} rows")
    return inserted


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
    
    inserted = upsert_dg_predictions(conn, records)
    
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
    
    inserted = upsert_market_odds(conn, records)
    
    return inserted


def _first_non_null(row: pd.Series, cols: list[str]):
    for col in cols:
        if col not in row.index:
            continue
        value = row[col]
        if pd.notna(value) and str(value).strip() != "":
            return value
    return None


def _normalize_position(value) -> Optional[str]:
    if pd.isna(value):
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith(".0"):
        try:
            return str(int(float(text)))
        except ValueError:
            return text
    return text


def _normalize_score_to_par(value) -> Optional[str]:
    if pd.isna(value):
        return None

    if isinstance(value, (int, float)):
        n = int(value)
        if n == 0:
            return "E"
        return f"+{n}" if n > 0 else str(n)

    text = str(value).strip().upper()
    if not text:
        return None
    if text in {"E", "EVEN", "PAR", "0", "+0", "-0"}:
        return "E"
    try:
        n = int(float(text))
        if n == 0:
            return "E"
        return f"+{n}" if n > 0 else str(n)
    except ValueError:
        return text


def load_live_leaderboard_for_event(
    conn: sqlite3.Connection,
    event_id: int,
    year: int,
    use_in_play_fallback: bool = False,
    expected_event_name: str = "",
):
    """
    Derive event leaderboard context from round-level feed and upsert rows.

    Output fields are intentionally resilient to source shape drift by checking
    multiple candidate column names.
    """
    df = fetch_live_leaderboard(event_id, year, TOUR)

    if (df is None or df.empty) and use_in_play_fallback:
        in_play = fetch_in_play(TOUR)
        if in_play is not None and not in_play.empty and "dg_id" in in_play.columns:
            if "event_name" in in_play.columns and expected_event_name:
                names = {str(v).strip().lower() for v in in_play["event_name"].dropna().unique()}
                if names and expected_event_name.strip().lower() not in names:
                    logger.info(
                        f"Skipping in-play leaderboard fallback for event {event_id} ({year}) - "
                        f"feed appears to target {sorted(names)[:2]}"
                    )
                    return 0

            fallback = in_play.copy()
            if "player_name" not in fallback.columns:
                fallback["player_name"] = None
            fallback["leaderboard_position"] = fallback.get("current_pos")
            fallback["leaderboard_score_to_par"] = fallback.get("current_score")
            thru = fallback.get("thru")
            if thru is None:
                fallback["leaderboard_round_status"] = "live"
            else:
                fallback["leaderboard_round_status"] = thru.fillna("live").astype(str)
            fallback["round_num"] = pd.to_numeric(fallback.get("round_num"), errors="coerce")
            if "round_num" in fallback.columns:
                fallback["round_num"] = fallback["round_num"].fillna(0)
            df = fallback

    if df is None or df.empty:
        logger.debug(f"No leaderboard data for event {event_id} ({year})")
        return 0

    if "dg_id" not in df.columns:
        logger.warning(f"Leaderboard payload missing dg_id for event {event_id} ({year})")
        return 0

    round_col_candidates = ["round_num", "round", "rnd", "round_number"]
    position_candidates = ["position", "pos", "rank", "fin_text", "leaderboard_position", "place"]
    score_to_par_candidates = ["score_to_par", "to_par", "total_to_par", "leaderboard_score_to_par", "score"]
    status_candidates = ["round_status", "status", "round_state", "thru", "holes_completed"]

    round_col = next((c for c in round_col_candidates if c in df.columns), None)
    source_ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows: list[tuple] = []

    for dg_id, group in df.groupby("dg_id", dropna=True):
        group = group.copy()
        if round_col:
            group[round_col] = pd.to_numeric(group[round_col], errors="coerce")
            group = group.sort_values(round_col, na_position="last")

        latest_row = group.iloc[-1]
        rounds_played = int(group[round_col].dropna().nunique()) if round_col else int(len(group))

        player_name = _first_non_null(latest_row, ["player_name", "player"]) or ""
        position = _normalize_position(_first_non_null(latest_row, position_candidates))
        score_to_par = _normalize_score_to_par(_first_non_null(latest_row, score_to_par_candidates))

        status_raw = _first_non_null(latest_row, status_candidates)
        if status_raw is None:
            if rounds_played >= 4:
                round_status = "final"
            elif rounds_played > 0:
                round_status = f"R{rounds_played}"
            else:
                round_status = "n/a"
        else:
            round_status = str(status_raw).strip() or "n/a"

        rows.append((
            int(event_id),
            int(year),
            int(dg_id),
            str(player_name),
            position,
            score_to_par,
            round_status,
            rounds_played,
            source_ts,
        ))

    if not rows:
        return 0

    conn.executemany(
        """
        INSERT INTO live_leaderboard (
            event_id,
            year,
            dg_id,
            player_name,
            leaderboard_position,
            leaderboard_score_to_par,
            leaderboard_round_status,
            rounds_played,
            source_ts
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(event_id, year, dg_id) DO UPDATE SET
            player_name = excluded.player_name,
            leaderboard_position = excluded.leaderboard_position,
            leaderboard_score_to_par = excluded.leaderboard_score_to_par,
            leaderboard_round_status = excluded.leaderboard_round_status,
            rounds_played = excluded.rounds_played,
            source_ts = excluded.source_ts
        """,
        rows,
    )

    return len(rows)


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
        logger.info("\n[6/7] Loading results...")
        results_count = 0
        for event_id, year, start_date in tqdm(events, desc="Results"):
            try:
                results_count += load_results_for_event(conn, event_id, year)
            except Exception as e:
                logger.warning(f"Error loading results for event {event_id}: {e}")
        conn.commit()
        logger.info(f"Loaded {results_count} result records")

        # Step 7: Load leaderboard snapshots for each event
        logger.info("\n[7/7] Loading leaderboard snapshots...")
        leaderboard_count = 0
        for event_id, year, start_date in tqdm(events, desc="Leaderboard"):
            try:
                leaderboard_count += load_live_leaderboard_for_event(conn, event_id, year)
            except Exception as e:
                logger.warning(f"Error loading leaderboard for event {event_id}: {e}")
        conn.commit()
        logger.info(f"Loaded {leaderboard_count} leaderboard records")
        
        # Skip rankings for now - API returns 404 for historical dates
        # TODO: Re-enable when we find correct endpoint/parameters
        logger.info("\n[Skipped] Rankings snapshots - API not available for historical dates")
        rankings_count = 0
        
        # Summary
        logger.info("\n" + "=" * 60)
        logger.info("DATABASE BUILD COMPLETE")
        logger.info("=" * 60)
        
        cursor = conn.cursor()
        for table in ["players", "tournaments", "dg_predictions", "market_odds", "results", "live_leaderboard", "rankings"]:
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            count = cursor.fetchone()[0]
            logger.info(f"  {table}: {count:,} rows")
        
        logger.info(f"\nDatabase saved to: {DB_PATH}")
        
    finally:
        conn.close()


if __name__ == "__main__":
    build_database()
