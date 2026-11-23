// The skip link (WCAG 2.4.1): the first focusable element on every route, visually hidden until it has focus (.sr .skip in tokens.css), so
// no Figma frame changes. Activating it moves focus to the h1 of the main landmark, or to main itself, and works under any --base
// because it never navigates. Session V31-skip made it; App.tsx renders it before the routes. Its text is the generated first-route
// constant SKIP_TO_MAIN (vocab term skip_to_main), so VOCAB stays out of the entry chunk.
import { SKIP_TO_MAIN } from "../api/emptyValue";

function skip(e: React.MouseEvent<HTMLAnchorElement>): void {
  e.preventDefault();
  const main = document.querySelector<HTMLElement>("main");
  const target = main?.querySelector<HTMLElement>("h1") ?? main;
  if (!target) return;
  if (!target.hasAttribute("tabindex")) target.tabIndex = -1;
  target.focus();
}

export function SkipLink(): React.JSX.Element {
  return (
    <a className="sr skip" href="#main" onClick={skip}>
      {SKIP_TO_MAIN}
    </a>
  );
}
