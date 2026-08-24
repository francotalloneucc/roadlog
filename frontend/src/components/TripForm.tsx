import { useState, type FormEvent } from "react";
import { reverseGeocode } from "../api/geocode";
import type { LocationKey } from "../lib/mapIcons";
import type { TripRequest } from "../types/trip";
import LocationField, { type LocationValue } from "./LocationField";
import PickerMap from "./PickerMap";

interface Props {
  onSubmit: (request: TripRequest) => void;
  loading: boolean;
}

const FIELDS: { key: LocationKey; label: string; placeholder: string }[] = [
  { key: "current", label: "Current location", placeholder: "Chicago, IL" },
  { key: "pickup", label: "Pickup location", placeholder: "Indianapolis, IN" },
  { key: "dropoff", label: "Drop-off location", placeholder: "Denver, CO" },
];

const EMPTY: LocationValue = { text: "", coords: null };

/** "now" formatted for a datetime-local input, in the user's clock. */
function nowForInput(): string {
  const d = new Date(Date.now() - new Date().getTimezoneOffset() * 60000);
  return d.toISOString().slice(0, 16);
}

/** datetime-local value -> ISO with the browser's UTC offset. */
function toOffsetISO(local: string): string {
  const offset = -new Date(local).getTimezoneOffset();
  const sign = offset >= 0 ? "+" : "-";
  const hh = String(Math.floor(Math.abs(offset) / 60)).padStart(2, "0");
  const mm = String(Math.abs(offset) % 60).padStart(2, "0");
  return `${local}:00${sign}${hh}:${mm}`;
}

/** The planning screen: the trip form beside a map where the three
 * locations can be typed (with suggestions) or pinned directly. */
export default function TripForm({ onSubmit, loading }: Props) {
  const [locations, setLocations] = useState<Record<LocationKey, LocationValue>>({
    current: EMPTY,
    pickup: EMPTY,
    dropoff: EMPTY,
  });
  const [cycle, setCycle] = useState("0");
  const [picking, setPicking] = useState<LocationKey | null>(null);

  const setLocation = (key: LocationKey, value: LocationValue) =>
    setLocations((prev) => ({ ...prev, [key]: value }));

  const handleMapPick = async (key: LocationKey, lat: number, lng: number) => {
    // show the pin immediately with raw coords, then swap in the address
    setLocation(key, { text: `${lat.toFixed(4)}, ${lng.toFixed(4)}`, coords: [lat, lng] });
    setPicking(null);
    const match = await reverseGeocode(lat, lng);
    setLocation(key, { text: match.label, coords: [lat, lng] });
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const { current, pickup, dropoff } = locations;
    onSubmit({
      current_location: current.text.trim(),
      pickup_location: pickup.text.trim(),
      dropoff_location: dropoff.text.trim(),
      current_cycle_used: Number(cycle),
      current_coords: current.coords ?? undefined,
      pickup_coords: pickup.coords ?? undefined,
      dropoff_coords: dropoff.coords ?? undefined,
      // depart now, on the user's local clock
      start_time: toOffsetISO(nowForInput()),
    });
  };

  const cycleNum = Number(cycle);
  const valid =
    FIELDS.every(({ key }) => locations[key].text.trim() !== "") &&
    Number.isFinite(cycleNum) &&
    cycleNum >= 0 &&
    cycleNum <= 70;

  return (
    <div className="grid gap-6 lg:grid-cols-[420px_1fr]">
      <form
        onSubmit={handleSubmit}
        className="paper-sheet self-start rounded-md border border-rule p-6 sm:p-8"
      >
        <h2 className="font-display text-lg font-bold uppercase tracking-wide text-sign-900">
          Trip details
        </h2>
        <p className="mt-1 text-sm text-ink-soft">
          Property-carrying driver · 70 hours / 8 days
        </p>

        <div className="mt-6 grid gap-5">
          {FIELDS.map(({ key, label, placeholder }) => (
            <LocationField
              key={key}
              fieldKey={key}
              label={label}
              placeholder={placeholder}
              value={locations[key]}
              onChange={(v) => setLocation(key, v)}
              picking={picking === key}
              onTogglePick={() => setPicking(picking === key ? null : key)}
            />
          ))}

          <label className="block">
            <span className="mb-1 block text-xs font-semibold uppercase tracking-wider text-ink-soft">
              Current cycle used (hours)
            </span>
            <input
              type="number"
              required
              min={0}
              max={70}
              step={0.25}
              value={cycle}
              onChange={(e) => setCycle(e.target.value)}
              className="w-40 rounded border border-rule bg-white px-3 py-2.5 font-mono text-ink
                         focus:border-sign-600 focus:outline-none focus:ring-2 focus:ring-sign-600/25"
            />
            <span className="ml-3 text-sm text-ink-soft">
              of 70 h available this cycle
            </span>
          </label>
        </div>

        <button
          type="submit"
          disabled={!valid || loading}
          className="mt-7 w-full rounded bg-sign-600 px-5 py-3 font-display text-base font-bold
                     uppercase tracking-wide text-white transition-colors hover:bg-sign-700
                     focus:outline-none focus-visible:ring-2 focus-visible:ring-sign-900
                     focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {loading ? "Planning route…" : "Plan trip"}
        </button>
      </form>

      <PickerMap locations={locations} picking={picking} onPick={handleMapPick} />
    </div>
  );
}
