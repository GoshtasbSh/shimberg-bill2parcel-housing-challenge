// The gallery's Figma page-04 component sheet: one specimen per component PNG in docs/design/figma-v2/components/, in a forced light
// and a forced dark block, each tagged data-spec / data-spec-theme for the component gate (app/e2e/figma/components.json), plus the
// frame-level pieces with no page-04 PNG. Session F1 made it (WP2). Specimen boxes have the PNG size; content inside uses flow layout.
// Session F3 (round 1, add-only) added the restyled county map specimen (map-florida-counties): light is the page-04 component (every
// county tier 3 at 1000 x 979), dark is the page-06 D2 instance (the D2 tier classes at 839 x 821.5). Styling only; map logic is V29's.
// Run 10 (H2): a specimen inside a Scroll region keeps its PNG width (no max-width squeeze to the block); the region scrolls instead.
import { useState } from "react";
import { Card, Dialog } from "../kit/Card";
import { Button } from "../kit/Controls";
import { RangeBar } from "../kit/DataTable";
import { ClauseQuote, TraceChain, type TraceStep } from "../kit/Evidence";
import { FuturesStrip } from "../kit/FuturesStrip";
import { FIGMA_ICONS } from "../kit/figma-icons";
import { Brand, Seal, SourceMarker, TierChip, type Tier } from "../kit/Marks";
import { Stamp, STAMP_KINDS, type StampKind } from "../kit/Stamp";
import { RESULTS } from "../content/results";
import CountyMap, { type MapClass, type MapStyle } from "../pages/results/CountyMap";
import { SPECIMEN as T, SPECIMEN_IS_SYNTHETIC } from "./page04-text";

type Theme = "light" | "dark";
type IconName = keyof typeof FIGMA_ICONS;

const CSS = `.p4{display:flex;flex-direction:column;gap:24px}
.p4-block{display:flex;flex-wrap:wrap;gap:24px 32px;align-items:flex-start;padding:16px;border-radius:12px}
.p4-fig{margin:0;display:flex;flex-direction:column;gap:6px;max-width:100%;min-width:0}
.p4-fig figcaption{font-size:12px;line-height:16px;color:var(--text-secondary);overflow-wrap:anywhere}
.p4-spec{position:relative;max-width:100%;display:flex;align-items:flex-start}
.p4-set{display:flex;flex-direction:column;align-items:flex-start;padding:16px}
.p4-icons{display:flex;flex-wrap:wrap;gap:12px}
.p4-icons .p4-fig{width:96px}
.p4-icons .p4-spec{display:flex;color:var(--text-primary)}
.p4-scroll{overflow-x:auto;max-width:100%}
.p4-scroll>.p4-fig,.p4-scroll .p4-spec{max-width:none}
.p4-scroll:focus-visible{border-radius:4px}
@media (min-width:600px){[data-spec="seal-run-check"] .seal-detail{white-space:nowrap}}`;
/* The seal specimen holds the Figma insets exactly (15.5 / 19.5), so the detail line (Inter wght-only, 0.7 px wider than Figma's 342)
   would wrap in the 431 px box; here it stays on one line and overhangs into the right inset (wide viewports only: at 320 px it would scroll the page, WCAG 1.4.10).
   The component itself still wraps. */

/** A gated specimen box: exactly the PNG size (width, min-height), named for components.json. */
function Spec({ name, theme, w, h, children, style }: { name: string; theme: Theme; w: number; h: number; children: React.ReactNode; style?: React.CSSProperties }): React.JSX.Element {
  return (
    <figure className="p4-fig">
      <div className="p4-spec" data-spec={name} data-spec-theme={theme} style={{ width: w, minHeight: h, ...style }}>{children}</div>
      <figcaption>{name}</figcaption>
    </figure>
  );
}

/** A fixed-size graphic specimen (set sheet, dot plot, range bar) scrolls in its own labelled, keyboard-focusable region at narrow
    widths (the 1.4.10 exception for two-dimensional content); text specimens reflow instead. */
