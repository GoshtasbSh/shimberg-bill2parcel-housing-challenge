// The How it works page "/how-it-works" (D6; desktop frame only, the phone renders the same page reflowed). Session F2 made it (WP2).
// Each section that claims a feature renders only when its features.ts check passes (app/src/content/how-it-works.ts); the rest is
// listed under NOT DONE. "What this model cannot tell you" is the headline Figure's cannot_say list (V09), the glossary is vocab.ts, and
// in the Vite mode figma the frame's own values come from the design fixture by node key, so the page equals the frame.
import { vocabLabel } from "../../api/vocab";
import type { FeatureId } from "../../content/features";
import { equations, glossary, HOW, registryTable } from "../../content/how-it-works";
import { PageState, useFocusH1 } from "../../data/PageState";
import type { ShellUnit } from "../../data/source";
import { designFixture } from "../../fixtures/source";
import { Card } from "../../kit/Card";
import { IconAlert } from "../../kit/figma-icons/alert";
import { IconDatabase } from "../../kit/figma-icons/database";
import { Stamp } from "../../kit/Stamp";
import { PublicDesktopShell, PublicShell } from "../../layout/DesktopShell";
import { PublicPhoneShell } from "../../layout/PhoneShell";
import { DeskBar, FIGMA, frameKeys, headline, NotDone, PhoneBar, PhoneNav, shellOf, useLinkParams, useShellRun } from "./chrome";
import { FRAME_HOW } from "./figmaHow";
import { GlyphT, isChild, key, T } from "./T";
import "./public-pages.css";

type Val = { key: string; value: string };

/** Figma mode: the frame values (later fields and design-fixture data) directly under parent, in frame order. */
function frameValues(): (parent: string) => Val[] {
  const { nodes } = frameKeys("d6");
  const design = FIGMA ? (designFixture("d6")?.data ?? []) : [];
  const all: Val[] = [...nodes, ...design].map((v) => ({ key: v.key, value: v.value }));
  return (parent) => all.filter((v) => isChild(v.key, `d6/${parent}`));
}

/** Layer names of a table row: same-named siblings get [0], [1], ... as the pack's key rule says. */
function sibling(names: readonly string[]): string[] {
  const seen = new Map<string, number>();
  return names.map((n) => {
    const i = seen.get(n) ?? 0;
    seen.set(n, i + 1);
    return `${n}[${i}]`;
  });
}

const B = "Body[0]";

