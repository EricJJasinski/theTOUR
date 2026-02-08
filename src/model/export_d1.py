"""
Export Features and ML Coefficients to Cloudflare D1 Format

Creates SQL file with:
1. Table schema for backtest_features and ml_model
2. INSERT statements for all features
3. INSERT statements for ML coefficients
"""

import pandas as pd
import json
from pathlib import Path


def create_d1_schema() -> str:
    """Generate CREATE TABLE statements for D1."""
    schema = """
-- =============================================================================
-- Cloudflare D1 Database Schema for Golf Betting Backtest
-- =============================================================================

-- Drop existing tables if they exist
DROP TABLE IF EXISTS backtest_features;
DROP TABLE IF EXISTS ml_model;

-- Features table: precomputed features for each player-tournament-market
CREATE TABLE backtest_features (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL,
    event_name TEXT NOT NULL,
    event_date TEXT NOT NULL,
    year INTEGER NOT NULL,
    dg_id INTEGER NOT NULL,
    player_name TEXT NOT NULL,
    market TEXT NOT NULL,

    -- Normalized features (0-1 scale) - 3 core features
    value_edge_norm REAL,
    dg_rank_pct_norm REAL,
    field_strength_norm REAL,

    -- Odds data
    open_odds REAL,
    close_odds REAL,
    odds_used REAL,
    implied_prob REAL,
    dg_prob REAL,

    -- Outcome
    bet_outcome INTEGER NOT NULL,

    -- Indexes for fast queries
    UNIQUE(event_id, year, dg_id, market)
);

CREATE INDEX idx_market ON backtest_features(market);
CREATE INDEX idx_year ON backtest_features(year);
CREATE INDEX idx_event_date ON backtest_features(event_date);

-- ML model coefficients table
CREATE TABLE ml_model (
    market TEXT NOT NULL,
    feature_name TEXT NOT NULL,
    coefficient REAL NOT NULL,
    PRIMARY KEY (market, feature_name)
);

CREATE INDEX idx_ml_market ON ml_model(market);
"""
    return schema


def escape_sql_string(s) -> str:
    """Escape single quotes for SQL."""
    if pd.isna(s):
        return 'NULL'
    return f"'{str(s).replace(chr(39), chr(39)+chr(39))}'"  # Escape single quotes


def features_to_sql_inserts(df: pd.DataFrame, batch_size: int = 500) -> str:
    """
    Convert features dataframe to SQL INSERT statements.

    Args:
        df: Features dataframe
        batch_size: Number of rows per INSERT statement

    Returns:
        SQL INSERT statements
    """
    print(f"Generating SQL inserts for {len(df)} feature records...")

    # Filter to only include rows with valid outcomes and key features (3 core features)
    df_export = df[[
        'event_id', 'event_name', 'start_date', 'year',
        'dg_id', 'player_name', 'market',
        'value_edge_norm', 'dg_rank_pct_norm', 'field_strength_norm',
        'open_odds', 'close_odds', 'odds_used', 'implied_prob', 'dg_prob',
        'bet_outcome'
    ]].copy()

    # Drop rows with missing outcome
    df_export = df_export[df_export['bet_outcome'].notna()]

    print(f"Exporting {len(df_export)} records with valid outcomes...")

    inserts = ["\n-- Insert feature records"]

    for i in range(0, len(df_export), batch_size):
        batch = df_export.iloc[i:i+batch_size]

        if i % 5000 == 0:
            print(f"  Batch {i//batch_size + 1}: records {i} to {min(i+batch_size, len(df_export))}")

        values = []
        for _, row in batch.iterrows():
            # Handle NULL values
            def fmt(val):
                if pd.isna(val):
                    return 'NULL'
                elif isinstance(val, str):
                    return escape_sql_string(val)
                elif isinstance(val, (int, float)):
                    return str(val)
                else:
                    return escape_sql_string(str(val))

            value_str = f"({fmt(row['event_id'])}, {escape_sql_string(row['event_name'])}, " \
                       f"{escape_sql_string(row['start_date'])}, {fmt(row['year'])}, " \
                       f"{fmt(row['dg_id'])}, {escape_sql_string(row['player_name'])}, " \
                       f"{escape_sql_string(row['market'])}, " \
                       f"{fmt(row['value_edge_norm'])}, {fmt(row['dg_rank_pct_norm'])}, " \
                       f"{fmt(row['field_strength_norm'])}, " \
                       f"{fmt(row['open_odds'])}, {fmt(row['close_odds'])}, " \
                       f"{fmt(row['odds_used'])}, {fmt(row['implied_prob'])}, " \
                       f"{fmt(row['dg_prob'])}, {fmt(row['bet_outcome'])})"

            values.append(value_str)

        insert_stmt = "INSERT INTO backtest_features " \
                     "(event_id, event_name, event_date, year, dg_id, player_name, market, " \
                     "value_edge_norm, dg_rank_pct_norm, field_strength_norm, " \
                     "open_odds, close_odds, odds_used, implied_prob, dg_prob, bet_outcome) VALUES \n"

        insert_stmt += ",\n".join(values) + ";"
        inserts.append(insert_stmt)

    return "\n\n".join(inserts)


