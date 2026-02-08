"""
Build current-week board data and model artifacts for the web UI.

This script:
1) Loads deduplicated advanced features for training data
2) Chooses a board event using this priority:
   a) active tournament with live odds/predictions
   b) next upcoming tournament with available odds/predictions
   c) latest historical tournament (fallback)
3) Trains three models per market on strictly prior historical rows
4) Predicts probabilities for board rows
5) Writes board + artifact files for API/UI consumption

Usage:
    python -m src.model.build_weekly_board
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
import warnings

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

try:
    import xgboost as xgb
except Exception:  # pragma: no cover - runtime fallback
    xgb = None


ROOT = Path(__file__).parent.parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "golf_betting.db"

ALPHA_FEATURES = [
    "value_edge_norm",
    "sg_total_5_norm",
    "sg_trend_norm",
    "sg_putt_hot_norm",
    "field_strength_norm",
]

ADVANCED_FEATURES = [
    "sg_peak_5_norm",
    "sg_volatility_norm",
    "sg_weighted_recent_norm",
    "course_history_sg_norm",
    "course_fit_score_norm",
    "closing_ability_norm",
]

ALL_FEATURES = ALPHA_FEATURES + ADVANCED_FEATURES
MARKETS = ["win", "top_5", "top_10", "top_20", "make_cut"]
ACTIVE_STATUSES = {"active", "in_progress", "live", "ongoing"}
COMPLETED_STATUSES = {"completed", "final", "finished"}

# Numerical warnings from linear algebra on sparse/imbalanced markets are noisy
# and non-fatal for this artifact generation step.
warnings.filterwarnings("ignore", category=RuntimeWarning)


def sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -50, 50)))


def american_to_prob(odds: pd.Series) -> pd.Series:
    odds = pd.to_numeric(odds, errors="coerce")
    result = pd.Series(index=odds.index, dtype=float)
    positive_mask = odds > 0
    negative_mask = odds < 0
    result[positive_mask] = 100 / (odds[positive_mask] + 100)
    result[negative_mask] = abs(odds[negative_mask]) / (abs(odds[negative_mask]) + 100)
    return result


def fit_alpha_lr(train_df: pd.DataFrame) -> tuple[LogisticRegression | None, dict[str, float], float]:
    train = train_df[train_df[ALPHA_FEATURES].notna().all(axis=1) & train_df["bet_outcome"].notna()].copy()
    if len(train) < 100 or train["bet_outcome"].nunique() < 2:
        return None, {f: 0.0 for f in ALPHA_FEATURES}, 0.0

    X = train[ALPHA_FEATURES].values
    y = train["bet_outcome"].astype(int).values
    model = LogisticRegression(
        penalty="l2",
        C=1.0,
        class_weight="balanced",
        max_iter=1000,
        random_state=42,
    )
    model.fit(X, y)
    weights = dict(zip(ALPHA_FEATURES, [float(v) for v in model.coef_[0]]))
    intercept = float(model.intercept_[0])
    return model, weights, intercept


def fit_advanced_lr(train_df: pd.DataFrame) -> tuple[LogisticRegression | None, dict[str, float], float, dict[str, float]]:
    train = train_df[train_df[ALPHA_FEATURES].notna().all(axis=1) & train_df["bet_outcome"].notna()].copy()
    if len(train) < 100 or train["bet_outcome"].nunique() < 2:
        return None, {f: 0.0 for f in ALL_FEATURES}, 0.0, {f: 0.5 for f in ADVANCED_FEATURES}

    medians = {}
    for f in ADVANCED_FEATURES:
        if f in train.columns:
            med = train[f].median()
            medians[f] = 0.5 if pd.isna(med) else float(med)
        else:
            medians[f] = 0.5

    X = train[ALL_FEATURES].copy()
    for f in ADVANCED_FEATURES:
        X[f] = X[f].fillna(medians[f])

    y = train["bet_outcome"].astype(int).values
    model = LogisticRegression(
        penalty="l2",
        C=1.0,
        class_weight="balanced",
        max_iter=1000,
        random_state=42,
    )
    model.fit(X.values, y)

    weights = dict(zip(ALL_FEATURES, [float(v) for v in model.coef_[0]]))
    intercept = float(model.intercept_[0])
    return model, weights, intercept, medians


def fit_xgboost(train_df: pd.DataFrame) -> tuple[object | None, dict[str, float], dict[str, float]]:
    if xgb is None:
        return None, {f: 1.0 / len(ALL_FEATURES) for f in ALL_FEATURES}, {f: 0.5 for f in ADVANCED_FEATURES}

    train = train_df[train_df[ALPHA_FEATURES].notna().all(axis=1) & train_df["bet_outcome"].notna()].copy()
    if len(train) < 100 or train["bet_outcome"].nunique() < 2:
        return None, {f: 1.0 / len(ALL_FEATURES) for f in ALL_FEATURES}, {f: 0.5 for f in ADVANCED_FEATURES}

    medians = {}
    for f in ADVANCED_FEATURES:
        if f in train.columns:
            med = train[f].median()
            medians[f] = 0.5 if pd.isna(med) else float(med)
        else:
            medians[f] = 0.5

    X = train[ALL_FEATURES].copy()
    for f in ADVANCED_FEATURES:
        X[f] = X[f].fillna(medians[f])

    y = train["bet_outcome"].astype(int).values
    n_pos = int(y.sum())
    n_neg = int(len(y) - n_pos)
    scale_pos_weight = (n_neg / n_pos) if n_pos > 0 else 1.0

    model = xgb.XGBClassifier(
        objective="binary:logistic",
        scale_pos_weight=scale_pos_weight,
        max_depth=5,
        learning_rate=0.1,
        n_estimators=150,
        eval_metric="auc",
        random_state=42,
        subsample=0.8,
        colsample_bytree=0.8,
    )
    model.fit(X.values, y, verbose=False)

    imp = model.feature_importances_
    imp_sum = float(np.sum(np.abs(imp)))
    if imp_sum == 0:
        weights = {f: 1.0 / len(ALL_FEATURES) for f in ALL_FEATURES}
    else:
        weights = {f: float(v / imp_sum) for f, v in zip(ALL_FEATURES, imp)}

    return model, weights, medians


def build_live_candidates(train_df: pd.DataFrame) -> tuple[pd.DataFrame, dict | None]:
    if not DB_PATH.exists():
        return pd.DataFrame(), None

    conn = sqlite3.connect(DB_PATH)
    try:
        has_live_leaderboard = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='live_leaderboard'"
            ).fetchone()
        )

        leaderboard_select = (
            """
              lb.leaderboard_position,
              lb.leaderboard_score_to_par,
              lb.leaderboard_round_status,
              lb.source_ts AS leaderboard_source_ts
            """
            if has_live_leaderboard
            else """
              NULL AS leaderboard_position,
              NULL AS leaderboard_score_to_par,
              NULL AS leaderboard_round_status,
              NULL AS leaderboard_source_ts
            """
        )
        leaderboard_join = (
            """
            LEFT JOIN live_leaderboard lb
              ON mo.event_id = lb.event_id
             AND mo.year = lb.year
             AND mo.dg_id = lb.dg_id
            """
            if has_live_leaderboard
            else ""
        )

        query = f"""
            SELECT
              mo.event_id,
              mo.year,
              COALESCE(t.event_name, mo.player_name) AS event_name,
              t.start_date,
              t.status,
              mo.dg_id,
              COALESCE(mo.player_name, dp.player_name) AS player_name,
              mo.market,
              mo.open_odds,
              mo.close_odds,
              COALESCE(mo.close_time, mo.open_time) AS odds_source_ts,
              COALESCE(mo.close_odds, mo.open_odds) AS odds_used,
              dp.win_prob,
              dp.top_5_prob,
              dp.top_10_prob,
              dp.top_20_prob,
              dp.make_cut_prob,
              {leaderboard_select}
            FROM market_odds mo
            JOIN dg_predictions dp
              ON mo.event_id = dp.event_id
             AND mo.year = dp.year
             AND mo.dg_id = dp.dg_id
            LEFT JOIN tournaments t
              ON mo.event_id = t.event_id
             AND mo.year = t.season
            {leaderboard_join}
            WHERE mo.book = 'draftkings'
              AND mo.year >= CAST(strftime('%Y', 'now') AS INTEGER)
            """
        live = pd.read_sql_query(query, conn)
    finally:
        conn.close()

    if live.empty:
        return pd.DataFrame(), None

    # Keep only expected markets
    live = live[live["market"].isin(MARKETS)].copy()
    if live.empty:
        return pd.DataFrame(), None

    market_to_pred = {
        "win": "win_prob",
        "top_5": "top_5_prob",
        "top_10": "top_10_prob",
        "top_20": "top_20_prob",
        "make_cut": "make_cut_prob",
    }
    live["dg_prob"] = live.apply(lambda r: r.get(market_to_pred.get(r["market"], "win_prob"), np.nan), axis=1)
    live["implied_prob"] = american_to_prob(live["odds_used"])
    live["value_edge_norm"] = (live["dg_prob"] - live["implied_prob"] + 0.5).clip(0, 1)

    # Normalize status and dates for active/upcoming selection.
    live["status_norm"] = live["status"].astype(str).str.lower().str.strip()
    live["start_date_ts"] = pd.to_datetime(live["start_date"], errors="coerce", utc=True)
    recent_start = pd.Timestamp.now(tz="UTC").normalize() - pd.Timedelta(days=6)
    likely_active_by_date = (
        (~live["status_norm"].isin(COMPLETED_STATUSES))
        & live["start_date_ts"].notna()
        & (live["start_date_ts"] <= pd.Timestamp.now(tz="UTC").normalize() + pd.Timedelta(days=1))
        & (live["start_date_ts"] >= recent_start)
    )
    live["leaderboard_live_available"] = live["status_norm"].isin(ACTIVE_STATUSES) | likely_active_by_date

    # Product requirement: non-active events should explicitly show leaderboard
    # unavailable state instead of historical/final rows.
    for col in [
        "leaderboard_position",
        "leaderboard_score_to_par",
        "leaderboard_round_status",
        "leaderboard_source_ts",
    ]:
        if col in live.columns:
            live.loc[~live["leaderboard_live_available"], col] = np.nan

    event_keys = live[["event_id", "year", "event_name", "start_date", "start_date_ts", "status_norm"]].drop_duplicates()
    today = pd.Timestamp.now(tz="UTC").normalize()

    active_events = event_keys[event_keys["status_norm"].isin(ACTIVE_STATUSES)]
    if active_events.empty:
        likely_active_events = event_keys[
            (~event_keys["status_norm"].isin(COMPLETED_STATUSES))
            & event_keys["start_date_ts"].notna()
            & (event_keys["start_date_ts"] <= today + pd.Timedelta(days=1))
            & (event_keys["start_date_ts"] >= (today - pd.Timedelta(days=6)))
        ]
        if not likely_active_events.empty:
            active_events = likely_active_events
    if not active_events.empty:
        chosen = active_events.sort_values(["start_date_ts", "year", "event_id"], na_position="last").iloc[0]
        selection_mode = "active"
    else:
        upcoming = event_keys[event_keys["start_date_ts"].notna() & (event_keys["start_date_ts"] >= today)]
        if not upcoming.empty:
            chosen = upcoming.sort_values(["start_date_ts", "year", "event_id"]).iloc[0]
            selection_mode = "next"
        else:
            # No active/upcoming event in currently available odds snapshot;
            # use latest event available in current-season live data.
            chosen = event_keys.sort_values(["start_date_ts", "year", "event_id"], na_position="last").iloc[-1]
            selection_mode = "latest_current_season_available"

    # Include all events for the selected season so UI can switch tournaments.
    board = live[live["year"] == chosen["year"]].copy()

    # Attach player's latest historical feature profile.
    latest_player = (
        train_df.sort_values(["event_sort_key", "market"])  # deterministic
        .drop_duplicates(["dg_id"], keep="last")
        [["dg_id", "sg_total_5_norm", "sg_trend_norm", "sg_putt_hot_norm", "field_strength_norm", *ADVANCED_FEATURES]]
    )
    board = board.merge(latest_player, on="dg_id", how="left")

    # Compute event-level field strength from win probs and map using historical normalization band.
    event_strength = (
        board.groupby(["event_id", "year"])["win_prob"]
        .apply(lambda s: s.dropna().nlargest(min(30, s.notna().sum())).mean() if s.notna().any() else np.nan)
        .rename("field_strength_raw_live")
        .reset_index()
    )
    board = board.merge(event_strength, on=["event_id", "year"], how="left")

    fs_min = train_df["field_strength_raw"].min() if "field_strength_raw" in train_df.columns else np.nan
    fs_max = train_df["field_strength_raw"].max() if "field_strength_raw" in train_df.columns else np.nan
    if pd.notna(fs_min) and pd.notna(fs_max) and fs_max > fs_min:
        board["field_strength_norm"] = 1 - ((board["field_strength_raw_live"] - fs_min) / (fs_max - fs_min))
    else:
        board["field_strength_norm"] = 0.5
    board["field_strength_norm"] = board["field_strength_norm"].fillna(0.5).clip(0, 1)

    # Fill alpha features
    for col in ALPHA_FEATURES:
        if col not in board.columns:
            board[col] = np.nan
        col_med = train_df[col].median() if col in train_df.columns else np.nan
        board[col] = board[col].fillna(0.5 if pd.isna(col_med) else col_med)

    # Build/fill advanced features with robust defaults.
    if "sg_peak_5_norm" not in board.columns:
        board["sg_peak_5_norm"] = board["sg_total_5_norm"]
    board["sg_peak_5_norm"] = board["sg_peak_5_norm"].fillna(board["sg_total_5_norm"])

    if "sg_volatility_norm" not in board.columns:
        board["sg_volatility_norm"] = (board["sg_trend_norm"] - 0.5).abs() * 2
    board["sg_volatility_norm"] = board["sg_volatility_norm"].fillna((board["sg_trend_norm"] - 0.5).abs() * 2)

    if "sg_weighted_recent_norm" not in board.columns:
        board["sg_weighted_recent_norm"] = 0.7 * board["sg_total_5_norm"] + 0.3 * board["sg_trend_norm"]
    board["sg_weighted_recent_norm"] = board["sg_weighted_recent_norm"].fillna(
        0.7 * board["sg_total_5_norm"] + 0.3 * board["sg_trend_norm"]
    )

    if "course_history_sg_norm" not in board.columns:
        board["course_history_sg_norm"] = board["sg_total_5_norm"]
    board["course_history_sg_norm"] = board["course_history_sg_norm"].fillna(board["sg_total_5_norm"])

    if "course_fit_score_norm" not in board.columns:
        board["course_fit_score_norm"] = 0.5 * board["sg_total_5_norm"] + 0.5 * board["field_strength_norm"]
    board["course_fit_score_norm"] = board["course_fit_score_norm"].fillna(
        0.5 * board["sg_total_5_norm"] + 0.5 * board["field_strength_norm"]
    )

    if "closing_ability_norm" not in board.columns:
        board["closing_ability_norm"] = 0.6 * board["sg_total_5_norm"] + 0.4 * board["sg_trend_norm"]
    board["closing_ability_norm"] = board["closing_ability_norm"].fillna(
        0.6 * board["sg_total_5_norm"] + 0.4 * board["sg_trend_norm"]
    )

    # Hard fallback for any remaining NaNs.
    for col in ALL_FEATURES:
        med = train_df[col].median() if col in train_df.columns else np.nan
        board[col] = board[col].fillna(0.5 if pd.isna(med) else med)

    board = board[
        [
            "event_id",
            "year",
            "event_name",
            "start_date",
            "dg_id",
            "player_name",
            "leaderboard_position",
            "leaderboard_score_to_par",
            "leaderboard_round_status",
            "leaderboard_source_ts",
            "odds_source_ts",
            "market",
            "odds_used",
            "implied_prob",
            *ALL_FEATURES,
        ]
    ].copy()

    current_event_rows = live[
        (live["event_id"] == chosen["event_id"]) & (live["year"] == chosen["year"])
    ].copy()
    current_odds_ts = None
    current_leaderboard_ts = None
    has_live_leaderboard = False
    if not current_event_rows.empty:
        odds_ts_series = current_event_rows["odds_source_ts"] if "odds_source_ts" in current_event_rows.columns else pd.Series(dtype=str)
        leaderboard_ts_series = (
            current_event_rows["leaderboard_source_ts"]
            if "leaderboard_source_ts" in current_event_rows.columns
            else pd.Series(dtype=str)
        )
        current_odds_ts = None if odds_ts_series.dropna().empty else str(odds_ts_series.dropna().max())
        current_leaderboard_ts = (
            None if leaderboard_ts_series.dropna().empty else str(leaderboard_ts_series.dropna().max())
        )
        has_live_leaderboard = bool(
            current_event_rows["leaderboard_position"].notna().any()
            or current_event_rows["leaderboard_score_to_par"].notna().any()
            or current_event_rows["leaderboard_round_status"].notna().any()
        )

    event_info = {
        "event_id": int(chosen["event_id"]),
        "year": int(chosen["year"]),
        "event_name": str(chosen["event_name"]),
        "start_date": None if pd.isna(chosen["start_date"]) else str(chosen["start_date"]),
        "selection_mode": selection_mode,
        "odds_source_ts": current_odds_ts,
        "leaderboard_source_ts": current_leaderboard_ts,
        "has_live_leaderboard": has_live_leaderboard,
    }
    return board, event_info


def main() -> int:
    features_path = DATA_DIR / "features_advanced.csv"
    board_out = DATA_DIR / "current_week_board.csv"
    artifact_out = DATA_DIR / "model_artifacts.json"

    if not features_path.exists():
        raise FileNotFoundError(f"Missing {features_path}")

    df = pd.read_csv(features_path)
    df = df.replace([np.inf, -np.inf], np.nan)

    # Remove duplicate keys to guarantee deterministic training/inference.
    key_cols = ["event_id", "year", "dg_id", "market"]
    before = len(df)
    df = df.drop_duplicates(key_cols, keep="last").copy()
    after = len(df)
    if after != before:
        print(f"Dropped {before - after:,} duplicate rows before model fitting")

    df["event_sort_key"] = df["year"].fillna(0).astype(int) * 10000 + df["event_id"].fillna(0).astype(int)

    # Try live/upcoming board from current odds feed first.
    board_df, current_event = build_live_candidates(df)
    if board_df.empty:
        # Historical fallback.
        event_cols = ["event_id", "year", "event_name", "start_date"]
        event_keys = df[event_cols].drop_duplicates().sort_values(["year", "event_id"])
        chosen = event_keys.iloc[-1]

        current_event = {
            "event_id": int(chosen["event_id"]),
            "year": int(chosen["year"]),
            "event_name": str(chosen["event_name"]),
            "start_date": None if pd.isna(chosen["start_date"]) else str(chosen["start_date"]),
            "selection_mode": "historical_fallback",
            "odds_source_ts": None,
            "leaderboard_source_ts": None,
            "has_live_leaderboard": False,
        }

        current_key = int(chosen["year"] * 10000 + chosen["event_id"])
        board_df = df[df["event_sort_key"] == current_key].copy()
        board_df["leaderboard_position"] = np.nan
        board_df["leaderboard_score_to_par"] = np.nan
        board_df["leaderboard_round_status"] = np.nan
        board_df["leaderboard_source_ts"] = np.nan
        board_df["odds_source_ts"] = np.nan
        board_df = board_df[
            [
                "event_id",
                "year",
                "event_name",
                "start_date",
                "dg_id",
                "player_name",
                "leaderboard_position",
                "leaderboard_score_to_par",
                "leaderboard_round_status",
                "leaderboard_source_ts",
                "odds_source_ts",
                "market",
                "odds_used",
                "implied_prob",
                *ALL_FEATURES,
            ]
        ].copy()

    current_key = int(current_event["year"] * 10000 + current_event["event_id"])
    train_df = df[df["event_sort_key"] < current_key].copy()
    if train_df.empty:
        train_df = df.copy()

    board_df["prob_alpha_lr"] = np.nan
    board_df["prob_advanced_lr"] = np.nan
    board_df["prob_xgboost"] = np.nan

    artifacts: dict[str, object] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "current_event": current_event,
        "models": {
            "alpha_lr": {
                "display_name": "Alpha LR",
                "probability_column": "prob_alpha_lr",
                "factors": ALPHA_FEATURES,
            },
            "advanced_lr": {
                "display_name": "Advanced LR",
                "probability_column": "prob_advanced_lr",
                "factors": ALL_FEATURES,
            },
            "xgboost": {
                "display_name": "XGBoost",
                "probability_column": "prob_xgboost",
                "factors": ALL_FEATURES,
            },
        },
        "markets": {},
    }

    for market in MARKETS:
        market_train = train_df[train_df["market"] == market].copy()
        market_board_idx = board_df[board_df["market"] == market].index
        market_board = board_df.loc[market_board_idx].copy()

        if market_board.empty:
            continue

        alpha_model, alpha_weights, alpha_intercept = fit_alpha_lr(market_train)
        adv_model, adv_weights, adv_intercept, adv_medians = fit_advanced_lr(market_train)
        xgb_model, xgb_weights, xgb_medians = fit_xgboost(market_train)

        feature_fill = {}
        for f in ALL_FEATURES:
            if f in market_train.columns:
                med = market_train[f].median()
                feature_fill[f] = 0.5 if pd.isna(med) else float(med)
            else:
                feature_fill[f] = 0.5

        # Alpha LR predictions
        if alpha_model is not None:
            X_alpha = market_board[ALPHA_FEATURES].fillna(0.5).values
            board_df.loc[market_board_idx, "prob_alpha_lr"] = alpha_model.predict_proba(X_alpha)[:, 1]
        else:
            board_df.loc[market_board_idx, "prob_alpha_lr"] = 0.5

        # Advanced LR predictions
        X_adv = market_board[ALL_FEATURES].copy()
        for f in ALL_FEATURES:
            fallback = feature_fill.get(f, 0.5)
            if f in ADVANCED_FEATURES:
                fallback = adv_medians.get(f, fallback)
            X_adv[f] = X_adv[f].fillna(fallback)
        if adv_model is not None:
            board_df.loc[market_board_idx, "prob_advanced_lr"] = adv_model.predict_proba(X_adv.values)[:, 1]
        else:
            z = np.zeros(len(X_adv))
            for f in ALL_FEATURES:
                z += X_adv[f].fillna(0.5).values * adv_weights.get(f, 0.0)
            board_df.loc[market_board_idx, "prob_advanced_lr"] = sigmoid(z)

        # XGBoost predictions
        X_xgb = market_board[ALL_FEATURES].copy()
        for f in ALL_FEATURES:
            fallback = feature_fill.get(f, 0.5)
            if f in ADVANCED_FEATURES:
                fallback = xgb_medians.get(f, fallback)
            X_xgb[f] = X_xgb[f].fillna(fallback)
        if xgb_model is not None:
            board_df.loc[market_board_idx, "prob_xgboost"] = xgb_model.predict_proba(X_xgb.values)[:, 1]
        else:
            z = np.zeros(len(X_xgb))
            for f in ALL_FEATURES:
                z += X_xgb[f].fillna(0.5).values * xgb_weights.get(f, 0.0)
            board_df.loc[market_board_idx, "prob_xgboost"] = sigmoid(z)

        artifacts["markets"][market] = {
            "alpha_lr": {
                "intercept": alpha_intercept,
                "weights": alpha_weights,
            },
            "advanced_lr": {
                "intercept": adv_intercept,
                "weights": adv_weights,
            },
            "xgboost": {
                "intercept": 0.0,
                "weights": xgb_weights,
            },
        }

    board_df = board_df.sort_values(["market", "player_name"]).reset_index(drop=True)
    board_df.to_csv(board_out, index=False)

    with open(artifact_out, "w") as f:
        json.dump(artifacts, f, indent=2)

    print(f"Wrote {board_out} ({len(board_df):,} rows)")
    print(f"Wrote {artifact_out}")
    print(f"Selected event mode: {current_event.get('selection_mode')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
