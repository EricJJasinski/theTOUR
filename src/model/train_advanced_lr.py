"""
Walk-Forward Training for Advanced Features (Logistic Regression)

Trains logistic regression with ALL features (alpha + advanced) using walk-forward validation.
Compares to baseline alpha-only model.

Usage:
    python -m src.model.train_advanced_lr
"""

import json
import pandas as pd
import numpy as np
from pathlib import Path
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, roc_auc_score


def american_to_decimal(odds: float) -> float:
    """Convert American odds to decimal odds for profit calculation."""
    if odds > 0:
        return odds / 100
    else:
        return 100 / abs(odds)


def calculate_roi(df: pd.DataFrame, predictions: np.ndarray, threshold: float = 0.5) -> dict:
    """Calculate ROI for bets placed where model predicts positive outcome."""
    bet_mask = predictions >= threshold
    
    if bet_mask.sum() == 0:
        return {
            'n_bets': 0,
            'n_wins': 0,
            'total_wagered': 0,
            'profit': 0,
            'roi': 0
        }
    
    bets = df[bet_mask].copy()
    stake = 100
    n_bets = len(bets)
    n_wins = bets['bet_outcome'].sum()
    
    profit = 0
    for _, row in bets.iterrows():
        if row['bet_outcome'] == 1:
            profit += stake * american_to_decimal(row['odds_used'])
        else:
            profit -= stake
    
    total_wagered = n_bets * stake
    roi = (profit / total_wagered * 100) if total_wagered > 0 else 0
    
    return {
        'n_bets': n_bets,
        'n_wins': n_wins,
        'win_rate': n_wins / n_bets if n_bets > 0 else 0,
        'total_wagered': total_wagered,
        'profit': profit,
        'roi': roi
    }


