"""
ML Model Training for Golf Betting

Trains a logistic regression model to predict bet outcomes.
Exports coefficients for use in Cloudflare Workers.
"""

import pandas as pd
import numpy as np
import json
from pathlib import Path
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.metrics import (
    accuracy_score, precision_score, recall_score,
    roc_auc_score, classification_report, confusion_matrix
)
from sklearn.preprocessing import StandardScaler
import warnings
warnings.filterwarnings('ignore')


def train_model_by_market(df: pd.DataFrame, market: str, test_size: float = 0.2, random_state: int = 42):
    """
    Train logistic regression model for a specific market.

    Args:
        df: Features dataframe
        market: Market to train on (win, top_5, top_10, top_20, make_cut)
        test_size: Fraction of data for testing
        random_state: Random seed for reproducibility

    Returns:
        dict with model, metrics, and feature importance
    """
    print(f"\n{'='*60}")
    print(f"Training model for market: {market.upper()}")
    print(f"{'='*60}")

    # Filter for market
    df_market = df[df['market'] == market].copy()

    # Feature columns (normalized) - 3 core features
    feature_cols = [
        'value_edge_norm',
        'dg_rank_pct_norm',
        'field_strength_norm'
    ]

    # Drop rows with missing features or outcome
    df_clean = df_market[feature_cols + ['bet_outcome']].dropna()

    # Ensure bet_outcome is integer (sklearn classifier requires discrete labels)
    df_clean['bet_outcome'] = df_clean['bet_outcome'].astype(int)

    print(f"Total records for {market}: {len(df_market)}")
    print(f"Records with complete features: {len(df_clean)}")
    print(f"Win rate: {df_clean['bet_outcome'].mean():.2%}")

    if len(df_clean) < 100:
        print(f"WARNING: Insufficient data for {market}, skipping...")
        return None

    # Split features and target
    X = df_clean[feature_cols]
    y = df_clean['bet_outcome']

    # Check if we have enough samples in each class for stratification
    min_class_count = y.value_counts().min()
    use_stratify = min_class_count >= 2

    if not use_stratify:
        print(f"WARNING: Not enough samples for stratification, using random split")

    # Train/test split
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=test_size, random_state=random_state,
        stratify=y if use_stratify else None
    )

    print(f"\nTrain size: {len(X_train)} | Test size: {len(X_test)}")

    # Train logistic regression
    # Note: Features already normalized 0-1, but standardization can still help
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train)
    X_test_scaled = scaler.transform(X_test)

    model = LogisticRegression(
        penalty='l2',
        C=1.0,
        solver='lbfgs',
        max_iter=1000,
        random_state=random_state,
        class_weight='balanced'  # Handle class imbalance
    )

    model.fit(X_train_scaled, y_train)

    # Predictions
    y_pred = model.predict(X_test_scaled)
    y_pred_proba = model.predict_proba(X_test_scaled)[:, 1]

    # Metrics
    accuracy = accuracy_score(y_test, y_pred)
    precision = precision_score(y_test, y_pred, zero_division=0)
    recall = recall_score(y_test, y_pred, zero_division=0)
    roc_auc = roc_auc_score(y_test, y_pred_proba)

    print(f"\n=== Model Performance ===")
    print(f"Accuracy:  {accuracy:.3f}")
    print(f"Precision: {precision:.3f}")
    print(f"Recall:    {recall:.3f}")
    print(f"ROC AUC:   {roc_auc:.3f}")

    print(f"\n=== Confusion Matrix ===")
    cm = confusion_matrix(y_test, y_pred)
    print(f"True Neg: {cm[0,0]:>5} | False Pos: {cm[0,1]:>5}")
    print(f"False Neg: {cm[1,0]:>5} | True Pos:  {cm[1,1]:>5}")

    print(f"\n=== Feature Importance (Coefficients) ===")
    coefficients = dict(zip(feature_cols, model.coef_[0]))
    for feat, coef in sorted(coefficients.items(), key=lambda x: abs(x[1]), reverse=True):
        print(f"{feat:25s}: {coef:+.4f}")

    # Calculate ROI on test set using Kelly Criterion style betting
    print(f"\n=== Backtest on Test Set ===")
    test_df = df_clean.loc[y_test.index].copy()
    test_df['predicted_prob'] = y_pred_proba

    # Simple strategy: bet when predicted prob > threshold
    threshold = 0.5
    test_df['should_bet'] = test_df['predicted_prob'] > threshold

    bets_made = test_df[test_df['should_bet']]
    if len(bets_made) > 0:
        total_wagered = len(bets_made) * 100  # $100 per bet
        wins = bets_made[bets_made['bet_outcome'] == 1]

        # Calculate profit from wins (need odds from parent df)
        # For now, estimate average odds return
        total_return = len(wins) * 100 * 5  # Rough estimate: 4:1 average
        profit = total_return - total_wagered
        roi = (profit / total_wagered) * 100

        print(f"Bets placed: {len(bets_made)}")
        print(f"Bets won: {len(wins)} ({len(wins)/len(bets_made):.2%})")
        print(f"Estimated ROI: {roi:+.1f}%")
    else:
        print("No bets passed threshold on test set")

    return {
        'model': model,
        'scaler': scaler,
        'feature_cols': feature_cols,
        'coefficients': coefficients,
        'metrics': {
            'accuracy': accuracy,
            'precision': precision,
            'recall': recall,
            'roc_auc': roc_auc
        },
        'market': market
    }


def train_all_markets(features_path: str, output_dir: str):
    """
    Train models for all markets and export coefficients.

    Args:
        features_path: Path to features.csv
        output_dir: Directory to save model outputs
    """
    print("Loading features dataset...")
    df = pd.read_csv(features_path)

    markets = ['win', 'top_5', 'top_10', 'top_20', 'make_cut']
    results = {}

    for market in markets:
        result = train_model_by_market(df, market)
        if result:
            results[market] = result

    # Export all model coefficients
    print(f"\n{'='*60}")
    print("Exporting model coefficients...")
    print(f"{'='*60}")

    output_path = Path(output_dir) / "ml_coefficients.json"

    coefficients_export = {}
    for market, result in results.items():
        coefficients_export[market] = {
            'coefficients': result['coefficients'],
            'metrics': result['metrics'],
            'feature_cols': result['feature_cols']
        }

    with open(output_path, 'w') as f:
        json.dump(coefficients_export, f, indent=2)

    print(f"Coefficients saved to {output_path}")

    # Summary table
    print(f"\n=== Model Summary ===")
    print(f"{'Market':<15} {'Accuracy':<10} {'ROC AUC':<10} {'Precision':<10} {'Recall':<10}")
    print("-" * 60)
    for market, result in results.items():
        m = result['metrics']
        print(f"{market:<15} {m['accuracy']:<10.3f} {m['roc_auc']:<10.3f} {m['precision']:<10.3f} {m['recall']:<10.3f}")

    return results


if __name__ == "__main__":
    # Paths
    project_root = Path(__file__).parent.parent.parent
    features_path = project_root / "data" / "features.csv"
    output_dir = project_root / "data"

    if not features_path.exists():
        print(f"ERROR: Features file not found at {features_path}")
        print("Run features.py first to generate the features dataset")
        exit(1)

    print("="*60)
    print("Golf Betting ML Model Training")
    print("="*60)

    results = train_all_markets(str(features_path), str(output_dir))

    print("\n✓ Training complete!")
