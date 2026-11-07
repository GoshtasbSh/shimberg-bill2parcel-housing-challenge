// The FIGMA PIXEL GATE built-frame filter (RUNBOOK-v3 section 1 merge rule step 2): which FRAME-MAP rows are checked, skipped or refused.
// Pure functions over the FRAME-MAP.csv text, the STATUS.md text, the session id and the env switches; no file or browser access here.
// Session F1 made it (WP3); scope.test.ts covers every rule, run.ts and gate.spec.ts call resolveScope. The F1 resume run added
// resolveRoute and frameStateKey for the scoped-bill figma state (decision D7: a frame on another frame's route, told apart by its state).

export type FrameRow = { frame: string; slug: string; builds_it: string; width: number; height: number; state_id: string; route_proposed?: string };
export type ScopeState = "check" | "not-built" | "reflow-only" | "unchosen";
export type ScopeEntry = { slug: string; frame: string; builders: string[]; state: ScopeState; note: string; masks: string[] };
export type ScopeInput = {
  rows: FrameRow[];
  merged: Set<string>;
  decisions: Map<string, string>;
  session: string | null;
  figmaAll: boolean;
  required: boolean;
  hasPng: (slug: string) => boolean;
};
export type Scope = { id: string | null; entries: ScopeEntry[]; errors: string[] };

const ID = /\b(V\d+[a-z]?|F\d+[a-z]?)\b/g;

/** RFC 4180 CSV: quoted cells may hold commas and doubled quotes. */
export function parseCsv(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') { cell += '"'; i++; }
      else if (c === '"') quoted = false;
      else cell += c;
    } else if (c === '"') quoted = true;
    else if (c === ",") { row.push(cell); cell = ""; }
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;
      row.push(cell); cell = "";
      if (row.some((x) => x !== "")) rows.push(row);
      row = [];
    } else cell += c;
  }
  row.push(cell);
  if (row.some((x) => x !== "")) rows.push(row);
  return rows;
}

/** INDEX.md slug rule: first whitespace token of the frame name, lowercased; the Spec row is spec-focus-states. */
export function frameSlug(name: string): string {
  if (/^Spec\b/.test(name)) return "spec-focus-states";
  return name.trim().split(/\s+/)[0].toLowerCase();
}

export function parseFrameMap(text: string): FrameRow[] {
  const [head, ...rest] = parseCsv(text);
  const col = (n: string) => {
    const i = head.indexOf(n);
    if (i < 0) throw new Error(`FRAME-MAP.csv has no ${n} column`);
    return i;
  };
  const [f, b, w, h, s] = ["frame", "builds_it", "width", "height", "state_id"].map(col);
  const rp = head.indexOf("route_proposed");
  return rest.map((r) => ({ frame: r[f], slug: frameSlug(r[f]), builds_it: r[b], width: Number(r[w]), height: Number(r[h]), state_id: r[s], ...(rp >= 0 ? { route_proposed: r[rp] } : {}) }));
}

/** Session ids in a builds_it cell, ignoring WP numbers and any text inside ( ) or [ ]. */
export function builderIds(cell: string): string[] {
  let t = cell;
  for (let prev = ""; prev !== t; ) { prev = t; t = t.replace(/\([^()]*\)/g, " ").replace(/\[[^[\]]*\]/g, " "); }
  t = t.replace(/\bWP\s*\d+\b/g, " ");
  return [...new Set([...t.matchAll(ID)].map((m) => m[1]))];
}

/** Sessions table: ids whose latest row is MERGED. Decisions table: first column -> answer. */
export function parseStatus(md: string): { merged: Set<string>; decisions: Map<string, string> } {
  const latest = new Map<string, string>();
  const decisions = new Map<string, string>();
  let section = "";
  for (const line of md.split("\n")) {
    const h = /^##\s+(.*)$/.exec(line);
    if (h) { section = h[1].trim().toLowerCase(); continue; }
    if (!line.startsWith("|") || /^\|\s*-/.test(line)) continue;
    const cells = line.split("|").slice(1, -1).map((c) => c.trim());
    if (section === "sessions" && cells[0] !== "id") latest.set(cells[0], cells[1]);
    if (section === "decisions" && cells[0] !== "§4 item") decisions.set(cells[0], cells[1] ?? "");
  }
  return { merged: new Set([...latest].filter(([, s]) => s === "MERGED").map(([id]) => id)), decisions };
}

/** Session id from the branch name: worktrees/<id>, claude/<id>-*, v3/<id>. */
export function sessionFromBranch(branch: string): string | null {
  const m = /^worktrees\/([vf]\d+[a-z]?)$/i.exec(branch) ?? /^claude\/([vf]\d+[a-z]?)-/i.exec(branch) ?? /^v3\/([vf]\d+[a-z]?)$/i.exec(branch);
  return m ? m[1][0].toUpperCase() + m[1].slice(1) : null;
}

