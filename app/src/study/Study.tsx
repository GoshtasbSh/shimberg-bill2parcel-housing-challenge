import { useEffect, useId, useRef, useState } from "react";
import { useLocation } from "react-router";
import { Button } from "../kit/Controls";
import { isStatus, isTask, optionsFor, routeOf, STORAGE_KEY, TASKS, type Choice, type EventData, type StudyLog, type Task } from "./model";
import "./study-styles.css";

const TASK_IDS = Object.keys(TASKS) as Task[];
const MAX_TRACE_EVENTS = 2000;
const ANSWERS = "[data-study-answer]";

function loadLog(): StudyLog {
  try {
    const parsed = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? "null");
    if (parsed?.version === 1 && Array.isArray(parsed.events)) return parsed;
  } catch {
    // The control can export its in-memory log if storage becomes unavailable.
  }
  return { version: 1, events: [] };
}

function activeTask(log: StudyLog): Task | null {
  let task: Task | null = null;
  for (const event of log.events) {
    if (event.type === "start") task = event.task;
    if (event.type === "response") task = null;
  }
  return task;
}

function targetOf(element: Element) {
  if (element.closest("summary")) return "summary";
  if (element.closest("a[href]")) return "link";
  if (element.closest('button,[role="button"]')) return "button";
  if (element.closest("h1,h2,h3,h4,h5,h6")) return "heading";
  if (element.closest("input,select,textarea")) return "form-control";
  return "content";
}

function downloadLog(log: StudyLog): void {
  const url = URL.createObjectURL(new Blob([JSON.stringify(log, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "bill2parcel-study.json";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function Study(): React.JSX.Element {
  const { pathname, search, key } = useLocation();
  const [initial] = useState(loadLog);
  const log = useRef(initial);
  const traceCount = useRef(initial.events.filter((event) => !("task" in event)).length);
  const [active, setActive] = useState(() => activeTask(initial));
  const [completed, setCompleted] = useState(() => initial.events.flatMap((event) => event.type === "response" ? [event.task] : []));
  const [prompt, setPrompt] = useState(false);
  const [choice, setChoice] = useState<Choice | "">("");
  const [storageFailed, setStorageFailed] = useState(false);
  const id = useId();

  function record(event: EventData): void {
    if (!("task" in event) && traceCount.current++ >= MAX_TRACE_EVENTS) return;
    log.current.events.push({ ...event, at: Date.now() });
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(log.current));
    } catch {
      setStorageFailed(true);
    }
  }

  useEffect(() => {
    record({ type: "route", route: routeOf(pathname, search) });
  }, [key, pathname, search]);

  useEffect(() => {
    const trace = (event: Event): void => {
      const element = event.target;
      if (!(element instanceof Element) || element.closest(".study-controls")) return;
      if (event.type === "toggle") {
        if (element instanceof HTMLDetailsElement && element.open) record({ type: "disclosure" });
      } else {
        record({ type: event.type === "click" ? "click" : "focus", target: targetOf(element) });
      }
    };
    document.addEventListener("click", trace, true);
    document.addEventListener("focusin", trace, true);
    document.addEventListener("toggle", trace, true);
    const expanded = new MutationObserver((changes) => {
      for (const { target, oldValue } of changes) {
        if (target instanceof Element && oldValue === "false" && target.getAttribute("aria-expanded") === "true") {
          record({ type: "disclosure" });
        }
      }
    });
    expanded.observe(document.getElementById("root")!, { subtree: true, attributes: true, attributeFilter: ["aria-expanded"], attributeOldValue: true });
    return () => {
      document.removeEventListener("click", trace, true);
      document.removeEventListener("focusin", trace, true);
      document.removeEventListener("toggle", trace, true);
      expanded.disconnect();
    };
  }, []);

  useEffect(() => {
    if (!active || log.current.events.some((event) => event.type === "answer" && event.task === active)) return;
    const root = document.getElementById("root")!;
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting || entry.intersectionRatio < 0.5 || !entry.target.checkVisibility({ visibilityProperty: true })) continue;
        const [task, status] = (entry.target.getAttribute("data-study-answer") ?? "").split(":");
        if (task === active && isTask(task) && isStatus(task, status)) {
          record({ type: "answer", task, status });
          observer.disconnect();
          changes.disconnect();
          return;
        }
      }
    }, { threshold: 0.5 });
    const selector = `${ANSWERS}[data-study-answer^="${active}:"]`;
    const seen = new Set<Element>();
    const observe = () => {
      for (const marker of root.querySelectorAll(selector)) {
        if (seen.has(marker)) continue;
        seen.add(marker);
        observer.observe(marker);
      }
      for (const marker of seen) {
        if (marker.isConnected) continue;
        observer.unobserve(marker);
        seen.delete(marker);
      }
    };
    const changes = new MutationObserver(observe);
    changes.observe(root, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-study-answer"] });
    observe();
    return () => {
      changes.disconnect();
      observer.disconnect();
    };
  }, [active]);

  const next = TASK_IDS.find((task) => !completed.includes(task));
  const task = active ?? next;
  return (
    <section className="study-controls card" aria-label="Click study">
      {task && <p id={`${id}-task`}><strong>{task}</strong> {TASKS[task]}</p>}
      {!active && task && (
        <Button type="button" size="m" kind="primary" aria-describedby={`${id}-task`} onClick={() => {
          record({ type: "start", task });
          setActive(task);
        }}>Start task</Button>
      )}
      {active && !prompt && (
        <Button type="button" size="m" kind="primary" onClick={() => setPrompt(true)}>State answer status</Button>
      )}
      {active && prompt && (
        <form onSubmit={(event) => {
          event.preventDefault();
          if (!choice) return;
          record({ type: "response", task: active, choice });
          setCompleted((tasks) => [...tasks, active]);
          setActive(null);
          setPrompt(false);
          setChoice("");
        }}>
          <label htmlFor={`${id}-choice`}>Answer status</label>
          <select id={`${id}-choice`} required autoFocus value={choice} onChange={(event) => {
            const value = event.target.value;
            if (value === "" || value === "unknown" || isStatus(active, value)) setChoice(value);
          }}>
            <option value="">Choose a status</option>
            {optionsFor(active).map(({ id, label }) => <option key={id} value={id}>{label}</option>)}
            <option value="unknown">Don’t know</option>
          </select>
          <label htmlFor={`${id}-notes`}>Optional notes</label>
          <textarea id={`${id}-notes`} aria-describedby={`${id}-privacy`} rows={2} />
          <p id={`${id}-privacy`}>Do not type your name or contact details.</p>
          <p>Notes are cleared when you record the answer.</p>
          <Button type="submit" size="m" kind="primary">Record answer</Button>
        </form>
      )}
      {storageFailed && <p role="status">Tab storage is unavailable. Export the log before leaving this page.</p>}
      <Button type="button" size="m" kind="secondary" onClick={() => downloadLog(log.current)}>Export log</Button>
    </section>
  );
}
