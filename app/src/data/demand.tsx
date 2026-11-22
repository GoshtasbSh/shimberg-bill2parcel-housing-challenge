// The 2.x headline's demand-limited lines (team lead decision 2026-11-22): when the demand ceiling binds (ceiling_binding), the label
// the engine put in the Figure's labels, and the uncapped supply potential line it put in cannot_say. The words are the engine's;
// nothing is written here. Session V30 made it; pages show DemandNote wherever the headline Figure renders. The uncapped supply
// potential is shown on every 2.x headline that carries it, whether or not the ceiling binds: the team lead wants the supply
// potential reported on every 2.x headline (checker 2026-11-22). The demand-limited label shows only when the ceiling binds. The
// builder-response floor label (lead F1, D-1.39 (d)) shows on every 2.x headline whose Figure carries the builder_response_at_floor
// badge; the engine's label starts with that badge's vocab label, so no new words ship here.
import { vocabLabel } from "../api/vocab";

type Demand = {
  ceiling_binding?: boolean | null;
  labels?: readonly string[] | null;
  cannot_say?: readonly string[] | null;
  badges?: readonly string[] | null;
};

/** The prefixes b2p.aggregate.demand_label and b2p.figure.uncapped_line start with. */
const LABEL_PREFIX = "demand-limited:";
const UNCAPPED_PREFIX = "uncapped supply potential";
const FLOOR = "builder_response_at_floor";

export function demandLines(f: Demand): { label: string | null; uncapped: string | null; floor: string | null } {
  const labels = f.labels ?? [];
  const label = f.ceiling_binding === true ? labels.find((l) => l.startsWith(LABEL_PREFIX)) ?? null : null;
  const uncapped = (f.cannot_say ?? []).find((l) => l.startsWith(UNCAPPED_PREFIX)) ?? null;
  const floor = f.badges?.includes(FLOOR) ? labels.find((l) => l.startsWith(vocabLabel("badge", FLOOR))) ?? null : null;
  return { label, uncapped, floor };
}

export function DemandNote({ figure, className = "t-body-small" }: { figure: Demand; className?: string }): React.JSX.Element | null {
  const { label, uncapped, floor } = demandLines(figure);
  if (!label && !uncapped && !floor) return null;
  return (
    <div className="demand-note" data-src="figure:StateFigure.labels">
      {label ? <p className={`${className} demand-label`}>{label}</p> : null}
      {floor ? <p className={className}>{floor}</p> : null}
      {uncapped ? <p className={className} data-src="figure:StateFigure.cannot_say">{uncapped}</p> : null}
    </div>
  );
}
