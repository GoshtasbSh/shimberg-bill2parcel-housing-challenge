// Tests of the W6 live-slider controller (F6 WP1, 06-DESIGN D-3.2, D-4.5, D-4.6): a slider move re-runs one exact point; while it
// runs the values shown are the previous ones (busy, their run_hash, no "exact pre-computed point" chip); the latest move wins; a
// point the server turns into a job is followed in the job lane and read when done; a point that fails its check is never shown;
// one announcement per settled point. Session V27 wrote them before the code; the evaluate, job and read calls are fakes here.
import { describe, expect, it, vi } from "vitest";
import { type Answer, createLiveLever, type LiveDeps } from "./liveLever";

type P = { level: number; run_hash: string; median: number };
const point = (level: number, run_hash = "r".repeat(64)): P => ({ level, run_hash, median: level * 10 });

function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function deps(over: Partial<LiveDeps<P>> = {}): LiveDeps<P> {
  return {
    evaluate: async (level) => ({ kind: "point", point: point(level) }),
    follow: async () => "done",
    read: async (level) => point(level),
    check: () => null,
    summary: (p) => `median ${p.median}`,
    ...over,
  };
}

describe("W6 live slider controller (F6, D-3.2)", () => {
  it("shows the previous values as busy, with their run_hash and no chip, until the new point settles", async () => {
    const d = deferred<{ kind: "point"; point: P }>();
    const c = createLiveLever(deps({ evaluate: () => d.promise }), point(1, "a".repeat(64)));
    expect(c.state()).toMatchObject({ busy: false, chip: true, shown: { level: 1 } });
    const done = c.move(2);
    expect(c.state()).toMatchObject({ busy: true, chip: false, level: 2, shown: { level: 1 }, shownRunHash: "a".repeat(64) });
    d.resolve({ kind: "point", point: point(2) });
    await done;
    expect(c.state()).toMatchObject({ busy: false, chip: true, level: 2, shown: { level: 2 }, error: null });
  });

  it("the latest move wins: an earlier answer that arrives late is dropped", async () => {
    const first = deferred<{ kind: "point"; point: P }>();
    const second = deferred<{ kind: "point"; point: P }>();
    const calls = [first, second];
    const c = createLiveLever(deps({ evaluate: () => calls.shift()!.promise }), point(1));
    const a = c.move(2);
    const b = c.move(3);
    second.resolve({ kind: "point", point: point(3) });
    await b;
    first.resolve({ kind: "point", point: point(2) });
    await a;
    expect(c.state()).toMatchObject({ busy: false, level: 3, shown: { level: 3 } });
  });

  it("a point the server makes a job is followed in the job lane, its state shown, and read when the job is done", async () => {
    const states: string[] = [];
    const job = deferred<"done" | "failed" | "cancelled">();
    const read = vi.fn(async (level: number) => point(level));
    const c = createLiveLever(
      deps({
        evaluate: async () => ({ kind: "job", job_id: "j1" }),
        follow: (id, onState) => {
          expect(id).toBe("j1");
          onState("running");
          return job.promise;
        },
        read,
      }),
      point(1),
    );
    c.subscribe((s) => states.push(`${s.busy}:${s.job?.state ?? "-"}`));
    const done = c.move(4);
    await Promise.resolve();
    expect(c.state()).toMatchObject({ busy: true, chip: false, job: { id: "j1", state: "running" }, shown: { level: 1 } });
    job.resolve("done");
    await done;
    expect(read).toHaveBeenCalledWith(4);
    expect(c.state()).toMatchObject({ busy: false, chip: true, job: null, shown: { level: 4 } });
    expect(states).toContain("true:running");
  });

  it("a job that fails keeps the previous values, stops being busy and names the failure", async () => {
    const c = createLiveLever(deps({ evaluate: async () => ({ kind: "job", job_id: "j2" }), follow: async () => "failed" }), point(1));
    await c.move(5);
    expect(c.state()).toMatchObject({ busy: false, chip: true, level: 1, shown: { level: 1 }, error: "job failed" });
  });

  it("a point that fails its check (run_hash, validator, cannot_say line) is never shown", async () => {
    const c = createLiveLever(deps({ check: (p) => (p.level === 6 ? "no cannot_say line" : null) }), point(1));
    await c.move(6);
    expect(c.state()).toMatchObject({ busy: false, level: 1, shown: { level: 1 }, error: "no cannot_say line" });
  });

  it("an evaluate error keeps the previous values and is reported", async () => {
    const c = createLiveLever(
      deps({
        evaluate: async () => {
          throw new Error("HTTP 409 evaluate_refused");
        },
      }),
      point(1),
    );
    await c.move(7);
    expect(c.state()).toMatchObject({ busy: false, chip: true, level: 1, shown: { level: 1 }, error: "HTTP 409 evaluate_refused" });
  });

  it("announces each settled point once, and not the points a later move overtook", async () => {
    const first = deferred<{ kind: "point"; point: P }>();
    const calls = [first.promise, Promise.resolve({ kind: "point" as const, point: point(3) })];
    const c = createLiveLever(deps({ evaluate: () => calls.shift()! }), point(1));
    const said: string[] = [];
    c.subscribe((s) => {
      if (s.announce && said.at(-1) !== s.announce) said.push(s.announce);
    });
    const a = c.move(2);
    await c.move(3);
    first.resolve({ kind: "point", point: point(2) });
    await a;
    expect(said).toEqual(["median 30"]);
  });

  it("a job's point read after a later move settled is dropped", async () => {
    const read = deferred<P | null>();
    const answers: Array<Promise<Answer<P>>> = [Promise.resolve({ kind: "job", job_id: "j3" }), Promise.resolve({ kind: "point", point: point(3) })];
    const c = createLiveLever(deps({ evaluate: () => answers.shift()!, read: () => read.promise }), point(1));
    const a = c.move(2);
    await new Promise((r) => setTimeout(r, 0)); // the job ended; its read is waiting
    await c.move(3);
    read.resolve(point(2));
    await a;
    expect(c.state()).toMatchObject({ busy: false, level: 3, shown: { level: 3 } });
  });

  it("moving back to the shown level makes no request", async () => {
    const evaluate = vi.fn(deps().evaluate);
    const c = createLiveLever(deps({ evaluate }), point(1));
    await c.move(1);
    expect(evaluate).not.toHaveBeenCalled();
    expect(c.state()).toMatchObject({ busy: false, chip: true });
  });
});
