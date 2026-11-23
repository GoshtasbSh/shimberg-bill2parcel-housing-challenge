// Tests for the static adapter (app/src/data/staticSource.ts, D-4.12 judged site): it reads the files `make publish` writes (bills.json,
// publish.json, runs/<run_id>/run.json and its siblings), checks every run file against the sha256 publish.json lists before parsing,
// and answers the DataSource units through createSource. Session V27 made them before the code; test data only (the synthetic answers).
import { createHash } from "node:crypto";
import { describe, expect, it, vi } from "vitest";
import answers from "../gate/fixtures/answers.valid.synthetic.json";
import { showDataKind, staticLoader, staticSource, type Fetcher } from "./staticSource";

const H = answers.run_hash;
const band = (median: number, p10: number, p90: number) => ({ median, p10, p90 });
const PLACES = {
  run_hash: H,
  unit: "places",
  counties: [
    {
      county_fips: "12001",
      scenario: "bill1",
      places: [{ place: "1200001", name: "Alpha (synthetic)", ...band(40, 10, 90) }],
      unincorporated: band(12, 3, 30),
      new_plat: band(2, 2, 2),
      county: band(55, 16, 120),
      matches_county: true,
    },
  ],
};
const enc = (v: unknown): Uint8Array<ArrayBuffer> => new TextEncoder().encode(JSON.stringify(v));
const sha = (b: Uint8Array): string => createHash("sha256").update(b).digest("hex");

const RUN = {
  run_hash: H,
  methods_ref: answers.methods_ref,
  methods: { [answers.methods_ref]: answers.methods },
  figures: answers.figures,
  variants_run: [],
  method_deltas: [],
  fit_notes: [],
  schema_version: answers.schema_version,
  places: [
    { kind: "county", fips: "12001", name: "Example County A (synthetic)" },
    { kind: "county", fips: "12003", name: "Example County B (synthetic)" },
  ],
  run: { run_hash: H, run_id: "synthetic-run", lock_sha: null, seed: 7, engine_version: "0.0.0" },
};

// The engine's beta_sweep.json: a bare BetaSweepRow list (b2p.manifests), shipped byte-for-byte (V27, D-3.16 e).
const srow = (scenario: string, beta: number, median: number) => ({ scenario, level: "state", county_fips: null, beta, median, p10: median, p90: median,
  note: "n", label: "planted beta sweep: never real", no_estimate_reason: null });
const SWEEP = [srow("bill1", 0, 1), srow("bill1", 0.05, 3)];

// rules.json and ledger.json as engine/b2p/publish.py _rules_files writes them (V27 item c); planted rows.
const RULES = { run_hash: H, rules: [{ id: "r1", evidence_quote: "a planted quote", citation: { clause: "1(a)" }, status: "approved", rules_file: "f", scenario: "s" }] };
const LEDGER = { run_hash: H, entries: [{ clause_id: "c1", citation: "s. 1(a)", rule_ids: "r1", rules_proposed: "1", pending: "0", rejected_by_verifier: "0",
  approved: "1", edited: "0", rejected_by_reviewer: "0", status: "modelled by r1", rules_file: "f" }] };

/** A published site as path -> bytes, with publish.json listing the sha of each run file (override any file to tamper). */
function site(over: { files?: Record<string, Uint8Array<ArrayBuffer> | null>; listed?: Record<string, string> } = {}): Record<string, Uint8Array<ArrayBuffer> | null> {
  const files: Record<string, Uint8Array<ArrayBuffer>> = { "run.json": enc(RUN), "places_unit.json": enc(PLACES), "beta_sweep.json": enc(SWEEP), "rules.json": enc(RULES), "ledger.json": enc(LEDGER), "source.json": enc({ project_id: "p" }) };
  const listed = Object.fromEntries(Object.entries(files).map(([n, b]) => [n, sha(b)]));
  const out: Record<string, Uint8Array<ArrayBuffer> | null> = {
    "bills.json": enc({ bills: [{ project_id: "p", title: "A bill (synthetic)", label: "synthetic", run_id: H }] }),
    "publish.json": enc({ site_version: 1, k: 5, runs: [{ project_id: "p", run_id: H, files: { ...listed, ...over.listed } }] }),
  };
  for (const [n, b] of Object.entries(files)) out[`runs/${H}/${n}`] = b;
  for (const [n, b] of Object.entries(over.files ?? {})) out[n] = b;
  return out;
}