function Scroll({ label, children }: { label: string; children: React.ReactNode }): React.JSX.Element {
  return <div className="p4-scroll" tabIndex={0} role="region" aria-label={label}>{children}</div>;
}

const BUTTONS: Array<{ kind: "primary" | "secondary" | "ghost"; size: "l" | "m"; w: Record<Theme, number> }> = [
  { kind: "primary", size: "l", w: { light: 81, dark: 241 } },
  { kind: "primary", size: "m", w: { light: 70, dark: 151 } },
  { kind: "secondary", size: "l", w: { light: 83, dark: 168 } },
  { kind: "secondary", size: "m", w: { light: 72, dark: 169 } },
  { kind: "ghost", size: "l", w: { light: 81, dark: 124 } },
  { kind: "ghost", size: "m", w: { light: 70, dark: 142 } },
];
const STAMP_W: Record<Theme, Record<StampKind, number>> = {
  light: { "not-passed": 295, passed: 295, "not-backtested": 295, estimate: 295, proxy: 295, illustrative: 295 },
  dark: { "not-passed": 295, passed: 77, "not-backtested": 328, estimate: 199, proxy: 85, illustrative: 275 },
};
const TIERS: Array<{ tier: Tier; slug: string; w: number }> = [
  { tier: "1", slug: "1", w: 144 },
  { tier: "2", slug: "2", w: 152 },
  { tier: "3", slug: "3", w: 153 },
  { tier: "excluded", slug: "excluded", w: 93 },
];
/** The D2 dark instance's tier per county (figma mode only; the same lists as pages/results/figmaResults.ts frameTierClass, kept here
 *  so the gallery and the results route share no chunk: sharing one adds 9 B gz to the first route, measured 2026-11-09). */
const D2_TIERS: Record<string, MapClass> =
  import.meta.env.MODE !== "figma"
    ? {}
    : Object.fromEntries([
        ...["12001", "12011", "12057", "12073", "12086", "12095", "12103"].map((f) => [f, "tier-1"]),
        ...["12009", "12021", "12031", "12071", "12099", "12101", "12105", "12115", "12117", "12127"].map((f) => [f, "tier-2"]),
        ["12087", "excluded"],
      ]);
const d2Tier = (fips: string): MapClass => D2_TIERS[fips] ?? "tier-3";

/** The county map specimen per theme: box (the PNG size), map size, county class and strokes (1.2 viewBox units at the map scale). */
const MAP_SPEC: Record<Theme, { w: number; h: number; mw: number; mh: number; classOf: (fips: string) => MapClass; style: MapStyle }> = {
  light: { w: 1000, h: 979, mw: 1000, mh: 979, classOf: () => "tier-3", style: { stroke: 1.2, dash: [3.4884, 2.3256] } },
  dark: { w: 840, h: 822, mw: 839.122, mh: 821.5, classOf: d2Tier, style: { stroke: 1.00695, dash: [2.92717, 1.95145] } },
};

const TRACE_ICONS: IconName[] = ["quote", "file-text", "engine", "chart"];

