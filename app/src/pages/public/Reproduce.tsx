// The Reproduce page "/fl/:bill/:run/reproduce?run_hash=": D7 (desktop) and M12 (phone, 480 px or less). Session F2 made it (WP2).
// It shows the run's identity from the DataSource (run.json fields, the headline Figure's futures, the methods map) and only the CLI
// commands that run in this repository (app/src/content/reproduce.ts, gated by features.ts); every other claim is listed under NOT DONE.
// In the Vite mode figma the frame's own values come from the design fixture by node key, so the page equals the frame.
import { useState } from "react";
import type { FeatureId } from "../../content/features";
import { REPRO } from "../../content/reproduce";
import { FRAME_REPRO } from "./figmaRepro";
import { useDataSource, useRouteRunHash } from "../../data/context";
import { combine, PageState, useFocusH1, useUnit, type PageResult } from "../../data/PageState";
import type { MethodsUnit, RunUnit, ShellUnit } from "../../data/source";
import { designFixture } from "../../fixtures/source";
import { Card } from "../../kit/Card";
import { IconCopy } from "../../kit/figma-icons/copy";
import { IconShieldCheck } from "../../kit/figma-icons/shield-check";
import { PublicDesktopShell, PublicShell } from "../../layout/DesktopShell";
import { PublicPhoneShell } from "../../layout/PhoneShell";
import { DeskBar, FIGMA, frameKeys, headline, NotDone, PhoneBar, PhoneNav, useLinkParams } from "./chrome";
import { GlyphT, isChild, key, T } from "./T";
import "./public-pages.css";

type Units = readonly [ShellUnit, RunUnit, MethodsUnit];
type Slug = "d7" | "m12";
type Val = { key?: string; value: string };

/** Layer paths of the two frames (the phone frame nests the same layout in a scroll and wraps the terminal in a scroll region). */
const PATHS = {
  d7: { body: "Body[0]", left: "Body[0]/Frame[0]", right: "Body[0]/Frame[1]", termWrap: null, term: "Body[0]/Frame[0]/Terminal[0]" },
  m12: { body: "Scroll[0]/Body[0]", left: "Scroll[0]/Body[0]/Frame[0]", right: "Scroll[0]/Body[0]/Frame[1]", termWrap: "Scroll[0]/Body[0]/Frame[0]/Scroll region · Terminal[0]", term: "Scroll[0]/Body[0]/Frame[0]/Scroll region · Terminal[0]/Terminal[0]" },
} as const;

/** Figma mode: the frame values (later fields and design-fixture data) whose node sits directly under parent, in frame order. */
function frameValues(slug: Slug): (parent: string) => Val[] {
  const { nodes } = frameKeys(slug);
  const design = FIGMA ? (designFixture(slug)?.data ?? []) : [];
  const all = [...nodes.map((n) => ({ key: n.key, value: n.value })), ...design.map((d) => ({ key: d.key, value: d.value }))];
  return (parent) => all.filter((v) => isChild(v.key, `${slug}/${parent}`));
}

const short = (h: string, a = 6, b = 4) => `${h.slice(0, a)}…${h.slice(-b)}`;
const count = (n: number) => n.toLocaleString("en-US");

/** The shell, run and methods units of the route's run (?run_hash=), as one PageState result. */
function useUnits(): { result: PageResult<Units>; run_hash: string } {
  const src = useDataSource();
  const run_hash = useRouteRunHash();
  const result = combine<Units>(
    useUnit(() => src.shell(run_hash), [src, run_hash]),
    useUnit(() => src.run(run_hash), [src, run_hash]),
    useUnit(() => src.methods(run_hash), [src, run_hash]),
  );
  return { result, run_hash };
}