function fetcher(files: Record<string, Uint8Array<ArrayBuffer> | null>): Fetcher & ReturnType<typeof vi.fn> {
  return vi.fn(async (path: string) => files[path] ?? null);
}

describe("static adapter units", () => {
  it("shell: the run's state Figures and county places, never a fixture", async () => {
    const r = await staticSource(fetcher(site())).shell(H);
    expect(r.status).toBe("ok");
    if (r.status !== "ok") throw new Error("narrowing");
    expect(r.fixture).toBe(false);
    expect(r.figure.state.length).toBe(answers.figures.filter((f) => f.level === "state").length);
    expect(r.figure.places.map((p) => (p.kind === "county" ? p.fips : p.id))).toEqual(["12001", "12003"]);
  });

  it("county, run and methods come from the same run.json, fetched once", async () => {
    const f = fetcher(site());
    const src = staticSource(f);
    const county = await src.county(H, "12003");
    const run = await src.run(H);
    const methods = await src.methods(H);
    expect(county.status).toBe("ok");
    if (county.status !== "ok") throw new Error("narrowing");
    expect(county.figure.figures.every((x) => x.county_fips === "12003")).toBe(true);
    expect(run.status === "ok" && run.figure.run_id).toBe("synthetic-run");
    expect(methods.status === "ok" && methods.figure.methods).toEqual(answers.methods);
    expect(f.mock.calls.filter(([p]) => p === `runs/${H}/run.json`).length).toBe(1);
  });

  it("places: the listed place unit, parsed by parsePlaces", async () => {
    const r = await staticSource(fetcher(site())).places(H);
    expect(r.status).toBe("ok");
    if (r.status !== "ok") throw new Error("narrowing");
    expect(r.figure.counties[0]?.county_fips).toBe("12001");
  });

  it("sweep: the listed beta_sweep.json, sha checked, becomes the BetaSweep of the run (V27, D-3.16 e)", async () => {
    const f = fetcher(site());
    const r = await staticSource(f).sweep(H);
    expect(r.status).toBe("ok");
    if (r.status !== "ok") throw new Error("narrowing");
    expect(r.fixture).toBe(false);
    expect(r.figure.sweep.points.map((p) => [p.beta, p.medians.bill1])).toEqual([[0, 1], [0.05, 3]]);
    expect(r.figure.sweep.planted).toBe(true);
    expect(f).toHaveBeenCalledWith(`runs/${H}/beta_sweep.json`);
  });

  it("sweep: an unlisted or tampered beta_sweep.json is refused", async () => {
    const tampered = staticSource(fetcher(site({ files: { [`runs/${H}/beta_sweep.json`]: enc([srow("bill1", 0, 9)]) } })));
    expect((await tampered.sweep(H)).status).toBe("refused");
    const unlisted = site();
    const pub = JSON.parse(new TextDecoder().decode(unlisted["publish.json"] ?? new Uint8Array())) as { runs: Array<{ files: Record<string, string> }> };
    delete pub.runs[0].files["beta_sweep.json"];
    const f = fetcher({ ...unlisted, "publish.json": enc(pub) });
    expect((await staticSource(f).sweep(H)).status).toBe("refused");
    expect(f).not.toHaveBeenCalledWith(`runs/${H}/beta_sweep.json`);
  });

  it("rules and ledger: the listed rules.json and ledger.json, sha checked (V27 item c)", async () => {
    const f = fetcher(site());
    const src = staticSource(f);
    const rules = await src.rules(H);
    const ledger = await src.ledger(H);
    expect(rules.status === "ok" && rules.figure.rules).toEqual(RULES.rules);
    expect(ledger.status === "ok" && ledger.figure.entries).toEqual(LEDGER.entries);
    expect(f).toHaveBeenCalledWith(`runs/${H}/rules.json`);
    expect(f).toHaveBeenCalledWith(`runs/${H}/ledger.json`);
  });

  it("rules and ledger: a tampered file or one of another run is refused", async () => {
    const bad = staticSource(fetcher(site({ files: { [`runs/${H}/rules.json`]: enc({ ...RULES, rules: [] }) } })));
    expect((await bad.rules(H)).status).toBe("refused");
    const other = { ...LEDGER, run_hash: "b".repeat(64) };
    const otherSite = site({ files: { [`runs/${H}/ledger.json`]: enc(other) }, listed: { "ledger.json": sha(enc(other)) } });
    expect((await staticSource(fetcher(otherSite)).ledger(H)).status).toBe("refused");
  });

  it("an unlisted sweep or ledger is absent; a listed one that fails its sha or parse is refused, not absent (lead fix 2)", async () => {
    for (const unit of ["sweep", "ledger"] as const) {
      const name = unit === "sweep" ? "beta_sweep.json" : "ledger.json";
      const s0 = site();
      const pub = JSON.parse(new TextDecoder().decode(s0["publish.json"] ?? new Uint8Array())) as { runs: Array<{ files: Record<string, string> }> };
      delete pub.runs[0].files[name];
      const absent = await staticSource(fetcher({ ...s0, "publish.json": enc(pub) }))[unit](H);
      expect(absent.status === "refused" && absent.absent).toBe(true);
      const bad = await staticSource(fetcher(site({ files: { [`runs/${H}/${name}`]: new TextEncoder().encode("{not json") } })))[unit](H);
      expect(bad.status).toBe("refused");
      expect(bad.status === "refused" && bad.absent).toBeFalsy();
    }
  });

  it("a run file not listed in publish.json is never fetched and its unit is refused", async () => {
    const files = site();
    const index = JSON.parse(new TextDecoder().decode(files["publish.json"] as Uint8Array<ArrayBuffer>));
    delete index.runs[0].files["places_unit.json"];
    files["publish.json"] = enc(index);
    const f = fetcher(files);
    const r = await staticSource(f).places(H);
    expect(r.status).toBe("refused");
    expect(f.mock.calls.some(([p]) => p === `runs/${H}/places_unit.json`)).toBe(false);
  });

  it("grid is not published yet: refused, never a made-up unit", async () => {
    expect((await staticSource(fetcher(site())).grid(H, "12001", 0)).status).toBe("refused");
  });

  it.each(["rules", "ledger"] as const)("%s not listed in publish.json (a run without it): refused, the file never fetched", async (unit) => {
    const s0 = site();
    const pub = JSON.parse(new TextDecoder().decode(s0["publish.json"] ?? new Uint8Array())) as { runs: Array<{ files: Record<string, string> }> };
    delete pub.runs[0].files[`${unit}.json`];
    const f = fetcher({ ...s0, "publish.json": enc(pub) });
    expect((await staticSource(f)[unit](H)).status).toBe("refused");
    expect(f).not.toHaveBeenCalledWith(`runs/${H}/${unit}.json`);
  });
});

