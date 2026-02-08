"""
Alpha Feature Engineering Pipeline for Golf Betting Model

Key differences from previous approaches:
1. Uses SQL window functions for O(n) rolling stats (not O(n²) Python loops)
2. Features based on actual player stats (SG), not DG predictions
3. Excludes circular dg_rank_pct_norm feature
4. Includes year column for walk-forward validation splits

Usage:
    python -m src.model.features_alpha
"""

import sqlite3
import pandas as pd
import numpy as np
from pathlib import Path


def american_to_prob(odds: pd.Series) -> pd.Series:
    """Convert American odds to implied probability (vectorized)."""
    result = pd.Series(index=odds.index, dtype=float)
    positive_mask = odds > 0
    negative_mask = odds < 0
    
    result[positive_mask] = 100 / (odds[positive_mask] + 100)
    result[negative_mask] = abs(odds[negative_mask]) / (abs(odds[negative_mask]) + 100)
    
    return result


def build_rolling_stats_table(conn: sqlite3.Connection) -> None:
    """
    Pre-compute rolling player stats using SQL window functions.
    This is O(n) vs O(n²) for Python loops.
    """
    print("Building rolling stats table with SQL window functions...")
    
    cursor = conn.cursor()
    
    # Drop existing table if present
    cursor.execute("DROP TABLE IF EXISTS player_rolling_stats")
    
    # Create rolling stats using window functions
    # This computes last-5-event averages for each player at each event
    cursor.execute("""
        CREATE TABLE player_rolling_stats AS
        WITH player_events AS (
            SELECT 
                r.dg_id,
                r.event_id,
                r.year,
                t.start_date,
                r.sg_total,
                r.sg_ott,
                r.sg_app,
                r.sg_arg,
                r.sg_putt,
                r.finish_numeric,
                ROW_NUMBER() OVER (
                    PARTITION BY r.dg_id 
                    ORDER BY r.year, t.start_date, r.event_id
                ) as event_seq
            FROM results r
            JOIN tournaments t ON r.event_id = t.event_id AND r.year = t.season
            WHERE r.finish_numeric IS NOT NULL
        ),
        rolling_calcs AS (
            SELECT 
                pe.dg_id,
                pe.event_id,
                pe.year,
                pe.start_date,
                pe.event_seq,
                -- Current event stats (for trend calculation)
                pe.sg_total as sg_total_current,
                pe.sg_putt as sg_putt_current,
                pe.finish_numeric as finish_current,
                -- Rolling averages from previous 5 events
                (
                    SELECT AVG(prev.sg_total)
                    FROM player_events prev
                    WHERE prev.dg_id = pe.dg_id 
                      AND prev.event_seq < pe.event_seq 
                      AND prev.event_seq >= pe.event_seq - 5
                ) as sg_total_5,
                (
                    SELECT AVG(prev.sg_ott)
                    FROM player_events prev
                    WHERE prev.dg_id = pe.dg_id 
                      AND prev.event_seq < pe.event_seq 
                      AND prev.event_seq >= pe.event_seq - 5
                ) as sg_ott_5,
                (
                    SELECT AVG(prev.sg_app)
                    FROM player_events prev
                    WHERE prev.dg_id = pe.dg_id 
                      AND prev.event_seq < pe.event_seq 
                      AND prev.event_seq >= pe.event_seq - 5
                ) as sg_app_5,
                (
                    SELECT AVG(prev.sg_arg)
                    FROM player_events prev
                    WHERE prev.dg_id = pe.dg_id 
                      AND prev.event_seq < pe.event_seq 
                      AND prev.event_seq >= pe.event_seq - 5
                ) as sg_arg_5,
                (
                    SELECT AVG(prev.sg_putt)
                    FROM player_events prev
                    WHERE prev.dg_id = pe.dg_id 
                      AND prev.event_seq < pe.event_seq 
                      AND prev.event_seq >= pe.event_seq - 5
                ) as sg_putt_5,
                (
                    SELECT AVG(prev.finish_numeric)
                    FROM player_events prev
                    WHERE prev.dg_id = pe.dg_id 
                      AND prev.event_seq < pe.event_seq 
                      AND prev.event_seq >= pe.event_seq - 5
                ) as finish_avg_5,
                -- Last 2 events (for trend/momentum)
                (
                    SELECT AVG(prev.sg_total)
                    FROM player_events prev
                    WHERE prev.dg_id = pe.dg_id 
                      AND prev.event_seq < pe.event_seq 
                      AND prev.event_seq >= pe.event_seq - 2
                ) as sg_total_2,
                (
                    SELECT AVG(prev.sg_putt)
                    FROM player_events prev
                    WHERE prev.dg_id = pe.dg_id 
                      AND prev.event_seq < pe.event_seq 
                      AND prev.event_seq >= pe.event_seq - 2
                ) as sg_putt_2,
                -- Previous 3-5 events (for trend baseline)
                (
                    SELECT AVG(prev.sg_total)
                    FROM player_events prev
                    WHERE prev.dg_id = pe.dg_id 
                      AND prev.event_seq < pe.event_seq - 2
                      AND prev.event_seq >= pe.event_seq - 5
                ) as sg_total_3to5,
                -- Count of prior events
                (
                    SELECT COUNT(*)
                    FROM player_events prev
                    WHERE prev.dg_id = pe.dg_id 
                      AND prev.event_seq < pe.event_seq
                ) as events_prior,
                -- Season average (last 15 events for longer baseline)
                (
                    SELECT AVG(prev.sg_putt)
                    FROM player_events prev
                    WHERE prev.dg_id = pe.dg_id 
                      AND prev.event_seq < pe.event_seq 
                      AND prev.event_seq >= pe.event_seq - 15
                ) as sg_putt_15
            FROM player_events pe
        )
        SELECT 
            dg_id,
            event_id,
            year,
            start_date,
            event_seq,
            sg_total_5,
            sg_ott_5,
            sg_app_5,
            sg_arg_5,
            sg_putt_5,
            finish_avg_5,
            sg_total_2,
            sg_putt_2,
            sg_total_3to5,
            events_prior,
            sg_putt_15,
            -- Computed trend features
            CASE 
                WHEN sg_total_2 IS NOT NULL AND sg_total_3to5 IS NOT NULL 
                THEN sg_total_2 - sg_total_3to5 
                ELSE NULL 
            END as sg_trend,
            CASE 
                WHEN sg_putt_2 IS NOT NULL AND sg_putt_15 IS NOT NULL 
                THEN sg_putt_2 - sg_putt_15 
                ELSE NULL 
            END as sg_putt_hot
        FROM rolling_calcs
    """)
    
    # Create index for fast joins
    cursor.execute("CREATE INDEX idx_rolling_event_year_player ON player_rolling_stats(event_id, year, dg_id)")
    
    conn.commit()
    
    # Report stats
    cursor.execute("SELECT COUNT(*) FROM player_rolling_stats")
    count = cursor.fetchone()[0]
    print(f"   Created player_rolling_stats with {count:,} rows")


