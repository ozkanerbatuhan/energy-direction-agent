import Dashboard from "@/components/Dashboard";
import { readOutageFilters } from "@/lib/outages";
import { requestLang } from "@/lib/request-lang";
import { currentMinute, dateOf, validDate } from "@/lib/time";
import { toView } from "@/lib/views";

export default async function Page({ searchParams }: PageProps<"/">) {
  const params = await searchParams;
  const { date, view } = params;
  const now = currentMinute();
  const entries = Object.entries(params).flatMap(([name, value]): [string, string][] =>
    typeof value === "string" ? [[name, value]] : [],
  );
  const initialOutageFilters = readOutageFilters(new URLSearchParams(entries));
  return (
    <Dashboard
      initialLang={await requestLang()}
      initialDate={validDate(date, dateOf(now))}
      initialView={toView(view)}
      initialOutageFilters={initialOutageFilters}
      serverNow={now}
    />
  );
}
