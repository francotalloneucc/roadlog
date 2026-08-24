import L from "leaflet";
import { useEffect, useMemo, useRef } from "react";
import {
  MapContainer,
  Marker,
  Polyline,
  Popup,
  TileLayer,
  useMap,
} from "react-leaflet";
import { STOP_META, formatDuration, formatTime } from "../lib/duty";
import { cumulativeMiles, sliceByMiles } from "../lib/geo";
import { pinIcon } from "../lib/mapIcons";
import type { RouteInfo, Segment, Stop } from "../types/trip";

interface Props {
  route: RouteInfo;
  stops: Stop[];
  segments: Segment[];
  totalMiles: number;
  /** Itinerary selection: an index into `segments`. Driving legs get their
   * stretch highlighted; stops get flown to with their popup opened. */
  focusedSegment: number | null;
}

/** Fits the viewport to the route once per new geometry. */
function FitBounds({ geometry }: { geometry: [number, number][] }) {
  const map = useMap();
  useEffect(() => {
    if (geometry.length > 1) {
      map.fitBounds(L.latLngBounds(geometry), { padding: [30, 30] });
    }
  }, [map, geometry]);
  return null;
}

/** Reacts to itinerary clicks. */
function FocusHandler({
  segments,
  focusedSegment,
  highlight,
  stopIndexOf,
  stops,
  markerRefs,
}: {
  segments: Segment[];
  focusedSegment: number | null;
  highlight: [number, number][] | null;
  stopIndexOf: Map<number, number>;
  stops: Stop[];
  markerRefs: React.MutableRefObject<(L.Marker | null)[]>;
}) {
  const map = useMap();
  useEffect(() => {
    if (focusedSegment === null) return;
    const seg = segments[focusedSegment];
    if (!seg) return;
    if (seg.kind === "drive") {
      if (highlight && highlight.length > 1) {
        map.fitBounds(L.latLngBounds(highlight), { padding: [40, 40] });
      }
      return;
    }
    const stopIdx = stopIndexOf.get(focusedSegment);
    if (stopIdx === undefined) return;
    map.flyTo(stops[stopIdx].coords, Math.max(map.getZoom(), 10), {
      duration: 0.8,
    });
    const timer = setTimeout(() => markerRefs.current[stopIdx]?.openPopup(), 850);
    return () => clearTimeout(timer);
  }, [map, segments, focusedSegment, highlight, stopIndexOf, stops, markerRefs]);
  return null;
}

function stopPopup(stop: Stop) {
  const meta = STOP_META[stop.kind];
  const station = stop.kind === "fuel" ? stop.station : null;
  return (
    <Popup>
      <strong>{meta.label}</strong>
      {stop.kind === "fuel" && (
        <>
          <br />
          {station ? (
            <>
              {station.name}
              {station.brand && station.brand !== station.name && (
                <> · {station.brand}</>
              )}
              <br />
              <em>{station.distance_from_route_miles} mi off route</em>
              {station.diesel && (
                <>
                  <br />
                  Diesel available
                </>
              )}
              {station.opening_hours && (
                <>
                  <br />
                  Hours: {station.opening_hours}
                </>
              )}
            </>
          ) : (
            <em>approximate location — no station verified nearby</em>
          )}
        </>
      )}
      <br />
      {formatTime(stop.start)} · {formatDuration(stop.duration_hours)}
      <br />
      Mile {Math.round(stop.mile)}
      {station && (
        <>
          <br />
          <a
            href={`https://www.google.com/maps/search/?api=1&query=${station.coords[0]},${station.coords[1]}`}
            target="_blank"
            rel="noopener noreferrer"
            style={{ fontWeight: 600 }}
          >
            View on Google Maps ↗
          </a>
          <br />
          <span style={{ fontSize: "11px", color: "#4d5a55" }}>
            photos, reviews and live hours
          </span>
        </>
      )}
    </Popup>
  );
}

export default function RouteMap({
  route,
  stops,
  segments,
  totalMiles,
  focusedSegment,
}: Props) {
  const { current } = route.locations;
  const markerRefs = useRef<(L.Marker | null)[]>([]);

  const cumulative = useMemo(
    () => cumulativeMiles(route.geometry),
    [route.geometry],
  );

  // segments index -> stops index (stops are the non-driving segments in order)
  const stopIndexOf = useMemo(() => {
    const m = new Map<number, number>();
    let n = 0;
    segments.forEach((seg, i) => {
      if (seg.kind !== "drive") m.set(i, n++);
    });
    return m;
  }, [segments]);

  const highlight = useMemo(() => {
    if (focusedSegment === null) return null;
    const seg = segments[focusedSegment];
    if (!seg || seg.kind !== "drive") return null;
    return sliceByMiles(
      route.geometry,
      cumulative,
      seg.start_mile,
      seg.end_mile,
      totalMiles,
    );
  }, [focusedSegment, segments, route.geometry, cumulative, totalMiles]);

  return (
    <MapContainer
      center={current.coords}
      zoom={5}
      className="h-[380px] w-full rounded-md border border-rule sm:h-[520px]"
      scrollWheelZoom
    >
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <Polyline
        positions={route.geometry}
        pathOptions={{ color: "#0e6b4a", weight: 4, opacity: 0.85 }}
      />
      {highlight && (
        <Polyline
          positions={highlight}
          pathOptions={{ color: "#e8620c", weight: 6, opacity: 0.9 }}
        />
      )}
      <FitBounds geometry={route.geometry} />
      <FocusHandler
        segments={segments}
        focusedSegment={focusedSegment}
        highlight={highlight}
        stopIndexOf={stopIndexOf}
        stops={stops}
        markerRefs={markerRefs}
      />

      <Marker position={current.coords} icon={pinIcon("#1a2321", "●")}>
        <Popup>
          <strong>Start</strong>
          <br />
          {current.label}
        </Popup>
      </Marker>

      {/* dashed spur: the short detour off the highway to a real station */}
      {stops.map((stop, i) =>
        stop.route_point && stop.station ? (
          <Polyline
            key={`spur-${i}`}
            positions={[stop.route_point, stop.station.coords]}
            pathOptions={{
              color: "#b48a1f",
              weight: 2.5,
              dashArray: "6 6",
              opacity: 0.9,
            }}
          />
        ) : null,
      )}

      {stops.map((stop, i) => {
        const meta = STOP_META[stop.kind];
        return (
          <Marker
            key={i}
            position={stop.coords}
            icon={pinIcon(meta.color, meta.icon)}
            ref={(m) => {
              markerRefs.current[i] = m;
            }}
          >
            {stopPopup(stop)}
          </Marker>
        );
      })}
    </MapContainer>
  );
}
