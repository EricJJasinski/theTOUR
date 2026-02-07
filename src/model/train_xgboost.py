"""
Walk-Forward Training with XGBoost Ensemble Model

Trains XGBoost with ALL features (alpha + advanced) using walk-forward validation.
XGBoost captures non-linear feature interactions automatically.

Usage:
    python -m src.model.train_xgboost
"""

import json
import pandas as pd
import numpy as np
from pathlib import Path
import xgboost as xgb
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
    """Train XGBoost with advanced features using walk-forward validation."""
    print("=" * 60)
    print("WALK-FORWARD TRAINING: XGBOOST ENSEMBLE")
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
    
    # Filter to records with all alpha features
    complete_mask = df[alpha_features].notna().all(axis=1) & df['bet_outcome'].notna()
    df_complete = df[complete_mask].copy()
    df_complete['bet_outcome'] = df_complete['bet_outcome'].astype(int)
    
    print(f"Records with complete alpha features: {len(df_complete):,}")
    
    # Define walk-forward folds
    folds = [
        {'train_years': [2020, 2021], 'test_year': 2022},
        {'train_years': [2020, 2021, 2022], 'test_year': 2023},
        {'train_years': [2020, 2021, 2022, 2023], 'test_year': 2024},
        {'train_years': [2020, 2021, 2022, 2023, 2024], 'test_year': 2025},
    ]
    
    markets = ['win', 'top_5', 'top_10', 'top_20', 'make_cut']
    
    all_results = {}
    all_feature_importance = {}
    
    for market in markets:
        print(f"\n{'=' * 60}")
        print(f"MARKET: {market.upper()}")
        print(f"{'=' * 60}")
        
        market_data = df_complete[df_complete['market'] == market].copy()
        print(f"Records for {market}: {len(market_data):,}")
        
        fold_results = []
        fold_importance = []
        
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
            
            # Prepare features (fill NaNs with median)
            X_train = train_data[all_features].copy()
            X_test = test_data[all_features].copy()
            
            for feat in advanced_features:
                if feat in X_train.columns:
                    median_val = X_train[feat].median()
                    X_train[feat] = X_train[feat].fillna(median_val)
                    X_test[feat] = X_test[feat].fillna(median_val)
            
            X_train = X_train.values
            y_train = train_data['bet_outcome'].values
            X_test = X_test.values
            y_test = test_data['bet_outcome'].values
            
            # Calculate class imbalance weight
            n_positive = y_train.sum()
            n_negative = len(y_train) - n_positive
            scale_pos_weight = n_negative / n_positive if n_positive > 0 else 1.0
            
            # Train XGBoost model
            params = {
                'objective': 'binary:logistic',
                'scale_pos_weight': scale_pos_weight,
                'max_depth': 5,
                'learning_rate': 0.1,
                'n_estimators': 100,
                'eval_metric': 'auc',
                'random_state': 42,
                'subsample': 0.8,
                'colsample_bytree': 0.8
            }
            
            model = xgb.XGBClassifier(**params)
            model.fit(
                X_train, y_train,
                eval_set=[(X_test, y_test)],
                verbose=False
            )
            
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
            
            # Get feature importance
            importance_dict = dict(zip(all_features, model.feature_importances_))
            fold_importance.append({
                'fold': fold_num,
                'test_year': test_year,
                **importance_dict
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
            
            # Show top 5 feature importance
            print(f"    Top 5 feature importance:")
            sorted_importance = sorted(importance_dict.items(), key=lambda x: x[1], reverse=True)[:5]
            for feat, imp in sorted_importance:
                print(f"      {feat:30s}: {imp:.4f}")
        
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
            all_feature_importance[market] = fold_importance
    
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
        'feature_importance': all_feature_importance
    }


if __name__ == "__main__":
    features_path = Path(__file__).parent.parent.parent / "data" / "features_advanced.csv"
    output_path = Path(__file__).parent.parent.parent / "data" / "xgboost_results.json"
    importance_path = Path(__file__).parent.parent.parent / "data" / "xgboost_feature_importance.json"
    
    results = train_walk_forward(str(features_path))
    
    # Save results
    with open(output_path, 'w') as f:
        json.dump(results['results'], f, indent=2, default=str)
    
    with open(importance_path, 'w') as f:
        json.dump(results['feature_importance'], f, indent=2, default=str)
    
    print(f"\n✓ Results saved to {output_path}")
    print(f"✓ Feature importance saved to {importance_path}")
