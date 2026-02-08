export type ModelKey = "alpha_lr" | "advanced_lr" | "xgboost";

export interface Env {
  DB: D1Database;
}

export interface SliderMap {
  [factorKey: string]: number;
}

export interface AdjustRequest {
  event_id: number;
  year: number;
  market: string;
  model: ModelKey;
  sliders: SliderMap;
  limit?: number;
}
