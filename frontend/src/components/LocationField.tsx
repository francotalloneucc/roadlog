import { useEffect, useId, useRef, useState } from "react";
import { autocomplete, type GeocodeMatch } from "../api/geocode";
import { LOCATION_PIN, type LocationKey } from "../lib/mapIcons";

export interface LocationValue {
  text: string;
  /** Exact coordinates when picked from a suggestion or the map — null
   * while the text is free-typed (backend geocodes it on submit). */
  coords: [number, number] | null;
}

interface Props {
  fieldKey: LocationKey;
  label: string;
  placeholder: string;
  value: LocationValue;
  onChange: (value: LocationValue) => void;
  picking: boolean;
  onTogglePick: () => void;
}

const DEBOUNCE_MS = 350;
const MIN_CHARS = 3;

export default function LocationField({
  fieldKey,
  label,
  placeholder,
  value,
  onChange,
  picking,
  onTogglePick,
}: Props) {
  const [options, setOptions] = useState<GeocodeMatch[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const rootRef = useRef<HTMLDivElement>(null);
  const skipNextFetch = useRef(false);
  const listId = useId();

  // debounced suggestion fetch; selecting an option must not re-trigger it
  useEffect(() => {
    if (skipNextFetch.current) {
      skipNextFetch.current = false;
      return;
    }
    const query = value.text.trim();
    if (query.length < MIN_CHARS || value.coords) {
      setOptions([]);
      setOpen(false);
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const results = await autocomplete(query, controller.signal);
        setOptions(results);
        setOpen(results.length > 0);
        setActive(-1);
      } catch {
        /* aborted or offline: keep quiet, text geocoding still works */
      }
    }, DEBOUNCE_MS);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [value.text, value.coords]);

  useEffect(() => {
    const onClickOutside = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, []);

  const select = (match: GeocodeMatch) => {
    skipNextFetch.current = true;
    onChange({ text: match.label, coords: match.coords });
    setOpen(false);
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (!open) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((a) => Math.min(a + 1, options.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => Math.max(a - 1, 0));
    } else if (e.key === "Enter" && active >= 0) {
      e.preventDefault();
      select(options[active]);
    } else if (e.key === "Escape") {
      setOpen(false);
    }
  };

  const pin = LOCATION_PIN[fieldKey];

  return (
    <div ref={rootRef} className="relative">
      <div className="mb-1 flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wider text-ink-soft">
          <span
            aria-hidden
            className="mr-1.5 inline-block h-2 w-2 rounded-full align-middle"
            style={{ backgroundColor: pin.color }}
          />
          {label}
        </span>
        <button
          type="button"
          onClick={onTogglePick}
          aria-pressed={picking}
          className={`rounded border px-2 py-0.5 text-[11px] font-semibold transition-colors
            focus:outline-none focus-visible:ring-2 focus-visible:ring-sign-600 ${
              picking
                ? "border-sign-600 bg-sign-600 text-white"
                : "border-rule bg-white text-ink-soft hover:border-sign-600 hover:text-sign-600"
            }`}
        >
          {picking ? "Click the map…" : "Pick on map"}
        </button>
      </div>
      <input
        type="text"
        required
        role="combobox"
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={active >= 0 ? `${listId}-${active}` : undefined}
        value={value.text}
        placeholder={placeholder}
        onChange={(e) => onChange({ text: e.target.value, coords: null })}
        onKeyDown={onKeyDown}
        onFocus={() => options.length > 0 && !value.coords && setOpen(true)}
        className="w-full rounded border border-rule bg-white px-3 py-2.5 text-ink
                   placeholder:text-ink-soft/40 focus:border-sign-600 focus:outline-none
                   focus:ring-2 focus:ring-sign-600/25"
      />
      {value.coords && (
        <span className="pointer-events-none absolute right-2.5 top-[34px] text-sign-600" title="Exact location set">
          ✓
        </span>
      )}
      {open && (
        <ul
          id={listId}
          role="listbox"
          className="absolute z-[1100] mt-1 w-full overflow-hidden rounded-md border border-rule
                     bg-white shadow-lg"
        >
          {options.map((opt, i) => (
            <li
              key={`${opt.label}-${i}`}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => {
                e.preventDefault(); // keep input focus
                select(opt);
              }}
              onMouseEnter={() => setActive(i)}
              className={`cursor-pointer px-3 py-2 text-sm ${
                i === active ? "bg-sign-100 text-sign-900" : "text-ink"
              }`}
            >
              {opt.label}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
