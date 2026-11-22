// The /gallery page: every kit component, chart, map and shell with illustrative fixtures, in the page theme plus a forced light and dark pair.
// Session 09; Session F1 (WP2) replaced the values that also appear in Figma frames with synthetic ones (dist fixture-grep) and added the page-04 sheet.
// Region wrappers carry the g-* test ids that the visual tests compare against the prototype, and the phone chrome appears at 480 px or less.
import { useEffect, useState } from "react";
import { vocabLabel } from "../api/vocab";
import { BuildOutCurve } from "../charts/BuildOutCurve";
import { DotWhisker } from "../charts/DotWhisker";
import { Funnel } from "../charts/Funnel";
import { Tornado } from "../charts/Tornado";
import { Waterfall } from "../charts/Waterfall";
import { Button, Segmented, SelectorPill, ThemeToggle } from "../kit/Controls";
import { DataTable, RangeBar } from "../kit/DataTable";
import { Icon } from "../kit/Icons";
import { Legend, List, ListRow } from "../kit/Lists";
import { Callout, FixtureBanner, Headline, Panel, formatSigned } from "../kit/Panel";
import { Chip, StatusPill, type Status } from "../kit/Pills";
import { Rail } from "../kit/Rail";
import { BottomNav, Sheet, type Snap } from "../kit/Sheet";
import { Breadcrumb, TopBar } from "../kit/TopBar";
import { DesktopShell } from "../layout/DesktopShell";
import { PhoneShell } from "../layout/PhoneShell";
import { FloridaMap } from "../map/FloridaMap";
import { ScaleBar } from "../map/ScaleBar";
import * as fx from "./fixtures";
import { Page04Sheet } from "./Page04";

const CSS = `.g-wrap{display:flex;flex-direction:column;gap:32px;max-width:1152px}
.g-head{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;flex-wrap:wrap}
.g-head p{color:var(--text-2);margin-top:4px}
.g-sec>h2{margin-bottom:12px;display:flex;align-items:center;gap:12px}
.g-note{color:var(--text-2);font-size:13px;line-height:18px;margin-bottom:12px}
.g-atlas{position:relative}
.g-map{position:relative;background:var(--water);border-radius:var(--radius);overflow:hidden;height:700px;box-shadow:var(--shadow)}
.g-map svg.flmap{position:absolute;inset:0;width:100%;height:100%}
.g-float{position:absolute;z-index:2}
.g-impact{left:16px;top:16px;width:308px}
.g-lg{right:16px;top:16px;width:236px}
.g-cl{right:16px;bottom:76px;width:236px}
.g-segf{right:16px;bottom:16px}
.g-scale{left:344px;bottom:16px}
.map-scale{display:flex;align-items:flex-end;gap:14px;color:var(--text-2);font-size:12px}
.map-scale-n{text-align:center;font-weight:600}
.map-scale-bar{display:flex;flex-direction:column;gap:3px}
.map-scale-ticks{display:flex;justify-content:space-between;width:200px}
.map-scale-line{width:200px;height:6px;border:1px solid var(--text-2);border-top:0;position:relative}
.map-scale-line i{position:absolute;top:0;bottom:0;border-left:1px solid var(--text-2)}
.g-lg .panel,.g-cl .panel{padding:14px 16px}
.g-cl h4{font-size:13px;margin-bottom:4px}
.g-impact .panel{max-height:calc(700px - 32px);overflow:auto}
.g-small{font-size:13px}.g-int{font-size:15px;color:var(--text-2);margin-top:10px}
.g-plain{font-size:13.5px;color:var(--text-2);margin:10px 0;padding-top:10px;border-top:1px solid var(--line)}
.g-plain small{display:block;font-size:11px;color:var(--text-3);margin-top:6px;letter-spacing:.02em}
.g-cl h4 span{font-weight:400;color:var(--text-2)}
.g-btn-sm{height:44px;padding:0 14px;font-size:14px}.g-block{width:100%}
.g-grid2{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px}
.g-grid3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}
.g-row{display:flex;flex-wrap:wrap;gap:12px;align-items:center}
.g-runs h2{display:flex;align-items:center;gap:12px;margin-bottom:12px}
.g-runs h2 .link{margin-left:auto}
.g-big{font-size:28px;font-weight:700;color:var(--accent-dark);font-variant-numeric:tabular-nums;margin:8px 0}
.g-demo{padding:16px;border-radius:var(--radius);display:flex;flex-direction:column;gap:12px}
.g-handle{display:none;width:40px;height:4px;border-radius:2px;background:var(--line-2);margin:0 auto 14px}
@media (min-width:481px) and (max-width:1100px){
 .g-atlas{display:flex;flex-direction:column;gap:16px}
 .g-float{position:static;width:auto;inset:auto}
 .g-impact .panel{max-height:none}
}
@media (max-width:480px){
 .g-wrap{gap:24px}
 .g-map{height:auto;box-shadow:none;background:none}
 .g-float{position:static;width:auto;inset:auto}
 .g-segf,.g-scale{display:none}
 .g-atlas{display:flex;flex-direction:column;gap:16px}
 .g-impact{margin:-20px -16px 0;position:relative;z-index:3}
 .g-impact .panel{border-radius:20px 20px 0 0;padding:12px 20px 20px;max-height:none}
 .g-handle{display:block}
 .g-grid2,.g-grid3{grid-template-columns:1fr}
}`;

