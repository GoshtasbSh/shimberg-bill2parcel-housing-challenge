// The render gate (ARCH-17): takes untrusted JSON, runs the runtime validator (api/validate.ts) and renders either its children with the
// typed Figure or answers file, or the refusal page; children are never called for refused data, so there is no partial render.
// Session V09 made it (WP2); F2's DataSource is meant to hand every answers.json and API Figure through it before render.
import { useMemo } from "react";
import type { AnswersFile, Figure } from "../api/figure";
import { parseAnswers, parseFigure, type AnswersResult, type FigureResult } from "../api/validate";
import { RefusalPage } from "./RefusalPage";

/** Validate untrusted answers once per input value. */
export function useAnswers(data: unknown): AnswersResult {
  return useMemo(() => parseAnswers(data), [data]);
}

/** Validate an untrusted Figure once per input value. */
export function useFigure(data: unknown): FigureResult {
  return useMemo(() => parseFigure(data), [data]);
}

export function AnswersGate({ data, children }: { data: unknown; children: (answers: AnswersFile) => React.ReactNode }): React.JSX.Element {
  const r = useAnswers(data);
  return r.ok ? <>{children(r.answers)}</> : <RefusalPage run_hash={r.run_hash} schema_version={r.schema_version} />;
}

export function FigureGate({ data, children }: { data: unknown; children: (figure: Figure) => React.ReactNode }): React.JSX.Element {
  const r = useFigure(data);
  return r.ok ? <>{children(r.figure)}</> : <RefusalPage run_hash={r.run_hash} schema_version={r.schema_version} />;
}
