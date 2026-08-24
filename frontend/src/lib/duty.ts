import type { DutyStatus, StopKind } from "../types/trip";

/** Single source of truth for duty-status colors (matches index.css tokens). */
export const DUTY_COLORS: Record<DutyStatus, string> = {
  off_duty: "#64748b",
  sleeper: "#4662d0",
  driving: "#e8620c",
  on_duty: "#178578",
};

export const DUTY_LABELS: Record<DutyStatus, string> = {
  off_duty: "Off duty",
  sleeper: "Sleeper berth",
  driving: "Driving",
  on_duty: "On duty (not driving)",
};

/** FMCSA paper-log row order: 1 Off, 2 Sleeper, 3 Driving, 4 On duty. */
export const DUTY_ROW_ORDER: DutyStatus[] = [
  "off_duty",
  "sleeper",
  "driving",
  "on_duty",
];

export const STOP_META: Record<
  StopKind,
  { label: string; icon: string; color: string }
> = {
  pickup: { label: "Pickup", icon: "▲", color: "#178578" },
  dropoff: { label: "Drop-off", icon: "■", color: "#0b3d2e" },
  fuel: { label: "Fuel", icon: "⛽", color: "#b48a1f" },
  break: { label: "30 min break", icon: "☕", color: "#64748b" },
  rest: { label: "10 h rest", icon: "☾", color: "#4662d0" },
  restart: { label: "34 h restart", icon: "⟲", color: "#8b2f8f" },
  off: { label: "Off duty", icon: "·", color: "#64748b" },
};

const timeFmt = new Intl.DateTimeFormat("en-US", {
  hour: "numeric",
  minute: "2-digit",
});
const dayFmt = new Intl.DateTimeFormat("en-US", {
  weekday: "short",
  month: "short",
  day: "numeric",
});
const fullFmt = new Intl.DateTimeFormat("en-US", {
  weekday: "long",
  month: "long",
  day: "numeric",
  year: "numeric",
});

/** Render trip timestamps as written (their own offset), never converted
 * to the viewer's timezone, so labels agree with the log-grid positions. */
const asWallClock = (iso: string) => new Date(iso.slice(0, 19));

export const formatTime = (iso: string) => timeFmt.format(asWallClock(iso));
export const formatDay = (iso: string) => dayFmt.format(asWallClock(iso));
export const formatFullDate = (isoDate: string) =>
  fullFmt.format(new Date(`${isoDate}T12:00:00`));

export function formatDuration(hours: number): string {
  const h = Math.floor(hours);
  const m = Math.round((hours - h) * 60);
  if (m === 0) return `${h} h`;
  if (h === 0) return `${m} min`;
  return `${h} h ${m.toString().padStart(2, "0")} min`;
}