function useMedia(query: string): boolean {
  const get = (): boolean => typeof window.matchMedia === "function" && window.matchMedia(query).matches;
  const [on, setOn] = useState(get);
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia(query);
    const update = (): void => setOn(mq.matches);
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, [query]);
  return on;
}

function Section({ title, fixture = false, children }: { title: string; fixture?: boolean; children: React.ReactNode }): React.JSX.Element {
  return (
    <section className="g-sec" aria-label={title} data-fixture={fixture ? "" : undefined}>
      <h2>{title}</h2>
      {fixture ? <p className="g-note">Illustrative fixtures, not model output.</p> : null}
      {children}
    </section>
  );
}

function ImpactCard({ phone }: { phone: boolean }): React.JSX.Element {
  return (
    <div className="g-float g-impact" data-testid="g-impact-card">
      <Panel>
        {phone ? <div className="g-handle" /> : null}
        <Headline label="Statewide impact" context="Florida · Live Local 4.0 · 5 years" value={31000} caption="Extra homes authorized over 5 years" p10={14000} p90={58000} comparison="Compared with current rules." />
        <div className="g-int">{"If this bill passes as written \u00b7 Synthetic bill SB-0 (synthetic) \u00b7 Enacted"}</div>
        <p className="g-plain">{fx.PLAIN_SENTENCE}<small>Sentence written by the model from the run results. Numbers computed by the engine.</small></p>
        <Button variant="primary" className="g-block">Compare scenarios<Icon name="arrow" /></Button>
        <button type="button" className="link circ" style={{ marginTop: 8 }}><Icon name="chart" />Why this result?</button>
      </Panel>
    </div>
  );
}

function Atlas({ phone, selected, onSelect }: { phone: boolean; selected: string; onSelect: (fips: string) => void }): React.JSX.Element {
  const [view, setView] = useState("map");
  const map = <FloridaMap values={fx.COUNTY_VALUES} classes={fx.MAP_CLASSES} proxy={fx.PROXY} callouts={fx.CALLOUTS} selected={selected} onSelect={onSelect} />;
  return (
    <div className="g-atlas">
      {phone ? null : <div className="g-map">{map}</div>}
      <ImpactCard phone={phone} />
      <div className="g-float g-lg" data-testid="g-legend">
        <Panel>
          <Legend title={<>Extra homes by county <span>{"\u00b7 illustrative"}</span></>} classes={fx.LEGEND_CLASSES} noEstimate proxyCount={fx.PROXY.size} />
        </Panel>
      </div>
      <div className="g-float g-scale"><ScaleBar /></div>
      <div className="g-float g-segf" data-testid="g-view-seg">
        <Segmented label="Show as" options={[{ value: "map", label: "Map" }, { value: "list", label: "List" }]} value={view} onChange={setView} />
      </div>
      <div className="g-float g-cl">
        <Panel>
          <h4>Counties with the largest gains <span>(illustrative)</span></h4>
          <div data-testid="g-county-list">
            <List>
              {fx.TOP_COUNTIES.map((c) => (
                <ListRow key={c.fips} color={c.color} label={c.name} value={c.value} onSelect={() => onSelect(c.fips)} />
              ))}
            </List>
          </div>
        </Panel>
      </div>
    </div>
  );
}

