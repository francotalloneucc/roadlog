import L from "leaflet";

/** Teardrop map pin used across the picker and the route map. */
export function pinIcon(color: string, glyph: string) {
  return L.divIcon({
    className: "",
    html: `<div style="
        width:28px;height:28px;border-radius:50% 50% 50% 0;
        transform:rotate(-45deg);background:${color};
        border:2px solid #fdfdfb;box-shadow:0 1px 4px rgb(0 0 0 / .4);
        display:flex;align-items:center;justify-content:center;">
        <span style="transform:rotate(45deg);font-size:12px;color:#fff;line-height:1">${glyph}</span>
      </div>`,
    iconSize: [28, 28],
    iconAnchor: [14, 26],
    popupAnchor: [0, -24],
  });
}

/** The three trip locations share pin colors between form, picker and route map. */
export const LOCATION_PIN = {
  current: { color: "#1a2321", glyph: "●", label: "Start" },
  pickup: { color: "#178578", glyph: "▲", label: "Pickup" },
  dropoff: { color: "#0b3d2e", glyph: "■", label: "Drop-off" },
} as const;

export type LocationKey = keyof typeof LOCATION_PIN;
