"""
Export weekly board + model artifacts to Cloudflare D1 SQL.

Inputs:
- data/current_week_board.csv
- data/model_artifacts.json

Output:
- data/weekly_board.sql

Usage:
    python -m src.model.export_weekly_d1
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).parent.parent.parent
DATA_DIR = ROOT / "data"

ALL_FEATURES = [
    "value_edge_norm",
    "sg_total_5_norm",
    "sg_trend_norm",
    "sg_putt_hot_norm",
    "field_strength_norm",
    "sg_peak_5_norm",
    "sg_volatility_norm",
    "sg_weighted_recent_norm",
    "course_history_sg_norm",
    "course_fit_score_norm",
    "closing_ability_norm",
]


def esc(val) -> str:
    if pd.isna(val):
        return "NULL"
    s = str(val).replace("'", "''")
    return f"'{s}'"


def num(val) -> str:
    if pd.isna(val):
        return "NULL"
    return str(float(val))


def text(val) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and pd.isna(val):
        return ""
    return str(val)


def create_schema() -> str:
    return """
DROP TABLE IF EXISTS weekly_meta;
DROP TABLE IF EXISTS model_registry;
DROP TABLE IF EXISTS factor_catalog;
DROP TABLE IF EXISTS model_factor_weights;
DROP TABLE IF EXISTS weekly_player_market_features;

CREATE TABLE weekly_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE model_registry (
    model_key TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    model_type TEXT NOT NULL,
    probability_column TEXT NOT NULL,
    active INTEGER NOT NULL
);

CREATE TABLE factor_catalog (
    factor_key TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    description TEXT NOT NULL,
    min_value REAL NOT NULL,
    max_value REAL NOT NULL,
    default_value REAL NOT NULL,
    sort_order INTEGER NOT NULL
);

CREATE TABLE model_factor_weights (
    model_key TEXT NOT NULL,
    market TEXT NOT NULL,
    factor_key TEXT NOT NULL,
    weight REAL NOT NULL,
    PRIMARY KEY (model_key, market, factor_key)
);

CREATE TABLE weekly_player_market_features (
    event_id INTEGER NOT NULL,
    year INTEGER NOT NULL,
    event_name TEXT,
    start_date TEXT,
    dg_id INTEGER NOT NULL,
    player_name TEXT NOT NULL,
    leaderboard_position TEXT,
    leaderboard_score_to_par TEXT,
    leaderboard_round_status TEXT,
    leaderboard_source_ts TEXT,
    odds_source_ts TEXT,
    market TEXT NOT NULL,
    odds_used REAL,
    implied_prob REAL,
    value_edge_norm REAL,
    sg_total_5_norm REAL,
    sg_trend_norm REAL,
    sg_putt_hot_norm REAL,
    field_strength_norm REAL,
    sg_peak_5_norm REAL,
    sg_volatility_norm REAL,
    sg_weighted_recent_norm REAL,
    course_history_sg_norm REAL,
    course_fit_score_norm REAL,
    closing_ability_norm REAL,
    prob_alpha_lr REAL,
    prob_advanced_lr REAL,
    prob_xgboost REAL,
    PRIMARY KEY (event_id, year, dg_id, market)
);

