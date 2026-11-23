import { VOCAB } from "../api/vocab.ts";

export const STORAGE_KEY = "b2p.study.v1";

export const TASKS = {
  T1: "What does this bill do to homebuilding in Florida over five years, and how much should we trust it?",
  T2: "Why are most counties grey?",
  T3: "Find the exact words in the bill behind this number.",
  T4: "What changes in your House district, and how many districts passed?",
  T5: "Review these three drafted rules. One quote does not support its rule. Then try to run.",
  // V31 (AMENDMENT-A2.md A2-11 Y11): the W7 parcel lookup task, simulated only (scripted personas), n stated, no time claim.
  T6: "For Gainesville, find one lot Live Local changes, name the clause and its status (PROXY or cited).",
} as const;

export type Task = keyof typeof TASKS;
export type Status = keyof typeof VOCAB.source_status;
export type AnswerStatus = Status | keyof typeof VOCAB.stamp;
export type Choice = AnswerStatus | "unknown";

export function isTask(value: string): value is Task {
  return Object.hasOwn(TASKS, value);
}

export function optionsFor(task: Task): readonly { id: AnswerStatus; label: string }[] {
  return Object.entries(task === "T2" ? VOCAB.stamp : VOCAB.source_status)
    .map(([id, { label }]) => ({ id: id as AnswerStatus, label }));
}

export function isStatus(task: Task, value: string): value is AnswerStatus {
  return Object.hasOwn(task === "T2" ? VOCAB.stamp : VOCAB.source_status, value);
}

type Route = "questions" | "state" | "county" | "why" | "reproduce" | "review" | "workbench" | "other";
type Target = "link" | "button" | "summary" | "heading" | "form-control" | "content";

export type EventData =
  | { type: "route"; route: Route }
  | { type: "focus" | "click"; target: Target }
  | { type: "disclosure" }
  | { type: "start"; task: Task }
  | { type: "answer"; task: Task; status: AnswerStatus }
  | { type: "response"; task: Task; choice: Choice };

export type StudyEvent = EventData & { at: number };
export type StudyLog = { version: 1; events: StudyEvent[] };

export function routeOf(path: string, search: string): Route {
  if (path === "/") return "questions";
  if (/^\/fl\/[^/]+\/[^/]+\/?$/.test(path)) {
    return new URLSearchParams(search).get("geo")?.startsWith("county:") ? "county" : "state";
  }
  if (/^\/fl\/[^/]+\/[^/]+\/why\/?$/.test(path)) return "why";
  if (/^\/fl\/[^/]+\/[^/]+\/reproduce\/?$/.test(path)) return "reproduce";
  if (/^\/workbench\/projects\/[^/]+\/review\/?$/.test(path)) return "review";
  return path.startsWith("/workbench") ? "workbench" : "other";
}