/** Dark icon specimens are the page-06 instances the dark PNGs were rendered from: size in px and the token the instance paints with. */
const ICON_DARK: Partial<Record<IconName, [number, string]>> = {
  alert: [16, "--status-warn-text"], "arrow-right": [14, "--accent-text"], book: [15, "--accent-text"], chart: [15, "--accent-on"],
  "check-circle": [14, "--status-good-text"], check: [12, "--accent-on"], "chevron-down": [14, "--text-tertiary"], "chevron-right": [14, "--text-tertiary"],
  "circle-dashed": [14, "--stamp-text"], "circle-slash": [14, "--stamp-text"], clock: [14, "--accent-text"], copy: [15, "--accent-text"],
  database: [18, "--text-secondary"], download: [14, "--accent-text"], external: [14, "--accent-text"], "file-text": [16, "--text-secondary"],
  filter: [16, "--text-tertiary"], grid: [18, "--text-primary"], info: [14, "--status-warn-text"], key: [16, "--accent-text"],
  layers: [14, "--stamp-text"], lock: [18, "--text-tertiary"], map: [15, "--accent-on"], menu: [24, "--text-primary"], moon: [18, "--text-secondary"],
  pin: [18, "--text-secondary"], play: [18, "--text-secondary"], search: [16, "--text-tertiary"], share: [15, "--accent-text"],
  "shield-check": [18, "--status-good-text"], sliders: [18, "--text-secondary"], sparkles: [14, "--status-warn-text"], stop: [16, "--status-bad-text"],
  table: [15, "--text-secondary"], terminal: [14, "--text-tertiary"], trace: [16, "--text-secondary"], undo: [14, "--text-tertiary"], x: [12, "--status-bad-text"],
};

function Block({ theme }: { theme: Theme }): React.JSX.Element {
  const light = theme === "light";
  const trace: TraceStep[] = T.trace.map((s, i) => ({ ...s, icon: TRACE_ICONS[i] ?? "chart", ...(i === 0 ? { minWidth: 157 } : {}) }));
  const btnLabel = (kind: string, size: string): string => (light ? T.button : T.buttonDark[`${kind}-${size}` as keyof typeof T.buttonDark]);
  const button = (kind: "primary" | "secondary" | "ghost", size: "l" | "m") => (
    <Button kind={kind} size={size} disabled={!light && kind === "primary" && size === "m"}>{btnLabel(kind, size)}</Button>
  );
  const clause = T.clause[theme];
  return (
    <div className="p4-block" data-theme-scope={theme} aria-label={`Page 04 components, ${theme}`} role="group">
      <Spec name="brand" theme={theme} w={133} h={24}><Brand /></Spec>
      {light ? (
        <Scroll label={`Button set specimen, ${theme}`}><Spec name="button" theme={theme} w={420} h={136}>
          {BUTTONS.map((b, i) => (
            <div key={i} style={{ position: "absolute", left: [16, 113, 199, 298, 16, 113][i], top: i < 4 ? 16 : 76 }}>{button(b.kind, b.size)}</div>
          ))}
        </Spec></Scroll>
      ) : null}
      {BUTTONS.map((b) => (
        <Spec key={`${b.kind}-${b.size}`} name={`button--kind-${b.kind}-size-${b.size}`} theme={theme} w={b.w[theme]} h={b.size === "l" ? 44 : 36}>{button(b.kind, b.size)}</Spec>
      ))}
      {light ? (
        <Spec name="stamp" theme={theme} w={327} h={275}>
          <div className="p4-set" style={{ gap: 12 }}>{STAMP_KINDS.map((k) => <Stamp key={k} kind={k}>{T.stamp}</Stamp>)}</div>
        </Spec>
      ) : null}
      {STAMP_KINDS.map((k) => (
        <Spec key={k} name={`stamp--kind-${k}`} theme={theme} w={STAMP_W[theme][k]} h={31}><Stamp kind={k}>{light ? T.stamp : T.stampDark[k]}</Stamp></Spec>
      ))}
      {light ? (
        <Spec name="tier-chip" theme={theme} w={185} h={174}>
          <div className="p4-set" style={{ gap: 10 }}>{TIERS.map((t) => <TierChip key={t.tier} tier={t.tier}>{T.tiers[t.tier]}</TierChip>)}</div>
        </Spec>
      ) : null}
      {TIERS.map((t) => (
        <Spec key={t.slug} name={`tier-chip--tier-${t.slug}`} theme={theme} w={t.w} h={28}><TierChip tier={t.tier}>{T.tiers[t.tier]}</TierChip></Spec>
      ))}
      <Spec name="source-marker" theme={theme} w={18} h={18}><SourceMarker n={1} /></Spec>
      <Spec name="seal-run-check" theme={theme} w={431} h={87}><Seal {...T.seal} /></Spec>
      <Scroll label={`Futures strip specimen, ${theme}`}>
        <Spec name="futures-strip-20-dots" theme={theme} w={360} h={109}>
          <div style={{ transform: "translateY(0.125px)" }}><FuturesStrip bracketLabel={T.futures.bracket} zeroLabel={T.futures.zero} thresholdLabel={T.futures.t} /></div>
        </Spec>
      </Scroll>
      <Scroll label={`Range bar specimen, ${theme}`}>
        <Spec name="range-bar" theme={theme} w={light ? 240 : 360} h={light ? 16 : 24}>
          <RangeBar min={0} p10={20} median={43.333} p90={75} max={100} width={light ? 240 : 360} height={light ? 16 : 24} />
        </Spec>
      </Scroll>
      <Spec name="clause-quote" theme={theme} w={light ? 520 : 340} h={light ? 240 : 256}><ClauseQuote {...clause} /></Spec>
      {light ? <Spec name="trace-chain" theme={theme} w={809} h={52}><TraceChain steps={trace} /></Spec> : null}
      <Scroll label={`County map specimen, ${theme}`}>
        <Spec name="map-florida-counties" theme={theme} w={MAP_SPEC[theme].w} h={MAP_SPEC[theme].h} style={{ background: "var(--map-water)" }}>
          <CountyMap width={MAP_SPEC[theme].mw} height={MAP_SPEC[theme].mh} classOf={MAP_SPEC[theme].classOf} style={MAP_SPEC[theme].style} label={`${RESULTS.mapLabel}, ${theme}`} />
        </Spec>
      </Scroll>
      <div className="p4-icons">
        {(Object.keys(FIGMA_ICONS) as IconName[]).map((n) => {
          const dark = ICON_DARK[n];
          if (!light && !dark) return null;
          const [size, token] = light ? [24, "--text-primary"] : (dark as [number, string]);
          const Glyph = FIGMA_ICONS[n];
          return <Spec key={n} name={`icon-${n}`} theme={theme} w={size} h={size} style={{ color: `var(${token})` }}><Glyph size={size} /></Spec>;
        })}
      </div>
    </div>
  );
}

