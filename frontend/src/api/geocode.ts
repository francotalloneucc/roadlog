/** Geocoding helpers: typeahead suggestions and reverse lookup for map pins. */

const API_BASE = import.meta.env.VITE_API_URL ?? "";

export interface GeocodeMatch {
  label: string;
  coords: [number, number];
}

const cache = new Map<string, GeocodeMatch[]>();

export async function autocomplete(
  query: string,
  signal?: AbortSignal,
): Promise<GeocodeMatch[]> {
  const key = query.trim().toLowerCase();
  const cached = cache.get(key);
  if (cached) return cached;
  const resp = await fetch(
    `${API_BASE}/api/geocode/autocomplete/?q=${encodeURIComponent(query)}`,
    { signal },
  );
  if (!resp.ok) return [];
  const data = await resp.json();
  const results: GeocodeMatch[] = data.results ?? [];
  cache.set(key, results);
  return results;
}

export async function reverseGeocode(
  lat: number,
  lng: number,
): Promise<GeocodeMatch> {
  const resp = await fetch(
    `${API_BASE}/api/geocode/reverse/?lat=${lat}&lng=${lng}`,
  );
  if (!resp.ok) {
    return { label: `${lat.toFixed(4)}, ${lng.toFixed(4)}`, coords: [lat, lng] };
  }
  const data = await resp.json();
  return { label: data.label, coords: data.coords };
}