function Body({ shell }: { shell: ShellUnit }): React.JSX.Element {
  const { k } = frameKeys("d6");
  const vals = frameValues();
  const b = (p: string) => k(`${B}/${p}`);
  const head = headline(shell);
  const cannot: Val[] = FIGMA
    ? Array.from({ length: 7 }, (_, j) => vals(`${B}/Frame[1]/What this model cannot tell you[0]/Frame[${j + 1}]`).find((v) => v.value !== "•")).filter((v): v is Val => !!v)
    : (head?.cannot_say ?? []).map((value) => ({ key: "", value }));
  // Frame values (equations, data rows, registry rows) exist only in the Vite mode figma; elsewhere the equations and the registry rows
  // come from the engine (model-sources.ts, V17 WP3) and the other sections still need a real source.
  const eqs: ReadonlyArray<{ title: string; formula?: string; body?: string; source?: string }> | null = __B2P_FEATURE__.how_model_equations
    ? (FRAME_HOW ? FRAME_HOW.equations : equations())
    : null;
  const reg = HOW.registry ? (FRAME_HOW ? FRAME_HOW.registry : registryTable()) : null;
  const adding = __B2P_FEATURE__.how_adding_method ? (FRAME_HOW?.registry.adding ?? null) : null;
  const missing = [
    __B2P_FEATURE__.how_model_equations && !eqs ? "how_model_equations" : null,
    __B2P_FEATURE__.how_backtest && !FRAME_HOW ? "how_backtest" : null,
    __B2P_FEATURE__.how_data_used && !FRAME_HOW ? "how_data_used" : null,
    __B2P_FEATURE__.how_methods_registry && !reg ? "how_methods_registry" : null,
    __B2P_FEATURE__.how_adding_method && !adding ? "how_adding_method" : null,
  ].filter((x): x is FeatureId => x !== null);
  return (
    <main className="pg-main pg-how" id="main" {...key(k(B))}>
      {HOW.title ? <T cls="t-label-overline pg-over" k={b(`${HOW.overline}[0]`)}>{HOW.overline}</T> : null}
      <T as="h1" cls="t-display-l pg-how-title" k={HOW.title ? b(`${HOW.title}[0]`) : undefined}>{HOW.title ?? HOW.overline}</T>

      {eqs ? (
        <ol className="pg-eqs" {...key(b("Frame[0]"))}>
          {eqs.map((e, i) => {
            const c = `Frame[0]/Frame[${i}]`;
            const badge = vals(`${B}/${c}/Frame[0]`)[0];
            const formula = e.formula ?? vals(`${B}/${c}/Frame[1]`)[0]?.value;
            const body = e.body ?? vals(`${B}/${c}`)[0]?.value;
            return (
              <li key={e.title} className="card pg-eq" {...key(b(c))}>
                <span className={`pg-badge${i === 4 ? " accent" : ""}`} {...key(b(`${c}/Frame[0]`))}>
                  <T as="span" cls="t-label-default" k={badge?.key}>{badge?.value ?? String(i + 1)}</T>
                </span>
                <T as="h2" cls="t-heading-h3" k={b(`${c}/${e.title}[0]`)}>{e.title}</T>
                {formula ? (
                  <div className="pg-formula" {...key(b(`${c}/Frame[1]`))}>
                    <T as="code" cls="t-mono-small" k={b(`${c}/Frame[1]/${formula}[0]`)}>{formula}</T>
                  </div>
                ) : null}
                {body ? <T cls="t-body-small pg-note" k={b(`${c}/${body}[0]`)}>{body}</T> : null}
                {e.source ? <T cls="t-label-caption pg-tert">{`${HOW.source}: ${e.source}`}</T> : null}
              </li>
            );
          })}
        </ol>
      ) : null}
      {HOW.forms ? <T cls="t-label-caption pg-tert pg-w900" k={b(`${HOW.forms}[0]`)}>{HOW.forms}</T> : null}

      {HOW.backtest && FRAME_HOW ? <Backtest vals={vals} /> : null}

      <div className="pg-how-row" {...key(b("Frame[1]"))}>
        {HOW.cannotSay && cannot.length ? (
          <section className="pg-cannot" aria-labelledby="pg-cannot-h" {...key(b("Frame[1]/What this model cannot tell you[0]"))}>
            <div className="pg-cannot-head" {...key(b("Frame[1]/What this model cannot tell you[0]/Frame[0]"))}>
              <IconAlert size={18} {...key(b("Frame[1]/What this model cannot tell you[0]/Frame[0]/Icon/alert[0]"))} />
              <T as="h2" id="pg-cannot-h" cls="t-heading-h3" k={b(`Frame[1]/What this model cannot tell you[0]/Frame[0]/${HOW.cannotSay}[0]`)}>{HOW.cannotSay}</T>
            </div>
            <ul className="pg-cannot-list">
              {cannot.map((c, j) => {
                const r = b(`Frame[1]/What this model cannot tell you[0]/Frame[${j + 1}]`);
                return (
                  <li key={`${j}${c.value}`} {...key(r)}>
                    <span className="t-body-small pg-bullet" aria-hidden="true" {...key(r && `${r}/•[0]`)}>{"•"}</span>
                    <T as="span" cls="t-body-small" k={c.key || undefined}>{c.value}</T>
                  </li>
                );
              })}
            </ul>
          </section>
        ) : null}
        {__B2P_FEATURE__.how_data_used && FRAME_HOW ? <DataUsed vals={vals} /> : null}
      </div>

      {reg ? (
        <Card as="section" className="pg-reg" tabIndex={0} role="region" ariaLabel={HOW.registry ?? undefined} figmaKey={b("Methods registry[0]")}>
          <div className="pg-reg-head" {...key(b("Methods registry[0]/Frame[0]"))}>
            <T as="h2" cls="t-heading-h2" k={b(`Methods registry[0]/Frame[0]/${HOW.registry}[0]`)}>{HOW.registry}</T>
            {HOW.generated ? (
              <span className="pg-chip t-label-caption inset" {...key(b("Methods registry[0]/Frame[0]/Frame[0]"))}>
                <span {...key(b(`Methods registry[0]/Frame[0]/Frame[0]/${HOW.generated}[0]`))}>{HOW.generated}</span>
              </span>
            ) : null}
            <span className="pg-fill" aria-hidden="true" />
            {adding ? <GlyphT as="span" cls="t-label-default pg-link" k={b(`Methods registry[0]/Frame[0]/${adding}[0]`)} text={adding} /> : null}
          </div>
          <table className="pg-table">
            <thead>
              <tr {...key(b("Methods registry[0]/Frame[1]"))}>
                {reg.head.map((h) => <th key={h} scope="col"><T as="span" cls="t-label-overline pg-tert" k={b(`Methods registry[0]/Frame[1]/${h}[0]`)}>{h}</T></th>)}
              </tr>
            </thead>
            <tbody>
              {reg.rows.map((row, r) => {
                const names = sibling(row);
                const rk = b(`Methods registry[0]/Frame[${r + 2}]`);
                return (
                  <tr key={r} {...key(rk)}>
                    {row.map((cell, c) => (
                      <td key={c}><GlyphT as="span" cls={`${c < 3 ? "t-mono-small" : "t-label-default"}${cell.endsWith("\u2197") ? " pg-link" : ""}`} k={rk && `${rk}/${names[c]}`} text={cell} /></td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
          <div className="pg-reg-foot" {...key(b("Methods registry[0]/Frame[7]"))}>
            <T cls="t-label-caption pg-tert" k={b(`Methods registry[0]/Frame[7]/${"noteKey" in reg ? reg.noteKey : reg.note}[0]`)}>{reg.note}</T>
          </div>
        </Card>
      ) : null}

      <section className="pg-gloss" aria-labelledby="pg-gloss-h" {...key(b("Glossary[0]"))}>
        <T as="h2" id="pg-gloss-h" cls="t-heading-h3" k={b(`Glossary[0]/${HOW.glossary}[0]`)}>{HOW.glossary}</T>
        <dl>
          {glossary().map((g, i) => (
            <div key={g.term} className="pg-gloss-row" {...key(b(`Glossary[0]/Frame[${i}]`))}>
              <T as="dt" cls="t-body-small-strong" k={b(`Glossary[0]/Frame[${i}]/${g.term}[0]`)}>{g.term}</T>
              <T as="dd" cls="t-body-small pg-note" k={b(`Glossary[0]/Frame[${i}]/${g.gloss}[0]`)}>{g.gloss}</T>
            </div>
          ))}
        </dl>
      </section>
      <NotDone title={HOW.notDone} prefix="how_" missing={missing} />
    </main>
  );
}

/** The backtest panel: heading, the baseline stamp (never a pass: pooled_gate_passed is false until V26), and the frame's chart. */
function Backtest({ vals }: { vals: (parent: string) => Val[] }): React.JSX.Element | null {
  const { k } = frameKeys("d6");
  const title = HOW.backtest;
  const bt = FRAME_HOW;
  if (!title || !bt) return null;
  const P = `${B}/Backtest[0]`;
  const b = (p: string) => k(`${P}/${p}`);
  const desc = vals(P)[0];
  const chart = vals(`${P}/Frame[1]/Frame[0]`);
  const years = chart.slice(0, 6);
  const axis = chart.slice(6, 9);
  const side = vals(`${P}/Frame[1]/Frame[1]`);
  const stamp = vocabLabel("stamp", "backtest_not_passed");
  return (
    <Card as="section" className="pg-bt" figmaKey={k(P)}>
      <div className="pg-bt-head" {...key(b("Frame[0]"))}>
        <T as="h2" cls="t-heading-h2" k={b(`Frame[0]/${title}[0]`)}>{title}</T>
        <span className="pg-fill" aria-hidden="true" />
        <Stamp kind="not-passed" figmaKey={b("Frame[0]/Stamp[0]")}>{stamp}</Stamp>
      </div>
      {desc ? <T cls="t-body-default pg-note pg-bt-desc" k={desc.key}>{desc.value}</T> : null}
      {FIGMA ? (
        <div className="pg-bt-row" {...key(b("Frame[1]"))}>
          {/* The 720 px chart scrolls inside its own labelled, keyboard-focusable region below that width (WCAG 1.4.10 exception). */}
          <div className="pg-chart-scroll" role="group" aria-label={title} tabIndex={0}>
          <figure className="pg-chart" {...key(b("Frame[1]/Frame[0]"))}>
            {bt.grid.map((y, i) => <i key={`g${i}`} className="pg-grid" style={{ top: y }} {...key(b(`Frame[1]/Frame[0]/Rectangle[${i}]`))} />)}
            {bt.bars.map((r, i) => (
              <span key={`b${i}`}>
                <i className="pg-bar" style={{ left: r.x, top: r.y, height: r.h }} {...key(b(`Frame[1]/Frame[0]/Rectangle[${3 + 2 * i}]`))} />
                <i className={`pg-line${r.inside ? "" : " out"}`} style={{ left: r.x - 10, top: r.lineY }} {...key(b(`Frame[1]/Frame[0]/Rectangle[${4 + 2 * i}]`))} />
                {years[i] ? <span className="t-label-caption pg-tert pg-abs" style={{ left: r.x, top: 196 }} {...key(years[i].key)}>{years[i].value}</span> : null}
              </span>
            ))}
            {axis.map((a, i) => <span key={a.key} className="t-label-caption pg-tert pg-abs" style={{ left: 8, top: bt.axis[i] }} {...key(a.key)}>{a.value}</span>)}
            <span className="t-label-caption pg-tert pg-abs" style={{ left: 8, top: 8 }} {...key(b(`Frame[1]/Frame[0]/${bt.axisTitle}[0]`))}>{bt.axisTitle}</span>
          </figure>
          </div>
          <div className="pg-legend" {...key(b("Frame[1]/Frame[1]"))}>
            <T as="h3" cls="t-label-overline pg-tert" k={b(`Frame[1]/Frame[1]/${bt.level}[0]`)}>{bt.level}</T>
            {side[0] ? <T cls="t-heading-h3" k={side[0].key}>{side[0].value}</T> : null}
            {bt.legend.map((l, i) => (
              <div key={l} className="pg-legend-row" {...key(b(`Frame[1]/Frame[1]/Frame[${i}]`))}>
                <i className={`pg-swatch${i === 0 ? " bar" : i === 1 ? "" : " out"}`} {...key(b(`Frame[1]/Frame[1]/Frame[${i}]/Rectangle[0]`))} />
                <T as="span" cls="t-label-caption pg-note" k={b(`Frame[1]/Frame[1]/Frame[${i}]/${l}[0]`)}>{l}</T>
              </div>
            ))}
            {side[1] ? <T cls="t-body-small pg-note" k={side[1].key}>{side[1].value}</T> : null}
          </div>
        </div>
      ) : null}
    </Card>
  );
}

/** Data used: one row per layer with its source and vintage (frame values in figma mode; V28 brings the data.lock rows). */
function DataUsed({ vals }: { vals: (parent: string) => Val[] }): React.JSX.Element | null {
  const { k } = frameKeys("d6");
  const rows = FRAME_HOW?.dataUsed;
  if (!rows) return null;
  const P = `${B}/Frame[1]/Data used[0]`;
  const b = (p: string) => k(`${P}/${p}`);
  const title = vals(`${P}/Frame[0]`)[0];
  return (
    <Card as="section" className="pg-data" figmaKey={k(P)}>
      <div className="pg-data-head" {...key(b("Frame[0]"))}>
        <IconDatabase size={18} {...key(b("Frame[0]/Icon/database[0]"))} />
        {title ? <T as="h2" cls="t-heading-h3" k={title.key}>{title.value}</T> : null}
      </div>
      {rows.map((r, i) => {
        const v = vals(`${P}/Frame[${i + 1}]`);
        // The frame values of a row: the vintage, preceded by the source where the source itself is a value (Rents).
        const source = r.source ?? (v.length > 1 ? v[0].value : undefined);
        const vintage = r.source ? v[0] : v[1];
        return (
          <div key={r.label} className="pg-data-row" {...key(b(`Frame[${i + 1}]`))}>
            <T as="span" cls="t-body-small-strong pg-data-label" k={b(`Frame[${i + 1}]/${r.label}[0]`)}>{r.label}</T>
            {source ? <T as="span" cls="t-body-small pg-note pg-data-src" k={b(`Frame[${i + 1}]/${source}[0]`)}>{source}</T> : null}
            {vintage ? <T as="span" cls="t-mono-small pg-tert" k={vintage.key}>{vintage.value}</T> : null}
          </div>
        );
      })}
    </Card>
  );
}

function D6(): React.JSX.Element {
  const { result, run_hash } = useShellRun(false);
  // Session V28 (BN-1, ARCH-18): focus to the route h1 on each navigation and once the result settles.
  useFocusH1(undefined, result.status);
  const params = useLinkParams(run_hash);
  return (
    <PublicDesktopShell figmaKey={FIGMA ? "d6" : undefined} top={<DeskBar slug="d6" current="d6" params={params} shell={shellOf(result)} />}>
      <PageState result={result}>{([shell]) => <Body shell={shell} />}</PageState>
    </PublicDesktopShell>
  );
}

/** D6 has no phone frame: at 480 px or less the same page body reflows inside the public phone shell. */
function PhoneD6(): React.JSX.Element {
  const { result, run_hash } = useShellRun(false);
  // Session V28 (BN-1, ARCH-18): focus to the route h1 on each navigation and once the result settles.
  useFocusH1(undefined, result.status);
  const params = useLinkParams(run_hash);
  return (
    <PublicPhoneShell flow top={<PhoneBar slug="" shell={shellOf(result)} current="d6" params={params} />} nav={<PhoneNav slug="" current="more" params={params} />}>
      <PageState result={result}>{([shell]) => <Body shell={shell} />}</PageState>
    </PublicPhoneShell>
  );
}

/** The "/how-it-works" route: D6 above 480 px; below it the same body in the phone shell (no M frame exists). */
export default function HowItWorksRoute(): React.JSX.Element {
  return <PublicShell desktop={() => <D6 />} phone={() => <PhoneD6 />} />;
}
