// The Illustrative demo banner, moved out of Panel.tsx by Session V27 so the first route (PageState) loads it alone. Panel.tsx
// re-exports it; nothing renders differently.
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
