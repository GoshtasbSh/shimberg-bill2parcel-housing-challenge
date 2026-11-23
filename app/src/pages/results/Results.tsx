// The Florida results route "/fl/:bill/:run?view=map|table&run_hash=": picks the phone page (480 px or less: M2, M3, M9, M10, M16),
// the one-column reflow (481 to 1023 px: D2-zoom200) or the desktop page (D2, D2b, D2c, D2-loading). Session F3 made it (WP1).
// It is a lazy route chunk (app/src/routes/public/results.tsx); the county outlines are a further lazy chunk the route passes in (mapSlot.tsx).
// The Vite mode figma reads ?figma-state= (pending, passed) to show the frame states the gate checks; no other build reads it.
// WP2 (Session F3): with ?geo=county:<fips> the route renders the county page instead (D3 desktop, M5 phone; County.tsx).
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
// results-page.css first, so the phone sheet styles (results-phone.css, imported by Phone.tsx) win at equal specificity.
import "./results-page.css";
import { usePhone } from "../../layout/DesktopShell";
import { PublicDesktopShell } from "../../layout/DesktopShell";
import { figmaState } from "../../figma/state";
import { useFocusH1 } from "../../data/PageState";
import { useResults } from "./data";
import { DeskBar, DeskBody, useRouteParams, useView, ZoomBar, type DeskSlug } from "./Desk";
import { scopeName } from "../../content/scope";
import { FIGMA, frameOf } from "./parts";
import { MapSlot, type MapComponent } from "./mapSlot";
import PhonePage from "./Phone";
import { CountyDesk, CountyPhone, frameFips, geoFips, useCounty } from "./County";
import DistrictPending from "../../data/DistrictPending";


const ZOOM_QUERY = "(max-width: 1023px)";

/** True from 481 to 1023 px: the D2-zoom200 one-column layout; live on resize. */
function useZoom(): boolean {
  const [zoom, setZoom] = useState(() => typeof window.matchMedia === "function" && window.matchMedia(ZOOM_QUERY).matches);
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia(ZOOM_QUERY);
    const on = (): void => setZoom(mq.matches);
    on();
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return zoom;
}

export default function ResultsPage({ CountyMap }: { CountyMap: MapComponent }): React.JSX.Element {
  const [sp] = useSearchParams();
  const geo = sp.get("geo");
  // Session V28 (BN-2, D-3.3): a district geo shows the district-pending card until the district plan is confirmed.
  const district = !FIGMA && geo?.startsWith("district:") ? geo.slice("district:".length) : null;
  if (district) return <DistrictPending id={district} />;
  return (
    <MapSlot value={CountyMap}>
      {geo === null ? <Page /> : <CountyPage fips={FIGMA ? (frameFips() ?? geoFips(geo)) : geoFips(geo)} />}
    </MapSlot>
  );
}

/** ?geo=county:<fips>: the county page (D3, M5); a geo that names no county shows the not-computed card, never a number. */
function CountyPage({ fips }: { fips: string | null }): React.JSX.Element {
  const phone = usePhone();
  const { result, run_hash } = useCounty(fips);
  const params = useRouteParams(run_hash);
  useFocusH1(undefined, result.status);
  return phone ? <CountyPhone result={result} fips={fips} params={params} /> : <CountyDesk result={result} fips={fips} params={params} />;
}

function Page(): React.JSX.Element {
  const phone = usePhone();
  const zoom = useZoom() && !phone;
  const { result, run_hash } = useResults();
  const params = useRouteParams(run_hash);
  const [view, setView] = useView();
  const state = FIGMA ? figmaState() : null;
  const pending = state === "pending";
  const passed = state === "passed";
  useFocusH1(undefined, result.status);
  // Vite mode figma only: the D2, D2b, D2c and D2-zoom200 frames are 1315.5 and 1456.5 px tall, so their PNG's last row is half
  // transparent. The page then ends at the half pixel over an unpainted canvas, as the frame does (no other build runs this).
  useEffect(() => {
    if (!FIGMA) return;
    const b = document.body.style;
    const prev = b.background;
    b.background = "transparent";
    return () => {
      b.background = prev;
    };
  }, []);
  if (phone) {
    return <PhonePage result={result} view={view} onView={setView} passed={passed} pending={pending} params={params} />;
  }
  const slug: DeskSlug | "" = !FIGMA ? "" : pending ? "d2-loading" : zoom ? "d2-zoom200" : passed ? "d2c" : view === "table" ? "d2b" : "d2";
  const shell = result.status === "ok" || result.status === "superseded" ? result.figure[0] : null;
  const body = <DeskBody slug={slug} result={pending ? { status: "pending" } : result} view={view} onView={setView} passed={passed} zoom={zoom} params={params} />;
  if (zoom) {
    return (
      <div className="rs-zoom" {...(slug ? { "data-figma-key": slug } : {})}>
        <ZoomBar f={frameOf(slug)} params={params} view={view} onView={setView} scope={scopeName(shell?.places)} />
        {body}
      </div>
    );
  }
  return (
    <PublicDesktopShell figmaKey={slug || undefined} top={<DeskBar slug={slug} current="d2" params={params} shell={shell} />}>
      {body}
    </PublicDesktopShell>
  );
}
