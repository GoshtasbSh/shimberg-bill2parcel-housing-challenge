// The one polite live region of the live results (ARCH-21, AA-5 FIX; 06-DESIGN D-3.2): a settled recompute is read once, 500 ms after the last change,
// and job states (queued, running, done, failed, cancelled) are read at once and cancel a pending result. Session V30 (B1) made it; F6 wires it to the sliders.
import { useCallback, useEffect, useRef, useState } from "react";

/** ARCH-21: the result is announced 500 ms after the last live recompute, so dragging a slider reads one settled value, not every step. */
export const LIVE_DEBOUNCE_MS = 500;

/** Visually hidden but read by screen readers (no page CSS needed, so any route can host the region). */
const HIDDEN: React.CSSProperties = { position: "absolute", width: 1, height: 1, margin: -1, padding: 0, overflow: "hidden", clip: "rect(0 0 0 0)", whiteSpace: "nowrap", border: 0 };

export type JobState = "queued" | "running" | "done" | "failed" | "cancelled";

/** Plain words for each job state (the job fallback lane, D-4.6); progress is a whole percent when the job reports one. */
export function jobText(state: JobState, progress?: number): string {
  switch (state) {
    case "queued":
      return "Re-run queued as a job.";
    case "running":
      return progress === undefined || !Number.isFinite(progress) ? "Re-run job running." : `Re-run job running, ${Math.round(progress)}% done.`;
    case "done":
      return "Re-run job done; new values shown.";
    case "failed":
      return "Re-run job failed; values shown are from the previous settings.";
    case "cancelled":
      return "Re-run job cancelled; values shown are from the previous settings.";
  }
}

export interface LiveRegion {
  /** The region element; render it once per page. */
  region: React.JSX.Element;
  /** A live recompute settled on this text; read after LIVE_DEBOUNCE_MS unless a newer result or a job state comes first. */
  result: (text: string) => void;
  /** A job state change; read at once. */
  job: (state: JobState, progress?: number) => void;
}

export function useLiveRegion(): LiveRegion {
  const [msg, setMsg] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const n = useRef(0);
  const say = useCallback((t: string) => {
    n.current += 1;
    // The same words twice still change the node (a trailing no-break space toggles), so a second settled result is read again.
    setMsg(n.current % 2 ? t : `${t}\u00a0`);
  }, []);
  const clear = useCallback(() => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = null;
  }, []);
  const result = useCallback(
    (t: string) => {
      clear();
      timer.current = setTimeout(() => {
        timer.current = null;
        say(t);
      }, LIVE_DEBOUNCE_MS);
    },
    [clear, say],
  );
  const job = useCallback(
    (state: JobState, progress?: number) => {
      clear();
      say(jobText(state, progress));
    },
    [clear, say],
  );
  useEffect(() => clear, [clear]);
  const region = (
    <p role="status" aria-live="polite" aria-atomic="true" style={HIDDEN} data-live-region="results">
      {msg}
    </p>
  );
  return { region, result, job };
}
