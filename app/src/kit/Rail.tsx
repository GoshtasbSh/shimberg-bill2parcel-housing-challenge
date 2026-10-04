// The fixed 240 px project rail with nine sections and the mono manifest footer.
// Session 09; sections arrive as data, with an optional icon, status pill and value badge each.
import { Icon, type IconName } from "./Icons";
import { StatusPill, type Status } from "./Pills";

export type RailSection = { id: string; label: string; icon?: IconName; status?: Status; value?: string };
export type Manifest = { engine: string; rules: string; data: string; run: string; seed: string };

/** Reproducibility line set: every figure on screen traces back to these five values. */
export function ManifestFooter({ engine, rules, data, run, seed }: Manifest): React.JSX.Element {
  return (
    <footer className="mono" style={{ marginTop: "auto", padding: "12px 10px 4px", fontSize: 12, color: "var(--text-3)", lineHeight: 1.5, wordBreak: "break-word" }}>
      <div>{engine}</div>
      <div>{rules}</div>
      <div>{data}</div>
      <div>{run}</div>
      <div>{seed}</div>
    </footer>
  );
}

const HOVER_CSS = ".rail-link:hover{background:var(--surface-2)}.rail-link[aria-current=page],.rail-link[aria-current=page]:hover{background:var(--accent-soft)}";

type RailProps = { project: string; scope: string; sections: RailSection[]; active: string; manifest: Manifest; /** True when the fixture notice sits above the rail, so it starts at 93 px instead of 64 px. */ fixture?: boolean };

export function Rail({ project, scope, sections, active, manifest, fixture = false }: RailProps): React.JSX.Element {
  const top = fixture ? 93 : 64;
  return (
    <aside aria-label="Project sections" style={{ width: 240, flex: "none", boxSizing: "border-box", position: "sticky", top, alignSelf: "flex-start", height: `calc(100vh - ${top}px)`, overflowY: "auto", padding: "16px 12px", display: "flex", flexDirection: "column", background: "var(--surface)", borderRight: "1px solid var(--line)" }}>
      <style>{HOVER_CSS}</style>
      <div style={{ padding: "8px 10px 14px" }}>
        <div style={{ fontWeight: 600, fontSize: 15, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={project}>{project}</div>
        <div style={{ fontSize: 12, color: "var(--text-2)", marginTop: 2 }}>Scope: {scope}</div>
      </div>
      <nav aria-label="Project sections" style={{ display: "flex", flexDirection: "column", gap: 2 }}>
        {sections.map((s) => {
          const on = s.id === active;
          return (
            <a
              key={s.id}
              className="rail-link"
              href={`#${s.id}`}
              aria-current={on ? "page" : undefined}
              style={{ display: "flex", alignItems: "center", gap: 10, minHeight: 44, padding: "0 10px", borderRadius: 10, color: on ? "var(--accent-dark)" : "var(--text)", background: on ? "var(--accent-soft)" : "none", fontWeight: 500, textDecoration: "none" }}
            >
              <span style={{ display: "inline-flex", color: on ? "var(--accent-dark)" : "var(--text-2)" }}><Icon name={s.icon ?? "doc"} /></span>
              <span style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{s.label}</span>
              {s.value ? <span className="mono" style={{ marginLeft: "auto", fontSize: 12, color: "var(--text-2)" }}>{s.value}</span> : null}
              {s.status ? <StatusPill status={s.status} /> : null}
            </a>
          );
        })}
      </nav>
      <ManifestFooter {...manifest} />
    </aside>
  );
}