/** Frame-level pieces with no page-04 PNG: shown, never counted as a pass. */
function FramePieces(): React.JSX.Element {
  const [open, setOpen] = useState(false);
  return (
    <div className="p4-block" style={{ background: "var(--bg-canvas)" }}>
      <p className="g-note" style={{ flexBasis: "100%" }}>No page-04 PNG; gated in first frame gate (F2/F3/F5). Card, Dialog, Sheet (elevation 3), Segmented Map/Table and TopBar are built from the frames that use them.</p>
      <Card><h3 style={{ marginBottom: 4 }}>Card</h3><p className="muted">Elevation 1 card surface (synthetic text).</p></Card>
      <Button kind="secondary" onClick={() => setOpen(true)}>Open dialog</Button>
      <Dialog title="Dialog (synthetic)" open={open} onClose={() => setOpen(false)} actions={<Button kind="primary" onClick={() => setOpen(false)}>Close</Button>}>
        <p>Elevation 3 dialog with a scrim; Escape closes it and focus returns to the button.</p>
      </Dialog>
    </div>
  );
}

export function Page04Sheet(): React.JSX.Element {
  return (
    <div className="p4" data-spec-sheet="">
      <style>{CSS}</style>
      <p className="g-note">Figma page 04 components, light and dark. {SPECIMEN_IS_SYNTHETIC ? "Specimen text is synthetic (the Figma text loads only in the figma pixel-gate build)." : "Figma page-04 specimen text (figma mode)."}</p>
      <Block theme="light" />
      <Block theme="dark" />
      <FramePieces />
    </div>
  );
}