/** The terminal: the commands that run here, then what make reproduce prints for this run (once it takes RUN). */
function Terminal({ slug, shell, info, phone }: { slug: Slug; shell: ShellUnit; info: RunUnit; phone: boolean }): React.JSX.Element {
  const P = PATHS[slug];
  const { k } = frameKeys(slug);
  const vals = frameValues(slug);
  const head = headline(shell);
  const c = REPRO.commands;
  const o = REPRO.output;
  const commands = [c.clone, c.cd, c.setup, c.sample, c.run?.(info.run_id) ?? null].filter((x): x is string => x !== null);
  const output = o
    ? [info.lock_sha ? o.lock(info.lock_sha.slice(0, 7)) : null, head ? o.futures(count(head.n_draws), String(info.seed)) : null, o.match(short(info.run_hash, 4, 4)), o.done(info.run_id)].filter((x): x is string => x !== null)
    : [];
  const lines: Array<{ text: string; out: boolean; key?: string }> = FIGMA
    ? vals(P.term).map((v) => ({ text: v.value, out: !v.value.startsWith("$ "), key: v.key }))
    : [...commands.map((text) => ({ text, out: false })), ...output.map((text) => ({ text, out: true }))];
  // Copy writes exactly the command lines shown, in every mode, without the "$ " prompt (review round 1, B3).
  const shown = lines.filter((l) => !l.out).map((l) => l.text.replace(/^\$ /, ""));
  // WCAG 4.1.3 (V31 d): Copy says what happened in a polite status that is always in the page (so the change is read), never moving focus.
  const [copied, setCopied] = useState("");
  const copy = (): void => {
    // Copies exactly the commands shown (no prompt, no output); navigator.clipboard only, client-side.
    const clip = typeof navigator !== "undefined" ? navigator.clipboard : undefined;
    if (!clip) return setCopied(REPRO.copyFailed);
    clip.writeText(shown.join("\n")).then(() => setCopied(REPRO.copied), () => setCopied(REPRO.copyFailed));
  };
  const term = (
    <div className="pg-term" {...key(k(P.term))}>
      <div className="pg-term-bar" {...key(k(`${P.term}/Frame[0]`))}>
        {[0, 1, 2].map((i) => <i key={i} className="pg-term-dot" aria-hidden="true" {...key(k(`${P.term}/Frame[0]/Ellipse[${i}]`))} />)}
        <span className="pg-term-fill" aria-hidden="true" />
        <span className="pg-term-act">
        <span className="pg-term-status" role="status">{copied}</span>
        <button type="button" className="pg-term-copy" onClick={copy} {...key(k(`${P.term}/Frame[0]/Frame[1]`))}>
          <IconCopy size={14} {...key(k(`${P.term}/Frame[0]/Frame[1]/Icon/copy[0]`))} />
          <span {...key(k(`${P.term}/Frame[0]/Frame[1]/${REPRO.copy}[0]`))}>{REPRO.copy}</span>
        </button>
        </span>
      </div>
      {lines.map((l, i) => (
        <code key={i} className={`t-mono-default pg-term-line${l.out ? " out" : ""}`} {...key(l.key)}>
          {FIGMA ? l.text : l.out ? l.text : (<><span aria-hidden="true">{"$ "}</span>{l.text}</>)}
        </code>
      ))}
    </div>
  );
  if (!phone || !P.termWrap) return term;
  // On the phone the 868 px terminal scrolls inside its own labelled, keyboard-focusable region (WCAG 1.4.10 exception).
  return (
    <div className="pg-term-scroll" role="region" aria-label={REPRO.overline} tabIndex={0} {...key(k(P.termWrap))}>
      {term}
    </div>
  );
}

