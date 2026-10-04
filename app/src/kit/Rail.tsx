// The fixed 240 px project rail with nine sections and the mono manifest footer.
// Session 09; sections arrive as data, with an optional status pill and value badge each.
import { StatusPill, type Status } from "./Pills";

export type RailSection = { id: string; label: string; status?: Status; value?: string };
export type Manifest = { engine: string; rules: string; data: string; run: string; seed: string };

/** Reproducibility line set: every figure on screen traces back to these five values. */
export function ManifestFooter({ engine, rules, data, run, seed }: Manifest): React.JSX.Element {
  return (
    <footer className="mono" style={{ marginTop: 24, fontSize: 12, color: "var(--text-3)", lineHeight: 1.6, wordBreak: "break-word" }}>
      <div>{engine}</div>
      <div>{rules}</div>
      <div>{data}</div>
      <div>{run}</div>
      <div>{seed}</div>
    </footer>
  );
}

type RailProps = { project: string; scope: string; sections: RailSection[]; active: string; manifest: Manifest };

export function Rail({ project, scope, sections, active, manifest }: RailProps): React.JSX.Element {
  return (
    <aside aria-label="Project sections" style={{ width: 240, flex: "none", boxSizing: "border-box", position: "sticky", top: 64, alignSelf: "flex-start", height: "calc(100vh - 64px)", overflowY: "auto", padding: "20px 16px", background: "var(--surface)", borderRight: "1px solid var(--line)" }}>
      <div style={{ padding: "0 8px 16px" }}>
        <div style={{ fontWeight: 600, fontSize: 16, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={project}>{project}</div>
        <div style={{ fontSize: 13, color: "var(--text-2)", marginTop: 4 }}>Scope: {scope}</div>
      </div>
      <nav aria-label="Project sections">
        {sections.map((s) => {
          const on = s.id === active;
          return (
            <a
              key={s.id}
              href={`#${s.id}`}
              aria-current={on ? "page" : undefined}
              style={{ display: "flex", alignItems: "center", gap: 8, minHeight: 44, padding: "0 8px", borderRadius: 10, color: on ? "var(--accent-dark)" : "var(--text)", background: on ? "var(--accent-soft)" : "none", fontWeight: on ? 600 : 500, textDecoration: "none" }}
            >
              <span style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{s.label}</span>
              {s.value ? <span className="mono" style={{ color: "var(--text-2)" }}>{s.value}</span> : null}
              {s.status ? <StatusPill status={s.status} /> : null}
            </a>
          );
        })}
      </nav>
      <ManifestFooter {...manifest} />
    </aside>
  );
}
