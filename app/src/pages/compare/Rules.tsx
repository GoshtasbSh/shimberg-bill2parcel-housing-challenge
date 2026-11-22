// Session F4 WP2. Clause evidence and rejection count from the run's rules unit.
import { useState } from "react";
import { vocabLabel } from "../../api/vocab";
import { useDataSource, useRouteRunHash } from "../../data/context";
import { combine, PageState, useFocusH1, useUnit } from "../../data/PageState";
import type { Entry } from "../../data/source";
import { Card } from "../../kit/Card";
import { usePhone } from "../../layout/DesktopShell";
import { FIGMA, frameKeys } from "../public/chrome";
import { RulesPhoneSpecimen, RulesSpecimen } from "./RulesSpecimen";
import { RunFrame } from "./RunFrame";
import "./note-rules.css";

type Clause = { id: string; section?: string; quote: string };
type Frame = ReturnType<typeof frameKeys>;
const notFound = vocabLabel("source_status", "not_found");

function evidence(rule: Entry): Clause | null {
  if (typeof rule.id !== "string" || typeof rule.evidence_quote !== "string" || !rule.evidence_quote.trim()) return null;
  const cite = rule.citation;
  const section = cite && typeof cite === "object" && "clause" in cite && typeof cite.clause === "string" ? cite.clause : undefined;
  return { id: rule.id, section, quote: rule.evidence_quote };
}

function RuleBody({ rules, frame, phone, slug, run }: { rules: Entry[]; frame: Frame; phone: boolean; slug: string; run: string }): React.JSX.Element {
  const [index, setIndex] = useState(0);
  const rejected = rules.filter((rule) => rule.status === "rejected").length;
  const countKnown = rules.every((rule) => ["pending", "approved", "edited", "rejected"].includes(String(rule.status)));
  const clauses = rules.map(evidence).filter((clause) => clause !== null);
  const selected = clauses[Math.min(index, clauses.length - 1)];
  const title = "Rules from the bill";
  const count = <p className="f4-rejected-count">Rejected rules: {countKnown ? rejected : notFound}</p>;
  if (import.meta.env.MODE === "figma" && slug === "d5") return <RulesSpecimen frame={frame} count={count} run={run} />;
  if (import.meta.env.MODE === "figma" && slug === "m7") return <RulesPhoneSpecimen frame={frame} run={run} />;
  return (
    <main className={`f4-rules${phone ? " f4-rules-phone" : ""}`}>
      <h1 className="t-heading-h1">{title}</h1>
      {count}
      {clauses.length === 0 ? <Card>{notFound}</Card> : phone ? (
        <>
          <Card className="f4-clause">
            {selected.section ? <span className="clause-sec">{selected.section}</span> : null}
            <blockquote>{selected.quote}</blockquote>
          </Card>
          {(clauses.length > 1) ? (
            <div className="f4-clause-pager">
              <button className="btn secondary" type="button" aria-disabled={index === 0} onClick={() => setIndex((i) => Math.max(0, i - 1))}>Previous</button>
              <button className="btn secondary" type="button" aria-disabled={index >= clauses.length - 1} onClick={() => setIndex((i) => Math.min(clauses.length - 1, i + 1))}>Next clause</button>
            </div>
          ) : null}
        </>
      ) : (
        <Card className="f4-clause">
          {clauses.map((clause) => (
            <div key={clause.id}>
              {clause.section ? <p>{clause.section}</p> : null}
              <blockquote>{clause.quote}</blockquote>
            </div>
          ))}
        </Card>
      )}
    </main>
  );
}

export default function Rules(): React.JSX.Element {
  const source = useDataSource();
  const run = useRouteRunHash();
  const shell = useUnit(() => source.shell(run), [source, run]);
  const rules = useUnit(() => source.rules(run), [source, run]);
  const result = combine(shell, rules);
  const phone = usePhone();
  const slug = FIGMA ? (phone ? "m7" : "d5") : "";
  const frame = frameKeys(slug);
  useFocusH1(undefined, result.status);
  return (
    <RunFrame phone={phone} slug={slug} run={run} rules shell={shell.status === "ok" || shell.status === "superseded" ? shell.figure : null}>
      <PageState result={result}>
        {([, unit]) => <RuleBody key={run} rules={unit.rules} frame={frame} phone={phone} slug={slug} run={run} />}
      </PageState>
    </RunFrame>
  );
}
