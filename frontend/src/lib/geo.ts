/** Geometry helpers for slicing the route polyline by trip miles. */

function haversineMiles(a: [number, number], b: [number, number]): number {
  const rad = Math.PI / 180;
  const dLat = (b[0] - a[0]) * rad;
  const dLng = (b[1] - a[1]) * rad;
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(a[0] * rad) * Math.cos(b[0] * rad) * Math.sin(dLng / 2) ** 2;
  return 2 * 3958.7613 * Math.asin(Math.sqrt(h));
}

/** Cumulative distance at each vertex of the polyline. */
export function cumulativeMiles(points: [number, number][]): number[] {
  const acc = [0];
  for (let i = 1; i < points.length; i++) {
    acc.push(acc[i - 1] + haversineMiles(points[i - 1], points[i]));
  }
  return acc;
}

/** Slice of the polyline between two trip miles. Trip miles come from the
 * routing API and differ slightly from the haversine length, so both are
 * mapped through their fraction of the total. */
export function sliceByMiles(
  points: [number, number][],
  cumulative: number[],
  startMile: number,
  endMile: number,
  totalMiles: number,
): [number, number][] {
  if (points.length < 2 || totalMiles <= 0) return points;
  const geoTotal = cumulative[cumulative.length - 1];
  const from = (startMile / totalMiles) * geoTotal;
  const to = (endMile / totalMiles) * geoTotal;
  let i0 = cumulative.findIndex((m) => m >= from);
  let i1 = cumulative.findIndex((m) => m >= to);
  if (i0 === -1) i0 = points.length - 1;
  if (i1 === -1) i1 = points.length - 1;
  return points.slice(Math.max(0, i0 - 1), i1 + 1);
}
