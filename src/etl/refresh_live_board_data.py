"""
Refresh tournaments/predictions/odds for current and next season.

Purpose:
- Populate active/upcoming events for the weekly board UI.
- Avoid full historical rebuild when only live board freshness is needed.

Usage:
    python -m src.etl.refresh_live_board_data
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from .build_database import (
    create_tables,
    load_tournaments,
    get_events_to_process,
    get_priority_live_events,
    load_predictions_for_event,
    load_odds_for_event,
    load_live_predictions_for_event,
    load_live_odds_for_event,
    load_live_leaderboard_for_event,
)
from .config import DB_PATH, logger
from .fetch_data import fetch_odds_event_list


def main() -> int:
    logger.info("=" * 60)
    logger.info("Refreshing live board data (current + next season)")
    logger.info("=" * 60)

    current_year = datetime.now().year
    target_years = {current_year, current_year + 1}

    conn = sqlite3.connect(DB_PATH)
    try:
        create_tables(conn)
        load_tournaments(conn)

        events = get_events_to_process(conn)
        events = [e for e in events if int(e[1]) in target_years]
        odds_events = fetch_odds_event_list()
        odds_keys: set[tuple[int, int]] = set()
        if odds_events is not None and not odds_events.empty:
            odds_events = odds_events.copy()
            year_col = "calendar_year" if "calendar_year" in odds_events.columns else None
            if year_col:
                for _, row in odds_events.iterrows():
                    try:
                        odds_keys.add((int(row["event_id"]), int(row[year_col])))
                    except Exception:
                        continue
        historical_events = [e for e in events if (int(e[0]), int(e[1])) in odds_keys]
        logger.info(f"Target seasons: {sorted(target_years)}")
        logger.info(f"Schedule events in target seasons: {len(events)}")
        logger.info(f"Historical-odds-backed events to refresh: {len(historical_events)}")

        preds_inserted = 0
        odds_inserted = 0
        leaderboard_inserted = 0
        live_preds_upserted = 0
        live_odds_upserted = 0

        for event_id, year, _ in historical_events:
            preds_inserted += load_predictions_for_event(conn, event_id, year)
            odds_inserted += load_odds_for_event(conn, event_id, year)
            leaderboard_inserted += load_live_leaderboard_for_event(conn, event_id, year)

        # Live feed pass: active + next upcoming event(s), to avoid dependency
        # on historical-odds lag for in-progress tournaments.
        live_events = get_priority_live_events(conn, target_years)
        logger.info(f"Priority live events: {len(live_events)}")
        for evt in live_events:
            event_id = int(evt["event_id"])
            year = int(evt["year"])
            mode = str(evt.get("mode") or "")
            event_name = str(evt.get("event_name") or "")

            live_preds_upserted += load_live_predictions_for_event(
                conn,
                event_id=event_id,
                year=year,
                mode=mode,
                expected_event_name=event_name,
            )
            live_odds_upserted += load_live_odds_for_event(
                conn,
                event_id=event_id,
                year=year,
                mode=mode,
                expected_event_name=event_name,
            )
            leaderboard_inserted += load_live_leaderboard_for_event(
                conn,
                event_id,
                year,
                use_in_play_fallback=(mode == "active"),
                expected_event_name=event_name,
            )

        conn.commit()
        logger.info(f"Predictions rows inserted: {preds_inserted:,}")
        logger.info(f"Odds rows inserted: {odds_inserted:,}")
        logger.info(f"Live predictions rows upserted: {live_preds_upserted:,}")
        logger.info(f"Live odds rows upserted: {live_odds_upserted:,}")
        logger.info(f"Leaderboard rows upserted: {leaderboard_inserted:,}")
        logger.info("Live board refresh complete")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