def train_walk_forward(features_path: str) -> dict:
    """Train logistic regression with advanced features using walk-forward validation."""
    print("=" * 60)
    print("WALK-FORWARD TRAINING: ADVANCED FEATURES (LOGISTIC REGRESSION)")
    print("=" * 60)
    
    # Load features
    df = pd.read_csv(features_path)
    print(f"\nLoaded {len(df):,} feature records")
    
    # Define ALL features (alpha + advanced)
    alpha_features = [
        'value_edge_norm',
        'sg_total_5_norm',
        'sg_trend_norm',
        'sg_putt_hot_norm',
        'field_strength_norm'
    ]
    
    advanced_features = [
        'sg_peak_5_norm',
        'sg_volatility_norm',
        'sg_weighted_recent_norm',
        'course_history_sg_norm',
        'course_fit_score_norm',
        'closing_ability_norm'
    ]
    
    all_features = alpha_features + advanced_features
    
    # Filter to records with all alpha features (advanced may have NaNs)
    complete_mask = df[alpha_features].notna().all(axis=1) & df['bet_outcome'].notna()
    df_complete = df[complete_mask].copy()
    df_complete['bet_outcome'] = df_complete['bet_outcome'].astype(int)
    
    print(f"Records with complete alpha features: {len(df_complete):,}")
    
    # Check advanced feature coverage
    print(f"\nAdvanced feature coverage:")
    for feat in advanced_features:
        if feat in df_complete.columns:
            pct = df_complete[feat].notna().mean()
            print(f"  {feat:30s}: {pct:.1%}")
    
    # Define walk-forward folds
    folds = [
        {'train_years': [2020, 2021], 'test_year': 2022},
        {'train_years': [2020, 2021, 2022], 'test_year': 2023},
        {'train_years': [2020, 2021, 2022, 2023], 'test_year': 2024},
        {'train_years': [2020, 2021, 2022, 2023, 2024], 'test_year': 2025},
    ]
    
    markets = ['win', 'top_5', 'top_10', 'top_20', 'make_cut']
    
    all_results = {}
    all_coefficients = {}
    
    for market in markets:
        print(f"\n{'=' * 60}")
        print(f"MARKET: {market.upper()}")
        print(f"{'=' * 60}")
        
        market_data = df_complete[df_complete['market'] == market].copy()
        print(f"Records for {market}: {len(market_data):,}")
        
        fold_results = []
        fold_coefficients = []
        
        for fold_num, fold in enumerate(folds, 1):
            train_years = fold['train_years']
            test_year = fold['test_year']
            
            train_mask = market_data['year'].isin(train_years)
            test_mask = market_data['year'] == test_year
            
            train_data = market_data[train_mask]
            test_data = market_data[test_mask]
            
            if len(train_data) == 0 or len(test_data) == 0:
                print(f"  Fold {fold_num}: Skipped (no data)")
                continue
            
            # Use features that are available (fill NaNs with median)
            X_train = train_data[all_features].copy()
            X_test = test_data[all_features].copy()
            
            # Fill NaNs with median from training set
            for feat in advanced_features:
                if feat in X_train.columns:
                    median_val = X_train[feat].median()
                    X_train[feat] = X_train[feat].fillna(median_val)
                    X_test[feat] = X_test[feat].fillna(median_val)
            
            X_train = X_train.values
            y_train = train_data['bet_outcome'].values
            X_test = X_test.values
            y_test = test_data['bet_outcome'].values
            
            # Train model
            model = LogisticRegression(
                penalty='l2',
                C=1.0,
                class_weight='balanced',
                max_iter=1000,
                random_state=42
            )
            model.fit(X_train, y_train)
            
            # Predict
            y_pred_proba = model.predict_proba(X_test)[:, 1]
            y_pred = (y_pred_proba >= 0.5).astype(int)
            
            # Calculate metrics
            accuracy = accuracy_score(y_test, y_pred)
            try:
                roc_auc = roc_auc_score(y_test, y_pred_proba)
            except:
                roc_auc = 0.5
            
            # Calculate ROI
            roi_results = calculate_roi(test_data, y_pred_proba, threshold=0.5)
            
            # Store coefficients
            coef_dict = dict(zip(all_features, model.coef_[0]))
            fold_coefficients.append({
                'fold': fold_num,
                'test_year': test_year,
                'intercept': model.intercept_[0],
                **coef_dict
            })
            
            # Store results
            fold_result = {
                'fold': fold_num,
                'train_years': train_years,
                'test_year': test_year,
                'n_train': len(train_data),
                'n_test': len(test_data),
                'accuracy': accuracy,
                'roc_auc': roc_auc,
                'win_rate_actual': y_test.mean(),
                **roi_results
            }
            fold_results.append(fold_result)
            
            print(f"\n  Fold {fold_num}: Train {train_years} → Test {test_year}")
            print(f"    Train: {len(train_data):,} | Test: {len(test_data):,}")
            print(f"    Accuracy: {accuracy:.3f} | ROC AUC: {roc_auc:.3f}")
            print(f"    Bets: {roi_results['n_bets']} | Wins: {roi_results['n_wins']} | ROI: {roi_results['roi']:+.1f}%")
            
            # Show top 5 coefficients
            print(f"    Top 5 coefficients:")
            sorted_coefs = sorted(coef_dict.items(), key=lambda x: abs(x[1]), reverse=True)[:5]
            for feat, coef in sorted_coefs:
                print(f"      {feat:30s}: {coef:+.3f}")
        
        # Calculate average metrics
        if fold_results:
            avg_roc_auc = np.mean([r['roc_auc'] for r in fold_results])
            avg_roi = np.mean([r['roi'] for r in fold_results])
            total_bets = sum([r['n_bets'] for r in fold_results])
            total_wins = sum([r['n_wins'] for r in fold_results])
            
            print(f"\n  --- {market.upper()} SUMMARY ---")
            print(f"  Avg ROC AUC: {avg_roc_auc:.3f}")
            print(f"  Avg OOS ROI: {avg_roi:+.1f}%")
            print(f"  Total Bets: {total_bets} | Total Wins: {total_wins}")
            
            all_results[market] = {
                'folds': fold_results,
                'avg_roc_auc': avg_roc_auc,
                'avg_roi': avg_roi,
                'total_bets': total_bets,
                'total_wins': total_wins
            }
            all_coefficients[market] = fold_coefficients
    
    # Overall summary
    print(f"\n{'=' * 60}")
    print("OVERALL SUMMARY")
    print(f"{'=' * 60}")
    print(f"\n{'Market':<12} {'Avg ROC AUC':>12} {'Avg OOS ROI':>14} {'Total Bets':>12}")
    print("-" * 52)
    
    overall_roi = []
    for market in markets:
        if market in all_results:
            r = all_results[market]
            print(f"{market:<12} {r['avg_roc_auc']:>12.3f} {r['avg_roi']:>13.1f}% {r['total_bets']:>12}")
            overall_roi.append(r['avg_roi'])
    
    print("-" * 52)
    if overall_roi:
        print(f"{'AVERAGE':<12} {'':<12} {np.mean(overall_roi):>13.1f}%")
    
    return {
        'results': all_results,
        'coefficients': all_coefficients
    }


if __name__ == "__main__":
    features_path = Path(__file__).parent.parent.parent / "data" / "features_advanced.csv"
    output_path = Path(__file__).parent.parent.parent / "data" / "advanced_lr_results.json"
    
    results = train_walk_forward(str(features_path))
    
    # Save results
    with open(output_path, 'w') as f:
        json.dump(results, f, indent=2, default=str)
    
    print(f"\n✓ Results saved to {output_path}")
