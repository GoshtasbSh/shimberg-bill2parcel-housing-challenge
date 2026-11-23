// The W6 live-slider controller (F6 WP1, 06-DESIGN D-3.2, D-4.5, D-4.6): one lever's exact points, never interpolated. A move asks the
// server for the point (V25 POST .../evaluate: the point, or a job when live work would be too slow, which this follows in the job lane
// and then reads with GET .../points); until it settles the previous values stay shown, busy, with their run_hash and no "exact
// pre-computed point" chip. The latest move wins, a point that fails its check is never shown, and each settled point is announced once.
// Session V27 made it; the API calls are injected, so it computes nothing and needs no engine code.

export type Answer<P> = { kind: "point"; point: P } | { kind: "job"; job_id: string };
export type JobEnd = "done" | "failed" | "cancelled";

export interface LiveDeps<P> {
  /** POST evaluate for one level: the point, or the job the server made of it. */
  evaluate(level: number): Promise<Answer<P>>;
  /** Follow a job to its end, reporting each state it passes through. */
  follow(job_id: string, onState: (state: string) => void): Promise<JobEnd>;
  /** GET the saved point of a level after its job; null when it is not there. */
  read(level: number): Promise<P | null>;
  /** Why a point may not be shown (wrong run_hash, failed validator, no cannot_say line), or null. */
  check(p: P): string | null;
  /** The polite announcement of a settled point (its median and range). */
  summary(p: P): string;
}

export interface LiveState<P> {
  /** The level last asked for. */
  level: number;
  /** The point whose values are shown. */
  shown: P;
  /** The run_hash of the values shown (the D-3.2 busy text names it). */
  shownRunHash: string;
  busy: boolean;
  /** The "exact pre-computed point" chip: shown only when the values shown are settled. */
  chip: boolean;
  job: { id: string; state: string } | null;
  error: string | null;
  announce: string;
}

export interface LiveLever<P> {
  state(): LiveState<P>;
  subscribe(fn: (s: LiveState<P>) => void): () => void;
  /** Ask for a level; resolves when this move settles or a later move overtakes it. */
  move(level: number): Promise<void>;
}

export function createLiveLever<P extends { level: number; run_hash: string }>(deps: LiveDeps<P>, initial: P): LiveLever<P> {
  let s: LiveState<P> = {
    level: initial.level,
    shown: initial,
    shownRunHash: initial.run_hash,
    busy: false,
    chip: true,
    job: null,
    error: null,
    announce: "",
  };
  let seq = 0;
  const subs = new Set<(s: LiveState<P>) => void>();
  const set = (patch: Partial<LiveState<P>>) => {
    s = { ...s, ...patch };
    for (const fn of subs) fn(s);
  };
  const settle = (p: P) => {
    const why = deps.check(p);
    if (why !== null) return set({ level: s.shown.level, busy: false, chip: true, job: null, error: why });
    set({ level: p.level, shown: p, shownRunHash: p.run_hash, busy: false, chip: true, job: null, error: null, announce: deps.summary(p) });
  };
  const fail = (error: string) => set({ level: s.shown.level, busy: false, chip: true, job: null, error });

  async function move(level: number): Promise<void> {
    const mine = ++seq;
    const live = () => mine === seq;
    if (level === s.shown.level) {
      set({ level, busy: false, chip: true, job: null, error: null });
      return;
    }
    set({ level, busy: true, chip: false, job: null, error: null });
    try {
      const answer = await deps.evaluate(level);
      if (!live()) return;
      if (answer.kind === "point") return settle(answer.point);
      set({ job: { id: answer.job_id, state: "queued" } });
      const end = await deps.follow(answer.job_id, (state) => {
        if (live()) set({ job: { id: answer.job_id, state } });
      });
      if (!live()) return;
      if (end !== "done") return fail(`job ${end}`);
      const p = await deps.read(level);
      if (!live()) return;
      if (p === null) return fail("the job's point is missing");
      settle(p);
    } catch (e) {
      if (live()) fail(e instanceof Error ? e.message : String(e));
    }
  }

  return {
    state: () => s,
    subscribe(fn) {
      subs.add(fn);
      return () => subs.delete(fn);
    },
    move,
  };
}
