import { useEffect, useState } from "react";

/** Overlay shown while the trip is computed: a mini log grid whose duty
 * line draws itself, plus captions for each pipeline stage. The form stays
 * mounted underneath so typed input survives a failed request. */

const STAGES = [
  "Geocoding locations…",
  "Calculating the truck route…",
  "Finding fuel stations along the route…",
  "Applying FMCSA hours-of-service rules…",
  "Drawing your daily log sheets…",
];

const ROWS = [10, 24, 38, 52]; // y of the 4 duty rows in the mini grid

// A stepped duty line: off duty -> driving -> on duty -> driving -> sleeper
const DUTY_PATH =
  `M 4 ${ROWS[0]} H 40 V ${ROWS[2]} H 84 V ${ROWS[3]} H 104 V ${ROWS[2]} ` +
  `H 150 V ${ROWS[1]} H 196`;

export default function PlanningLoader() {
  const [stage, setStage] = useState(0);

  useEffect(() => {
    const timer = setInterval(
      () => setStage((s) => Math.min(s + 1, STAGES.length - 1)),
      3200,
    );
    return () => clearInterval(timer);
  }, []);

  return (
    <div
      className="fixed inset-0 z-[2000] flex items-center justify-center bg-paper/85 backdrop-blur-[2px]"
      role="status"
      aria-live="polite"
    >
      <div className="paper-sheet mx-4 w-full max-w-sm rounded-md border border-rule px-8 py-7 text-center">
        <svg viewBox="0 0 200 62" className="mx-auto w-56" aria-hidden>
          {/* mini grid: hour ticks + row lines */}
          {ROWS.map((y) => (
            <line key={y} x1="4" y1={y} x2="196" y2={y}
                  stroke="#d4d9d2" strokeWidth="1" />
          ))}
          {Array.from({ length: 13 }, (_, i) => 4 + i * 16).map((x) => (
            <line key={x} x1={x} y1="4" x2={x} y2="58"
                  stroke="#e7eae5" strokeWidth="1" />
          ))}
          {/* the duty line drawing itself */}
          <path
            d={DUTY_PATH}
            pathLength={100}
            fill="none"
            stroke="#0e6b4a"
            strokeWidth="2.5"
            strokeLinecap="round"
            strokeLinejoin="round"
            className="duty-draw"
          />
        </svg>
        <p className="mt-5 font-display text-sm font-bold uppercase tracking-wide text-sign-900">
          Planning your trip
        </p>
        <p key={stage} className="caption-in mt-1 text-sm text-ink-soft">
          {STAGES[stage]}
        </p>
      </div>
    </div>
  );
}
