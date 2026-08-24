import { formatDay, formatDuration, formatTime } from "../lib/duty";
import type { TripPlan } from "../types/trip";

interface Props {
  plan: TripPlan;
}

export default function TripSummary({ plan }: Props) {
  const items = [
    { label: "Total distance", value: `${Math.round(plan.total_miles)} mi` },
    { label: "Driving time", value: formatDuration(plan.total_drive_hours) },
    { label: "Trip duration", value: formatDuration(plan.total_duration_hours) },
    { label: "Log sheets", value: String(plan.daily_logs.length) },
    {
      label: "Arrival",
      value: `${formatDay(plan.end)} · ${formatTime(plan.end)}`,
    },
  ];

  return (
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-md border border-rule bg-rule sm:grid-cols-5">
      {items.map((it) => (
        <div
          key={it.label}
          className="bg-sheet px-4 py-3 last:col-span-2 sm:last:col-span-1"
        >
          <dt className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">
            {it.label}
          </dt>
          <dd className="mt-0.5 font-mono text-lg font-medium text-sign-900">
            {it.value}
          </dd>
        </div>
      ))}
    </dl>
  );
}