function Runs(): React.JSX.Element {
  return (
    <div className="g-runs">
      <h2 data-testid="g-runs-header">Runs <span className="small muted" style={{ fontWeight: 400 }}>{"Three synthetic runs \u00b7 this project"}</span><button type="button" className="link">All runs<Icon name="right" size={16} /></button></h2>
      <div className="g-grid3">
        {fx.RUNS.map((r) => (
          <Panel key={r.id}>
            <div style={{ fontWeight: 600, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>{r.id} <StatusPill status={r.status as Status} /></div>
            <div className="g-big">{formatSigned(r.value)}</div>
            <div className="muted g-small">80%: {r.range}</div>
          </Panel>
        ))}
      </div>
    </div>
  );
}

function CountyTable(): React.JSX.Element {
  const columns = [{ key: "c", label: "County" }, { key: "v", label: "Extra homes", numeric: true }, { key: "r", label: "80% interval" }, { key: "z", label: "Zoning" }];
  const rows = fx.TABLE_ROWS.map((r) => ({
    c: r.name,
    v: formatSigned(r.value),
    r: <RangeBar min={0} p10={r.p10} median={r.value ?? Number.NaN} p90={r.p90} max={12000} />,
    z: <StatusPill status={r.zoning as Status} />,
  }));
  return <Panel><DataTable caption="Counties, illustrative" columns={columns} rows={rows} /></Panel>;
}

function Controls({ view, setView }: { view: string; setView: (v: string) => void }): React.JSX.Element {
  const statuses: Status[] = ["connected", "partial", "proposed", "stale", "approved", "pending", "rejected", "published"];
  return (
    <div data-gallery-screen className="g-demo" style={{ background: "var(--surface)" }}>
      <p className="muted">One primary button per screen. Secondary and tertiary buttons carry everything else.</p>
      <div className="g-row">
        <Button variant="primary" icon="run">Run scenario</Button>
        <Button variant="secondary" icon="export">Export</Button>
        <Button variant="tertiary" icon="search">Find a county</Button>
        <Button variant="secondary" disabled>Disabled</Button>
        <ThemeToggle />
      </div>
      <div className="g-row">
        <SelectorPill icon="pin" label="Place" value="Florida" />
        <SelectorPill icon="doc" label="Bill" value="Live Local 4.0" />
        <SelectorPill icon="cal" label="Horizon" value="5 years" />
      </div>
      <Segmented label="Show as" options={[{ value: "map", label: "Map" }, { value: "list", label: "List" }]} value={view} onChange={setView} />
      <div className="g-row"><Chip>SB-0 synthetic</Chip><Chip mono>rules v1.2.0</Chip><Chip mono>run S-03</Chip>{statuses.map((s) => <StatusPill key={s} status={s} />)}</div>
      <Callout tone="info" title="Note">Callouts carry a title and a sentence.</Callout>
      <Callout tone="warn" title={vocabLabel("badge", "proxy_zoning")}>Some counties use a proxy for local zoning.</Callout>
      <Callout tone="bad" title="Stale data">The data snapshot is older than the rules.</Callout>
      <FixtureBanner fixture />
    </div>
  );
}

function ThemePair(): React.JSX.Element {
  const one = (theme: "light" | "dark"): React.JSX.Element => (
    <div data-theme-scope={theme} data-gallery-screen data-fixture className="g-demo">
      <h3>{theme === "dark" ? "Dark" : "Light"} theme (illustrative)</h3>
      <Panel><Headline label="Statewide impact" context="Florida · 5 years" value={31000} caption="Extra homes over 5 years" p10={14000} p90={58000} comparison="Compared with current rules." /></Panel>
      <Panel><List>{fx.TOP_COUNTIES.slice(0, 3).map((c) => <ListRow key={c.fips} color={c.color} label={c.name} value={c.value} />)}</List></Panel>
      <Button variant="primary">Compare scenarios</Button>
      <Button variant="secondary">Why this result?</Button>
    </div>
  );
  return <div className="g-grid2">{one("light")}{one("dark")}</div>;
}

function Content({ phone }: { phone: boolean }): React.JSX.Element {
  const [selected, setSelected] = useState("");
  const [view, setView] = useState("map");
  const name = fx.TOP_COUNTIES.find((c) => c.fips === selected)?.name ?? "none";
  return (
    <div className="g-wrap">
      <style>{CSS}</style>
      <div className="g-head">
        <div><h1>Gallery</h1><p>Every part of the Atlas kit with illustrative fixtures. Selected county: {name}.</p></div>
        <ThemeToggle />
      </div>
      <section data-gallery-screen data-fixture aria-label="Overview screen">
        <p className="g-note">Overview screen. Illustrative numbers.</p>
        <Atlas phone={phone} selected={selected} onSelect={setSelected} />
        <div style={{ height: 24 }} />
        <CountyTable />
        <div style={{ height: 24 }} />
        <Runs />
      </section>
      <Section title="Buttons, selectors and status"><Controls view={view} setView={setView} /></Section>
      <Section title="Charts" fixture>
        <div className="g-grid2">
          <BuildOutCurve {...fx.BUILD_OUT} />
          <DotWhisker rows={fx.DOTS} />
          <Funnel stages={fx.STAGES} />
          <Tornado source="fixture" bars={fx.TORNADO} />
          <Waterfall title="Cost per unit" unit="$ per unit" steps={fx.WATERFALL} caveat="no price feedback" />
        </div>
      </Section>
      <Section title="Light and dark side by side" fixture><ThemePair /></Section>
      <Section title="Figma page 04 components"><Page04Sheet /></Section>
    </div>
  );
}

export default function Gallery(): React.JSX.Element {
  const phone = useMedia("(max-width: 480px)");
  const [snap, setSnap] = useState<Snap>("collapsed");
  const selectors = (
    <>
      <SelectorPill icon="pin" label="Place" value="Florida" />
      <SelectorPill icon="doc" label="Bill" value="Live Local 4.0" />
      <SelectorPill icon="cal" label="Horizon" value="5 years" />
    </>
  );
  const crumbs = <Breadcrumb items={[{ label: "Projects" }, { label: "Synthetic bill SB-0" }, { label: "rules v1.2.0", mono: true }, { label: "run S-03", mono: true }]} />;
  const top = (
    <div data-testid="g-topbar">
      <TopBar fixture selectors={selectors} crumbs={crumbs} onMenu={phone ? () => setSnap("half") : undefined} />
    </div>
  );
  if (phone) {
    const navItems = fx.NAV_ITEMS.map((it) => (it.id === "more" ? { ...it, onClick: () => setSnap("half") } : it));
    const map = <div className="g-map" style={{ height: "100%", borderRadius: 0, boxShadow: "none" }}><FloridaMap values={fx.COUNTY_VALUES} classes={fx.MAP_CLASSES} proxy={fx.PROXY} callouts={fx.CALLOUTS} /></div>;
    const sheet = (
      <>
        <Sheet snap={snap} onSnap={setSnap}>
          <h3>More sections (illustrative)</h3>
          <List>{fx.TOP_COUNTIES.map((c) => <ListRow key={c.fips} color={c.color} label={c.name} value={c.value} />)}</List>
        </Sheet>
        <div style={{ padding: 16 }}><Content phone /></div>
      </>
    );
    const nav = <div data-testid="g-phone-chrome" style={{ position: "fixed", left: 0, right: 0, bottom: 0, height: 64, zIndex: 40 }}><BottomNav items={navItems} active="overview" /></div>;
    return <PhoneShell top={top} map={map} sheet={sheet} nav={nav} />;
  }
  const rail = (
    <div data-testid="g-rail" style={{ width: 240, flex: "none" }}>
      <Rail project="Synthetic bill SB-0" scope="State of Florida · 67 counties" sections={fx.RAIL_SECTIONS} active="overview" manifest={fx.MANIFEST} fixture />
    </div>
  );
  return <DesktopShell top={top} rail={rail}><Content phone={false} /></DesktopShell>;
}
