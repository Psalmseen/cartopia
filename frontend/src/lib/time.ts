const time = new Intl.DateTimeFormat("en-NG", { hour: "numeric", minute: "2-digit" });
const day = new Intl.DateTimeFormat("en-NG", { weekday: "short", day: "numeric", month: "short" });

const sameDay = (a: Date, b: Date) => a.toDateString() === b.toDateString();

export const clockTime = (iso: string) => time.format(new Date(iso));

export function dayLabel(iso: string) {
  const date = new Date(iso);
  const yesterday = new Date();
  yesterday.setDate(yesterday.getDate() - 1);
  if (sameDay(date, new Date())) return "Today";
  if (sameDay(date, yesterday)) return "Yesterday";
  return day.format(date);
}

/** For lists: the time today, otherwise the day. */
export function shortWhen(iso: string | null | undefined) {
  if (!iso) return "";
  return sameDay(new Date(iso), new Date()) ? clockTime(iso) : dayLabel(iso);
}

export function lastSeen(iso: string | null | undefined) {
  return iso ? `Last seen ${dayLabel(iso).toLowerCase()} at ${clockTime(iso)}` : "Offline";
}

/** A date for a promise or deadline, e.g. "3 Dec". */
export function dayOf(iso: string | null | undefined) {
  return iso ? day.format(new Date(iso)) : "";
}

/** When something runs out: "today 14:05", "tomorrow 09:00" or "3 Dec, 09:00". */
export function deadline(iso: string) {
  const date = new Date(iso);
  const tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate() + 1);
  if (sameDay(date, new Date())) return `today ${clockTime(iso)}`;
  if (sameDay(date, tomorrow)) return `tomorrow ${clockTime(iso)}`;
  return `${day.format(date)}, ${clockTime(iso)}`;
}
