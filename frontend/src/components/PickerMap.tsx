import { MapContainer, Marker, Popup, TileLayer, useMapEvents } from "react-leaflet";
import { LOCATION_PIN, pinIcon, type LocationKey } from "../lib/mapIcons";
import type { LocationValue } from "./LocationField";

interface Props {
  locations: Record<LocationKey, LocationValue>;
  picking: LocationKey | null;
  onPick: (key: LocationKey, lat: number, lng: number) => void;
}

function ClickHandler({ picking, onPick }: {
  picking: LocationKey | null;
  onPick: Props["onPick"];
}) {
  useMapEvents({
    click(e) {
      if (picking) onPick(picking, e.latlng.lat, e.latlng.lng);
    },
  });
  return null;
}

/** US-wide map where the three trip locations can be placed as pins. */
export default function PickerMap({ locations, picking, onPick }: Props) {
  return (
    <div className="relative h-full min-h-[380px]">
      <MapContainer
        center={[39.5, -96.5]}
        zoom={4}
        className={`h-full w-full rounded-md border border-rule ${
          picking ? "cursor-crosshair" : ""
        }`}
        scrollWheelZoom
      >
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        <ClickHandler picking={picking} onPick={onPick} />
        {(Object.keys(LOCATION_PIN) as LocationKey[]).map((key) => {
          const value = locations[key];
          if (!value.coords) return null;
          const pin = LOCATION_PIN[key];
          return (
            <Marker key={key} position={value.coords} icon={pinIcon(pin.color, pin.glyph)}>
              <Popup>
                <strong>{pin.label}</strong>
                <br />
                {value.text}
              </Popup>
            </Marker>
          );
        })}
      </MapContainer>
      {picking && (
        <div
          className="pointer-events-none absolute inset-x-0 top-3 z-[1000] mx-auto w-fit rounded
                     bg-sign-900/90 px-4 py-1.5 text-sm font-semibold text-white shadow"
          role="status"
        >
          Click the map to set the {LOCATION_PIN[picking].label.toLowerCase()} location
        </div>
      )}
    </div>
  );
}
