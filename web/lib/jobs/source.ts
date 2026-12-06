import { getCloudflareContext } from "@opennextjs/cloudflare";
import type { Envelope } from "@/lib/schema.gen";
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
 * Read per request from the Cloudflare env: under `next dev` the secrets in
 * .dev.vars arrive only there, never in process.env.
 */
export function jobSource(): JobSource {
  const url = setting("MODAL_GATEWAY_URL");
  const secret = setting("MODAL_GATEWAY_SECRET");
  if (url) {
    if (!secret) throw new Error("MODAL_GATEWAY_URL is set but MODAL_GATEWAY_SECRET is not");
    return createModalSource({ url, secret });
  }
  return (fixture ??= createFixtureSource());
}

function setting(name: "MODAL_GATEWAY_URL" | "MODAL_GATEWAY_SECRET"): string | undefined {
  const env = getCloudflareContext().env as unknown as Record<string, string | undefined>;
  return env[name] || process.env[name] || undefined;
}
