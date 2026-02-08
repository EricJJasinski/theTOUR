"""
Feature Engineering Pipeline for Golf Betting Model

Creates normalized features (0-1 scale) from historical data:
- value_edge: DG probability - implied probability from odds
- dg_rank_pct: Proxy using win probability percentile
- recent_form: Average finish in last 5 tournaments
- course_history: Past performance at the same course
- sg_total: Recent strokes gained total
- field_strength: Relative strength of tournament field
"""

import sqlite3
import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime, timedelta


def american_to_prob(odds: float) -> float:
    """Convert American odds to implied probability."""
    if pd.isna(odds):
        return np.nan
    if odds > 0:
        return 100 / (odds + 100)
    else:
        return abs(odds) / (abs(odds) + 100)


def get_recent_tournaments(conn, dg_id: int, event_date: str, n: int = 5) -> pd.DataFrame:
    """Get player's last N tournaments before event_date."""
    query = """
    SELECT r.event_id, r.finish_position, r.sg_total, t.start_date
    FROM results r
    JOIN tournaments t ON r.event_id = t.event_id
    WHERE r.dg_id = ?
      AND t.start_date < ?
      AND r.finish_position NOT IN ('CUT', 'WD', 'DQ', 'DNS')
    ORDER BY t.start_date DESC
    LIMIT ?
    """
    return pd.read_sql_query(query, conn, params=(dg_id, event_date, n))


def get_course_history(conn, dg_id: int, course: str, event_date: str) -> pd.DataFrame:
    """Get player's historical performance at the same course."""
    query = """
    SELECT r.finish_position, r.sg_total
    FROM results r
    JOIN tournaments t ON r.event_id = t.event_id
    WHERE r.dg_id = ?
      AND t.course = ?
      AND t.start_date < ?
      AND r.finish_position NOT IN ('CUT', 'WD', 'DQ', 'DNS')
    """
    return pd.read_sql_query(query, conn, params=(dg_id, course, event_date))


def finish_position_to_numeric(pos: str) -> float:
    """Convert finish position to numeric (lower is better)."""
    if pd.isna(pos) or pos in ['CUT', 'WD', 'DQ', 'DNS']:
        return np.nan

    # Handle ties like "T5" -> 5
    if isinstance(pos, str) and pos.startswith('T'):
        return float(pos[1:])

    try:
        return float(pos)
    except:
        return np.nan


