import { STOP_META, formatDay, formatDuration, formatTime } from "../lib/duty";
import type { Stop } from "../types/trip";

interface Props {
  stops: Stop[];
  /** Clicking a stop focuses it on the route map. */
  onSelect: (index: number) => void;
  selected: number | null;
}

export default function StopsTimeline({ stops, onSelect, selected }: Props) {
  return (
    <ol className="relative space-y-0 border-l-2 border-rule pl-0">
      {stops.map((stop, i) => {
        const meta = STOP_META[stop.kind];
        return (
          <li key={i} className="relative">
            <span
              aria-hidden
              className="absolute -left-[7px] top-4 z-10 h-3 w-3 rounded-full border-2 border-sheet"
              style={{ backgroundColor: meta.color }}
            />
            <button
              type="button"
              onClick={() => onSelect(i)}
              aria-pressed={selected === i}
              className={`block w-full rounded-r px-2 py-2.5 pl-5 text-left transition-colors
                focus:outline-none focus-visible:ring-2 focus-visible:ring-inset
                focus-visible:ring-sign-600 ${
                  selected === i ? "bg-sign-100/70" : "hover:bg-sign-100/40"
                }`}
              title="Show on map"
            >
              <div className="flex items-baseline justify-between gap-2">
                <span className="font-semibold text-ink">{meta.label}</span>
                <span className="shrink-0 font-mono text-xs text-ink-soft">
                  mile {Math.round(stop.mile)}
                </span>
              </div>
              {stop.kind === "fuel" && (
                <div className="mt-0.5 text-xs text-ink">
                  {stop.station ? (
                    <>
                      {stop.station.name}
                      <span className="text-ink-soft">
                        {" "}· {stop.station.distance_from_route_miles} mi off route
                      </span>
                    </>
                  ) : (
                    <span className="italic text-ink-soft">
                      approximate location — no station verified nearby
                    </span>
                  )}
                </div>
              )}
              <div className="mt-0.5 font-mono text-xs text-ink-soft">
                {formatDay(stop.start)} {formatTime(stop.start)} ·{" "}
                {formatDuration(stop.duration_hours)}
              </div>
            </button>
          </li>
        );
      })}
    </ol>
  );
}
