import { useRef, useState } from "react";
import { ApiError, planTrip } from "./api/client";
import Itinerary from "./components/Itinerary";
import RouteMap from "./components/RouteMap";
import TripForm from "./components/TripForm";
import TripSummary from "./components/TripSummary";
import LogSheet from "./components/eld/LogSheet";
import PlanningLoader from "./components/PlanningLoader";
import { DUTY_COLORS, DUTY_LABELS } from "./lib/duty";
import type { DutyStatus, TripRequest, TripResponse } from "./types/trip";

type State =
  | { phase: "idle" }
  | { phase: "loading" }
  | { phase: "error"; message: string }
  | { phase: "result"; data: TripResponse };

export default function App() {
  const [state, setState] = useState<State>({ phase: "idle" });
  const [focusedSegment, setFocusedSegment] = useState<number | null>(null);
  const mapSectionRef = useRef<HTMLDivElement>(null);

  const submit = async (request: TripRequest) => {
    setState({ phase: "loading" });
    setFocusedSegment(null);
    try {
      const data = await planTrip(request);
      setState({ phase: "result", data });
    } catch (err) {
      setState({
        phase: "error",
        message:
          err instanceof ApiError ? err.message : "Something went wrong.",
      });
    }
  };

  const selectSegment = (index: number) => {
    setFocusedSegment(index);
    // on mobile the map sits above the itinerary: bring it back into view
    mapSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  };

  const result = state.phase === "result" ? state.data : null;

  return (
    <div className="min-h-screen">
      {/* guide-sign header */}
      <header className="border-b-4 border-sign-900/20 bg-sign-900 text-white">
        <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-4 sm:px-6">
          <svg viewBox="0 0 100 100" className="h-9 w-9 shrink-0" aria-hidden>
            <rect width="100" height="100" rx="14" fill="#0e6b4a" />
            <path d="M20 72 L45 30 L58 53 L70 41 L80 72 Z" fill="#f4f5f2" />
          </svg>
          <div>
            <h1 className="font-display text-xl font-extrabold uppercase tracking-wider">
              RoadLog
            </h1>
            <p className="text-xs text-sign-100">
              FMCSA hours-of-service trip planner
            </p>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
        {!result && (
          <div>
            <TripForm onSubmit={submit} loading={state.phase === "loading"} />
            {state.phase === "error" && (
              <div
                role="alert"
                className="mt-4 rounded-md border border-duty-driving/40 bg-duty-driving/10 px-4 py-3 text-sm text-ink"
              >
                {state.message}
              </div>
            )}
            {state.phase === "loading" && <PlanningLoader />}
          </div>
        )}

        {result && (
          <div className="space-y-8">
            <div className="flex items-start justify-between gap-4">
              <div>
                <h2 className="font-display text-lg font-bold uppercase tracking-wide text-sign-900">
                  {result.route.locations.pickup.label} →{" "}
                  {result.route.locations.dropoff.label}
                </h2>
                <p className="mt-0.5 text-sm text-ink-soft">
                  Starting from {result.route.locations.current.label}
                </p>
              </div>
              <button
                onClick={() => setState({ phase: "idle" })}
                className="shrink-0 rounded border border-rule bg-sheet px-4 py-2 text-sm font-semibold
                           text-ink hover:border-sign-600 hover:text-sign-600 focus:outline-none
                           focus-visible:ring-2 focus-visible:ring-sign-600"
              >
                New trip
              </button>
            </div>

            <TripSummary plan={result.plan} />

            <section className="grid gap-6 lg:grid-cols-[1fr_320px]">
              <div ref={mapSectionRef} className="scroll-mt-4">
                <RouteMap
                  route={result.route}
                  stops={result.plan.stops}
                  segments={result.plan.segments}
                  totalMiles={result.plan.total_miles}
                  focusedSegment={focusedSegment}
                />
              </div>
              <div className="paper-sheet max-h-[380px] overflow-y-auto rounded-md border border-rule px-4 py-3 lg:max-h-[520px]">
                <h3 className="mb-2 font-display text-sm font-bold uppercase tracking-wide text-sign-900">
                  Itinerary
                </h3>
                <p className="mb-2 text-[11px] text-ink-soft">
                  Click a leg or stop to see it on the map.
                </p>
                <Itinerary
                  segments={result.plan.segments}
                  stops={result.plan.stops}
                  onSelect={selectSegment}
                  selected={focusedSegment}
                />
              </div>
            </section>

            <section>
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-display text-lg font-bold uppercase tracking-wide text-sign-900">
                  Daily log sheets
                </h3>
                <ul className="flex flex-wrap gap-x-4 gap-y-1">
                  {(Object.keys(DUTY_LABELS) as DutyStatus[]).map((s) => (
                    <li key={s} className="flex items-center gap-1.5 text-xs text-ink-soft">
                      <span
                        aria-hidden
                        className="inline-block h-[3px] w-5 rounded-full"
                        style={{ backgroundColor: DUTY_COLORS[s] }}
                      />
                      {DUTY_LABELS[s]}
                    </li>
                  ))}
                </ul>
              </div>
              <div className="space-y-6">
                {result.plan.daily_logs.map((log, i) => (
                  <LogSheet
                    key={log.date}
                    log={log}
                    dayNumber={i + 1}
                    dayCount={result.plan.daily_logs.length}
                    from={result.route.locations.current.label}
                    to={result.route.locations.dropoff.label}
                  />
                ))}
              </div>
            </section>
          </div>
        )}
      </main>

      <footer className="mt-8 border-t border-rule py-5 text-center text-xs text-ink-soft">
        Property-carrying driver · 70 hrs/8 days · no adverse driving conditions
      </footer>
    </div>
  );
}
