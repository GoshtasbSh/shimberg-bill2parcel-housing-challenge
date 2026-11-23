// Small number, scale, tick and label helpers shared by the four charts and their frame.
// Nothing here draws; it only keeps every chart from emitting NaN or overlong text. Session 09.
import { NO_VALUE } from "../api/emptyValue";

export const ok = (n: unknown): n is number => typeof n === "number" && Number.isFinite(n);

export function fmt(n: number): string {
  return ok(n) ? n.toLocaleString("en-US") : NO_VALUE;
}

/** The pages' display rounding (results/data.ts about): two significant figures from 100 up, grouped; 198.411 is "200" (V23). */
export function about(n: number): string {
  if (!ok(n)) return NO_VALUE;
  const a = Math.abs(n);
  if (a < 100) return Math.round(n).toLocaleString("en-US");
  const p = 10 ** (Math.floor(Math.log10(a)) - 1);
  return (Math.round(n / p) * p).toLocaleString("en-US");
}

/** Short axis form: 12000 becomes 12k and 3500000 becomes 3.5M. */
export function compact(n: number): string {
  const a = Math.abs(n);
  const trim = (v: number) => String(Math.round(v * 10) / 10);
  if (a >= 1e6) return `${trim(n / 1e6)}M`;
  if (a >= 1e3) return `${trim(n / 1e3)}k`;
  return trim(n);
}

/** Linear scale from a data domain to a pixel range; a flat domain maps to the range midpoint. */
export function scale(d0: number, d1: number, r0: number, r1: number): (v: number) => number {
  if (d1 === d0) return () => (r0 + r1) / 2;
  return (v) => r0 + ((v - d0) / (d1 - d0)) * (r1 - r0);
}

/** Round tick values from lo to at least hi, steps of 1, 2 or 5 times a power of ten. */
export function ticks(lo: number, hi: number, want = 5): number[] {
  if (!(hi > lo)) return [lo];
  const raw = (hi - lo) / want;
  const p = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * p).find((s) => s >= raw) ?? raw;
  const out: number[] = [];
  for (let t = Math.floor(lo / step) * step; t < hi + step * 0.999; t += step) {
    out.push(Math.round(t / step) * step);
    if (t >= hi) break;
  }
  return out;
}

/** Cut a label to max characters with an ellipsis so it stays inside its gutter. */
export function trunc(s: string, max: number): string {
  return s.length <= max ? s : `${s.slice(0, max - 1).trimEnd()}…`;
}
