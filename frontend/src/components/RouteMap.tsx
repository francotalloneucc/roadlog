import L from "leaflet";
import { useEffect, useRef } from "react";
import {
  MapContainer,
  Marker,
  Polyline,
  Popup,
  TileLayer,
  useMap,
} from "react-leaflet";
import { STOP_META, formatDuration, formatTime } from "../lib/duty";
import { pinIcon } from "../lib/mapIcons";
import type { RouteInfo, Stop } from "../types/trip";

interface Props {
  route: RouteInfo;
  stops: Stop[];
  /** Timeline selection: fly to this stop and open its popup. */
  focusedStop: number | null;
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

/** Reacts to timeline clicks: fly to the stop and open its popup. */
function FocusStop({ stops, focusedStop, markerRefs }: {
  stops: Stop[];
  focusedStop: number | null;
  markerRefs: React.MutableRefObject<(L.Marker | null)[]>;
}) {
  const map = useMap();
  useEffect(() => {
    if (focusedStop === null) return;
    const stop = stops[focusedStop];
    if (!stop) return;
    map.flyTo(stop.coords, Math.max(map.getZoom(), 10), { duration: 0.8 });
    const timer = setTimeout(
      () => markerRefs.current[focusedStop]?.openPopup(),
      850,
    );
    return () => clearTimeout(timer);
  }, [map, stops, focusedStop, markerRefs]);
  return null;
}

function googleMapsUrl(coords: [number, number]) {
  return `https://www.google.com/maps/search/?api=1&query=${coords[0]},${coords[1]}`;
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
            href={googleMapsUrl(station.coords)}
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

export default function RouteMap({ route, stops, focusedStop }: Props) {
  const { current } = route.locations;
  const markerRefs = useRef<(L.Marker | null)[]>([]);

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
      <FitBounds geometry={route.geometry} />
      <FocusStop stops={stops} focusedStop={focusedStop} markerRefs={markerRefs} />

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
