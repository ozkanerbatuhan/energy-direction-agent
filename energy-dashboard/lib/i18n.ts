import { en, type Messages } from "./messages/en.ts";
import { tr } from "./messages/tr.ts";

export const LANGS = ["tr", "en"] as const;
export type Lang = (typeof LANGS)[number];
export type { Messages };

export const LANG_COOKIE = "lang";
export const MESSAGES: Record<Lang, Messages> = { en, tr };

const isLang = (value: string | undefined): value is Lang => LANGS.includes(value as Lang);

/** The saved choice wins, then the browser's own order of languages, then English. */
export function pickLang(saved: string | undefined, acceptLanguage: string | null): Lang {
  if (isLang(saved)) return saved;
  const wanted = (acceptLanguage ?? "")
    .split(",")
    .map((part) => {
      const [tag, ...params] = part.trim().split(";");
      const q = params.find((p) => p.trim().startsWith("q="));
      return { lang: tag.toLowerCase().split("-")[0], q: q ? Number(q.split("=")[1]) : 1 };
    })
    .filter(({ q }) => q > 0)
    .sort((a, b) => b.q - a.q)
    .map(({ lang }) => lang);
  return wanted.find(isLang) ?? "en";
}

export type Format = ReturnType<typeof makeFormat>;

/** Numbers, dates and times in the reader's language. Times are always Istanbul time. */
export function makeFormat(lang: Lang) {
  const locale = lang === "tr" ? "tr-TR" : "en-GB";
  const timeZone = "Europe/Istanbul";
  const integer = new Intl.NumberFormat(locale, { maximumFractionDigits: 0 });
  const signed = new Intl.NumberFormat(locale, { maximumFractionDigits: 0, signDisplay: "exceptZero" });
  const decimal = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 });
  const price = new Intl.NumberFormat(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const percent = new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 0 });
  const day = new Intl.DateTimeFormat(locale, { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
  const clock = new Intl.DateTimeFormat(locale, { hour: "2-digit", minute: "2-digit", hour12: false, timeZone });
  const shortDay = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", timeZone });
  const longDay = new Intl.DateTimeFormat(locale, { day: "numeric", month: "long", year: "numeric", timeZone });
  return {
    integer: (n: number) => integer.format(n),
    signed: (n: number) => signed.format(n),
    decimal: (n: number) => decimal.format(n),
    price: (n: number) => price.format(n),
    percent: (n: number) => percent.format(n),
    /** "2026-12-23" */
    day: (date: string) => day.format(new Date(`${date}T00:00:00Z`)),
    clock: (iso: string) => clock.format(new Date(iso)),
    shortDay: (iso: string) => shortDay.format(new Date(iso)),
    longDay: (iso: string) => longDay.format(new Date(iso)),
    /** Load of an outage: kW below one megawatt, MW above. */
    load: (kw: number) => (kw < 1000 ? `${integer.format(kw)} kW` : `${decimal.format(kw / 1000)} MW`),
  };
}
