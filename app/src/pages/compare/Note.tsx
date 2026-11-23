// Session F4 WP2. The independent impact note from the validated state Figure.
import { vocabLabel } from "../../api/vocab";
import type { StateFigure } from "../../api/figure";
import { useDataSource, useRouteRunHash } from "../../data/context";
import { PageState, useFocusH1, useUnit } from "../../data/PageState";
import type { Place } from "../../data/source";
import { Card } from "../../kit/Card";
import { usePhone } from "../../layout/DesktopShell";
import { FIGMA } from "../public/chrome";
import { NOTE_TITLE, NoteSpecimen } from "./NoteSpecimen";
import { RunFrame } from "./RunFrame";
import { about } from "../../charts/chartUtil";
import "./note-rules.css";

const DISCLAIMER = "This is not an official legislative staff analysis.";
const LIMITS = "4. What this analysis cannot tell you";
// V23: the results pages' rounding ("about 200"); the exact numbers are in the compare page's CSV and PDF downloads.
const formatted = (n: number | null) => n === null ? vocabLabel("empty_value", "no_value") : about(n);

function NoteBody({ figure, places }: { figure: StateFigure; places: Place[] }): React.JSX.Element {
  const countyNames = new Map(places.flatMap((place) => place.kind === "county" ? [[place.fips, place.name]] : []));
  return (
    <main className="f4-note">
      <article className="f4-note-sheet">
        <header>
          <h1 className="t-heading-h1">{NOTE_TITLE}</h1>
          <p className="f4-note-disclaimer">{DISCLAIMER}</p>
        </header>
        <section aria-labelledby="f4-note-answer">
          <h2 id="f4-note-answer">1. The answer</h2>
          <p>Median {vocabLabel("terms", "change_in_homes")}: about {formatted(figure.median)}.</p>
          {figure.p10 !== null && figure.p90 !== null ? <p>80% simulation interval: {formatted(figure.p10)} to {formatted(figure.p90)}.</p> : null}
        </section>
        {figure.excluded_counties.length > 0 ? (
          <section aria-labelledby="f4-note-excluded">
            <h2 id="f4-note-excluded">Excluded counties</h2>
            <ul>{figure.excluded_counties.map((fips) => <li key={fips}>{countyNames.get(fips) ?? fips}</li>)}</ul>
          </section>
        ) : null}
        <section className="f4-note-limits" aria-labelledby="f4-note-limits">
          <h2 id="f4-note-limits">{LIMITS}</h2>
          <ul>{figure.cannot_say.map((item, index) => <li key={index}>{item}</li>)}</ul>
        </section>
      </article>
    </main>
  );
}

export default function Note(): React.JSX.Element {
  const source = useDataSource();
  const run = useRouteRunHash();
  const phone = usePhone();
  const slug = FIGMA ? (phone ? "m13" : "d8") : "";
  const result = useUnit(() => source.shell(run, slug || undefined), [source, run, slug]);
  useFocusH1(undefined, result.status);
  return (
    <RunFrame phone={phone} slug={slug} run={run} shell={result.status === "ok" || result.status === "superseded" ? result.figure : null}>
      <PageState result={result}>
        {(shell) => {
          const figure = shell.state.find((f) => f.side === null && f.source_status !== "benchmark");
          if (figure) return import.meta.env.MODE === "figma" && slug ? <NoteSpecimen figure={figure} slug={slug} citation={shell.noteCitation} /> : <NoteBody figure={figure} places={shell.places} />;
          return (
            <main className="f4-note"><h1>{NOTE_TITLE}</h1><p>{DISCLAIMER}</p><Card>{vocabLabel("source_status", "not_found")}</Card></main>
          );
        }}
      </PageState>
    </RunFrame>
  );
}
