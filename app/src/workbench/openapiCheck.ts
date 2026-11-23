// Test helper: checks workbench API bodies against app/src/api/openapi.json with every object schema closed (additionalProperties
// false unless the schema declares its own), so neither a fixture response nor a sent request can carry a field the API does not
// have. Session F5 made it (WP1 inside fixtures-schema.test.ts; WP2 moved it here and added request bodies). Only tests import it.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import Ajv2020 from "ajv/dist/2020";
import type { WbRequest } from "../api/workbench";

type Op = { requestBody?: { required?: boolean; content: Record<string, { schema?: unknown }> }; responses: Record<string, { content?: Record<string, { schema?: unknown }> }> };
const openapi = JSON.parse(readFileSync(join(__dirname, "..", "api", "openapi.json"), "utf8")) as {
  paths: Record<string, Record<string, Op>>;
  components: { schemas: Record<string, unknown> };
};

/** Deep copy with every object schema closed unless it declares additionalProperties itself. */
export function closeObjects(node: unknown): unknown {
  if (Array.isArray(node)) return node.map(closeObjects);
  if (!node || typeof node !== "object") return node;
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(node)) out[k] = k === "properties" ? Object.fromEntries(Object.entries(v as object).map(([p, s]) => [p, closeObjects(s)])) : closeObjects(v);
  const isObject = out.type === "object" || "properties" in out;
  if (isObject && !("additionalProperties" in out)) out.additionalProperties = false;
  return out;
}

const ajv = new Ajv2020({ strict: false, allErrors: true });
ajv.addFormat("date-time", /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$/);
ajv.addFormat("date", /^\d{4}-\d{2}-\d{2}$/);
ajv.addSchema({ $id: "openapi", components: closeObjects(openapi.components) });

const local = (schema: unknown): object => JSON.parse(JSON.stringify(closeObjects(schema)).replaceAll('"#/components/', '"openapi#/components/')) as object;
const lines = (prefix: string, v: ReturnType<typeof ajv.compile>): string[] =>
  (v.errors ?? []).map((e) => `${prefix}: ${e.instancePath || "/"} ${e.message}${e.params && "additionalProperty" in e.params ? ` (${String(e.params.additionalProperty)})` : ""}`);

/** The response schema for "METHOD /path-template status" (refs resolved inside the openapi schema), or null. */
export function responseSchema(key: string): object | null {
  const m = /^(GET|POST|PATCH|PUT|DELETE) (\S+) (\d{3})$/.exec(key);
  if (!m) return null;
  // F6: an exact-path key ("GET /api/jobs/j1 200") is checked against the template it fills ("/api/jobs/{job_id}").
  const path = openapi.paths[m[2]] ? m[2] : Object.keys(openapi.paths).find((t) => new RegExp(`^${t.replace(/[.*+?^$()|[\]\\]/g, "\\$&").replace(/\\\{[^/]+\\\}|\{[^/]+\}/g, "[^/]+")}$`).test(m[2]));
  const schema = path ? openapi.paths[path]?.[m[1].toLowerCase()]?.responses[m[3]]?.content?.["application/json"]?.schema : undefined;
  return schema ? local(schema) : null;
}

/** Every validation problem of one fixture's responses map, as readable lines (empty when valid). */
export function fixtureErrors(responses: Record<string, unknown>): string[] {
  const out: string[] = [];
  for (const [key, body] of Object.entries(responses)) {
    const schema = responseSchema(key);
    if (!schema) {
      out.push(`${key}: no response schema in openapi.json (TEAM NOTE)`);
      continue;
    }
    const validate = ajv.compile(schema);
    if (!validate(body)) out.push(...lines(key, validate));
  }
  return out;
}

/** Problems of one sent request against its endpoint's request schema; a body the API does not take, or a missing one, is a problem. */
export function requestErrors(req: WbRequest): string[] {
  const id = `${req.method} ${req.template}`;
  const op = openapi.paths[req.template]?.[req.method.toLowerCase()];
  if (!op) return [`${id}: no such operation`];
  const raw = op.requestBody?.content["application/json"]?.schema;
  if (!raw) return req.body === undefined ? [] : [`${id}: sends a body but the API takes none`];
  if (req.body === undefined) return op.requestBody?.required ? [`${id}: the API needs a body`] : [];
  const v = ajv.compile(local(raw));
  return v(req.body) ? [] : lines(id, v);
}
