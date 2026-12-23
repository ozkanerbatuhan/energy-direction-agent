import { cookies, headers } from "next/headers";
import { LANG_COOKIE, pickLang, type Lang } from "./i18n";

/** Language of the current request: the saved choice, or what the browser asks for. */
export async function requestLang(): Promise<Lang> {
  const saved = (await cookies()).get(LANG_COOKIE)?.value;
  return pickLang(saved, (await headers()).get("accept-language"));
}
