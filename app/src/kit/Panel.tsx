// Panel surface, headline number block, callout and fixture banner, plus the count formatter every number goes through.
// Session 09; zero shows as 0, a missing value shows as No estimate, and the plus sign appears only on positive numbers.
const NF = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

/** Thousands separators; null or a non-finite value gives "No estimate"; zero (and anything rounding to it) gives "0". */
export function formatCount(n: number | null): string {
  if (n === null || !Number.isFinite(n)) return "No estimate";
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
}

export function Headline({ label, context, value, caption, p10, p90, comparison }: HeadlineProps): React.JSX.Element {
  const interval = p10 === null || p90 === null ? "No estimate" : `${formatCount(p10)} to ${formatCount(p90)}`;
  return (
    <div className="impact">
      <div className="lab">{label}</div>
      <div className="ctx">{context}</div>
      <div className="big">{formatSigned(value)}</div>
      <div className="cap">{caption}</div>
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