describe("static adapter checks", () => {
  it("run.json whose bytes do not match publish.json's sha is refused", async () => {
    const bad = enc({ ...RUN, fit_notes: ["changed"] });
    const r = await staticSource(fetcher(site({ files: { [`runs/${H}/run.json`]: bad } }))).shell(H);
    expect(r.status).toBe("refused");
  });

  it("a place unit whose bytes do not match its sha is refused", async () => {
    const bad = enc({ ...PLACES, counties: [] });
    const r = await staticSource(fetcher(site({ files: { [`runs/${H}/places_unit.json`]: bad } }))).places(H);
    expect(r.status).toBe("refused");
  });

  it("a listed sha that is not 64 lowercase hex refuses the file", async () => {
    const r = await staticSource(fetcher(site({ listed: { "run.json": "ABC" } }))).shell(H);
    expect(r.status).toBe("refused");
  });

  it("a run.json for another run_hash is refused (sha listed for it, run_hash differs)", async () => {
    const other = enc({ ...RUN, run_hash: "a".repeat(64) });
    const r = await staticSource(fetcher(site({ files: { [`runs/${H}/run.json`]: other }, listed: { "run.json": sha(other) } }))).shell(H);
    expect(r.status).toBe("refused");
  });

  it("a run not in publish.json is unknown, with the first published bill's run as latest", async () => {
    const f = fetcher(site());
    const r = await staticSource(f).shell("b".repeat(64));
    expect(r).toEqual({ status: "unknown_run", unknown_run: true, latest_run_of_bill: H });
    expect(f.mock.calls.some(([p]) => p.startsWith("runs/"))).toBe(false);
  });

  it("a malformed run_hash fetches nothing", async () => {
    const f = fetcher(site());
    const r = await staticSource(f).shell("../publish");
    expect(r.status).toBe("unknown_run");
    expect(f).not.toHaveBeenCalled();
  });

  it("no publish.json: every run is unknown and nothing under runs/ is fetched", async () => {
    const f = fetcher({});
    const r = await staticSource(f).shell(H);
    expect(r.status).toBe("unknown_run");
    expect(f.mock.calls.some(([p]) => p.startsWith("runs/"))).toBe(false);
  });

  it("an index run_id that is no run_hash is ignored (never used in a path)", async () => {
    const files = site();
    files["publish.json"] = enc({ site_version: 1, k: 5, runs: [{ project_id: "p", run_id: "../x", files: {} }] });
    const f = fetcher(files);
    expect((await staticSource(f).shell(H)).status).toBe("unknown_run");
    expect(f.mock.calls.some(([p]) => p.includes(".."))).toBe(false);
  });

  // Lead fix (1) after the 7c9c6ea merge: the static home links use the first published bill's alias (its project_id), not the fixture's.
  it("bill(): the first published bill's alias (project_id) once the index is read; a non-slug id or no bill gives null", async () => {
    const l = staticLoader(fetcher(site()));
    expect(l.bill()).toBeNull();
    await l.ready();
    expect(l.bill()).toBe("p");
    const bad = site({ files: { "bills.json": enc({ bills: [{ project_id: "../x", title: "t", label: "l", run_id: H }] }) } });
    const lb = staticLoader(fetcher(bad));
    expect(await lb.ready()).toBe(H);
    expect(lb.bill()).toBeNull();
    const none = staticLoader(fetcher({}));
    await none.ready();
    expect(none.bill()).toBeNull();
  });

  it("boot() hands the latest run and its bill alias to the setter, and (null, null) when the index fails", async () => {
    const { boot } = await import("./staticSource");
    const set = vi.fn();
    vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("offline (planted)"); }));
    await boot(set);
    vi.unstubAllGlobals();
    expect(set).toHaveBeenCalledWith(null, null);
  });

  it("latest(): the first published bill's run once the index is read, else null", async () => {
    const l = staticLoader(fetcher(site()));
    expect(l.latestKnown?.()).toBeNull();
    expect(await l.ready()).toBe(H);
    expect(l.latestKnown?.()).toBe(H);
    expect(await staticLoader(fetcher({})).ready()).toBeNull();
  });
});

