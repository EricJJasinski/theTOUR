"""
Data integrity checks for model feature datasets.

Usage:
    python -m src.model.validate_integrity
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).parent.parent.parent
DATA_DIR = ROOT / "data"


def check_duplicates(csv_path: Path, key_cols: list[str]) -> tuple[bool, str]:
    df = pd.read_csv(csv_path, usecols=key_cols)
    dup_count = int(df.duplicated(key_cols).sum())
    if dup_count > 0:
        return False, f"{csv_path.name}: found {dup_count:,} duplicate rows on {key_cols}"
    return True, f"{csv_path.name}: no duplicate rows on {key_cols}"


def check_start_date_coverage(csv_path: Path) -> tuple[bool, str]:
    if not csv_path.exists():
        return False, f"{csv_path.name}: file missing"
    df = pd.read_csv(csv_path, usecols=["start_date"])
    non_null = int(df["start_date"].notna().sum())
    total = len(df)
    pct = (non_null / total) if total else 0.0
    # Missing start dates are allowed because the pipeline uses fallback ordering,
    # but we still report this clearly.
    return True, f"{csv_path.name}: start_date non-null {non_null:,}/{total:,} ({pct:.1%})"


def check_advanced_feature_coverage(csv_path: Path) -> tuple[bool, str]:
    cols = [
        "sg_peak_5_norm",
        "sg_volatility_norm",
        "sg_weighted_recent_norm",
        "course_history_sg_norm",
        "course_fit_score_norm",
        "closing_ability_norm",
    ]
    df = pd.read_csv(csv_path, usecols=cols)
    coverage = {c: float(df[c].notna().mean()) for c in cols}
    nonzero = [c for c, pct in coverage.items() if pct > 0.0]
    if not nonzero:
        return False, f"{csv_path.name}: all advanced normalized features are 0% coverage"
    summary = ", ".join([f"{c}={coverage[c]:.1%}" for c in cols])
    return True, f"{csv_path.name}: advanced coverage -> {summary}"


def check_join_inflation(db_path: Path) -> tuple[bool, str]:
    conn = sqlite3.connect(db_path)
    try:
        query = """
        WITH odds AS (
            SELECT event_id, year, dg_id, market
            FROM market_odds
            WHERE book = 'draftkings' AND year >= 2020 AND bet_outcome IS NOT NULL
        ),
        rolling AS (
            SELECT event_id, year, dg_id
            FROM player_rolling_stats
        )
        SELECT
            (SELECT COUNT(*) FROM odds) AS odds_rows,
            (SELECT COUNT(*) FROM odds o
              JOIN rolling r
                ON o.event_id = r.event_id
               AND o.dg_id = r.dg_id) AS join_without_year,
            (SELECT COUNT(*) FROM odds o
              JOIN rolling r
                ON o.event_id = r.event_id
               AND o.year = r.year
               AND o.dg_id = r.dg_id) AS join_with_year;
        """
        odds_rows, join_without_year, join_with_year = conn.execute(query).fetchone()
    finally:
        conn.close()

    # if without-year join is greater than with-year join, the schema is susceptible
    # and the feature script must always join with year.
    if join_without_year > join_with_year:
        msg = (
            "rolling join check: "
            f"odds={odds_rows:,}, without_year={join_without_year:,}, with_year={join_with_year:,}"
        )
        return True, msg
    return False, "rolling join check unexpected: without_year <= with_year"


def check_live_leaderboard_integrity(db_path: Path) -> tuple[bool, str]:
    conn = sqlite3.connect(db_path)
    try:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='live_leaderboard'"
        ).fetchone()
        if not exists:
            return True, "live_leaderboard table not present yet (run refresh_live_board_data to populate)"

        dup_count = conn.execute(
            """
            SELECT COUNT(*) FROM (
              SELECT event_id, year, dg_id, COUNT(*) AS c
              FROM live_leaderboard
              GROUP BY event_id, year, dg_id
              HAVING c > 1
            )
            """
        ).fetchone()[0]

        total, null_pos, null_score, null_status, null_ts = conn.execute(
            """
            SELECT
              COUNT(*) AS total_rows,
              SUM(CASE WHEN leaderboard_position IS NULL OR TRIM(leaderboard_position) = '' THEN 1 ELSE 0 END) AS null_pos,
              SUM(CASE WHEN leaderboard_score_to_par IS NULL OR TRIM(leaderboard_score_to_par) = '' THEN 1 ELSE 0 END) AS null_score,
              SUM(CASE WHEN leaderboard_round_status IS NULL OR TRIM(leaderboard_round_status) = '' THEN 1 ELSE 0 END) AS null_status,
              SUM(CASE WHEN source_ts IS NULL OR TRIM(source_ts) = '' THEN 1 ELSE 0 END) AS null_ts
            FROM live_leaderboard
            """
        ).fetchone()
    finally:
        conn.close()

    if dup_count > 0:
        return False, f"live_leaderboard: found {dup_count:,} duplicate key rows on (event_id, year, dg_id)"

    if total == 0:
        return True, "live_leaderboard: table exists but currently has 0 rows"

    if null_ts > 0:
        return False, f"live_leaderboard: source_ts missing on {null_ts:,}/{total:,} rows"

    return True, (
        "live_leaderboard: "
        f"rows={total:,}, null_position={null_pos/total:.1%}, "
        f"null_score_to_par={null_score/total:.1%}, null_round_status={null_status/total:.1%}"
    )


def main() -> int:
    errors: list[str] = []

    alpha_csv = DATA_DIR / "features_alpha.csv"
    advanced_csv = DATA_DIR / "features_advanced.csv"
    db_path = DATA_DIR / "golf_betting.db"

    print("=" * 72)
    print("MODEL DATA INTEGRITY CHECKS")
    print("=" * 72)

    checks = [
        check_duplicates(alpha_csv, ["event_id", "year", "dg_id", "market"]),
        check_duplicates(advanced_csv, ["event_id", "year", "dg_id", "market"]),
        check_start_date_coverage(alpha_csv),
        check_start_date_coverage(advanced_csv),
        check_advanced_feature_coverage(advanced_csv),
        check_join_inflation(db_path),
        check_live_leaderboard_integrity(db_path),
    ]

    for ok, message in checks:
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {message}")
        if not ok:
            errors.append(message)

    print("=" * 72)
    if errors:
        print(f"FAILED: {len(errors)} check(s) failed")
        for idx, err in enumerate(errors, 1):
            print(f"  {idx}. {err}")
        return 1

    print("SUCCESS: all integrity checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