def ml_coefficients_to_sql(coefficients_path: str) -> str:
    """
    Convert ML coefficients JSON to SQL INSERT statements.

    Args:
        coefficients_path: Path to ml_coefficients.json

    Returns:
        SQL INSERT statements
    """
    print(f"Loading ML coefficients from {coefficients_path}...")

    with open(coefficients_path, 'r') as f:
        coefficients = json.load(f)

    inserts = ["\n-- Insert ML model coefficients"]

    values = []
    for market, data in coefficients.items():
        for feature_name, coefficient in data['coefficients'].items():
            values.append(f"('{market}', '{feature_name}', {coefficient})")

    insert_stmt = "INSERT INTO ml_model (market, feature_name, coefficient) VALUES \n"
    insert_stmt += ",\n".join(values) + ";"

    inserts.append(insert_stmt)

    print(f"Exported coefficients for {len(coefficients)} markets")

    return "\n".join(inserts)


def export_to_d1(features_path: str, coefficients_path: str, output_path: str):
    """
    Main export function: create complete D1 SQL file.

    Args:
        features_path: Path to features.csv
        coefficients_path: Path to ml_coefficients.json
        output_path: Output path for backtest_data.sql
    """
    print("="*60)
    print("Exporting data to Cloudflare D1 format")
    print("="*60)

    # Load features
    df = pd.read_csv(features_path)
    print(f"Loaded {len(df)} feature records")

    # Generate SQL file
    with open(output_path, 'w') as f:
        # Schema
        f.write(create_d1_schema())
        f.write("\n\n")

        # Features
        f.write(features_to_sql_inserts(df))
        f.write("\n\n")

        # ML coefficients
        if Path(coefficients_path).exists():
            f.write(ml_coefficients_to_sql(coefficients_path))
        else:
            print(f"WARNING: ML coefficients not found at {coefficients_path}, skipping")

    print(f"\n✓ D1 export complete: {output_path}")

    # Show file size
    file_size_mb = Path(output_path).stat().st_size / (1024 * 1024)
    print(f"  File size: {file_size_mb:.2f} MB")


if __name__ == "__main__":
    project_root = Path(__file__).parent.parent.parent
    features_path = project_root / "data" / "features.csv"
    coefficients_path = project_root / "data" / "ml_coefficients.json"
    output_path = project_root / "data" / "backtest_data.sql"

    if not features_path.exists():
        print(f"ERROR: Features file not found at {features_path}")
        print("Run features.py first to generate the features dataset")
        exit(1)

    export_to_d1(str(features_path), str(coefficients_path), str(output_path))