CREATE INDEX idx_weekly_market ON weekly_player_market_features(market);
CREATE INDEX idx_weekly_model_weights_market ON model_factor_weights(market);
""".strip()


def main() -> int:
    board_path = DATA_DIR / "current_week_board.csv"
    artifact_path = DATA_DIR / "model_artifacts.json"
    out_path = DATA_DIR / "weekly_board.sql"

    if not board_path.exists():
        raise FileNotFoundError(f"Missing {board_path}")
    if not artifact_path.exists():
        raise FileNotFoundError(f"Missing {artifact_path}")

    board = pd.read_csv(board_path)
    artifacts = json.loads(artifact_path.read_text())

    parts: list[str] = [create_schema(), ""]

    # weekly meta
    current_event = artifacts.get("current_event", {})
    generated_at = artifacts.get("generated_at", "")
    meta_rows = [
        ("generated_at", text(generated_at)),
        ("current_event_id", text(current_event.get("event_id", ""))),
        ("current_event_year", text(current_event.get("year", ""))),
        ("current_event_name", text(current_event.get("event_name", ""))),
        ("current_event_start_date", text(current_event.get("start_date", ""))),
        ("current_event_selection_mode", text(current_event.get("selection_mode", ""))),
        ("current_event_odds_source_ts", text(current_event.get("odds_source_ts", ""))),
        ("current_event_leaderboard_source_ts", text(current_event.get("leaderboard_source_ts", ""))),
        ("current_event_has_live_leaderboard", "1" if current_event.get("has_live_leaderboard") else "0"),
    ]
    parts.append("-- weekly_meta")
    parts.append(
        "INSERT INTO weekly_meta (key, value) VALUES\n" +
        ",\n".join([f"({esc(k)}, {esc(v)})" for k, v in meta_rows]) +
        ";"
    )
    parts.append("")

    # model registry
    models = artifacts.get("models", {})
    model_rows = []
    for key, cfg in models.items():
        model_type = "xgboost" if key == "xgboost" else "logistic_regression"
        model_rows.append((key, cfg.get("display_name", key), model_type, cfg.get("probability_column", ""), 1))

    parts.append("-- model_registry")
    parts.append(
        "INSERT INTO model_registry (model_key, display_name, model_type, probability_column, active) VALUES\n" +
        ",\n".join([
            f"({esc(k)}, {esc(name)}, {esc(t)}, {esc(col)}, {active})"
            for k, name, t, col, active in model_rows
        ]) +
        ";"
    )
    parts.append("")

    # factor catalog
    display_names = {
        "value_edge_norm": "Value Edge",
        "sg_total_5_norm": "SG Total (5)",
        "sg_trend_norm": "SG Trend",
        "sg_putt_hot_norm": "SG Putting Momentum",
        "field_strength_norm": "Field Strength",
        "sg_peak_5_norm": "Peak SG (5)",
        "sg_volatility_norm": "SG Volatility",
        "sg_weighted_recent_norm": "Weighted Recent SG",
        "course_history_sg_norm": "Course History SG",
        "course_fit_score_norm": "Course Fit",
        "closing_ability_norm": "Closing Ability",
    }
    descriptions = {
        "value_edge_norm": "Model edge versus implied odds probability",
        "sg_total_5_norm": "Average total strokes gained over last 5 events",
        "sg_trend_norm": "Short-term improvement vs prior baseline",
        "sg_putt_hot_norm": "Recent putting form versus longer baseline",
        "field_strength_norm": "Relative field difficulty/opportunity",
        "sg_peak_5_norm": "Peak total SG from last 5 events",
        "sg_volatility_norm": "Variance of recent SG performance",
        "sg_weighted_recent_norm": "Recency-weighted SG signal",
        "course_history_sg_norm": "Historical SG at the same course",
        "course_fit_score_norm": "Player/course skill-shape fit score",
        "closing_ability_norm": "Performance in prior top-finish scenarios",
    }

    factor_values = []
    for idx, f in enumerate(ALL_FEATURES, 1):
        factor_values.append((f, display_names[f], descriptions[f], -0.5, 0.5, 0.0, idx))

    parts.append("-- factor_catalog")
    parts.append(
        "INSERT INTO factor_catalog (factor_key, display_name, description, min_value, max_value, default_value, sort_order) VALUES\n" +
        ",\n".join([
            f"({esc(fk)}, {esc(dn)}, {esc(desc)}, {mn}, {mx}, {dv}, {order})"
            for fk, dn, desc, mn, mx, dv, order in factor_values
        ]) +
        ";"
    )
    parts.append("")

    # model_factor_weights
    parts.append("-- model_factor_weights")
    weight_rows = []
    for market, market_models in artifacts.get("markets", {}).items():
        for model_key, model_info in market_models.items():
            for factor, w in model_info.get("weights", {}).items():
                weight_rows.append((model_key, market, factor, float(w)))

    if weight_rows:
        batch_size = 75
        for i in range(0, len(weight_rows), batch_size):
            batch = weight_rows[i:i + batch_size]
            parts.append(
                "INSERT INTO model_factor_weights (model_key, market, factor_key, weight) VALUES\n" +
                ",\n".join([
                    f"({esc(model)}, {esc(market)}, {esc(factor)}, {weight})"
                    for model, market, factor, weight in batch
                ]) +
                ";"
            )
    parts.append("")

    # weekly board rows
    cols = [
        "event_id", "year", "event_name", "start_date", "dg_id", "player_name", "market",
        "leaderboard_position", "leaderboard_score_to_par", "leaderboard_round_status", "leaderboard_source_ts", "odds_source_ts",
        "odds_used", "implied_prob",
        *ALL_FEATURES,
        "prob_alpha_lr", "prob_advanced_lr", "prob_xgboost",
    ]
    for col in cols:
        if col not in board.columns:
            board[col] = pd.NA
    board = board[cols].copy()

    parts.append("-- weekly_player_market_features")
    values_sql = []
    for _, row in board.iterrows():
        values_sql.append(
            "(" + ", ".join([
                str(int(row["event_id"])),
                str(int(row["year"])),
                esc(row["event_name"]),
                esc(row["start_date"]),
                str(int(row["dg_id"])),
                esc(row["player_name"]),
                esc(row["market"]),
                esc(row["leaderboard_position"]),
                esc(row["leaderboard_score_to_par"]),
                esc(row["leaderboard_round_status"]),
                esc(row["leaderboard_source_ts"]),
                esc(row["odds_source_ts"]),
                num(row["odds_used"]),
                num(row["implied_prob"]),
                num(row["value_edge_norm"]),
                num(row["sg_total_5_norm"]),
                num(row["sg_trend_norm"]),
                num(row["sg_putt_hot_norm"]),
                num(row["field_strength_norm"]),
                num(row["sg_peak_5_norm"]),
                num(row["sg_volatility_norm"]),
                num(row["sg_weighted_recent_norm"]),
                num(row["course_history_sg_norm"]),
                num(row["course_fit_score_norm"]),
                num(row["closing_ability_norm"]),
                num(row["prob_alpha_lr"]),
                num(row["prob_advanced_lr"]),
                num(row["prob_xgboost"]),
            ]) + ")"
        )

    if values_sql:
        batch_size = 50
        prefix = (
            "INSERT INTO weekly_player_market_features ("
            "event_id, year, event_name, start_date, dg_id, player_name, market, "
            "leaderboard_position, leaderboard_score_to_par, leaderboard_round_status, leaderboard_source_ts, odds_source_ts, "
            "odds_used, implied_prob, "
            "value_edge_norm, sg_total_5_norm, sg_trend_norm, sg_putt_hot_norm, field_strength_norm, "
            "sg_peak_5_norm, sg_volatility_norm, sg_weighted_recent_norm, course_history_sg_norm, "
            "course_fit_score_norm, closing_ability_norm, prob_alpha_lr, prob_advanced_lr, prob_xgboost"
            ") VALUES\n"
        )
        for i in range(0, len(values_sql), batch_size):
            batch = values_sql[i:i + batch_size]
            parts.append(prefix + ",\n".join(batch) + ";")

    out_path.write_text("\n".join(parts) + "\n")
    print(f"Wrote {out_path} with {len(board):,} board rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
