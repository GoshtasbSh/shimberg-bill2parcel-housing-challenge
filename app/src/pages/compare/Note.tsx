// Session F4 WP2. The independent impact note from the validated state Figure.
import { vocabLabel } from "../../api/vocab";
import type { StateFigure } from "../../api/figure";
import { isBenchmark } from "../../data/benchmarks";
import { useDataSource, useRouteRunHash } from "../../data/context";
import { PageState, useFocusH1, useUnit } from "../../data/PageState";
import type { Place } from "../../data/source";
import { Card } from "../../kit/Card";
import { usePhone } from "../../layout/DesktopShell";
import { FIGMA } from "../public/chrome";
import { NOTE_TITLE, NoteSpecimen } from "./NoteSpecimen";
import { RunFrame } from "./RunFrame";
import { scopeName } from "../../content/scope";
import { saveFile } from "./exports";
import { ANSWER, DISCLAIMER, EXCLUDED, LIMITS, answerLines, faceLines, noteCsv, notePdf } from "./noteExports";
import "./note-rules.css";

function NoteBody({ figure, places, run_hash }: { figure: StateFigure; places: Place[]; run_hash: string }): React.JSX.Element {
  const countyNames = new Map(places.flatMap((place) => place.kind === "county" ? [[place.fips, place.name]] : []));
  const name = `note-${run_hash.slice(0, 8)}`;
  return (
    <main className="f4-note">
      <article className="f4-note-sheet">
        <header>
          <h1 className="t-heading-h1">{NOTE_TITLE}</h1>
          <p className="f4-note-disclaimer">{DISCLAIMER}</p>
          {/* V23 (D-3.8): the Note as a tagged PDF and as a CSV of the same Figure, built in the browser from the page's own data. */}
          <div className="f4-note-exports">
            <button type="button" className="btn primary" onClick={() => saveFile(`${name}.pdf`, notePdf(figure, run_hash, countyNames, scopeName(places)), "application/pdf")}>
              Download the note (PDF)
            </button>
            <button type="button" className="btn secondary" onClick={() => saveFile(`${name}.csv`, noteCsv(figure, run_hash), "text/csv;charset=utf-8")}>
              Download the note (CSV)
            </button>
          </div>
        </header>
        <section aria-labelledby="f4-note-answer">
          <h2 id="f4-note-answer">{ANSWER}</h2>
          {[...answerLines(figure), ...faceLines(figure)].map((line) => <p key={line}>{line}</p>)}
        </section>
        {figure.excluded_counties.length > 0 ? (
          <section aria-labelledby="f4-note-excluded">
            <h2 id="f4-note-excluded">{EXCLUDED}</h2>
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
          const figure = shell.state.find((f) => f.side === null && !isBenchmark(f));
          if (figure) return import.meta.env.MODE === "figma" && slug ? <NoteSpecimen figure={figure} slug={slug} citation={shell.noteCitation} /> : <NoteBody figure={figure} places={shell.places} run_hash={shell.run_hash} />;
          return (
            <main className="f4-note"><h1>{NOTE_TITLE}</h1><p>{DISCLAIMER}</p><Card>{vocabLabel("source_status", "not_found")}</Card></main>
          );
        }}
      </PageState>
    </RunFrame>
  );
}
