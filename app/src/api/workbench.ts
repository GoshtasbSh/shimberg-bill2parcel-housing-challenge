// The one workbench API module: every call the /workbench pages make goes through here, over a Transport (the live API, or in the
// Vite mode figma the design-fixture transport that never touches the network). Session F5 made it (WP1).
// Session F5 (WP2) added the review writes (PATCH /draft/rules/{rule_id}, POST /rules/commit); WP3 added the W5 and W6 run calls
// (POST /runs, GET /runs/{id}, /counties and /funnel by ?scenario=, the slow /check, GET /layers/removed). W6 makes no diff call (D-3.1, V30 owns it).
// Session V28b (WP1, A1-2) added GET /llm/providers and the user's provider choice on POST /compile: the key rides only in that request's
// X-B2P-LLM-Key header (WbRequest.key), never in a URL or a body.
// Paths follow s08-api (app.py): project paths sit under /api/projects/{project_id}; only /api/jobs, /api/layers and /api/evidence are top-level.
import { API_BASE } from "./base";
import type { components } from "./types";

type S = components["schemas"];
export type Project = S["Project"];
export type ProjectSummary = S["ProjectSummary"];
export type DraftView = S["DraftView"];
export type BillLines = S["BillLines"];
export type BillLine = S["BillLine"];
export type MethodsView = S["MethodsView"];
export type Rule = S["Rule"];
export type RulesVersion = S["RulesVersion"];
export type RunSummary = S["RunSummary"];
export type Job = S["Job"];
export type JobStep = S["JobStep"];
export type CompileLog = S["CompileLog"];
export type BillInfo = S["BillInfo"];
export type LayerOut = S["LayerOut"];
export type ApiErrorBody = S["ApiError"];
export type RulePatch = S["RulePatch"];
export type CommitRequest = S["CommitRequest"];
export type RunRequest = S["RunRequest"];
export type RunDetail = S["RunDetail"];
export type StateResult = S["StateResult"];
export type CountyResult = S["CountyResult"];
export type FunnelStage = S["FunnelStage"];
export type InputCheck = S["InputCheck"];
export type RemovedLayer = S["RemovedLayer"];
export type LeverOut = S["LeverOut"];
export type Providers = S["Providers"];
export type ParcelHit = S["ParcelHit"];
export type ParcelPayload = S["ParcelPayload"];
export type ProviderChoice = S["ProviderChoice"];
export type ModelList = S["ModelList"];
// Draft rules question setup (team lead approval 2026-11-25): the cited list in topics, and a project's stars and own questions.
export type QuestionList = S["QuestionList"];
export type ProjectQuestions = S["ProjectQuestions"];
export type CustomQuestion = S["CustomQuestion"];
// Team lead 2026-11-25: the run's place map (city outlines and their change) for the results and parcel lookup.
export type PlaceMap = S["PlaceMap"];
export type AddressSuggestion = S["AddressSuggestion"];
export type RuleOptions = S["RuleOptions"];
export type ModelOut = S["ModelOut"];
/** Step 6: what a compile sends besides the first reader: the second reader and tie-breaker, or one reader only. */
export type Roles = { second?: ProviderChoice; tiebreak?: ProviderChoice; one_reader?: boolean; no_tiebreak?: boolean };

export type Method = "GET" | "POST" | "PATCH" | "PUT" | "DELETE";

/** One request: the concrete path (with ids), the OpenAPI path template it fills (the fixture key), and an optional JSON body. */
/** roleKeys (team lead 2026-11-29): the second reader's and tie-breaker's own keys, each only in its own header of that request. */
export type WbRequest = { method: Method; path: string; template: string; query?: Record<string, string>; body?: unknown; key?: string; roleKeys?: { second?: string; tiebreak?: string } };
export type WbResponse = { status: number; body: unknown };

/** How requests leave the module. now() is the clock the pages use for elapsed times (fixed in figma mode). */
export interface Transport {
  send(req: WbRequest): Promise<WbResponse>;
  now(): number;
  /** IANA zone for clock times shown on the page; undefined = the viewer's own zone (the figma fixture fixes it). */
  timeZone?: string;
}

