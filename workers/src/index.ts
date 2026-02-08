import type { AdjustRequest, Env, ModelKey } from "./types";

const MODEL_TO_PROB_COL: Record<ModelKey, string> = {
  alpha_lr: "prob_alpha_lr",
  advanced_lr: "prob_advanced_lr",
  xgboost: "prob_xgboost",
};

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
};

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      ...CORS_HEADERS,
    },
  });
}

function asModelKey(input: string | null): ModelKey {
  if (input === "alpha_lr" || input === "advanced_lr" || input === "xgboost") {
    return input;
  }
  return "alpha_lr";
}

function toNumber(val: string | null, fallback: number): number {
  if (!val) return fallback;
  const parsed = Number(val);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function clamp01(n: number): number {
  if (!Number.isFinite(n)) return 0.5;
  if (n < 0.001) return 0.001;
  if (n > 0.999) return 0.999;
  return n;
}

function sigmoid(x: number): number {
  const z = Math.max(-50, Math.min(50, x));
  return 1 / (1 + Math.exp(-z));
}

function logit(p: number): number {
  const c = clamp01(p);
  return Math.log(c / (1 - c));
}

async function getCurrentWeek(env: Env) {
  const rows = await env.DB.prepare(
    "SELECT key, value FROM weekly_meta WHERE key IN ('current_event_id','current_event_year','current_event_name','current_event_start_date','current_event_selection_mode','current_event_odds_source_ts','current_event_leaderboard_source_ts','current_event_has_live_leaderboard','generated_at')"
  ).all<{ key: string; value: string }>();

  const map = new Map<string, string>();
  for (const row of rows.results ?? []) map.set(row.key, row.value);

  return {
    event_id: Number(map.get("current_event_id") ?? "0"),
    year: Number(map.get("current_event_year") ?? "0"),
    event_name: map.get("current_event_name") ?? "",
    start_date: map.get("current_event_start_date") ?? "",
    selection_mode: map.get("current_event_selection_mode") ?? "",
    odds_source_ts: map.get("current_event_odds_source_ts") ?? "",
    leaderboard_source_ts: map.get("current_event_leaderboard_source_ts") ?? "",
    has_live_leaderboard: (map.get("current_event_has_live_leaderboard") ?? "0") === "1",
    generated_at: map.get("generated_at") ?? "",
  };
}

async function getEvents(env: Env) {
  const rows = await env.DB.prepare(
    `
    SELECT
      event_id,
      year,
      event_name,
      start_date,
      GROUP_CONCAT(DISTINCT market) AS markets_csv,
      MAX(odds_source_ts) AS odds_source_ts,
      MAX(leaderboard_source_ts) AS leaderboard_source_ts,
      MAX(
        CASE
          WHEN leaderboard_position IS NOT NULL OR leaderboard_score_to_par IS NOT NULL OR leaderboard_round_status IS NOT NULL
          THEN 1
          ELSE 0
        END
      ) AS has_live_leaderboard
    FROM weekly_player_market_features
    GROUP BY event_id, year, event_name, start_date
    ORDER BY year DESC, COALESCE(start_date, '') DESC, event_id DESC
    `
  ).all<{
    event_id: number;
    year: number;
    event_name: string;
    start_date: string | null;
    markets_csv: string | null;
    odds_source_ts: string | null;
    leaderboard_source_ts: string | null;
    has_live_leaderboard: number;
  }>();

  return (rows.results ?? []).map((r) => ({
    event_id: Number(r.event_id),
    year: Number(r.year),
    event_name: r.event_name,
    start_date: r.start_date ?? "",
    markets: (r.markets_csv ?? "").split(",").filter(Boolean).sort(),
    odds_source_ts: r.odds_source_ts ?? "",
    leaderboard_source_ts: r.leaderboard_source_ts ?? "",
    has_live_leaderboard: Number(r.has_live_leaderboard ?? 0) === 1,
  }));
}

async function getBoardRows(
  env: Env,
  eventId: number,
  year: number,
  market: string,
  model: ModelKey,
  limit: number
) {
  const probCol = MODEL_TO_PROB_COL[model];

  const query = `
    SELECT
      event_id,
      year,
      event_name,
      start_date,
      dg_id,
      player_name,
      market,
      leaderboard_position,
      leaderboard_score_to_par,
      leaderboard_round_status,
      leaderboard_source_ts,
      odds_source_ts,
      odds_used,
      implied_prob,
      value_edge_norm,
      sg_total_5_norm,
      sg_trend_norm,
      sg_putt_hot_norm,
      field_strength_norm,
      sg_peak_5_norm,
      sg_volatility_norm,
      sg_weighted_recent_norm,
      course_history_sg_norm,
      course_fit_score_norm,
      closing_ability_norm,
      ${probCol} AS base_prob
    FROM weekly_player_market_features
    WHERE event_id = ?1 AND year = ?2 AND market = ?3
    ORDER BY ${probCol} DESC
    LIMIT ?4
  `;

  const rows = await env.DB.prepare(query)
    .bind(eventId, year, market, limit)
    .all<Record<string, number | string | null>>();

  return rows.results ?? [];
}

async function getEventFreshness(env: Env, eventId: number, year: number) {
  const row = await env.DB.prepare(
    `
    SELECT
      MAX(odds_source_ts) AS odds_source_ts,
      MAX(leaderboard_source_ts) AS leaderboard_source_ts,
      MAX(
        CASE
          WHEN leaderboard_position IS NOT NULL OR leaderboard_score_to_par IS NOT NULL OR leaderboard_round_status IS NOT NULL
          THEN 1
          ELSE 0
        END
      ) AS has_live_leaderboard
    FROM weekly_player_market_features
    WHERE event_id = ?1 AND year = ?2
    `
  )
    .bind(eventId, year)
    .first<{
      odds_source_ts: string | null;
      leaderboard_source_ts: string | null;
      has_live_leaderboard: number | null;
    }>();

  return {
    odds_source_ts: row?.odds_source_ts ?? "",
    leaderboard_source_ts: row?.leaderboard_source_ts ?? "",
    has_live_leaderboard: Number(row?.has_live_leaderboard ?? 0) === 1,
  };
}

async function getWeights(env: Env, model: ModelKey, market: string) {
  const rows = await env.DB.prepare(
    "SELECT factor_key, weight FROM model_factor_weights WHERE model_key = ?1 AND market = ?2"
  )
    .bind(model, market)
    .all<{ factor_key: string; weight: number }>();

  const weights: Record<string, number> = {};
  for (const r of rows.results ?? []) weights[r.factor_key] = Number(r.weight);
  return weights;
}

function adjustedBoard(
  rows: Record<string, number | string | null>[],
  sliders: Record<string, number>,
  weights: Record<string, number>
) {
  const mapped = rows.map((row) => {
    const baseProb = Number(row.base_prob ?? 0.5);
    const impliedProb = Number(row.implied_prob ?? 0.0);
    let delta = 0;

    for (const [factor, sliderRaw] of Object.entries(sliders)) {
      const slider = Number(sliderRaw);
      if (!Number.isFinite(slider) || slider === 0) continue;

      const factorWeight = Number(weights[factor] ?? 0);
      const featureValRaw = row[factor];
      const featureVal = Number.isFinite(Number(featureValRaw)) ? Number(featureValRaw) : 0.5;

      // center features around 0 and scale slider in [-0.5, 0.5]
      const centered = (featureVal - 0.5) * 2;
      delta += factorWeight * slider * centered;
    }

    const z = logit(baseProb) + delta;
    const adjustedProb = clamp01(sigmoid(z));
    const baseEdge = baseProb - impliedProb;
    const adjustedEdge = adjustedProb - impliedProb;

    return {
      ...row,
      base_prob: baseProb,
      adjusted_prob: adjustedProb,
      base_edge: baseEdge,
      adjusted_edge: adjustedEdge,
      edge_delta: adjustedEdge - baseEdge,
    };
  });

  mapped.sort((a, b) => Number(b.adjusted_edge) - Number(a.adjusted_edge));

  return mapped.map((row, idx) => ({
    ...row,
    adjusted_rank: idx + 1,
  }));
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    try {
      const url = new URL(request.url);
      const { pathname } = url;

      if (pathname === "/api/health") {
        const week = await getCurrentWeek(env);
        return jsonResponse({ ok: true, ...week });
      }

      if (pathname === "/api/models") {
        const rows = await env.DB.prepare(
          "SELECT model_key, display_name, model_type, probability_column, active FROM model_registry WHERE active = 1 ORDER BY model_key"
        ).all();
        return jsonResponse({ models: rows.results ?? [] });
      }

      if (pathname === "/api/week/current") {
        const week = await getCurrentWeek(env);
        const markets = await env.DB.prepare(
          "SELECT DISTINCT market FROM weekly_player_market_features WHERE event_id = ?1 AND year = ?2 ORDER BY market"
        )
          .bind(week.event_id, week.year)
          .all<{ market: string }>();
        return jsonResponse({
          week,
          markets: (markets.results ?? []).map((r) => r.market),
        });
      }

      if (pathname === "/api/week/events") {
        const events = await getEvents(env);
        return jsonResponse({ events });
      }

      if (pathname === "/api/factors") {
        const model = asModelKey(url.searchParams.get("model"));
        const rows = await env.DB.prepare(
          "SELECT factor_key, display_name, description, min_value, max_value, default_value, sort_order FROM factor_catalog ORDER BY sort_order"
        ).all();
        return jsonResponse({ model, factors: rows.results ?? [] });
      }

      if (pathname === "/api/board") {
        const current = await getCurrentWeek(env);
        const eventId = toNumber(url.searchParams.get("event_id"), current.event_id);
        const year = toNumber(url.searchParams.get("year"), current.year);
        const market = url.searchParams.get("market") ?? "win";
        const model = asModelKey(url.searchParams.get("model"));
        const limit = Math.max(1, Math.min(500, toNumber(url.searchParams.get("limit"), 200)));

        const rows = await getBoardRows(env, eventId, year, market, model, limit);
        const output = rows.map((row, idx) => {
          const baseProb = Number(row.base_prob ?? 0.5);
          const impliedProb = Number(row.implied_prob ?? 0);
          return {
            ...row,
            base_prob: baseProb,
            base_edge: baseProb - impliedProb,
            base_rank: idx + 1,
          };
        });
        output.sort((a, b) => Number(b.base_edge) - Number(a.base_edge));
        const freshness = await getEventFreshness(env, eventId, year);

        return jsonResponse({ event_id: eventId, year, market, model, freshness, rows: output });
      }

      if (pathname === "/api/board/adjust" && request.method === "POST") {
        const body = (await request.json()) as AdjustRequest;
        const eventId = Number(body.event_id);
        const year = Number(body.year);
        const market = String(body.market || "win");
        const model = asModelKey(body.model || "alpha_lr");
        const limit = Math.max(1, Math.min(500, Number(body.limit ?? 200)));

        const rows = await getBoardRows(env, eventId, year, market, model, limit);
        const weights = await getWeights(env, model, market);
        const sliders = body.sliders ?? {};
        const adjusted = adjustedBoard(rows, sliders, weights);
        const freshness = await getEventFreshness(env, eventId, year);

        return jsonResponse({ event_id: eventId, year, market, model, freshness, rows: adjusted });
      }

      return jsonResponse({ error: "Not found" }, 404);
    } catch (err) {
      return jsonResponse(
        { error: "Internal error", detail: err instanceof Error ? err.message : String(err) },
        500
      );
    }
  },
};
