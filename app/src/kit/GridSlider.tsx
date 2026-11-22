// The grid slider (ARCH-21, 06-DESIGN D-3.2, SC 2.5.7): a native range input over the grid INDEX (grid points are uneven) with aria-valuetext in units,
// plus a number field that snaps to the nearest grid point, so every value shown is an exact pre-computed point, never interpolated. Session V30 (B2); F6 wires it.
import { useEffect, useId, useState } from "react";

/** The grid index whose value is nearest to v; a tie goes to the lower point, values past either end clamp to it. */
export function nearestIndex(grid: readonly number[], v: number): number {
  let best = 0;
  for (let i = 1; i < grid.length; i++) if (Math.abs(grid[i] - v) < Math.abs(grid[best] - v)) best = i;
  return best;
}

export interface GridSliderProps {
  label: string;
  /** The sorted grid of exact points (strictly increasing). */
  grid: readonly number[];
  /** The selected grid index. */
  index: number;
  /** The value in units, e.g. "$12,000 per unit"; used for aria-valuetext and the visible value. */
  format: (v: number) => string;
  onChange: (index: number) => void;
  /** A re-run is in progress; values shown are from the previous settings. */
  busy?: boolean;
  /** The run_hash of the values shown while busy (D-3.2 visible text). */
  runHash?: string;
}

export function GridSlider({ label, grid, index, format, onChange, busy = false, runHash }: GridSliderProps): React.JSX.Element {
  if (grid.length === 0 || grid.some((v, i) => !Number.isFinite(v) || (i > 0 && v <= grid[i - 1]))) {
    throw new Error("GridSlider: the grid must be a non-empty, strictly increasing list of finite numbers");
  }
  const i = Math.min(Math.max(0, Math.round(index)), grid.length - 1);
  const value = grid[i];
  const id = useId();
  const [draft, setDraft] = useState(String(value));
  useEffect(() => setDraft(String(value)), [value]);
  const commit = () => {
    const v = draft.trim() === "" ? NaN : Number(draft);
    if (!Number.isFinite(v)) {
      setDraft(String(value));
      return;
    }
    const j = nearestIndex(grid, v);
    setDraft(String(grid[j]));
    if (j !== i) onChange(j);
  };
  return (
    <div role="group" aria-labelledby={`${id}-l`} aria-busy={busy} className="grid-slider">
      <label id={`${id}-l`} htmlFor={`${id}-r`}>
        {label}
      </label>
      <input
        id={`${id}-r`}
        type="range"
        min={0}
        max={grid.length - 1}
        step={1}
        value={i}
        aria-valuetext={format(value)}
        onChange={(e) => onChange(Number(e.currentTarget.value))}
      />
      <input
        type="number"
        aria-label={`${label}, exact value`}
        min={grid[0]}
        max={grid[grid.length - 1]}
        value={draft}
        onChange={(e) => setDraft(e.currentTarget.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") commit();
        }}
      />
      <output htmlFor={`${id}-r`}>{format(value)}</output>
      {busy ? <p className="grid-slider-busy">{`Re-running; values shown are from previous settings (run ${runHash ?? "unknown"})`}</p> : null}
    </div>
  );
}