function Body({ slug, shell, info, methods, readOnly, phone }: { slug: Slug; shell: ShellUnit; info: RunUnit; methods: MethodsUnit; readOnly: boolean; phone: boolean }): React.JSX.Element {
  const P = PATHS[slug];
  const { k } = frameKeys(slug);
  const vals = frameValues(slug);
  const L = (p: string) => k(`${P.left}/${p}`);
  const R = (p: string) => k(`${P.right}/${p}`);
  const head = headline(shell);
  const title = REPRO.title;
  const prereq = vals(`${P.left}/Prerequisites[0]`)[0];
  const stepNo = (i: number) => vals(`${P.left}/Frame[0]/Frame[${i}]`)[0];
  const rowVal = (i: number, real: string | null): Val | null => (FIGMA ? (vals(`${P.right}/This run[0]/Frame[${i}]`)[0] ?? null) : real === null ? null : { value: real });
  const rows: Array<{ i: number; label: string; v: Val | null; stack: boolean }> = [
    { i: 1, label: REPRO.rows.run, v: rowVal(1, info.run_id), stack: false },
    { i: 2, label: REPRO.rows.run_hash, v: rowVal(2, short(info.run_hash)), stack: true },
    { i: 3, label: REPRO.rows.rules, v: rowVal(3, null), stack: true },
    { i: 4, label: REPRO.rows.assumptions, v: rowVal(4, null), stack: true },
    { i: 5, label: REPRO.rows.engine, v: rowVal(5, info.engine_version), stack: false },
    { i: 6, label: REPRO.rows.lock, v: rowVal(6, info.lock_sha ? info.lock_sha.slice(0, 7) : null), stack: true },
    { i: 7, label: REPRO.rows.futures, v: rowVal(7, head ? `${count(head.n_draws)} · seed ${info.seed}` : null), stack: true },
  ];
  const methodRows = FIGMA
    ? (FRAME_REPRO?.slots ?? []).map((slot, i) => ({ title: REPRO.slots[slot] ?? slot, chip: FRAME_REPRO?.chips[i] ?? null, method: FRAME_REPRO?.chips[i]?.method ?? slot }))
    : Object.entries(methods.methods).map(([slot, m]) => {
        const [id, ver] = m.split("@");
        return { title: REPRO.slots[slot] ?? slot, chip: null, method: ver ? `${id} v${ver}` : id };
      });
  const license = vals(`${P.right}/Frame[0]`)[0];
  // Variant rows have no source outside the Vite mode figma yet (V25b); analysis rows come from the run's manifest (F7 Q2), and a
  // run that computed none keeps repro_analyses under NOT DONE.
  const variants = __B2P_FEATURE__.repro_variants ? (FRAME_REPRO?.variants ?? null) : null;
  const missing = [
    __B2P_FEATURE__.repro_variants && !variants ? "repro_variants" : null,
    REPRO.analyses && !FIGMA && info.analyses.length === 0 ? "repro_analyses" : null,
  ].filter((x): x is FeatureId => x !== null);
  return (
    <main className={`pg-main pg-repro${phone ? " phone" : ""}`} id="main" {...key(k(P.body))}>
      <div className="pg-repro-left" {...key(k(P.left))}>
        <T cls="t-label-overline pg-over" k={L(`${REPRO.overline}[0]`)}>{REPRO.overline}</T>
        <T as="h1" cls="t-display-l pg-repro-title" k={title ? L(`${title}[0]`) : undefined}>{title ?? REPRO.overline}</T>
        {prereq ? (
          <Card as="section" className="pg-prereq" figmaKey={L("Prerequisites[0]")}>
            <T as="h2" cls="t-body-small-strong" k={L(`Prerequisites[0]/${REPRO.before}[0]`)}>{REPRO.before}</T>
            <T cls="t-body-small pg-note" k={prereq.key}>{prereq.value}</T>
          </Card>
        ) : null}
        <Terminal slug={slug} shell={shell} info={info} phone={phone} />
        {/* F7-12 (C): what each command needs; production copy only (the frame has no such lines). */}
        {!FIGMA && (REPRO.sampleNote || REPRO.realNote || REPRO.shortNote) ? (
          <div className="pg-repro-notes">
            {REPRO.shortNote ? <p className="t-body-small pg-note">{REPRO.shortNote}</p> : null}
            {REPRO.sampleNote ? <p className="t-body-small pg-note">{REPRO.sampleNote}</p> : null}
            {REPRO.realNote ? <p className="t-body-small pg-note">{REPRO.realNote}</p> : null}
          </div>
        ) : null}
        <ol className="pg-steps" {...key(L("Frame[0]"))}>
          {REPRO.steps.map((s, i) =>
            s ? (
              <li key={s.title} className="card pg-step" {...key(L(`Frame[0]/Frame[${i}]`))}>
                <T as="span" cls="t-number-m pg-over" k={stepNo(i)?.key}>{stepNo(i)?.value ?? String(i + 1)}</T>
                <T as="h2" cls="t-heading-h3" k={L(`Frame[0]/Frame[${i}]/${s.title}[0]`)}>{s.title}</T>
                <T cls="t-body-small pg-note" k={L(`Frame[0]/Frame[${i}]/${s.body}[0]`)}>{s.body}</T>
              </li>
            ) : null,
          )}
        </ol>
        <NotDone title={REPRO.notDone} prefix="repro_" missing={missing} />
      </div>
      <div className="pg-repro-right" {...key(k(P.right))}>
        <Card as="section" className="pg-panel" figmaKey={R("This run[0]")}>
          <div className="pg-panel-head" {...key(R("This run[0]/Frame[0]"))}>
            <T as="h2" cls="t-heading-h3" k={R(`This run[0]/Frame[0]/${REPRO.thisRun}[0]`)}>{REPRO.thisRun}</T>
          </div>
          <dl className="pg-rows">
            {rows.map((r) =>
              r.v ? (
                <div key={r.i} className={`pg-row${phone && r.stack ? " stack" : ""}`} {...key(R(`This run[0]/Frame[${r.i}]`))}>
                  <T as="dt" cls="t-body-small pg-note" k={R(`This run[0]/Frame[${r.i}]/${r.label}[0]`)}>{r.label}</T>
                  <T as="dd" cls="t-mono-default" k={r.v.key}>{r.v.value}</T>
                </div>
              ) : null,
            )}
            {REPRO.noAi ? (
              <div className="pg-row" {...key(R("This run[0]/Frame[8]"))}>
                <T as="dt" cls="t-body-small pg-note" k={R(`This run[0]/Frame[8]/${REPRO.noAi.label}[0]`)}>{REPRO.noAi.label}</T>
                <T as="dd" cls="t-mono-default" k={R(`This run[0]/Frame[8]/${REPRO.noAi.value}[0]`)}>{REPRO.noAi.value}</T>
              </div>
            ) : null}
          </dl>
        </Card>
        {REPRO.methodsUsed && methodRows.length ? (
          <Card as="section" className="pg-panel" figmaKey={R("Methods used[0]")}>
            <div className="pg-panel-head m" {...key(R("Methods used[0]/Frame[0]"))}>
              <T as="h2" cls="t-heading-h3" k={R(`Methods used[0]/Frame[0]/${REPRO.methodsUsed}[0]`)}>{REPRO.methodsUsed}</T>
            </div>
            <ul className="pg-methods">
              {methodRows.map((m, i) => {
                const rk = R(`Methods used[0]/Frame[${i + 1}]`);
                return (
                  <li key={`${m.title}${i}`} className="pg-method" {...key(rk)}>
                    <T as="h3" cls="t-label-default" k={rk && `${rk}/${m.title}[0]`}>{m.title}</T>
                    <div className="pg-chips" {...key(rk && `${rk}/Frame[0]`)}>
                      <T as="span" cls="t-mono-small pg-note" k={rk && `${rk}/Frame[0]/${m.method}[0]`}>{m.method}</T>
                      {m.chip ? (
                        <>
                          <span className={`pg-chip t-label-caption${m.chip.warn ? " warn" : " good"}`} {...key(rk && `${rk}/Frame[0]/Frame[0]`)}>
                            <span {...key(rk && `${rk}/Frame[0]/Frame[0]/${m.chip.status}[0]`)}>{m.chip.status}</span>
                          </span>
                          <span className="pg-chip t-label-caption stamp-tone" {...key(rk && `${rk}/Frame[0]/Frame[1]`)}>
                            <span {...key(rk && `${rk}/Frame[0]/Frame[1]/${m.chip.flags}[0]`)}>{m.chip.flags}</span>
                          </span>
                        </>
                      ) : null}
                    </div>
                    {FRAME_REPRO ? <GlyphT cls="t-label-caption pg-link" k={rk && `${rk}/${FRAME_REPRO.citation}[0]`} text={FRAME_REPRO.citation} /> : null}
                  </li>
                );
              })}
            </ul>
          </Card>
        ) : null}
        {variants ? (
          <Card as="section" className="pg-panel pg-pad19" figmaKey={R("Variants run[0]")}>
            <div className="pg-vhead" {...key(R("Variants run[0]/Frame[0]"))}>
              <T as="h2" cls="t-heading-h3" k={R(`Variants run[0]/Frame[0]/${variants.title}[0]`)}>{variants.title}</T>
              <span className="pg-fill" aria-hidden="true" />
              <T as="span" cls="t-label-default pg-link" k={R(`Variants run[0]/Frame[0]/${variants.showAll}[0]`)}>{variants.showAll}</T>
            </div>
            {variants.rows.map((text, i) => {
              const vk = R(`Variants run[0]/Frame[${i + 1}]`);
              const kind = variants.kinds[i] ?? "";
              return (
                <div key={text} className={`pg-variant${i === 1 ? " two" : ""}`} {...key(vk)}>
                  <span className="pg-chip t-label-caption inset" {...key(vk && `${vk}/Frame[0]`)}>
                    <span {...key(vk && `${vk}/Frame[0]/${kind}[0]`)}>{kind}</span>
                  </span>
                  <T as="span" cls="t-label-caption" k={vk && `${vk}/${text}[0]`}>{text}</T>
                </div>
              );
            })}
            <T cls="t-label-caption pg-tert" k={R(`Variants run[0]/${variants.note}[0]`)}>{variants.note}</T>
          </Card>
        ) : null}
        {/* Session F7 (Q2): outside figma mode the list is the run's own (run manifest analyses), never the frame's rows. */}
        {REPRO.analyses && !FIGMA && info.analyses.length > 0 ? (
          <Card as="section" className="pg-panel pg-pad19">
            <h2 className="t-heading-h3">{REPRO.analyses}</h2>
            {info.analyses.map((a) => {
              const [id, ver] = a.split("@");
              return <p key={a} className="t-label-default pg-note">{`${id} v${ver}`}</p>;
            })}
          </Card>
        ) : null}
        {REPRO.analyses && FIGMA && FRAME_REPRO ? (
          <Card as="section" className="pg-panel pg-pad19" figmaKey={R("Analyses computed[0]")}>
            <T as="h2" cls="t-heading-h3" k={R(`Analyses computed[0]/${REPRO.analyses}[0]`)}>{REPRO.analyses}</T>
            {FRAME_REPRO.analyses.map((t) => <T key={t} cls="t-label-default pg-note" k={R(`Analyses computed[0]/${t}[0]`)}>{t}</T>)}
          </Card>
        ) : null}
        {license ? (
          <Card as="section" className="pg-panel pg-lic" figmaKey={R("Frame[0]")}>
            <div className="pg-lic-head" {...key(R("Frame[0]/Frame[0]"))}>
              <IconShieldCheck size={18} {...key(R("Frame[0]/Frame[0]/Icon/shield-check[0]"))} />
              <T as="h2" cls="t-heading-h3" k={R(`Frame[0]/Frame[0]/${REPRO.licensed}[0]`)}>{REPRO.licensed}</T>
            </div>
            <T cls="t-body-small pg-note" k={license.key}>{license.value}</T>
          </Card>
        ) : null}
        {/* As drawn in figma mode only: V28 (answers.json download) and V34 (NOTICE asset) wire the links and lift the FIGMA check. */}
        {FIGMA && !readOnly && (REPRO.download || REPRO.notice) ? (
          <div className="pg-actions" {...key(R("Frame[1]"))}>
            {REPRO.download ? <a className="btn primary" href="#main" {...key(R("Frame[1]/Button[0]"))}><span {...key(R("Frame[1]/Button[0]/Label[0]"))}>{REPRO.download}</span></a> : null}
            {REPRO.notice ? <a className="btn secondary" href="#main" {...key(R("Frame[1]/Button[1]"))}><span {...key(R("Frame[1]/Button[1]/Label[0]"))}>{REPRO.notice}</span></a> : null}
          </div>
        ) : null}
      </div>
    </main>
  );
}

