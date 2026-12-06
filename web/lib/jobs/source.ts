import type { Envelope } from "@/lib/schema.gen";
import { createFixtureSource } from "./fixture-source";

/** Where jobs run and where their event logs are read from. */
export interface JobSource {
  /** Starts a job for an already validated public URL and returns its id. */
  create(url: string): Promise<string>;
  /**
   * The job's envelopes with `seq > after`, in order, each yielded once it
   * exists. Ends after a terminal event or when `signal` aborts. Null when
   * the job is unknown.
   */
  events(id: string, after: number, signal: AbortSignal): AsyncIterable<Envelope> | null;
}

export const jobSource: JobSource = createFixtureSource();