def build_features_dataset(db_path: str, markets: list = None) -> pd.DataFrame:
    """
    Build complete features dataset from SQLite database.

    Args:
        db_path: Path to golf_betting.db
        markets: List of markets to include (default: all)

    Returns:
        DataFrame with features for each player-tournament-market combination
    """
    if markets is None:
        markets = ['win', 'top_5', 'top_10', 'top_20', 'make_cut']

    conn = sqlite3.connect(db_path)

    print("Loading base data...")

    # Load all base tables
    tournaments = pd.read_sql_query("SELECT * FROM tournaments", conn)
    predictions = pd.read_sql_query("SELECT * FROM dg_predictions", conn)
    odds = pd.read_sql_query("SELECT * FROM market_odds WHERE book = 'draftkings'", conn)
    results = pd.read_sql_query("SELECT * FROM results", conn)
    players = pd.read_sql_query("SELECT * FROM players", conn)

    print(f"Loaded {len(tournaments)} tournaments, {len(predictions)} predictions, {len(odds)} odds records")

    # Filter for specified markets
    odds = odds[odds['market'].isin(markets)]

    # Merge to create base dataset
    print("Merging datasets...")
    df = odds.merge(
        predictions,
        on=['event_id', 'year', 'dg_id'],
        how='left'
    ).merge(
        tournaments[['event_id', 'event_name', 'start_date', 'course']],
        on='event_id',
        how='left'
    ).merge(
        players[['dg_id', 'player_name']],
        on='dg_id',
        how='left'
    ).merge(
        results[['event_id', 'dg_id', 'finish_position', 'sg_total']],
        on=['event_id', 'dg_id'],
        how='left'
    )

    print(f"Base dataset: {len(df)} records")

    # Feature 1: value_edge
    print("Computing value_edge...")

    # Map market to prediction column
    market_to_pred = {
        'win': 'win_prob',
        'top_5': 'top_5_prob',
        'top_10': 'top_10_prob',
        'top_20': 'top_20_prob',
        'make_cut': 'make_cut_prob'
    }

    df['dg_prob'] = df.apply(
        lambda row: row[market_to_pred.get(row['market'], 'win_prob')]
        if row['market'] in market_to_pred else np.nan,
        axis=1
    )

    # Use close_odds if available, else open_odds
    df['odds_used'] = df['close_odds'].fillna(df['open_odds'])
    df['implied_prob'] = df['odds_used'].apply(american_to_prob)
    df['value_edge'] = df['dg_prob'] - df['implied_prob']

    # Feature 2: dg_rank_pct (proxy using win_prob percentile within tournament)
    print("Computing dg_rank_pct...")
    df['dg_rank_pct'] = df.groupby(['event_id', 'year'])['win_prob'].rank(ascending=False, pct=True)

    # Feature 3: recent_form (average finish in last 5 events)
    print("Computing recent_form (this may take a few minutes)...")
    recent_form = []

    for idx, row in df.iterrows():
        if idx % 5000 == 0:
            print(f"  Processing record {idx}/{len(df)}...")

        recent = get_recent_tournaments(conn, row['dg_id'], row['start_date'], n=5)

        if len(recent) > 0:
            recent['finish_numeric'] = recent['finish_position'].apply(finish_position_to_numeric)
            avg_finish = recent['finish_numeric'].mean()
            recent_form.append(avg_finish)
        else:
            recent_form.append(np.nan)

    df['recent_form_raw'] = recent_form

    # Feature 4: course_history (average finish at this course)
    print("Computing course_history...")
    course_history = []

    for idx, row in df.iterrows():
        if idx % 5000 == 0:
            print(f"  Processing record {idx}/{len(df)}...")

        if pd.notna(row['course']):
            history = get_course_history(conn, row['dg_id'], row['course'], row['start_date'])

            if len(history) >= 2:  # Require at least 2 prior rounds at course
                history['finish_numeric'] = history['finish_position'].apply(finish_position_to_numeric)
                avg_finish = history['finish_numeric'].mean()
                course_history.append(avg_finish)
            else:
                course_history.append(np.nan)
        else:
            course_history.append(np.nan)

    df['course_history_raw'] = course_history

    # Feature 5: sg_total (recent strokes gained)
    print("Computing sg_total_recent...")
    sg_recent = []

    for idx, row in df.iterrows():
        if idx % 5000 == 0:
            print(f"  Processing record {idx}/{len(df)}...")

        recent = get_recent_tournaments(conn, row['dg_id'], row['start_date'], n=5)

        if len(recent) > 0:
            avg_sg = recent['sg_total'].mean()
            sg_recent.append(avg_sg)
        else:
            sg_recent.append(np.nan)

    df['sg_total_recent_raw'] = sg_recent

    # Feature 6: field_strength (average win_prob of top 30 in field)
    print("Computing field_strength...")
    field_strength = df.groupby(['event_id', 'year'])['win_prob'].apply(
        lambda x: x.nlargest(30).mean()
    )
    field_strength = field_strength.rename('field_strength_raw').reset_index()
    df = df.merge(field_strength, on=['event_id', 'year'], how='left')

    conn.close()

    # Normalize all features to 0-1 scale
    print("Normalizing features to 0-1 scale...")

    # value_edge: already roughly -0.5 to 0.5, shift to 0-1
    df['value_edge_norm'] = (df['value_edge'] + 0.5).clip(0, 1)

    # dg_rank_pct: already 0-1 (percentile), invert so higher rank = higher value
    df['dg_rank_pct_norm'] = 1 - df['dg_rank_pct']

    # recent_form: normalize finish position (lower = better), invert scale
    # Typical finish range: 1-80, normalize and invert
    df['recent_form_norm'] = 1 - (df['recent_form_raw'] / df['recent_form_raw'].max())

    # course_history: same as recent_form
    df['course_history_norm'] = 1 - (df['course_history_raw'] / df['course_history_raw'].max())

    # sg_total: normalize from typical range -5 to +5
    sg_min = df['sg_total_recent_raw'].min()
    sg_max = df['sg_total_recent_raw'].max()
    df['sg_total_norm'] = (df['sg_total_recent_raw'] - sg_min) / (sg_max - sg_min)

    # field_strength: normalize, then invert (weaker field = more opportunity)
    fs_min = df['field_strength_raw'].min()
    fs_max = df['field_strength_raw'].max()
    df['field_strength_norm'] = 1 - ((df['field_strength_raw'] - fs_min) / (fs_max - fs_min))

    # Select final columns
    feature_cols = [
        # Identifiers
        'event_id', 'event_name', 'start_date', 'year',
        'dg_id', 'player_name', 'market',
        # Odds
        'open_odds', 'close_odds', 'odds_used', 'implied_prob',
        # DG predictions
        'dg_prob', 'win_prob',
        # Normalized features (0-1 scale)
        'value_edge_norm', 'dg_rank_pct_norm', 'recent_form_norm',
        'course_history_norm', 'sg_total_norm', 'field_strength_norm',
        # Raw features (for analysis)
        'value_edge', 'recent_form_raw', 'course_history_raw',
        'sg_total_recent_raw', 'field_strength_raw',
        # Outcome
        'bet_outcome', 'finish_position', 'sg_total'
    ]

    df_features = df[feature_cols].copy()

    print(f"\nFeature engineering complete!")
    print(f"Total records: {len(df_features)}")
    print(f"Records with complete features: {df_features[['value_edge_norm', 'dg_rank_pct_norm', 'recent_form_norm', 'sg_total_norm', 'field_strength_norm']].notna().all(axis=1).sum()}")

    return df_features


if __name__ == "__main__":
    # Example usage
    db_path = Path(__file__).parent.parent.parent / "data" / "golf_betting.db"

    print("Starting feature engineering pipeline...")
    df = build_features_dataset(str(db_path))

    # Save to CSV for inspection
    output_path = Path(__file__).parent.parent.parent / "data" / "features.csv"
    df.to_csv(output_path, index=False)
    print(f"\nFeatures saved to {output_path}")

    # Show summary statistics
    print("\n=== Feature Summary ===")
    print(df[['value_edge_norm', 'dg_rank_pct_norm', 'recent_form_norm',
              'course_history_norm', 'sg_total_norm', 'field_strength_norm']].describe())
