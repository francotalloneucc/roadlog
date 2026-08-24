import {
  DUTY_COLORS,
  STOP_META,
  formatDay,
  formatDuration,
  formatTime,
} from "../lib/duty";
import type { Segment, Stop } from "../types/trip";

interface Props {
  /** The full trip timeline: driving legs and stops, in order. */
  segments: Segment[];
  /** Non-driving segments enriched with coords/station, in the same order. */
  stops: Stop[];
  /** Clicking a leg highlights it on the map; a stop flies to its pin. */
  onSelect: (index: number) => void;
  selected: number | null;
}

export default function Itinerary({ segments, stops, onSelect, selected }: Props) {
  let stopIdx = -1;
  return (
    <ol className="relative space-y-0 border-l-2 border-rule pl-0">
      {segments.map((seg, i) => {
        const isDrive = seg.kind === "drive";
        const stop = isDrive ? null : stops[++stopIdx];
        const meta = isDrive ? null : STOP_META[stops[stopIdx].kind];
        const dotColor = isDrive ? DUTY_COLORS.driving : meta!.color;
        return (
          <li key={i} className="relative">
            <span
              aria-hidden
              className="absolute -left-[7px] top-4 z-10 h-3 w-3 rounded-full border-2 border-sheet"
              style={{ backgroundColor: dotColor }}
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
                <span className="font-semibold text-ink">
                  {isDrive ? "Drive" : meta!.label}
                </span>
                <span className="shrink-0 font-mono text-xs text-ink-soft">
                  {isDrive
                    ? `${Math.round(seg.end_mile - seg.start_mile)} mi`
                    : `mile ${Math.round(seg.start_mile)}`}
                </span>
              </div>
              {isDrive && (
                <div className="mt-0.5 font-mono text-xs text-ink-soft">
                  mile {Math.round(seg.start_mile)} →{" "}
                  {Math.round(seg.end_mile)}
                </div>
              )}
              {stop?.kind === "fuel" && (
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
                {formatDay(seg.start)} {formatTime(seg.start)} ·{" "}
                {formatDuration(seg.hours)}
              </div>
            </button>
          </li>
        );
      })}
    </ol>
  );
}
