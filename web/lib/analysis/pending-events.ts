/**
 * PENDING: events from ARCHITECTURE.md's event contract that modal_app/schema.py
 * does not define yet. Typed by hand from the contract so the UI can be built
 * against them. When schema.py gains `page.improved`, regenerate schema.gen.ts,
 * delete this file and import Envelope from "@/lib/schema.gen" again.
 */
import type { Envelope as SchemaEnvelope } from "@/lib/schema.gen";

export interface Op {
  op_id: string;
  op: "replace_text" | "restyle" | "move" | "clone" | "insert" | "remove";
  /** One line: why this change, tied to the friction it addresses. */
  rationale: string;
}

export interface PageImproved {
  t: "page.improved";
  ops: Op[];
  fold: string;
  full: string;
  preview: string;
}

export type PendingEvent = PageImproved;

export const PENDING_EVENT_TYPES: readonly PendingEvent["t"][] = ["page.improved"];

/** The wire envelope: the generated contract plus the pending events. */
export interface Envelope {
  seq: number;
  event: SchemaEnvelope["event"] | PendingEvent;
}

export type JobEvent = Envelope["event"];
