// The checks of the feature registry (app/src/content/features.ts): each one proves a feature exists in this checkout (a named file,
// optionally holding a text; a Makefile target, optionally using a variable; a b2p CLI subcommand; a registered app route). Session F2
// made it (WP2). vite.config.ts runs them at build time so every claim of an unbuilt feature is compiled out of the production bundle.
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

const read = (p) => (existsSync(p) ? readFileSync(p, "utf8") : "");
const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** The recipe lines of one Makefile target ("" when the target is absent). Targets may share a line ("fetch fetch-sample:"). */
export function makeRecipe(makefile, target) {
  const lines = makefile.split("\n");
  const head = new RegExp(`^(?:[\\w.-]+\\s+)*${esc(target)}(?:\\s+[\\w.-]+)*\\s*:(?!=)`);
  const at = lines.findIndex((l) => head.test(l));
  if (at < 0) return null;
  const body = [];
  for (const l of lines.slice(at + 1)) {
    if (!l.startsWith("\t")) break;
    body.push(l);
  }
  return body.join("\n");
}

/** Python source with comments removed (a "#" outside a string literal to the end of its line). */
function stripPyComments(src) {
  return src.replace(/("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')|#[^\n]*/g, (m, str) => str ?? "");
}

/** Every b2p command path ("run", "run simulate") in engine/b2p/cli.py, resolved one argparse level at a time: a subparsers object
 *  made from a parser holds that parser's path, and each add_parser on it adds one word. The root subparsers come from the
 *  ArgumentParser (a variable that is no command parser). Comments are ignored. Review round 1 (B4) replaced the flat word list. */
export function cliPaths(repo) {
  const src = stripPyComments(read(join(repo, "engine", "b2p", "cli.py")));
  const subOf = new Map(); // subparsers variable -> the parser variable it was made from
  for (const m of src.matchAll(/(\w+)\s*=\s*(\w+)\.add_subparsers\(/g)) subOf.set(m[1], m[2]);
  const calls = [...src.matchAll(/(?:(\w+)\s*=\s*)?(\w+)\.add_parser\(\s*"([\w-]+)"/g)].map((m) => ({ v: m[1], sub: m[2], name: m[3] }));
  const pathOfSub = (sub, seen = new Set()) => {
    const parent = subOf.get(sub);
    if (parent === undefined || seen.has(sub)) return null;
    seen.add(sub);
    if (!calls.some((c) => c.v === parent)) return ""; // made from the ArgumentParser: the root level
    const call = calls.find((c) => c.v === parent);
    const base = pathOfSub(call.sub, seen);
    return base === null ? null : `${base}${base ? " " : ""}${call.name}`;
  };
  const out = new Set();
  for (const c of calls) {
    const base = pathOfSub(c.sub);
    if (base === null) continue;
    const path = `${base}${base ? " " : ""}${c.name}`;
    out.add(path);
  }
  return out;
}

/** The top-level b2p words (kept for callers that list them). */
export function cliWords(repo) {
  return new Set([...cliPaths(repo)].filter((p) => !p.includes(" ")));
}

/** Route paths registered as string literals in app/src/routes (the e2e parser reads them the same way). */
export function routePaths(repo) {
  const dir = join(repo, "app", "src", "routes");
  const files = [join(dir, "workbench.tsx"), ...(existsSync(join(dir, "public")) ? readdirSync(join(dir, "public")).map((f) => join(dir, "public", f)) : [])];
  return new Set(files.flatMap((f) => [...read(f).matchAll(/path:\s*"([^"]+)"/g)].map((m) => m[1])));
}

/** True when the check passes in the checkout at repo. */
export function evaluate(check, repo) {
  if ("file" in check) {
    const p = join(repo, check.file);
    if (!existsSync(p)) return false;
    // Comment lines ("#", "//") never satisfy a contains check (review round 1).
    return check.contains === undefined || read(p).split("\n").filter((l) => !/^\s*(#|\/\/)/.test(l)).join("\n").includes(check.contains);
  }
  if ("make" in check) {
    const recipe = makeRecipe(read(join(repo, "Makefile")), check.make);
    if (recipe === null) return false;
    // The variable must reach a command, not an echo or a printf of a message (review round 1).
    const lines = recipe.split("\n").filter((l) => !/^\t[@-]*\s*(echo|printf)\b/.test(l));
    return check.uses === undefined || lines.some((l) => l.includes(`$(${check.uses})`) || l.includes(`\${${check.uses}}`));
  }
  if ("cli" in check) return cliPaths(repo).has(check.cli);
  if ("route" in check) return routePaths(repo).has(check.route);
  return false;
}

/** {id: passes} for every registry entry. */
export function builtMap(features, repo) {
  return Object.fromEntries(Object.entries(features).map(([id, f]) => [id, evaluate(f.check, repo)]));
}
