import Dashboard from "@/components/Dashboard";
import { requestLang } from "@/lib/request-lang";
import { currentMinute, dateOf, validDate } from "@/lib/time";
import { toView } from "@/lib/views";

export default async function Page({ searchParams }: PageProps<"/">) {
  const { date, view } = await searchParams;
  const now = currentMinute();
  return (
    <Dashboard
      initialLang={await requestLang()}
      initialDate={validDate(date, dateOf(now))}
      initialView={toView(view)}
      serverNow={now}
    />
  );
}