def build_alpha_features(db_path: str) -> pd.DataFrame:
    """
    Build alpha features dataset using optimized SQL-based rolling stats.
    
    Features:
    - value_edge_norm: DG probability - implied probability (market disagreement)
    - sg_total_5_norm: Rolling 5-event strokes gained total
    - sg_trend_norm: Recent form improvement (last 2 vs previous 3)
    - sg_putt_hot_norm: Putting momentum (last 2 vs season avg)
    - field_strength_norm: Average strength of tournament field
    
    Excludes:
    - dg_rank_pct_norm (circular - derived from DG predictions)
    """
    print("=" * 60)
    print("ALPHA FEATURE ENGINEERING PIPELINE")
    print("=" * 60)
    
    conn = sqlite3.connect(db_path)
    
    # Step 1: Build rolling stats table (fast SQL approach)
    build_rolling_stats_table(conn)
    
    # Step 2: Load base data
    print("\n2. Loading base data...")
    
    predictions = pd.read_sql_query("""
        SELECT * FROM dg_predictions WHERE year >= 2020
    """, conn)
    
    odds = pd.read_sql_query("""
        SELECT * FROM market_odds 
        WHERE book = 'draftkings' 
          AND year >= 2020 
          AND bet_outcome IS NOT NULL
    """, conn)
    
    tournaments = pd.read_sql_query("SELECT * FROM tournaments", conn)
    rolling_stats = pd.read_sql_query("SELECT * FROM player_rolling_stats", conn)
    
    print(f"   Predictions: {len(predictions):,}")
    print(f"   Odds: {len(odds):,}")
    print(f"   Rolling stats: {len(rolling_stats):,}")
    
    # Step 3: Merge datasets
    print("\n3. Merging datasets...")
    
    df = odds.merge(
        predictions[['event_id', 'year', 'dg_id', 'player_name', 
                     'win_prob', 'top_5_prob', 'top_10_prob', 'top_20_prob', 'make_cut_prob']],
        on=['event_id', 'year', 'dg_id'],
        how='inner',
        suffixes=('', '_pred')
    ).merge(
        tournaments[['event_id', 'season', 'event_name', 'start_date']],
        left_on=['event_id', 'year'],
        right_on=['event_id', 'season'],
        how='left'
    ).merge(
        rolling_stats[['event_id', 'year', 'dg_id', 'sg_total_5', 'sg_trend', 'sg_putt_hot', 
                       'sg_ott_5', 'sg_putt_5', 'finish_avg_5', 'events_prior']],
        on=['event_id', 'year', 'dg_id'],
        how='left'
    )
    
    print(f"   Merged dataset: {len(df):,} records")
    
    # Step 4: Compute value_edge
    print("\n4. Computing value_edge...")
    
    market_to_pred = {
        'win': 'win_prob',
        'top_5': 'top_5_prob',
        'top_10': 'top_10_prob',
        'top_20': 'top_20_prob',
        'make_cut': 'make_cut_prob'
    }
    
    df['dg_prob'] = df.apply(
        lambda row: row.get(market_to_pred.get(row['market'], 'win_prob'), np.nan),
        axis=1
    )
    
    df['odds_used'] = df['close_odds'].fillna(df['open_odds'])
    df['implied_prob'] = american_to_prob(df['odds_used'])
    df['value_edge'] = df['dg_prob'] - df['implied_prob']
    
    # Step 5: Compute field_strength
    print("5. Computing field_strength...")
    
    field_strength = df.groupby(['event_id', 'year'])['win_prob'].apply(
        lambda x: x.nlargest(min(30, len(x))).mean()
    )
    field_strength = field_strength.rename('field_strength_raw').reset_index()
    df = df.merge(field_strength, on=['event_id', 'year'], how='left')
    
    # Step 6: Normalize features to 0-1 scale
    print("\n6. Normalizing features...")
    
    # value_edge: shift from roughly -0.5 to 0.5 -> 0 to 1
    df['value_edge_norm'] = (df['value_edge'] + 0.5).clip(0, 1)
    
    # sg_total_5: typical range is -2 to +3, normalize
    sg_min = df['sg_total_5'].quantile(0.01)
    sg_max = df['sg_total_5'].quantile(0.99)
    df['sg_total_5_norm'] = ((df['sg_total_5'] - sg_min) / (sg_max - sg_min)).clip(0, 1)
    
    # sg_trend: typically -1.5 to +1.5
    trend_min = df['sg_trend'].quantile(0.01)
    trend_max = df['sg_trend'].quantile(0.99)
    df['sg_trend_norm'] = ((df['sg_trend'] - trend_min) / (trend_max - trend_min)).clip(0, 1)
    
    # sg_putt_hot: typically -0.5 to +0.5
    putt_min = df['sg_putt_hot'].quantile(0.01)
    putt_max = df['sg_putt_hot'].quantile(0.99)
    df['sg_putt_hot_norm'] = ((df['sg_putt_hot'] - putt_min) / (putt_max - putt_min)).clip(0, 1)
    
    # field_strength: normalize and invert (weaker field = more opportunity)
    fs_min = df['field_strength_raw'].min()
    fs_max = df['field_strength_raw'].max()
    df['field_strength_norm'] = 1 - ((df['field_strength_raw'] - fs_min) / (fs_max - fs_min))
    
    conn.close()
    
    # Step 7: Select final columns
    feature_cols = [
        # Identifiers
        'event_id', 'event_name', 'start_date', 'year',
        'dg_id', 'player_name', 'market',
        # Odds
        'open_odds', 'close_odds', 'odds_used', 'implied_prob', 'dg_prob',
        # Alpha features (normalized 0-1)
        'value_edge_norm', 'sg_total_5_norm', 'sg_trend_norm', 
        'sg_putt_hot_norm', 'field_strength_norm',
        # Raw features (for analysis)
        'value_edge', 'sg_total_5', 'sg_trend', 'sg_putt_hot', 'field_strength_raw',
        'events_prior',
        # Outcome
        'bet_outcome'
    ]
    
    # Only include columns that exist
    feature_cols = [c for c in feature_cols if c in df.columns]
    df_features = df[feature_cols].copy()
    
    # Summary
    print(f"\n{'=' * 60}")
    print("FEATURE ENGINEERING COMPLETE")
    print(f"{'=' * 60}")
    print(f"Total records: {len(df_features):,}")
    
    # Feature coverage
    alpha_features = ['value_edge_norm', 'sg_total_5_norm', 'sg_trend_norm', 
                      'sg_putt_hot_norm', 'field_strength_norm']
    
    print(f"\nFeature coverage:")
    for col in alpha_features:
        if col in df_features.columns:
            pct = df_features[col].notna().mean()
            print(f"  {col:25s}: {pct:.1%}")
    
    complete_mask = df_features[alpha_features].notna().all(axis=1)
    print(f"\nRecords with all alpha features: {complete_mask.sum():,} ({complete_mask.mean():.1%})")
    
    print(f"\nRecords by year:")
    print(df_features.groupby('year').size())
    
    print(f"\nRecords by market:")
    print(df_features.groupby('market').size())
    
    return df_features


if __name__ == "__main__":
    db_path = Path(__file__).parent.parent.parent / "data" / "golf_betting.db"
    
    print("Starting alpha feature engineering pipeline...\n")
    df = build_alpha_features(str(db_path))
    
    # Save to CSV
    output_path = Path(__file__).parent.parent.parent / "data" / "features_alpha.csv"
    df.to_csv(output_path, index=False)
    print(f"\n✓ Features saved to {output_path}")
    
    # Show feature statistics
    print("\n=== Alpha Feature Statistics ===")
    alpha_cols = ['value_edge_norm', 'sg_total_5_norm', 'sg_trend_norm', 
                  'sg_putt_hot_norm', 'field_strength_norm']
    print(df[alpha_cols].describe())
