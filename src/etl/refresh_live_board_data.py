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
    load_predictions_for_event,
    load_odds_for_event,
)
from .config import DB_PATH, logger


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
        logger.info(f"Target seasons: {sorted(target_years)}")
        logger.info(f"Events to refresh: {len(events)}")

        preds_inserted = 0
        odds_inserted = 0

        for event_id, year, _ in events:
            preds_inserted += load_predictions_for_event(conn, event_id, year)
            odds_inserted += load_odds_for_event(conn, event_id, year)

        conn.commit()
        logger.info(f"Predictions rows inserted: {preds_inserted:,}")
        logger.info(f"Odds rows inserted: {odds_inserted:,}")
        logger.info("Live board refresh complete")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