export function resolveSession(env: { B2P_SESSION?: string }, branch: string): string | null {
  const s = env.B2P_SESSION?.trim();
  return s ? s : sessionFromBranch(branch);
}

/** Frame slugs a v3-F0b Decisions answer names after "reflow-only". */
function reflowOnly(answer: string | undefined): Set<string> {
  const i = answer ? answer.toLowerCase().indexOf("reflow-only") : -1;
  if (!answer || i < 0) return new Set();
  return new Set([...answer.slice(i).matchAll(/\b([DWM]\d+[a-z]?(?:-[a-z0-9]+)?)\b/g)].map((m) => m[1].toLowerCase()));
}

/** The W8/W8b frame the v3-c Decisions answer chooses, or null when there is no answer. */
function chosenSettings(answer: string | undefined): "w8" | "w8b" | null {
  if (!answer) return null;
  if (/\bW8b\b/.test(answer)) return "w8b";
  if (/\bW8\b/.test(answer)) return "w8";
  return null;
}

export function resolveScope(inp: ScopeInput): Scope {
  const errors: string[] = [];
  const chosen = chosenSettings(inp.decisions.get("v3-c"));
  const reflow = reflowOnly(inp.decisions.get("v3-F0b"));
  const built = (id: string) => id === inp.session || inp.merged.has(id);
  if (inp.required && !inp.figmaAll && !inp.session) errors.push("figma-diff: B2P_SESSION missing");
  if (inp.figmaAll) {
    const unmerged = inp.rows.flatMap((r) => builderIds(r.builds_it)).find((id) => !inp.merged.has(id));
    if (unmerged) errors.push(`figma-diff: FIGMA_ALL with unmerged builder ${unmerged}`);
  }
  const entries = inp.rows.map((r): ScopeEntry => {
    const builders = builderIds(r.builds_it);
    const base = { slug: r.slug, frame: r.frame, builders, masks: [] as string[] };
    if (reflow.has(r.slug)) return { ...base, state: "reflow-only", note: "reflow-only (v3-F0b)" };
    if ((r.slug === "w8" || r.slug === "w8b") && chosen !== r.slug) return { ...base, state: "unchosen", note: chosen ? `not chosen (v3-c: ${chosen.toUpperCase()})` : "not chosen (no v3-c row)" };
    const first = builders[0];
    if (!inp.figmaAll && (!first || !built(first))) return { ...base, state: "not-built", note: `not built yet (builder ${first ?? "none"})` };
    const masks = builders.slice(1).filter((id) => !built(id)).map((id) => `${id}-pending`);
    return { ...base, state: "check", note: "checked", masks };
  });
  for (const e of entries) if (e.state === "check" && !inp.hasPng(e.slug)) errors.push(`figma-diff: built frame ${e.slug} has no PNG`);
  return { id: inp.figmaAll ? (inp.session ?? "FIGMA_ALL") : inp.session, entries, errors };
}

/** States the harness reaches through ?figma-state alone, on another frame's route (decision D7). */
export const FIGMA_ONLY_STATES = new Set(["scoped-bill"]);

type RouteLike = { frame: string; route: string; route_proposed?: string; state_id?: string; screenshot: { mode: string; width: number; height: number; key?: string }; actions: unknown[]; figma_state: { value: string } | null; ready_key: string };

/**
 * The route spec for a FRAME-MAP row: its own routes.json entry when there is one; for a figma-only state (scoped-bill) with no entry
 * yet, the entry of the frame that first renders the same proposed route, re-pointed at this frame (its own keys/, strings/ and ready
 * key, no actions) with ?figma-state=<state>. Null when nothing matches.
 */
export function resolveRoute<R extends RouteLike>(row: FrameRow, routes: Map<string, R>): R | null {
  const own = routes.get(row.slug);
  if (own) return own;
  if (!FIGMA_ONLY_STATES.has(row.state_id) || !row.route_proposed) return null;
  const base = [...routes.values()].find((r) => r.route_proposed === row.route_proposed && (r.state_id ?? "default") === "default" && r.actions.length === 0);
  if (!base) return null;
  return { ...base, frame: row.slug, state_id: row.state_id, figma_state: { value: row.state_id }, actions: [], ready_key: row.slug, screenshot: { ...base.screenshot, key: base.screenshot.key ? row.slug : undefined } };
}

/** The identity of a rendered frame: route plus state, so two frames on one route (M2 and M17) never share it. */
export function frameStateKey(r: RouteLike): string {
  return `${r.route}#${r.figma_state?.value ?? r.state_id ?? "default"}`;
}
