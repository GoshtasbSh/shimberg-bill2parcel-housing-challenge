// The Utah capacity-only page "/ut/:bill/:run?run_hash=": D10 (desktop) and M15 (phone, 480 px or less), in the capacity-only stamp
// state (D-2.8 fallback; V33 brings real Utah data and the capacity-beside-homes state). Session F2 made it (WP2).
// The stamp is the vocab.ts capacity_only status; it never shows a passed check (the V09 gate fields stay backtest_pass null and
// pooled_gate_passed false). The run's units load through PageState; the frame's placeholder values render in the Vite mode figma only.
import { FIGMA_ONLY } from "../../content/home";
import { UTAH, UTAH_FIGMA } from "../../content/utah";
import { PageState, useFocusH1 } from "../../data/PageState";
import { Card } from "../../kit/Card";
import { Stamp } from "../../kit/Stamp";
import { PublicDesktopShell, PublicShell } from "../../layout/DesktopShell";
import { PublicPhoneShell } from "../../layout/PhoneShell";
import { DeskBar, FIGMA, frameKeys, NotDone, PhoneBar, PhoneNav, shellOf, useLinkParams, useShellRun } from "./chrome";
import { key, T } from "./T";
import "./public-pages.css";

function Body({ slug, base, fixture, phone }: { slug: "d10" | "m15"; base: string; fixture: boolean; phone: boolean }): React.JSX.Element {
  const { k, at } = frameKeys(slug);
  const p = (layer: string) => k(`${base}/${layer}`);
  const kOf = at(`${base}/Frame[1]/Frame[2]`, "number");
  const values = [UTAH_FIGMA?.values[0], UTAH_FIGMA?.values[1], kOf?.value];
  return (
    <main className={`pg-main pg-ut${phone ? " phone" : ""}`} id="main" {...key(k(base))}>
      <T cls="t-label-overline pg-over" k={p(`${UTAH.overline}[0]`)}>{UTAH.overline}</T>
      <T as="h1" cls="t-display-l pg-ut-title" k={p(`${UTAH.title}[0]`)}>{UTAH.title}</T>
      <div className={`pg-stamps${phone ? " col" : ""}`} {...(p("Frame[0]") ? { "data-figma-key": p("Frame[0]") } : {})}>
        <Stamp kind="estimate" className={phone ? "pg-stamp-wide" : undefined} figmaKey={p("Frame[0]/Stamp[0]")}>{UTAH.stamp}</Stamp>
        {FIGMA && fixture ? <Stamp kind="illustrative" figmaKey={p("Frame[0]/Stamp[1]")}>{FIGMA_ONLY.illustrativeShort}</Stamp> : null}
      </div>
      {UTAH.lead ? <T cls="t-body-lead pg-ut-lead" k={p(`${UTAH.lead}[0]`)}>{UTAH.lead}</T> : null}
      {UTAH.stats ? (
        <div className="pg-ut-stats" {...(p("Frame[1]") ? { "data-figma-key": p("Frame[1]") } : {})}>
          {UTAH.stats.map((s, i) => {
            const c = p(`Frame[1]/Frame[${i}]`);
            const v = values[i];
            return (
              <Card key={s.label} className="pg-stat" figmaKey={c}>
                <T as="h2" cls="t-label-overline" k={c && `${c}/${s.label}[0]`}>{s.label}</T>
                {v ? <T cls="t-number-l" k={i === 2 ? kOf?.key : c && `${c}/${v}[0]`}>{v}</T> : null}
                <T cls="t-body-small pg-note" k={c && `${c}/${s.note}[0]`}>{s.note}</T>
              </Card>
            );
          })}
        </div>
      ) : null}
      {UTAH.why ? (
        <section className="pg-why" aria-labelledby={`${slug}-why`} {...(p("Frame[2]") ? { "data-figma-key": p("Frame[2]") } : {})}>
          <T as="h2" id={`${slug}-why`} cls="t-body-small-strong pg-why-title" k={p(`Frame[2]/${UTAH.why.title}[0]`)}>{UTAH.why.title}</T>
          <T cls="t-body-small" k={p(`Frame[2]/${UTAH.why.body}[0]`)}>{UTAH.why.body}</T>
        </section>
      ) : null}
      <NotDone title={UTAH.notDone} prefix="ut_" />
    </main>
  );
}

function D10(): React.JSX.Element {
  const { result, run_hash } = useShellRun(true);
  // Session V28 (BN-1, ARCH-18): focus to the route h1 on each navigation and once the result settles.
  useFocusH1(undefined, result.status);
  const params = useLinkParams(run_hash);
  return (
    <PublicDesktopShell figmaKey={FIGMA ? "d10" : undefined} top={<DeskBar slug="d10" current="d2" params={params} shell={shellOf(result)} />}>
      <PageState result={result}>{(_, view) => <Body slug="d10" base="Frame[0]" fixture={view.fixture} phone={false} />}</PageState>
    </PublicDesktopShell>
  );
}

function M15(): React.JSX.Element {
  const { result, run_hash } = useShellRun(true);
  // Session V28 (BN-1, ARCH-18): focus to the route h1 on each navigation and once the result settles.
  useFocusH1(undefined, result.status);
  const params = useLinkParams(run_hash);
  return (
    <PublicPhoneShell flow figmaKey={FIGMA ? "m15" : undefined} scrollKey={FIGMA ? "m15/Scroll[0]" : undefined} top={<PhoneBar slug="m15" shell={shellOf(result)} current="d2" params={params} />} nav={<PhoneNav slug="m15" current="results" params={params} />}>
      <PageState result={result}>{(_, view) => <Body slug="m15" base="Scroll[0]/Frame[0]" fixture={view.fixture} phone />}</PageState>
    </PublicPhoneShell>
  );
}

/** The "/ut/:bill/:run" route: D10 above 480 px, M15 at 480 px or less. */
export default function UtahRoute(): React.JSX.Element {
  return <PublicShell desktop={() => <D10 />} phone={() => <M15 />} />;
}
