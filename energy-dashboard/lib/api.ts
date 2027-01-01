/**
 * Address of the backend. Set NEXT_PUBLIC_API_URL (for example in .env.local) to use another one,
 * such as http://localhost:8000. It is read at build time.
 */
export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "https://energy-direction-agent.onrender.com").replace(/\/+$/, "");

export type ApiHour = {
  hour: string;
  forecast_delta_mw: number;
  deficit_probability: number | null;
  realized_delta_mw: number | null;
  physical_delta_mw: number | null;
  outage_mw: number;
  plan_delta_mw: number | null;
  reason_parts: {
    baseline_mw: number;
    baseline_days: number;
    horizon_h: number | null;
    missing_features: number | null;
  };
};

export type ModelInfo = {
  trained_at: string;
  input_count?: number;
  walk_forward_accuracy: number;
  baseline_accuracy?: number | null;
  accuracy_by_confidence?: { from: number; to: number; n: number; accuracy: number }[];
};

export type Prediction = {
  model: ModelInfo | null;
  hourly_predictions: ApiHour[];
  calculated_at: string;
  stale_fields?: string[];
};

export type Items<T> = { items?: T[] } | null;

export type LoadPlanItem = { date: string; lep: number | null };
export type ConsumptionItem = { date: string; consumption: number | null };
export type GenerationItem = { date: string; total: number | null };
export type ProductionPlanItem = { date: string; toplam: number | null };

export type Finance = {
  k_ptf?: Items<{ date: string; price: number | null }>;
  smf?: Items<{ date: string; systemMarginalPrice: number | null }>;
  yal?: Items<{ date: string; upRegulationDelivered: number | null; net: number | null }>;
  yat?: Items<{ date: string; downRegulationDelivered: number | null }>;
  system_direction?: Items<{ date: string; systemDirection: string | null }>;
};

export type Outage = {
  id: number;
  province: string;
  district: string;
  distributionCompanyName: string | null;
  startTime: string;
  endTime: string;
  reason: string | null;
  effectedSubscribers: number | null;
  /** kW, although EPİAŞ does not name the unit */
  hourlyLoadAvg: number | null;
};

export type Outages = { planned?: Items<Outage>; unplanned?: Items<Outage> };

/** waiting: the backend runs but has no data yet. */
export type ApiError = "network" | "server" | "waiting";

export async function fetchJson<T>(path: string, signal: AbortSignal): Promise<{ data: T | null; error: ApiError | null }> {
  let response: Response;
  try {
    response = await fetch(API_URL + path, { signal });
  } catch {
    return { data: null, error: "network" };
  }
  try {
    const body = await response.json();
    if (body?.status === "waiting") return { data: null, error: "waiting" };
    if (!response.ok || body?.error) return { data: null, error: "server" };
    return { data: body as T, error: null };
  } catch {
    return { data: null, error: "server" };
  }
}
