// The 2.x headline's demand-limited lines (team lead decision 2026-11-22): when the demand ceiling binds (ceiling_binding), the label
// the engine put in the Figure's labels, and the uncapped supply potential line it put in cannot_say. The words are the engine's;
// nothing is written here. Session V30 made it; pages show DemandNote wherever the headline Figure renders. The uncapped supply
// potential is shown on every 2.x headline that carries it, whether or not the ceiling binds: the team lead wants the supply
// potential reported on every 2.x headline (checker 2026-11-22). The demand-limited label shows only when the ceiling binds.

type Demand = { ceiling_binding?: boolean | null; labels?: readonly string[] | null; cannot_say?: readonly string[] | null };

/** The prefixes b2p.aggregate.demand_label and b2p.figure.uncapped_line start with. */
const LABEL_PREFIX = "demand-limited:";
const UNCAPPED_PREFIX = "uncapped supply potential";

export function demandLines(f: Demand): { label: string | null; uncapped: string | null } {
  const label = f.ceiling_binding === true ? (f.labels ?? []).find((l) => l.startsWith(LABEL_PREFIX)) ?? null : null;
  const uncapped = (f.cannot_say ?? []).find((l) => l.startsWith(UNCAPPED_PREFIX)) ?? null;
  return { label, uncapped };
}

export function DemandNote({ figure, className = "t-body-small" }: { figure: Demand; className?: string }): React.JSX.Element | null {
  const { label, uncapped } = demandLines(figure);
  if (!label && !uncapped) return null;
  return (
    <div className="demand-note" data-src="figure:StateFigure.labels">
      {label ? <p className={`${className} demand-label`}>{label}</p> : null}
      {uncapped ? <p className={className} data-src="figure:StateFigure.cannot_say">{uncapped}</p> : null}
    </div>
  );
}