/** An API refusal, kept exactly as the API sent it ({code, reason, items}); the pages show reason and items verbatim. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly reason: string;
  readonly items: string[];
  constructor(status: number, body: Partial<ApiErrorBody> | null) {
    const reason = typeof body?.reason === "string" ? body.reason : `HTTP ${status}`;
    super(reason);
    this.name = "ApiError";
    this.status = status;
    this.code = typeof body?.code === "string" ? body.code : `http_${status}`;
    this.reason = reason;
    this.items = Array.isArray(body?.items) ? body.items.filter((i): i is string => typeof i === "string") : [];
  }
}

/** The CrossSiteGuard header (app.py): sent on every request that is not a GET. */
export const CLIENT_HEADER = { "x-b2p-client": "app" } as const;
/** A1-2 (V05c): the header that carries the user's own model key on POST /compile only. */
export const KEY_HEADER = "X-B2P-LLM-Key";

/** The live transport: same-origin fetch through API_BASE ("/api", proxied to the API by vite dev and preview). */
export function liveTransport(fetcher: typeof fetch = (...a) => fetch(...a)): Transport {
  return {
    now: () => Date.now(),
    async send(req) {
      const qs = req.query ? `?${new URLSearchParams(req.query).toString()}` : "";
      const headers: Record<string, string> = { accept: "application/json" };
      if (req.method !== "GET") Object.assign(headers, CLIENT_HEADER);
      // A file upload (FormData) sets its own multipart boundary; every other body is JSON.
      const form = typeof FormData !== "undefined" && req.body instanceof FormData;
      if (req.body !== undefined && !form) headers["content-type"] = "application/json";
      if (req.key !== undefined) headers[KEY_HEADER] = req.key;
      if (req.roleKeys?.second !== undefined) headers[`${KEY_HEADER}-Second`] = req.roleKeys.second;
      if (req.roleKeys?.tiebreak !== undefined) headers[`${KEY_HEADER}-Tiebreak`] = req.roleKeys.tiebreak;
      const res = await fetcher(`${API_BASE}${req.path.replace(/^\/api/, "")}${qs}`, {
        method: req.method,
        headers,
        body: req.body === undefined ? undefined : form ? (req.body as FormData) : JSON.stringify(req.body),
        credentials: "same-origin",
      });
      const text = await res.text();
      let body: unknown = null;
      if (text) {
        try {
          body = JSON.parse(text);
        } catch {
          body = { code: `http_${res.status}`, reason: text.slice(0, 500) };
        }
      }
      return { status: res.status, body };
    },
  };
}

const enc = encodeURIComponent;