function D7(): React.JSX.Element {
  const { result, run_hash } = useUnits();
  // Session V28 (BN-1, ARCH-18): focus to the route h1 on each navigation and once the result settles.
  useFocusH1(undefined, result.status);
  const params = useLinkParams(run_hash);
  const shell = result.status === "ok" || result.status === "superseded" ? result.figure[0] : null;
  return (
    <PublicDesktopShell figmaKey={FIGMA ? "d7" : undefined} top={<DeskBar slug="d7" current="d7" params={params} shell={shell} />}>
      <PageState result={result}>{([s, info, m], view) => <Body slug="d7" shell={s} info={info} methods={m} readOnly={view.readOnly} phone={false} />}</PageState>
    </PublicDesktopShell>
  );
}

function M12(): React.JSX.Element {
  const { result, run_hash } = useUnits();
  // Session V28 (BN-1, ARCH-18): focus to the route h1 on each navigation and once the result settles.
  useFocusH1(undefined, result.status);
  const params = useLinkParams(run_hash);
  const shell = result.status === "ok" || result.status === "superseded" ? result.figure[0] : null;
  return (
    <PublicPhoneShell flow figmaKey={FIGMA ? "m12" : undefined} scrollKey={FIGMA ? "m12/Scroll[0]" : undefined} top={<PhoneBar slug="m12" shell={shell} current="d7" params={params} />} nav={<PhoneNav slug="m12" current="more" params={params} />}>
      <PageState result={result}>{([s, info, m], view) => <Body slug="m12" shell={s} info={info} methods={m} readOnly={view.readOnly} phone />}</PageState>
    </PublicPhoneShell>
  );
}

/** The "/fl/:bill/:run/reproduce" route: D7 above 480 px, M12 at 480 px or less. */
export default function ReproduceRoute(): React.JSX.Element {
  return <PublicShell desktop={() => <D7 />} phone={() => <M12 />} />;
}

