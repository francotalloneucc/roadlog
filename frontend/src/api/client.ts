import type { TripRequest, TripResponse } from "../types/trip";

const API_BASE = import.meta.env.VITE_API_URL ?? "";

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

export async function planTrip(request: TripRequest): Promise<TripResponse> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}/api/trips/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
    });
  } catch {
    throw new ApiError(
      "Could not reach the server. If the demo backend was idle it may take ~40 s to wake up — try again.",
      0,
    );
  }

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail =
      data.error ??
      Object.values(data).flat().join(" ") ??
      "The request failed.";
    throw new ApiError(String(detail), response.status);
  }
  return data as TripResponse;
}
