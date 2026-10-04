// Small label shapes: the chip for rule ids and clause references, and the status pill with its eight states.
// Session 09; a status pill always carries a text label, never color alone.
export function Chip({ children, mono = false }: { children: React.ReactNode; mono?: boolean }): React.JSX.Element {
  return <span className={mono ? "chip mono" : "chip"}>{children}</span>;
}

const STATUS = {
  connected: ["Connected", "st-ok"],
  partial: ["Partial", "st-warn"],
  proposed: ["Proposed", "st-prop"],
  stale: ["Stale", "st-bad"],
  approved: ["Approved", "st-ok"],
  pending: ["Pending", "st-warn"],
  rejected: ["Rejected", "st-bad"],
  published: ["Published", "st-ok"],
} as const;

export type Status = keyof typeof STATUS;

export function StatusPill({ status }: { status: Status }): React.JSX.Element {
  const [label, cls] = STATUS[status] ?? ["Unknown", "st-prop"];
  return <span className={`st ${cls}`}>{label}</span>;
}
