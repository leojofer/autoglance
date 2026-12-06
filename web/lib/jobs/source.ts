import type { Envelope } from "@/lib/analysis/pending-events";
import { createFixtureSource } from "./fixture-source";
import { createModalSource } from "./modal-source";

/** Where jobs run and where their event logs are read from. */
export interface JobSource {
  /** Starts a job for an already validated public URL and returns its id. */
  create(url: string): Promise<string>;
  /**
   * The job's envelopes with `seq > after`, in order, each yielded once it
   * exists. Ends after a terminal event or when `signal` aborts. Null when
   * the job is unknown.
   */
  events(id: string, after: number, signal: AbortSignal): Promise<AsyncIterable<Envelope> | null>;
}

let fixture: JobSource | undefined;

/**
 * The Modal gateway when MODAL_GATEWAY_URL is set, else recorded fixtures.
 * Read per request: on Workers, env bindings reach process.env only then.
 */
export function jobSource(): JobSource {
  const url = process.env.MODAL_GATEWAY_URL;
  const secret = process.env.MODAL_GATEWAY_SECRET;
  if (url) {
    if (!secret) throw new Error("MODAL_GATEWAY_URL is set but MODAL_GATEWAY_SECRET is not");
    return createModalSource({ url, secret });
  }
  return (fixture ??= createFixtureSource());
}