describe("bill titles from bills.json (V23)", () => {
  const withBills = (bills: unknown[]) => ({ ...site(), "bills.json": enc({ bills }) });
  it("titles(): each listed bill's title by its project_id; a missing, non-text or overlong title is left out", async () => {
    const ok = staticLoader(fetcher(withBills([{ project_id: "p", title: "A bill (synthetic)", run_id: H }])));
    await ok.ready();
    expect([...ok.titles()]).toEqual([["p", "A bill (synthetic)"]]);
    for (const title of [undefined, 7, "", "x".repeat(201)]) {
      const bad = staticLoader(fetcher(withBills([{ project_id: "p", title, run_id: H }])));
      await bad.ready();
      expect(bad.titles().size, String(title)).toBe(0);
    }
  });
});

// Session V23 (deploy, lead decision on the synthetic marker): a run that publish.json does not state as real data is labelled on every
// page; a site of real runs only, or an empty site, carries no label.
describe("data kind label (V23)", () => {
  const H2 = "b".repeat(64);
  const recode = (f: Record<string, Uint8Array<ArrayBuffer> | null>, path: string, edit: (v: any) => void): void => {
    const v = JSON.parse(new TextDecoder().decode(f[path] as Uint8Array));
    edit(v);
    f[path] = enc(v);
  };
  const DROP = Symbol("drop");
  /** The site with publish.json's data_kind for the run and run.json's run.data_kind (undefined or DROP drops the key); run.json is re-listed. */
  const withKind = (kind: unknown, runKind: unknown = kind) => {
    const f = site();
    recode(f, `runs/${H}/run.json`, (r) => {
      if (runKind === undefined || runKind === DROP) delete r.run.data_kind;
      else r.run.data_kind = runKind;
    });
    recode(f, "publish.json", (idx) => {
      if (kind === undefined) delete idx.runs[0].data_kind;
      else idx.runs[0].data_kind = kind;
      idx.runs[0].files["run.json"] = sha(f[`runs/${H}/run.json`] as Uint8Array);
    });
    return f;
  };
  it("synthetic(): true unless every listed run states data_kind real", async () => {
    expect(await staticLoader(fetcher(withKind("synthetic"))).synthetic()).toBe(true);
    expect(await staticLoader(fetcher(withKind(undefined))).synthetic()).toBe(true);
    expect(await staticLoader(fetcher(withKind("REAL"))).synthetic()).toBe(true);
    expect(await staticLoader(fetcher(withKind("real"))).synthetic()).toBe(false);
    expect(await staticLoader(fetcher({})).synthetic()).toBe(false);
  });
  it("synthetic(): a site mixing one real and one synthetic run is labelled", async () => {
    const f = withKind("real");
    recode(f, "publish.json", (idx) => idx.runs.push({ ...idx.runs[0], project_id: "q", run_id: H2, data_kind: "synthetic" }));
    expect(await staticLoader(fetcher(f)).synthetic()).toBe(true);
  });
  it("synthetic(): reads publish.json only, so boot fetches nothing under runs/ (the unknown-run page fetches no run file)", async () => {
    for (const f of [withKind("real"), withKind("real", "synthetic"), withKind("synthetic", "real")]) {
      const get = fetcher(f);
      await staticLoader(get).synthetic();
      expect(get.mock.calls.map((c) => c[0] as string).filter((p) => p.startsWith("runs/"))).toEqual([]);
    }
    expect(await staticLoader(fetcher(withKind("synthetic", "real"))).synthetic()).toBe(true);
  });
  it("load(): the weaker claim wins: a page reading a run.json not stated real calls onSynthetic even when publish.json says real", async () => {
    for (const [runKind, unitName, calls] of [["real", "run", 0], ["synthetic", "shell", 1], [DROP, "county", 1], ["REAL", "methods", 1]] as const) {
      const seen = vi.fn();
      await staticLoader(fetcher(withKind("real", runKind)), seen).load(H, unitName === "county" ? { unit: "county", fips: "12001" } : { unit: unitName });
      expect(seen, String(runKind)).toHaveBeenCalledTimes(calls);
    }
  });
  it("showDataKind puts one visible label first in the body, outside the React root, only for a synthetic site", () => {
    document.body.innerHTML = '<div id="root"></div>';
    showDataKind(document, false);
    expect(document.querySelector("[data-b2p-data-kind]")).toBeNull();
    showDataKind(document, true);
    showDataKind(document, true);
    const all = document.querySelectorAll("[data-b2p-data-kind]");
    expect(all).toHaveLength(1);
    const label = all[0] as HTMLElement;
    expect(document.body.firstElementChild).toBe(label);
    expect(label.getAttribute("role")).toBe("note");
    expect(label.textContent).toMatch(/^Synthetic data, not real\./);
    expect(document.getElementById("root")?.contains(label)).toBe(false);
  });
});
