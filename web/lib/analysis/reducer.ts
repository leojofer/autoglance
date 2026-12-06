import type { Envelope, JobError, PageCaptured, PageFound, PageLayout } from "@/lib/schema.gen";
import { lastStepFor, NOT_STARTED, type StepIndex } from "./steps";

export interface AnalysisState {
  /** The last applied `seq`. Envelopes at or below it are duplicates. */
  seq: number;
  found: PageFound | null;
  layout: PageLayout | null;
  captured: PageCaptured | null;
  /** Terminal: once set, later events are ignored. */
  error: JobError | null;
  /** The furthest step whose trigger has arrived. */
  reached: StepIndex;
}

export const INITIAL: AnalysisState = {
  seq: -1,
  found: null,
  layout: null,
  captured: null,
  error: null,
  reached: NOT_STARTED,
};

export function reduce(state: AnalysisState, { seq, event }: Envelope): AnalysisState {
  if (seq <= state.seq || state.error) return state;
  const next = { ...state, seq, reached: Math.max(state.reached, lastStepFor(event.t)) };
  switch (event.t) {
    case "page.found":
      return { ...next, found: event };
    case "page.layout":
      return { ...next, layout: event };
    case "page.captured":
      return { ...next, captured: event };
    case "error":
      return { ...next, error: event };
    case "done":
      return next;
  }
}

const EVENT_TYPES = new Set<string>(["page.found", "page.layout", "page.captured", "error", "done"]);

/** The last event of a job's log: nothing follows it. */
export function isTerminal({ event }: Envelope): boolean {
  return event.t === "error" || event.t === "done";
}

/** Parses one SSE `data` payload. Returns null for anything this client can't apply. */
export function parseEnvelope(data: string): Envelope | null {
  let value: unknown;
  try {
    value = JSON.parse(data);
  } catch {
    return null;
  }
  if (typeof value !== "object" || value === null) return null;
  const { seq, event } = value as { seq?: unknown; event?: { t?: unknown } };
  if (!Number.isInteger(seq) || typeof event?.t !== "string" || !EVENT_TYPES.has(event.t)) {
    return null;
  }
  return value as Envelope;
}
