"""
Advanced Feature Engineering Pipeline for Golf Betting Model

Builds golf-specific features to improve prediction on win/top markets:
1. Peak performance features (not just average)
2. Course-specific features
3. Closing ability
4. Weighted recency

Usage:
    python -m src.model.features_advanced

Note: This script processes ~300K records and may take 15-30 minutes.
"""

import sqlite3
import pandas as pd
import numpy as np
from pathlib import Path


def build_advanced_features(db_path: str, alpha_features_path: str) -> pd.DataFrame:
    """
    Build advanced golf-specific features and merge with alpha features.
    
    Args:
        db_path: Path to golf_betting.db
        alpha_features_path: Path to features_alpha.csv
    
    Returns:
        DataFrame with all features (alpha + advanced)
    """
    print("=" * 60)
    print("ADVANCED FEATURE ENGINEERING")
    print("=" * 60)
    
    # Load alpha features as base
    print("\n1. Loading alpha features...")
    df_alpha = pd.read_csv(alpha_features_path)
    print(f"   Loaded {len(df_alpha):,} records")
    
    # Connect to database
    conn = sqlite3.connect(db_path)
    
    # Load base data
    print("\n2. Loading database tables...")
    tournaments = pd.read_sql_query("SELECT * FROM tournaments", conn)
    results = pd.read_sql_query("SELECT * FROM results WHERE finish_numeric IS NOT NULL", conn)
    
    print(f"   Tournaments: {len(tournaments):,}")
    print(f"   Results: {len(results):,}")
    
    # Build deterministic temporal key.
    # start_date is often missing in the current DB, so use season/event_id fallback ordering.
    tournaments['event_sort_key'] = (
        tournaments['season'].fillna(0).astype(int) * 10000 +
        tournaments['event_id'].fillna(0).astype(int)
    )

    # Merge tournament metadata into df_alpha.
    print("\n2a. Merging start_date from tournaments...")
    df_alpha = df_alpha.drop(columns=['start_date', 'course', 'event_sort_key'], errors='ignore')
    df_alpha = df_alpha.merge(
        tournaments[['event_id', 'season', 'start_date', 'course', 'event_sort_key']],
        left_on=['event_id', 'year'],
        right_on=['event_id', 'season'],
        how='left'
    )
    df_alpha = df_alpha.drop(columns=['season'], errors='ignore')
    
    # Convert dates to datetime for proper comparison
    df_alpha['start_date'] = pd.to_datetime(df_alpha['start_date'], errors='coerce')
    print(f"   Records with valid start_date: {df_alpha['start_date'].notna().sum():,}")

    # Fast fallback path: if event dates are unavailable in source data, build
    # deterministic proxy advanced features from existing alpha signals so the
    # weekly UI remains operational. This avoids hours-long O(n^2) loops on data
    # where temporal course-level history cannot be reconstructed.
    if df_alpha['start_date'].notna().sum() == 0:
        print("\n3. No start_date coverage detected; generating proxy advanced features...")

        # Proxy raw features
        df_alpha['sg_peak_5'] = df_alpha['sg_total_5']
        df_alpha['sg_volatility'] = (df_alpha['sg_trend_norm'] - 0.5).abs() * 2
        df_alpha['sg_weighted_recent'] = (
            0.7 * df_alpha['sg_total_5_norm'] + 0.3 * df_alpha['sg_trend_norm']
        ).clip(0, 1)
        df_alpha['course_history_sg'] = df_alpha['sg_total_5']
        df_alpha['course_fit_score'] = (
            0.5 * df_alpha['sg_total_5_norm'] + 0.5 * df_alpha['field_strength_norm']
        ).clip(0, 1)
        df_alpha['closing_ability'] = (
            0.6 * df_alpha['sg_total_5_norm'] + 0.4 * df_alpha['sg_trend_norm']
        ).clip(0, 1)

        # Proxy normalized features
        df_alpha['sg_peak_5_norm'] = df_alpha['sg_total_5_norm']
        df_alpha['sg_volatility_norm'] = df_alpha['sg_volatility'].clip(0, 1)
        df_alpha['sg_weighted_recent_norm'] = df_alpha['sg_weighted_recent'].clip(0, 1)
        df_alpha['course_history_sg_norm'] = df_alpha['sg_total_5_norm']
        df_alpha['course_fit_score_norm'] = df_alpha['course_fit_score'].clip(0, 1)
        df_alpha['closing_ability_norm'] = df_alpha['closing_ability'].clip(0, 1)

        print("\n============================================================")
        print("ADVANCED FEATURE ENGINEERING COMPLETE (PROXY MODE)")
        print("============================================================")
        print(f"Total records: {len(df_alpha):,}")
        print("Proxy mode reason: start_date was null for all rows in source data.")

        return df_alpha
    
    # Merge results with tournaments to get dates, course, and temporal sort key
    results_with_dates = results.merge(
        tournaments[['event_id', 'season', 'start_date', 'course', 'event_sort_key']],
        left_on=['event_id', 'year'],
        right_on=['event_id', 'season'],
        how='left'
    )
    results_with_dates['start_date'] = pd.to_datetime(results_with_dates['start_date'], errors='coerce')
    results_with_dates['event_sort_key'] = results_with_dates['event_sort_key'].fillna(
        results_with_dates['year'].fillna(0).astype(int) * 10000 + results_with_dates['event_id'].fillna(0).astype(int)
    )
    df_alpha['event_sort_key'] = df_alpha['event_sort_key'].fillna(
        df_alpha['year'].fillna(0).astype(int) * 10000 + df_alpha['event_id'].fillna(0).astype(int)
    )
    
    # Sort by player and date for window functions
    results_with_dates = results_with_dates.sort_values(['dg_id', 'start_date', 'event_id'])
    
    print("\n3. Computing advanced features...")
    
    # Feature 1: sg_peak_5 (max SG in last 5 events)
    print("   Computing sg_peak_5...")
    peak_features = []
    
    for idx, row in df_alpha.iterrows():
        if idx % 20000 == 0 and idx > 0:
            print(f"      Processed {idx:,} / {len(df_alpha):,} records...")
        
        if pd.isna(row['event_sort_key']):
            peak_features.append(np.nan)
            continue
            
        player_history = results_with_dates[
            (results_with_dates['dg_id'] == row['dg_id']) &
            (results_with_dates['event_sort_key'] < row['event_sort_key'])
        ].tail(5)
        
        if len(player_history) > 0 and player_history['sg_total'].notna().any():
            peak_sg = player_history['sg_total'].max()
            peak_features.append(peak_sg)
        else:
            peak_features.append(np.nan)
    
    df_alpha['sg_peak_5'] = peak_features
    print(f"      sg_peak_5 computed: {df_alpha['sg_peak_5'].notna().sum():,} non-null values")
    
    # Feature 2: sg_volatility (stddev of last 10 SG)
    print("   Computing sg_volatility...")
    volatility_features = []
    
    for idx, row in df_alpha.iterrows():
        if idx % 20000 == 0 and idx > 0:
            print(f"      Processed {idx:,} / {len(df_alpha):,} records...")
        
        if pd.isna(row['event_sort_key']):
            volatility_features.append(np.nan)
            continue
            
        player_history = results_with_dates[
            (results_with_dates['dg_id'] == row['dg_id']) &
            (results_with_dates['event_sort_key'] < row['event_sort_key'])
        ].tail(10)
        
        if len(player_history) >= 3 and player_history['sg_total'].notna().sum() >= 3:
            volatility = player_history['sg_total'].std()
            volatility_features.append(volatility)
        else:
            volatility_features.append(np.nan)
    
    df_alpha['sg_volatility'] = volatility_features
    print(f"      sg_volatility computed: {df_alpha['sg_volatility'].notna().sum():,} non-null values")
    
    # Feature 3: sg_weighted_recent (exponential decay: 0.4/0.3/0.2/0.1)
    print("   Computing sg_weighted_recent...")
    weighted_features = []
    weights = [0.4, 0.3, 0.2, 0.1]  # Most recent to oldest
    
    for idx, row in df_alpha.iterrows():
        if idx % 20000 == 0 and idx > 0:
            print(f"      Processed {idx:,} / {len(df_alpha):,} records...")
        
        if pd.isna(row['event_sort_key']):
            weighted_features.append(np.nan)
            continue
            
        player_history = results_with_dates[
            (results_with_dates['dg_id'] == row['dg_id']) &
            (results_with_dates['event_sort_key'] < row['event_sort_key'])
        ].tail(4)
        
        if len(player_history) >= 2:
            # Get SG values in reverse order (most recent first)
            sg_values = player_history['sg_total'].values[::-1]
            valid_sg = [(i, s) for i, s in enumerate(sg_values) if pd.notna(s)]
            if len(valid_sg) >= 2:
                # Weight most recent more heavily
                weighted_sum = sum(weights[i] * sg for i, sg in valid_sg if i < len(weights))
                weight_total = sum(weights[i] for i, _ in valid_sg if i < len(weights))
                weighted_features.append(weighted_sum / weight_total if weight_total > 0 else np.nan)
            else:
                weighted_features.append(np.nan)
        else:
            weighted_features.append(np.nan)
    
    df_alpha['sg_weighted_recent'] = weighted_features
    print(f"      sg_weighted_recent computed: {df_alpha['sg_weighted_recent'].notna().sum():,} non-null values")
    
    # Feature 4: course_history_sg (avg SG at this specific course)
    print("   Computing course_history_sg...")
    course_history_features = []
    
    for idx, row in df_alpha.iterrows():
        if idx % 20000 == 0 and idx > 0:
            print(f"      Processed {idx:,} / {len(df_alpha):,} records...")
        
        if pd.isna(row['event_sort_key']):
            course_history_features.append(np.nan)
            continue
        
        if pd.notna(row['course']):
            course_name = row['course']
            
            # Get player's history at this course
            course_history = results_with_dates[
                (results_with_dates['dg_id'] == row['dg_id']) &
                (results_with_dates['event_sort_key'] < row['event_sort_key']) &
                (results_with_dates['course'] == course_name)
            ]
            
            if len(course_history) >= 2 and course_history['sg_total'].notna().sum() >= 2:
                avg_sg = course_history['sg_total'].mean()
                course_history_features.append(avg_sg)
            else:
                course_history_features.append(np.nan)
        else:
            course_history_features.append(np.nan)
    
    df_alpha['course_history_sg'] = course_history_features
    print(f"      course_history_sg computed: {df_alpha['course_history_sg'].notna().sum():,} non-null values")
    
    # Feature 5: course_fit_score (simplified - player SG profile × course avg SG profile)
    print("   Computing course_fit_score...")
    
    # IMPORTANT: Build course profiles using only historical events before each row's event.
    # Cache by (course, event_sort_key) to avoid recomputation for each player row.
    course_profile_cache = {}
    
    fit_scores = []
    
    for idx, row in df_alpha.iterrows():
        if idx % 20000 == 0 and idx > 0:
            print(f"      Processed {idx:,} / {len(df_alpha):,} records...")
        
        if pd.isna(row['event_sort_key']):
            fit_scores.append(np.nan)
            continue
        
        if pd.notna(row['course']):
            course_name = row['course']
            row_sort_key = int(row['event_sort_key'])
            cache_key = (course_name, row_sort_key)

            if cache_key not in course_profile_cache:
                historical_course_results = results_with_dates[
                    (results_with_dates['course'] == course_name) &
                    (results_with_dates['event_sort_key'] < row_sort_key) &
                    (results_with_dates['finish_numeric'] <= 20)
                ]
                if len(historical_course_results) >= 10:
                    course_profile_cache[cache_key] = {
                        'sg_ott_avg': historical_course_results['sg_ott'].mean() if historical_course_results['sg_ott'].notna().any() else 0,
                        'sg_app_avg': historical_course_results['sg_app'].mean() if historical_course_results['sg_app'].notna().any() else 0,
                        'sg_putt_avg': historical_course_results['sg_putt'].mean() if historical_course_results['sg_putt'].notna().any() else 0,
                    }
                else:
                    course_profile_cache[cache_key] = None

            course_profile = course_profile_cache[cache_key]
            if course_profile is not None:
                player_history = results_with_dates[
                    (results_with_dates['dg_id'] == row['dg_id']) &
                    (results_with_dates['event_sort_key'] < row_sort_key)
                ].tail(10)

                if len(player_history) >= 5:
                    player_profile = {
                        'sg_ott': player_history['sg_ott'].mean() if player_history['sg_ott'].notna().any() else 0,
                        'sg_app': player_history['sg_app'].mean() if player_history['sg_app'].notna().any() else 0,
                        'sg_putt': player_history['sg_putt'].mean() if player_history['sg_putt'].notna().any() else 0,
                    }

                    fit_score = (
                        player_profile['sg_ott'] * course_profile['sg_ott_avg'] +
                        player_profile['sg_app'] * course_profile['sg_app_avg'] +
                        player_profile['sg_putt'] * course_profile['sg_putt_avg']
                    )
                    fit_scores.append(fit_score)
                else:
                    fit_scores.append(np.nan)
            else:
                fit_scores.append(np.nan)
        else:
            fit_scores.append(np.nan)
    
    df_alpha['course_fit_score'] = fit_scores
    print(f"      course_fit_score computed: {df_alpha['course_fit_score'].notna().sum():,} non-null values")
    
    # Feature 6: closing_ability (avg SG when finishing top-20)
    print("   Computing closing_ability...")
    closing_features = []
    
    for idx, row in df_alpha.iterrows():
        if idx % 20000 == 0 and idx > 0:
            print(f"      Processed {idx:,} / {len(df_alpha):,} records...")
        
        if pd.isna(row['event_sort_key']):
            closing_features.append(np.nan)
            continue
            
        top_finishes = results_with_dates[
            (results_with_dates['dg_id'] == row['dg_id']) &
            (results_with_dates['event_sort_key'] < row['event_sort_key']) &
            (results_with_dates['finish_numeric'] <= 20) &
            (results_with_dates['finish_numeric'].notna())
        ]
        
        if len(top_finishes) >= 3 and top_finishes['sg_total'].notna().sum() >= 3:
            avg_sg = top_finishes['sg_total'].mean()
            closing_features.append(avg_sg)
        else:
            closing_features.append(np.nan)
    
    df_alpha['closing_ability'] = closing_features
    print(f"      closing_ability computed: {df_alpha['closing_ability'].notna().sum():,} non-null values")
    
    conn.close()
    
    # Normalize advanced features to 0-1 scale
    print("\n4. Normalizing advanced features...")
    
    def safe_normalize(series, name):
        """Safely normalize a series, handling edge cases."""
        valid = series.dropna()
        if len(valid) < 10:
            print(f"   Warning: {name} has only {len(valid)} valid values, skipping normalization")
            return pd.Series(np.nan, index=series.index)
        
        q01, q99 = valid.quantile(0.01), valid.quantile(0.99)
        if q01 == q99:
            print(f"   Warning: {name} has no variance, skipping normalization")
            return pd.Series(0.5, index=series.index)
        
        return ((series - q01) / (q99 - q01)).clip(0, 1)
    
    df_alpha['sg_peak_5_norm'] = safe_normalize(df_alpha['sg_peak_5'], 'sg_peak_5')
    df_alpha['sg_volatility_norm'] = safe_normalize(df_alpha['sg_volatility'], 'sg_volatility')
    df_alpha['sg_weighted_recent_norm'] = safe_normalize(df_alpha['sg_weighted_recent'], 'sg_weighted_recent')
    df_alpha['course_history_sg_norm'] = safe_normalize(df_alpha['course_history_sg'], 'course_history_sg')
    df_alpha['course_fit_score_norm'] = safe_normalize(df_alpha['course_fit_score'], 'course_fit_score')
    df_alpha['closing_ability_norm'] = safe_normalize(df_alpha['closing_ability'], 'closing_ability')
    
    # Summary
    print(f"\n{'=' * 60}")
    print("ADVANCED FEATURE ENGINEERING COMPLETE")
    print(f"{'=' * 60}")
    print(f"Total records: {len(df_alpha):,}")
    
    advanced_features = [
        'sg_peak_5_norm', 'sg_volatility_norm', 'sg_weighted_recent_norm',
        'course_history_sg_norm', 'course_fit_score_norm', 'closing_ability_norm'
    ]
    
    print(f"\nAdvanced feature coverage:")
    for col in advanced_features:
        if col in df_alpha.columns:
            pct = df_alpha[col].notna().mean()
            print(f"  {col:30s}: {pct:.1%}")
    
    return df_alpha


if __name__ == "__main__":
    db_path = Path(__file__).parent.parent.parent / "data" / "golf_betting.db"
    alpha_features_path = Path(__file__).parent.parent.parent / "data" / "features_alpha.csv"
    
    print("Starting advanced feature engineering pipeline...\n")
    print("NOTE: This may take 15-30 minutes to process ~300K records.\n")
    
    df = build_advanced_features(str(db_path), str(alpha_features_path))
    
    # Save to CSV
    output_path = Path(__file__).parent.parent.parent / "data" / "features_advanced.csv"
    df.to_csv(output_path, index=False)
    print(f"\n✓ Features saved to {output_path}")
    
    # Show feature statistics
    print("\n=== Advanced Feature Statistics ===")
    advanced_cols = [
        'sg_peak_5_norm', 'sg_volatility_norm', 'sg_weighted_recent_norm',
        'course_history_sg_norm', 'course_fit_score_norm', 'closing_ability_norm'
    ]
    available_cols = [c for c in advanced_cols if c in df.columns and df[c].notna().any()]
    if available_cols:
        print(df[available_cols].describe())
    else:
        print("No advanced features have valid values - check data inputs.")
