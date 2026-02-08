"""
Simplified Feature Engineering - Fast computation with core features only

Focuses on features that can be computed efficiently:
- value_edge: DG probability - implied probability from odds
- dg_rank_pct: Win probability percentile (proxy for DG ranking)
- field_strength: Relative strength of tournament field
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


def build_features_simple(db_path: str) -> pd.DataFrame:
    """
    Build simplified features dataset with only fast-to-compute features.

    Returns:
        DataFrame with core features for each player-tournament-market combination
    """
    print("="*60)
    print("SIMPLIFIED FEATURE ENGINEERING PIPELINE")
    print("="*60)

    conn = sqlite3.connect(db_path)

    # Load base tables
    print("\n1. Loading base data...")
    tournaments = pd.read_sql_query("SELECT * FROM tournaments", conn)
    predictions = pd.read_sql_query("SELECT * FROM dg_predictions WHERE year >= 2020", conn)
    odds = pd.read_sql_query("""
        SELECT * FROM market_odds
        WHERE book = 'draftkings'
          AND year >= 2020
          AND bet_outcome IS NOT NULL
    """, conn)
    players = pd.read_sql_query("SELECT * FROM players", conn)

    print(f"   Predictions: {len(predictions):,}")
    print(f"   Odds: {len(odds):,}")

    # Build base dataset - use left join from odds to preserve uniqueness
    print("\n2. Merging base datasets...")
    df = odds.merge(
        predictions,
        on=['event_id', 'year', 'dg_id'],
        how='left'
    ).merge(
        tournaments[['event_id', 'event_name', 'start_date']],
        on='event_id',
        how='left'
    ).merge(
        players[['dg_id', 'player_name']],
        on='dg_id',
        how='left'
    )

    # Drop duplicates if any
    df = df.drop_duplicates(subset=['event_id', 'dg_id', 'market'])

    print(f"   Base dataset: {len(df):,} records")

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

    conn.close()

    # Normalize all features to 0-1 scale
    print("\n6. Normalizing features to 0-1 scale...")

    # value_edge: shift from roughly -0.5 to 0.5 -> 0 to 1
    df['value_edge_norm'] = (df['value_edge'] + 0.5).clip(0, 1)

    # dg_rank_pct: invert so higher rank = higher value
    df['dg_rank_pct_norm'] = 1 - df['dg_rank_pct']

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
        'value_edge_norm', 'dg_rank_pct_norm', 'field_strength_norm',
        # Raw features (for analysis)
        'value_edge', 'field_strength_raw',
        # Outcome
        'bet_outcome'
    ]

    df_features = df[feature_cols].copy()

    # Drop rows with missing key data
    df_features = df_features.dropna(subset=['dg_prob', 'implied_prob', 'bet_outcome'])

    # Summary statistics
    print(f"\n{'='*60}")
    print("FEATURE ENGINEERING COMPLETE")
    print(f"{'='*60}")
    print(f"Total records: {len(df_features):,}")

    # Count records with all core features
    core_features = ['value_edge_norm', 'dg_rank_pct_norm', 'field_strength_norm']
    complete_mask = df_features[core_features].notna().all(axis=1)
    print(f"Records with all core features: {complete_mask.sum():,} ({complete_mask.mean():.1%})")

    print(f"\nRecords by market:")
    print(df_features['market'].value_counts().sort_index())

    print(f"\nFeature coverage:")
    for col in core_features:
        pct = df_features[col].notna().mean()
        print(f"  {col:25s}: {pct:.1%}")

    print(f"\nBet outcome distribution:")
    print(f"  Losses (0): {(df_features['bet_outcome'] == 0).sum():,}")
    print(f"  Wins (1):   {(df_features['bet_outcome'] == 1).sum():,}")

    return df_features


if __name__ == "__main__":
    db_path = Path(__file__).parent.parent.parent / "data" / "golf_betting.db"

    print("Starting simplified feature engineering pipeline...\n")
    df = build_features_simple(str(db_path))

    # Save to CSV
    output_path = Path(__file__).parent.parent.parent / "data" / "features.csv"
    df.to_csv(output_path, index=False)
    print(f"\n✓ Features saved to {output_path}")

    # File size
    file_size_mb = output_path.stat().st_size / (1024 * 1024)
    print(f"  File size: {file_size_mb:.2f} MB")

    # Show sample
    print(f"\nSample features:")
    print(df[['player_name', 'event_name', 'market', 'value_edge_norm',
              'dg_rank_pct_norm', 'field_strength_norm', 'bet_outcome']].head(20))
