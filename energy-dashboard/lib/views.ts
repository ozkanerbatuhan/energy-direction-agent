export const VIEWS = ["forecast", "market", "outages"] as const;
export type View = (typeof VIEWS)[number];

export const toView = (value: unknown): View => VIEWS.find((v) => v === value) ?? "forecast";
