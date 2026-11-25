// The parcel lookup's address box (team lead 2026-11-25: any US address, suggestions while typing; Figma R2a): an ARIA combobox that asks
// for suggestions 200 ms after typing stops, lists the run's parcels first and other US addresses (OpenStreetMap via the API's geocoder)
// after, marks an address outside the run's counties, and is driven by arrows, Enter and Escape. The lead made it on 2026-11-25.
import { useEffect, useId, useRef, useState } from "react";
import type { AddressSuggestion } from "../api/workbench";
import { FIGMA_ICONS } from "../kit/figma-icons";

const WAIT_MS = 200;
const MIN = 2;

type Props = {
  suggest: (q: string) => Promise<AddressSuggestion[]>;
  onPick: (s: AddressSuggestion) => void;
  /** The run's county FIPS codes: a geocoder suggestion elsewhere is marked "outside this run". */
  runCounties: string[];
  /** Text to show and search at once (a city chosen on the map, or ?q= in the address). */
  initial?: string;
  autoFocus?: boolean;
  /** The input itself, so the page can return focus to it (a card closed, a city chosen). */
  inputRef?: React.RefObject<HTMLInputElement | null>;
  label?: string;
};

export function AddressBox({ suggest, onPick, runCounties, initial = "", autoFocus = false, inputRef, label = "Address, parcel ID or city" }: Props): React.JSX.Element {
  const [q, setQ] = useState(initial);
  const [items, setItems] = useState<AddressSuggestion[] | null>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [error, setError] = useState(false);
  const listId = useId();
  const inputId = useId();
  const seq = useRef(0);
  const Search = FIGMA_ICONS.search;
  const Pin = FIGMA_ICONS.pin;
  const MapI = FIGMA_ICONS.map;
  const X = FIGMA_ICONS.x;

  useEffect(() => setQ(initial), [initial]);
  useEffect(() => {
    const text = q.trim();
    if (text.length < MIN) {
      setItems(null);
      return;
    }
    const n = ++seq.current;
    const t = window.setTimeout(() => {
      suggest(text).then(
        (got) => {
          if (n !== seq.current) return; // a later keystroke won
          setItems(got);
          setError(false);
          setActive(-1);
        },
        () => {
          if (n !== seq.current) return;
          setItems([]);
          setError(true);
        },
      );
    }, WAIT_MS);
    return () => window.clearTimeout(t);
  }, [q, suggest]);

  const list = items ?? [];
  const shown = open && items !== null;
  const pick = (s: AddressSuggestion): void => {
    setQ(s.label);
    setOpen(false);
    setActive(-1);
    onPick(s);
  };
  const onKey = (e: React.KeyboardEvent<HTMLInputElement>): void => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setOpen(true);
      if (list.length) setActive((a) => (a + 1) % list.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (list.length) setActive((a) => (a <= 0 ? list.length - 1 : a - 1));
    } else if (e.key === "Enter") {
      const s = list[active >= 0 ? active : 0];
      if (shown && s) {
        e.preventDefault();
        pick(s);
      }
    } else if (e.key === "Escape") {
      setOpen(false);
      setActive(-1);
    }
  };
  const inRun = (s: AddressSuggestion) => s.parcel_id !== null || (s.county_fips !== null && runCounties.includes(s.county_fips));
  const groups: Array<[string, AddressSuggestion[]]> = [
    ["In this run · parcels", list.filter((s) => s.source === "parcel")],
    ["Any US address · OpenStreetMap", list.filter((s) => s.source === "geocoder")],
  ];
  const optId = (i: number) => `${listId}-o${i}`;
  return (
    <div className="ab">
      <label htmlFor={inputId} className="sr">{label}</label>
      <div className="ab-field">
        <Search size={18} aria-hidden="true" />
        <input
          ref={inputRef}
          id={inputId}
          role="combobox"
          aria-expanded={shown}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={shown && active >= 0 ? optId(active) : undefined}
          type="search"
          value={q}
          placeholder="Any US address, a parcel ID or a city"
          autoComplete="off"
          spellCheck={false}
          autoFocus={autoFocus}
          onChange={(e) => {
            setQ(e.target.value);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => window.setTimeout(() => setOpen(false), 120)}
          onKeyDown={onKey}
        />
        {q ? (
          <button type="button" className="ab-clear" aria-label="Clear the address" onClick={() => { setQ(""); setItems(null); }}>
            <X size={16} />
          </button>
        ) : null}
      </div>
      {shown ? (
        list.length ? (
          <div className="ab-pop">
            <ul id={listId} role="listbox" aria-label="Suggestions">
              {groups.map(([title, rows]) =>
                rows.length ? (
                  <li key={title} role="presentation">
                    <span className="ab-group" aria-hidden="true">{title}</span>
                    <ul role="presentation">
                      {rows.map((s) => {
                        const i = list.indexOf(s);
                        const out = !inRun(s);
                        const Icon = s.source === "parcel" ? Pin : MapI;
                        return (
                          <li
                            key={i}
                            id={optId(i)}
                            role="option"
                            aria-selected={i === active}
                            className={`ab-opt${i === active ? " on" : ""}`}
                            onMouseDown={(e) => {
                              e.preventDefault();
                              pick(s);
                            }}
                            onMouseEnter={() => setActive(i)}
                          >
                            <Icon size={16} aria-hidden="true" />
                            <span className="ab-text">
                              <span className="ab-main">{s.label}</span>
                              <span className={s.parcel_id ? "ab-sub mono" : "ab-sub"}>
                                {s.parcel_id ? `parcel ${s.parcel_id}` : out ? "outside this run" : "finds the parcel at this point"}
                              </span>
                            </span>
                            {out ? <span className="ab-tag warn">outside this run</span> : null}
                          </li>
                        );
                      })}
                    </ul>
                  </li>
                ) : null,
              )}
            </ul>
            <p className="ab-foot">Up and down to move, Enter to open, Esc to close · other US addresses: OpenStreetMap (ODbL)</p>
          </div>
        ) : (
          <p className="ab-none" role="status">
            {error
              ? "Suggestions are not available right now; try again."
              : "No address matches yet. Keep typing the street number and name, or try the parcel ID."}
          </p>
        )
      ) : null}
    </div>
  );
}
