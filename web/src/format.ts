// Display and input maths for gold, touch and money. Integers only, the same units as the server:
// milligrams, hundredths of a percent, paise. The server parses and stores; this only previews and shows.

/** n / d to the nearest whole, halves away from zero (ledger._div). */
function div(n: number, d: number): number {
  const q = Math.floor((2 * Math.abs(n) + d) / (2 * d));
  return n >= 0 ? q : -q;
}

/** "24.360" -> 24360 for places=3; null when it is not a plain number with at most that many decimals. */
export function parseScaled(text: string, places: number): number | null {
  const t = text.trim();
  if (!/^\d+(\.\d*)?$|^\.\d+$/.test(t)) return null;
  const [whole, frac = ""] = t.split(".");
  if (frac.length > places) return null;
  return Number(whole || "0") * 10 ** places + Number(frac.padEnd(places, "0") || "0");
}

/** Pure gold in a weighed item, or null if the inputs are not yet complete or valid. */
export function fineMg(gross: string, stone: string, touch: string): number | null {
  const g = parseScaled(gross, 3), s = stone.trim() ? parseScaled(stone, 3) : 0, t = parseScaled(touch, 2);
  if (g === null || s === null || t === null || g <= 0 || s >= g || t <= 0 || t > 10000) return null;
  return div((g - s) * t, 10000);
}

export function g(mg: number): string {
  const a = Math.abs(mg);
  return `${mg < 0 ? "−" : ""}${Math.floor(a / 1000)}.${String(a % 1000).padStart(3, "0")}`;
}

export function pct(bp: number): string {
  return `${Math.floor(bp / 100)}.${String(bp % 100).padStart(2, "0")}`;
}

const grouping = new Intl.NumberFormat("en-IN");

/** ₹6,192.00, or ₹6,192 with whole=true when there are no paise. */
export function inr(paise: number, whole = false): string {
  const a = Math.abs(paise);
  const rupees = grouping.format(Math.floor(a / 100));
  const p = a % 100;
  return `${paise < 0 ? "−" : ""}₹${rupees}${whole && p === 0 ? "" : `.${String(p).padStart(2, "0")}`}`;
}

/** Rupees as the jeweller would type them back: 6192.00 -> "6192". */
export function rupeesInput(paise: number): string {
  return paise % 100 ? `${Math.floor(paise / 100)}.${String(paise % 100).padStart(2, "0")}` : String(paise / 100);
}

const IST = "Asia/Kolkata";
const day = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const dayShort = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", timeZone: "UTC" });
const weekday = new Intl.DateTimeFormat("en-IN", { weekday: "long", timeZone: "UTC" });
const stamp = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: IST });

/** A calendar date ("2026-12-09") as "9 Dec 2026". */
export const dmy = (iso: string) => day.format(new Date(`${iso}T00:00:00Z`));
export const dm = (iso: string) => dayShort.format(new Date(`${iso}T00:00:00Z`));
export const weekdayOf = (iso: string) => weekday.format(new Date(`${iso}T00:00:00Z`));
/** A moment ("2026-12-09T08:30:00+00:00") in India time: "9 Dec, 2:00 pm". */
export const when = (ts: string) => stamp.format(new Date(ts));
/** The India-time calendar date of a moment. */
export const istDate = (ts: string) => new Intl.DateTimeFormat("en-CA", { timeZone: IST }).format(new Date(ts));

/** Whole days from a to b, both calendar dates. */
export function daysBetween(a: string, b: string): number {
  return Math.round((Date.parse(`${b}T00:00:00Z`) - Date.parse(`${a}T00:00:00Z`)) / 86_400_000);
}

export function plural(n: number, word: string, many = `${word}s`): string {
  return `${n} ${n === 1 ? word : many}`;
}

/** "3 days late", "due today", "due tomorrow", "due in 4 days". */
export function dueText(daysToDue: number): string {
  if (daysToDue < 0) return `${plural(-daysToDue, "day")} late`;
  if (daysToDue === 0) return "due today";
  if (daysToDue === 1) return "due tomorrow";
  return `due in ${daysToDue} days`;
}

/** "heard today", "heard yesterday", "last heard 6 Dec" for when a karigar last answered or wrote. */
export function heardText(ts: string | null, today: string): string {
  if (!ts) return "never heard from";
  const d = daysBetween(istDate(ts), today);
  return d <= 0 ? "heard today" : d === 1 ? "heard yesterday" : `last heard ${dm(istDate(ts))}`;
}
