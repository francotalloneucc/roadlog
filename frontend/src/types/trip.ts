/** Typed mirror of the backend contract (hos.planner.TripPlan.to_dict). */

export type DutyStatus = "driving" | "on_duty" | "off_duty" | "sleeper";

export type StopKind =
  | "pickup"
  | "dropoff"
  | "fuel"
  | "break"
  | "rest"
  | "restart"
  | "off";

export interface Segment {
  status: DutyStatus;
  kind: StopKind | "drive";
  label: string;
  start: string; // ISO datetime
  end: string;
  start_mile: number;
  end_mile: number;
  hours: number;
}

export interface FuelStation {
  name: string;
  coords: [number, number];
  distance_from_route_miles: number;
  /** Extra OpenStreetMap detail — present only when mapped. */
  brand: string | null;
  opening_hours: string | null;
  diesel: boolean | null;
}

export interface Stop {
  kind: StopKind;
  label: string;
  status: DutyStatus;
  mile: number;
  route_fraction: number;
  start: string;
  end: string;
  duration_hours: number;
  coords: [number, number]; // [lat, lng] resolved by the backend
  /** Fuel stops only: the real gas station this stop was snapped to, or
   * null when none could be verified near the mileage deadline. */
  station?: FuelStation | null;
  /** Fuel stops with a station: the point ON the route the detour leaves
   * from (coords then point at the station itself). */
  route_point?: [number, number];
}

export interface DailyLog {
  date: string; // YYYY-MM-DD
  entries: Segment[];
  totals: Record<DutyStatus, number>;
  miles_driven: number;
  recap: {
    on_duty_hours_today: number;
    cycle_used_total: number;
    cycle_remaining: number;
  };
}

export interface TripPlan {
  start: string;
  end: string;
  total_miles: number;
  total_drive_hours: number;
  total_duration_hours: number;
  speed_mph: number;
  segments: Segment[];
  stops: Stop[];
  daily_logs: DailyLog[];
}

export interface NamedLocation {
  label: string;
  coords: [number, number];
}

export interface RouteInfo {
  geometry: [number, number][];
  distance_miles: number;
  duration_hours: number;
  locations: {
    current: NamedLocation;
    pickup: NamedLocation;
    dropoff: NamedLocation;
  };
}

export interface TripResponse {
  route: RouteInfo;
  plan: TripPlan;
}

export interface TripRequest {
  current_location: string;
  pickup_location: string;
  dropoff_location: string;
  current_cycle_used: number;
  /** Exact coordinates from an autocomplete pick or a map pin; when set,
   * the backend skips geocoding that location. */
  current_coords?: [number, number];
  pickup_coords?: [number, number];
  dropoff_coords?: [number, number];
  /** ISO departure datetime with the user's UTC offset. */
  start_time?: string;
}
