import { DUTY_COLORS, DUTY_ROW_ORDER } from "../../lib/duty";
import type { DailyLog, DutyStatus } from "../../types/trip";

/**
 * The 24-hour FMCSA log grid, drawn as SVG. The duty line is built from
 * the entries' ISO timestamps (exact), not the rounded hour fields:
 * status-colored horizontal runs joined by thin vertical connectors,
 * stepping between the four rows like the paper log.
 */

const LABEL_W = 148;
const TOTAL_W = 64;
const GRID_W = 24 * 34; // 34 px per hour
const ROW_H = 44;
const HEADER_H = 22;
const W = LABEL_W + GRID_W + TOTAL_W;
const H = HEADER_H + 4 * ROW_H;

const ROW_LABELS: Record<DutyStatus, string> = {
  off_duty: "1. Off duty",
  sleeper: "2. Sleeper berth",
  driving: "3. Driving",
  on_duty: "4. On duty (not driving)",
};

function hourLabel(h: number): string {
  if (h === 0 || h === 24) return "M";
  if (h === 12) return "N";
  return String(h % 12);
}

const xAt = (hours: number) => LABEL_W + (hours / 24) * GRID_W;
const rowCenter = (status: DutyStatus) =>
  HEADER_H + DUTY_ROW_ORDER.indexOf(status) * ROW_H + ROW_H / 2;

export default function LogGrid({ log }: { log: DailyLog }) {
  const dayStartMs = Date.parse(log.entries[0].start);
  const toHours = (iso: string) => (Date.parse(iso) - dayStartMs) / 3_600_000;

  // Build the duty line: one horizontal run per entry + vertical connectors.
  const runs = log.entries.map((e) => ({
    x1: xAt(toHours(e.start)),
    x2: xAt(toHours(e.end)),
    y: rowCenter(e.status),
    color: DUTY_COLORS[e.status],
  }));

  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      className="w-full"
      role="img"
      aria-label={`Duty status grid for ${log.date}`}
    >
      {/* row bands */}
      {DUTY_ROW_ORDER.map((status, i) => (
        <rect
          key={status}
          x={LABEL_W}
          y={HEADER_H + i * ROW_H}
          width={GRID_W}
          height={ROW_H}
          fill={i % 2 === 0 ? "#fdfdfb" : "#f6f7f4"}
        />
      ))}

      {/* hour verticals + quarter ticks */}
      {Array.from({ length: 25 }, (_, h) => (
        <g key={h}>
          <line
            x1={xAt(h)}
            y1={HEADER_H}
            x2={xAt(h)}
            y2={H}
            stroke={h % 6 === 0 ? "#9aa39c" : "#d4d9d2"}
            strokeWidth={h % 6 === 0 ? 1.2 : 0.7}
          />
          <text
            x={xAt(h)}
            y={HEADER_H - 7}
            textAnchor="middle"
            fontSize="9.5"
            fontFamily="IBM Plex Mono, monospace"
            fill="#4d5a55"
          >
            {hourLabel(h)}
          </text>
          {h < 24 &&
            [0.25, 0.5, 0.75].map((q) =>
              DUTY_ROW_ORDER.map((_, row) => (
                <line
                  key={`${q}-${row}`}
                  x1={xAt(h + q)}
                  y1={HEADER_H + row * ROW_H}
                  x2={xAt(h + q)}
                  y2={HEADER_H + row * ROW_H + (q === 0.5 ? 12 : 7)}
                  stroke="#c3cac3"
                  strokeWidth={0.7}
                />
              )),
            )}
        </g>
      ))}

      {/* row separators + labels + per-row totals */}
      {DUTY_ROW_ORDER.map((status, i) => (
        <g key={status}>
          <line
            x1={0}
            y1={HEADER_H + i * ROW_H}
            x2={W}
            y2={HEADER_H + i * ROW_H}
            stroke="#9aa39c"
            strokeWidth={0.8}
          />
          <text
            x={8}
            y={HEADER_H + i * ROW_H + ROW_H / 2 + 3.5}
            fontSize="10.5"
            fontFamily="Public Sans, sans-serif"
            fontWeight={600}
            fill="#1a2321"
          >
            {ROW_LABELS[status]}
          </text>
          <text
            x={W - TOTAL_W / 2}
            y={HEADER_H + i * ROW_H + ROW_H / 2 + 3.5}
            textAnchor="middle"
            fontSize="11"
            fontFamily="IBM Plex Mono, monospace"
            fontWeight={500}
            fill={DUTY_COLORS[status]}
          >
            {log.totals[status].toFixed(2)}
          </text>
        </g>
      ))}
      <line x1={0} y1={H} x2={W} y2={H} stroke="#9aa39c" strokeWidth={0.8} />
      <line
        x1={W - TOTAL_W}
        y1={0}
        x2={W - TOTAL_W}
        y2={H}
        stroke="#9aa39c"
        strokeWidth={0.8}
      />
      <text
        x={W - TOTAL_W / 2}
        y={HEADER_H - 7}
        textAnchor="middle"
        fontSize="8.5"
        fontFamily="Public Sans, sans-serif"
        fontWeight={600}
        fill="#4d5a55"
      >
        TOTAL
      </text>

      {/* the duty line: vertical connectors first, then colored runs on top */}
      {runs.slice(1).map((run, i) => (
        <line
          key={`v${i}`}
          x1={run.x1}
          y1={runs[i].y}
          x2={run.x1}
          y2={run.y}
          stroke="#1a2321"
          strokeWidth={1.4}
        />
      ))}
      {runs.map((run, i) => (
        <line
          key={`h${i}`}
          x1={run.x1}
          y1={run.y}
          x2={run.x2}
          y2={run.y}
          stroke={run.color}
          strokeWidth={3.2}
          strokeLinecap="round"
        />
      ))}
    </svg>
  );
}
