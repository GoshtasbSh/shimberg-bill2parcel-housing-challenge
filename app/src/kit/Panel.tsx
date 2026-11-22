// Panel surface, headline number block, callout and fixture banner, plus the count formatter every number goes through.
// Session 09; zero shows as 0, a missing value shows the vocab "no value" label (V10, D-3.12), and the plus sign appears only on positive numbers.
// V30 (B4, ARCH-21, DM3-9): a homes headline whose median rounds to zero never reads "0 homes"; it reads "under 1" and, when known, the chance of any homes.
import { NO_VALUE } from "../api/emptyValue";
const NF = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

/** Thousands separators; null or a non-finite value gives the vocab "no value" label; zero (and anything rounding to it) gives "0". */
export function formatCount(n: number | null): string {
  if (n === null || !Number.isFinite(n)) return NO_VALUE;
  const r = Math.round(n);
  return r === 0 ? "0" : NF.format(r);
}

/** Like formatCount but with a plus sign on positive values. */
export function formatSigned(n: number | null): string {
  const text = formatCount(n);
  return n !== null && Number.isFinite(n) && Math.round(n) > 0 ? `+${text}` : text;
}

export function Panel({ children, floating = false }: { children: React.ReactNode; floating?: boolean }): React.JSX.Element {
  return <div className={floating ? "panel floating" : "panel"}>{children}</div>;
}

export interface HeadlineProps {
  label: string;
  context: string;
  value: number | null;
  caption: string;
  p10: number | null;
  p90: number | null;
  comparison: string;
  /** The share of draws with at least one home (0-1); shown only when the median rounds to zero (DM3-9). */
  chanceAny?: number | null;
}

/** ARCH-21 never "0 homes": the median of homes is below one half in size, so the headline says "under 1" instead of a bare 0. */
export const UNDER_ONE = "under 1";

export function Headline({ label, context, value, caption, p10, p90, comparison, chanceAny }: HeadlineProps): React.JSX.Element {
  const interval = p10 === null || p90 === null ? NO_VALUE : `${formatCount(p10)}–${formatCount(p90)}`;
  const zero = value !== null && Number.isFinite(value) && Math.round(value) === 0;
  const chance = zero && chanceAny !== undefined && chanceAny !== null && Number.isFinite(chanceAny) ? Math.round(chanceAny * 10) : null;
  // A small positive chance that rounds to 0 in 10 reads "under 1 in 10", never "0 in 10"; only a true zero reads 0.
  const chanceText = chance === null ? null : chance === 0 && chanceAny! > 0 ? UNDER_ONE : String(chance);
  return (
    <div className="impact">
      <div className="lab">{label}</div>
      <div className="ctx">{context}</div>
      <div className="big">{zero ? UNDER_ONE : formatSigned(value)}</div>
      <div className="cap">{caption}</div>
      {chanceText === null ? null : <div className="cap">{`Chance of any homes: ${chanceText} in 10`}</div>}
      <div className="int">
        <span>80% simulation interval: {interval}</span>
        <br />
        <span>{comparison}</span>
      </div>
    </div>
  );
}

export function Callout({ tone, title, children }: { tone: "info" | "warn" | "bad"; title: string; children: React.ReactNode }): React.JSX.Element {
  return (
    <div className={`callout ${tone}`} role="note">
      <strong>{title}</strong>
      <div>{children}</div>
    </div>
  );
}

/** Shows the Illustrative demo banner only when the numbers on screen are fixtures. */
export function FixtureBanner({ fixture }: { fixture: boolean }): React.JSX.Element | null {
  if (!fixture) return null;
  return (
    <div className="fixture-banner" role="status">
      <b>Illustrative demo</b>
      <span>Every number on this screen is a fixture, not a result.</span>
    </div>
  );
}
