"""
Optimized Feature Engineering Pipeline for Golf Betting Model

Uses vectorized operations for better performance.
"""

import sqlite3
import pandas as pd
import numpy as np
from pathlib import Path


def american_to_prob(odds):
    """Convert American odds to implied probability (vectorized)."""
    result = pd.Series(index=odds.index, dtype=float)
    positive_mask = odds > 0
    negative_mask = odds < 0

    result[positive_mask] = 100 / (odds[positive_mask] + 100)
    result[negative_mask] = abs(odds[negative_mask]) / (abs(odds[negative_mask]) + 100)

    return result


def finish_to_numeric(finish_series):
    """Convert finish positions to numeric (vectorized)."""
    def convert(pos):
        if pd.isna(pos) or pos in ['CUT', 'WD', 'DQ', 'DNS', '']:
            return np.nan
        # Handle ties like "T5" -> 5
        if isinstance(pos, str) and pos.startswith('T'):
            try:
                return float(pos[1:])
            except:
                return np.nan
        try:
            return float(pos)
        except:
            return np.nan

    return finish_series.apply(convert)


def build_features_optimized(db_path: str) -> pd.DataFrame:
    """
    Build features dataset using optimized vectorized operations.

    Returns:
        DataFrame with features for each player-tournament-market combination
    """
    print("="*60)
    print("OPTIMIZED FEATURE ENGINEERING PIPELINE")
    print("="*60)

    conn = sqlite3.connect(db_path)

    # Load base tables
    print("\n1. Loading base data...")
    tournaments = pd.read_sql_query("SELECT * FROM tournaments", conn)
    predictions = pd.read_sql_query("SELECT * FROM dg_predictions WHERE year >= 2020", conn)  # 2019 has no predictions
    odds = pd.read_sql_query("""
        SELECT * FROM market_odds
        WHERE book = 'draftkings'
          AND year >= 2020
          AND bet_outcome IS NOT NULL
    """, conn)
    results = pd.read_sql_query("SELECT * FROM results", conn)
    players = pd.read_sql_query("SELECT * FROM players", conn)

    print(f"   Tournaments: {len(tournaments)}")
    print(f"   Predictions: {len(predictions)}")
    print(f"   Odds: {len(odds)}")
    print(f"   Results: {len(results)}")

    # Build base dataset
    print("\n2. Merging base datasets...")
    df = odds.merge(
        predictions,
        on=['event_id', 'year', 'dg_id'],
        how='inner'  # Only keep records with both odds AND predictions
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
        how='left',
        suffixes=('', '_result')
    )

    print(f"   Base dataset: {len(df)} records")

    # Feature 1: value_edge
    print("\n3. Computing value_edge...")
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

    # Feature 2: dg_rank_pct (using win_prob as proxy for DG ranking)
    print("4. Computing dg_rank_pct...")
    df['dg_rank_pct'] = df.groupby(['event_id', 'year'])['win_prob'].rank(ascending=False, pct=True)

    # Feature 3: field_strength (average win_prob of top 30 in field)
    print("5. Computing field_strength...")
    field_strength = df.groupby(['event_id', 'year'])['win_prob'].apply(
        lambda x: x.nlargest(min(30, len(x))).mean()
    )
    field_strength = field_strength.rename('field_strength_raw').reset_index()
    df = df.merge(field_strength, on=['event_id', 'year'], how='left')

    # Feature 4 & 5: recent_form and sg_total_recent (optimized with precomputation)
    print("6. Computing recent_form and sg_total_recent...")

    # Prepare results data for efficient lookup
    results['finish_numeric'] = finish_to_numeric(results['finish_position'])
    results_with_dates = results.merge(
        tournaments[['event_id', 'start_date']],
        on='event_id',
        how='left'
    )

    # Sort by player and date for rolling calculations
    results_sorted = results_with_dates.sort_values(['dg_id', 'start_date'])

    # Compute rolling averages (last 5 events)
    recent_form = []
    sg_recent = []

    print("   Computing historical features (this may take a few minutes)...")

    for idx, row in df.iterrows():
        if idx % 10000 == 0 and idx > 0:
            print(f"   Processed {idx:,} / {len(df):,} records...")

        # Get player's history before this event
        player_history = results_sorted[
            (results_sorted['dg_id'] == row['dg_id']) &
            (results_sorted['start_date'] < row['start_date'])
        ].tail(5)  # Last 5 events

        if len(player_history) > 0:
            avg_finish = player_history['finish_numeric'].mean()
            avg_sg = player_history['sg_total'].mean()
            recent_form.append(avg_finish)
            sg_recent.append(avg_sg)
        else:
            recent_form.append(np.nan)
            sg_recent.append(np.nan)

    df['recent_form_raw'] = recent_form
    df['sg_total_recent_raw'] = sg_recent

    # Feature 6: course_history (average finish at same course)
    print("7. Computing course_history...")
    course_history = []

    for idx, row in df.iterrows():
        if idx % 10000 == 0 and idx > 0:
            print(f"   Processed {idx:,} / {len(df):,} records...")

        if pd.notna(row['course']):
            # Get player's history at this course
            course_hist = results_sorted[
                (results_sorted['dg_id'] == row['dg_id']) &
                (results_sorted['start_date'] < row['start_date'])
            ]

            # Join with tournaments to filter by course
            course_hist = course_hist.merge(
                tournaments[['event_id', 'course']],
                on='event_id',
                how='left'
            )

            course_hist = course_hist[course_hist['course'] == row['course']]

            if len(course_hist) >= 2:
                avg_finish = course_hist['finish_numeric'].mean()
                course_history.append(avg_finish)
            else:
                course_history.append(np.nan)
        else:
            course_history.append(np.nan)

    df['course_history_raw'] = course_history

    conn.close()

    # Normalize all features to 0-1 scale
    print("\n8. Normalizing features to 0-1 scale...")

    # value_edge: shift from roughly -0.5 to 0.5 -> 0 to 1
    df['value_edge_norm'] = (df['value_edge'] + 0.5).clip(0, 1)

    # dg_rank_pct: invert so higher rank = higher value
    df['dg_rank_pct_norm'] = 1 - df['dg_rank_pct']

    # recent_form: normalize and invert (lower finish = better)
    max_finish = df['recent_form_raw'].quantile(0.99)  # Use 99th percentile to avoid outliers
    df['recent_form_norm'] = 1 - (df['recent_form_raw'].clip(upper=max_finish) / max_finish)

    # course_history: same as recent_form
    df['course_history_norm'] = 1 - (df['course_history_raw'].clip(upper=max_finish) / max_finish)

    # sg_total: normalize from typical range
    sg_min = df['sg_total_recent_raw'].quantile(0.01)
    sg_max = df['sg_total_recent_raw'].quantile(0.99)
    df['sg_total_norm'] = ((df['sg_total_recent_raw'] - sg_min) / (sg_max - sg_min)).clip(0, 1)

    # field_strength: normalize and invert (weaker field = more opportunity)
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

    # Summary statistics
    print(f"\n{'='*60}")
    print("FEATURE ENGINEERING COMPLETE")
    print(f"{'='*60}")
    print(f"Total records: {len(df_features):,}")

    # Count records with all core features
    core_features = ['value_edge_norm', 'dg_rank_pct_norm', 'recent_form_norm', 'sg_total_norm', 'field_strength_norm']
    complete_mask = df_features[core_features].notna().all(axis=1)
    print(f"Records with all core features: {complete_mask.sum():,} ({complete_mask.mean():.1%})")

    print(f"\nRecords by market:")
    print(df_features['market'].value_counts().sort_index())

    print(f"\nFeature coverage:")
    for col in core_features:
        pct = df_features[col].notna().mean()
        print(f"  {col:25s}: {pct:.1%}")

    return df_features


if __name__ == "__main__":
    db_path = Path(__file__).parent.parent.parent / "data" / "golf_betting.db"

    print("Starting optimized feature engineering pipeline...\n")
    df = build_features_optimized(str(db_path))

    # Save to CSV
    output_path = Path(__file__).parent.parent.parent / "data" / "features.csv"
    df.to_csv(output_path, index=False)
    print(f"\n✓ Features saved to {output_path}")

    # Show sample
    print(f"\nSample features:")
    print(df[['player_name', 'event_name', 'market', 'value_edge_norm',
              'dg_rank_pct_norm', 'recent_form_norm', 'bet_outcome']].head(10))
