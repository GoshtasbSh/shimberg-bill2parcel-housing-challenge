// The D-2.6 partial stamp shared by every page that shows a statewide headline (Session V21 WP3 part 2): a state result or Figure
// whose excluded counties hold more than the partial share is stamped partial and is never shown as an unstamped headline number.
// Each headline sentence starts with the vocab "partial" label; pages that draw stamps also draw it as an estimate stamp.
import { vocabLabel } from "../api/vocab";

/** True for a partial state Figure (partial flag or source_status "partial") or state result (partial flag). */
export const isPartial = (f: { partial?: boolean | null; source_status?: string } | null | undefined): boolean =>
  !!f && (f.partial === true || f.source_status === "partial");

/** The prefix every headline sentence of a partial result takes ("partial: "), or "". */
export const partialPrefix = (f: Parameters<typeof isPartial>[0]): string => (isPartial(f) ? `${vocabLabel("source_status", "partial")}: ` : "");