/** The typed calls over one transport. A status of 400 or more throws ApiError with the API's own body. */
export function workbenchApi(t: Transport) {
  async function call<T>(method: Method, template: string, ids: Record<string, string> = {}, extra: { body?: unknown; query?: Record<string, string>; key?: string; roleKeys?: WbRequest["roleKeys"] } = {}): Promise<T> {
    const path = template.replace(/\{(\w+)\}/g, (_, k: string) => enc(ids[k] ?? ""));
    const res = await t.send({ method, path, template, ...extra });
    if (res.status >= 400) throw new ApiError(res.status, res.body as Partial<ApiErrorBody> | null);
    return res.body as T;
  }
  const P = "/api/projects/{project_id}";
  return {
    now: () => t.now(),
    timeZone: t.timeZone,
    // V23: the API's password login (ARCH-24 (b)); the password goes in this one request body and is kept nowhere.
    login: (user: string, password: string) => call<null>("POST", "/api/login", {}, { body: { user, password } }),
    logout: () => call<null>("POST", "/api/logout"),
    listProjects: () => call<ProjectSummary[]>("GET", "/api/projects"),
    createProject: (title: string) => call<Project>("POST", "/api/projects", {}, { body: { title } }),
    getProject: (id: string) => call<Project>("GET", P, { project_id: id }),
    getDraft: (id: string) => call<DraftView>("GET", `${P}/draft`, { project_id: id }),
    // Lead walk 2026-11-23: the whole bill as numbered lines for the review page's reader.
    billLines: (id: string) => call<BillLines>("GET", `${P}/bill/lines`, { project_id: id }),
    // Team lead live check 2026-11-23: the model equations and every registered method with its sources.
    methods: () => call<MethodsView>("GET", "/api/methods"),
    listRules: (id: string) => call<RulesVersion[]>("GET", `${P}/rules`, { project_id: id }),
    listRuns: (id: string) => call<RunSummary[]>("GET", `${P}/runs`, { project_id: id }),
    listJobs: (id: string) => call<Job[]>("GET", "/api/jobs", {}, { query: { project_id: id } }),
    getJob: (jobId: string) => call<Job>("GET", "/api/jobs/{job_id}", { job_id: jobId }),
    cancelJob: (jobId: string) => call<Job>("POST", "/api/jobs/{job_id}/cancel", { job_id: jobId }),
    listLayers: () => call<LayerOut[]>("GET", "/api/layers"),
    compileLog: (id: string) => call<CompileLog>("GET", `${P}/compile/log`, { project_id: id }),
    // Draft rules question setup (team lead approval 2026-11-25): a star only orders the review; own questions are asked by the next draft.
    questionList: () => call<QuestionList>("GET", "/api/questions"),
    projectQuestions: (id: string) => call<ProjectQuestions>("GET", `${P}/questions`, { project_id: id }),
    saveQuestions: (id: string, body: ProjectQuestions) => call<ProjectQuestions>("PUT", `${P}/questions`, { project_id: id }, { body }),
    billText: (id: string, text: string) => call<BillInfo>("POST", `${P}/bill/text`, { project_id: id }, { body: { text } }),
    billUrl: (id: string, url: string) => call<BillInfo>("POST", `${P}/bill/url`, { project_id: id }, { body: { url } }),
    // Step 2 E (team lead 2026-11-28): any PDF, text or HTML file from the computer; the API checks it is a bill.
    billFile: (id: string, file: File) => {
      const form = new FormData();
      form.append("file", file, file.name);
      return call<BillInfo>("POST", `${P}/bill`, { project_id: id }, { body: form });
    },
    // V28b (A1-2): with the user's choice the body names the provider and the key goes in the header of this one request.
    // Step 6: the AI roles ride in the same body; with none set the server uses its default roles.
    compile: (id: string, auth: { provider?: ProviderChoice; key?: string; roles?: Roles; roleKeys?: WbRequest["roleKeys"] } = {}) => {
      const body = { ...(auth.provider ? { provider: auth.provider } : {}), ...(auth.roles ?? {}) };
      return call<Job>("POST", `${P}/compile`, { project_id: id }, { ...(Object.keys(body).length ? { body } : {}), ...(auth.key !== undefined ? { key: auth.key } : {}), ...(auth.roleKeys ? { roleKeys: auth.roleKeys } : {}) });
    },
    // Step 6: a host's live model list for the AI roles; the user's key only in this request's header.
    listModels: (host: string, key?: string) => call<ModelList>("GET", "/api/llm/models", {}, { query: { host }, ...(key !== undefined ? { key } : {}) }),
    // Team lead 2026-11-29: a local model server's list by its loopback base url (local mode only).
    listLocalModels: (base_url: string, key?: string) => call<ModelList>("GET", "/api/llm/models", {}, { query: { base_url }, ...(key !== undefined ? { key } : {}) }),
    listProviders: () => call<Providers>("GET", "/api/llm/providers"),
    // Step 7: every valid field, op, zoning class and distance column for the edit panel.
    ruleOptions: () => call<RuleOptions>("GET", "/api/rules/options"),
    // V28b (WP3, A1-7): parcel search by id or site address, and one parcel's card (summary off; Q2 adds the chosen provider).
    findParcels: (id: string, runId: string, q: string) => call<ParcelHit[]>("GET", `${P}/runs/{run_id}/parcels`, { project_id: id, run_id: runId }, { query: { q } }),
    // V28b (Q2): with summary, the held provider choice rides in the query (base_url, model) and its key only in the header.
    inspectParcel: (id: string, runId: string, coNo: number, parcelId: string, scenario: string, summary?: { provider?: ProviderChoice; key?: string }) =>
      call<ParcelPayload>("GET", `${P}/runs/{run_id}/parcels/{co_no}/{parcel_id}`, { project_id: id, run_id: runId, co_no: String(coNo), parcel_id: parcelId }, {
        query: { scenario, summary: summary ? "true" : "false", ...(summary?.provider ? { base_url: summary.provider.base_url, model: summary.provider.model } : {}) },
        ...(summary?.key !== undefined ? { key: summary.key } : {}),
      }),
    // Session F5 (WP2): the review writes. base_hash always comes from the last GET /draft or the DraftView a PATCH returned.
    patchRule: (id: string, ruleId: string, body: RulePatch) => call<DraftView>("PATCH", `${P}/draft/rules/{rule_id}`, { project_id: id, rule_id: ruleId }, { body }),
    commitRules: (id: string, body: CommitRequest) => call<RulesVersion>("POST", `${P}/rules/commit`, { project_id: id }, { body }),
    // Session F5 (WP3): W5 check and run, W6 static results. Scenario names come from GET /runs/{id}.manifest.scenarios.
    listRemovedLayers: () => call<RemovedLayer[]>("GET", "/api/layers/removed"),
    // The body is partial: every RunRequest field has a server default (settings, assumptions), and W5 sends {} (no dry-run, no new route).
    startRun: (id: string, body: Partial<RunRequest>) => call<Job>("POST", `${P}/runs`, { project_id: id }, { body }),
    getRun: (id: string, runId: string) => call<RunDetail>("GET", `${P}/runs/{run_id}`, { project_id: id, run_id: runId }),
    runCheck: (id: string, runId: string) => call<InputCheck>("GET", `${P}/runs/{run_id}/check`, { project_id: id, run_id: runId }),
    runCounties: (id: string, runId: string, scenario: string) => call<CountyResult[]>("GET", `${P}/runs/{run_id}/counties`, { project_id: id, run_id: runId }, { query: { scenario } }),
    runFunnel: (id: string, runId: string, scenario: string) => call<FunnelStage[]>("GET", `${P}/runs/{run_id}/funnel`, { project_id: id, run_id: runId }, { query: { scenario } }),
    // Session V27 (F6 WP1): the W6 sliders over V25's routes. evaluate answers the point at once (200), or the job the server made of a
    // point too slow for the live lane (202, D-4.6); readPoint reads a saved point back, null while it is not made yet (404 no_point).
    // Team lead 2026-11-25: type-ahead over the run's parcel addresses and any US address (geocoder), and the parcel at a point.
    suggestParcels: (id: string, runId: string, q: string) => call<AddressSuggestion[]>("GET", `${P}/runs/{run_id}/parcels/suggest`, { project_id: id, run_id: runId }, { query: { q } }),
    parcelAt: (id: string, runId: string, lat: number, lon: number) => call<ParcelHit>("GET", `${P}/runs/{run_id}/parcels/at`, { project_id: id, run_id: runId }, { query: { lat: String(lat), lon: String(lon) } }),
    placeMap: (id: string, runId: string, scenario: string) => call<PlaceMap>("GET", `${P}/runs/{run_id}/places/map`, { project_id: id, run_id: runId }, { query: { scenario } }),
    listLevers: (id: string, runId: string) => call<LeverOut[]>("GET", `${P}/runs/{run_id}/levers`, { project_id: id, run_id: runId }),
    evaluate: async (id: string, runId: string, lever: string, level: number): Promise<{ kind: "point"; point: unknown } | { kind: "job"; job_id: string }> => {
      const template = `${P}/runs/{run_id}/evaluate`;
      const res = await t.send({ method: "POST", path: template.replace("{project_id}", enc(id)).replace("{run_id}", enc(runId)), template, body: { lever, level } });
      if (res.status >= 400) throw new ApiError(res.status, res.body as Partial<ApiErrorBody> | null);
      return res.status === 202 ? { kind: "job", job_id: String((res.body as Job).id) } : { kind: "point", point: res.body };
    },
    readPoint: async (id: string, runId: string, lever: string, level: number): Promise<unknown> => {
      try {
        return await call<unknown>("GET", `${P}/runs/{run_id}/points/{lever}/{level}`, { project_id: id, run_id: runId, lever, level: String(level) });
      } catch (e) {
        if (e instanceof ApiError && e.status === 404 && e.code === "no_point") return null; // an unknown run stays an error
        throw e;
      }
    },
  };
}

export type WorkbenchApi = ReturnType<typeof workbenchApi>;
