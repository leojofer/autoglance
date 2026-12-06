import { isTerminal, parseEnvelope } from "@/lib/analysis/reducer";
import type { Envelope } from "@/lib/analysis/pending-events";
import type { JobSource } from "./source";

interface Options {
  /** The gateway's base URL, e.g. https://…--autoglance-gateway.us-east.modal.run */
  url: string;
  /** Shared with the gateway's `autoglance-gateway` Modal secret. */
  secret: string;
  fetch?: typeof fetch;
  now?: () => number;
  retryMs?: number;
}

const JOB_ID = /^[0-9a-f]{20}$/;

/**
 * Jobs run on Modal. Every request is signed like modal_app/gateway.py expects:
 * hex(HMAC-SHA256(secret, "<ts>\n<METHOD>\n<path?query>\n<body>")).
 */
export function createModalSource({ url, secret, fetch: fetcher = fetch, now = Date.now, retryMs = 1000 }: Options): JobSource {
  const base = url.replace(/\/+$/, "");
  const key = crypto.subtle.importKey("raw", new TextEncoder().encode(secret), { name: "HMAC", hash: "SHA-256" }, false, [
    "sign",
  ]);

  async function signed(method: "GET" | "POST", path: string, body = "", signal?: AbortSignal): Promise<Response> {
    const ts = String(Math.floor(now() / 1000));
    const mac = await crypto.subtle.sign("HMAC", await key, new TextEncoder().encode(`${ts}\n${method}\n${path}\n${body}`));
    const headers: Record<string, string> = {
      "x-autoglance-timestamp": ts,
      "x-autoglance-signature": [...new Uint8Array(mac)].map((b) => b.toString(16).padStart(2, "0")).join(""),
    };
    if (body) headers["content-type"] = "application/json";
    return fetcher(base + path, { method, headers, body: body || undefined, signal });
  }

  const open = (id: string, after: number, signal: AbortSignal) => signed("GET", `/jobs/${id}/events?after=${after}`, "", signal);

  /**
   * Reads the gateway's SSE until a terminal event. The gateway closes each
   * stream before Modal's 150 s request limit, so a stream that ends early is
   * reopened after the last seq seen; the browser never notices.
   */
  async function* follow(id: string, first: Response, after: number, signal: AbortSignal): AsyncGenerator<Envelope> {
    let response: Response | null = first;
    while (!signal.aborted) {
      if (response?.ok && response.body) {
        try {
          for await (const envelope of readEvents(response.body)) {
            if (envelope.seq <= after) continue;
            yield envelope;
            after = envelope.seq;
            if (isTerminal(envelope)) return;
          }
        } catch (error) {
          if (signal.aborted) return;
          console.warn(`gateway stream for ${id} broke, reconnecting`, error);
        }
      } else {
        await sleep(retryMs, signal);
      }
      if (signal.aborted) return;
      response = await open(id, after, signal).catch(() => null);
    }
  }

  return {
    async create(target) {
      const response = await signed("POST", "/jobs", JSON.stringify({ url: target }));
      if (response.status !== 201) throw new Error(`gateway POST /jobs returned ${response.status}`);
      const { id } = (await response.json()) as { id: string };
      return id;
    },

    async events(id, after, signal) {
      if (!JOB_ID.test(id)) return null;
      const first = await open(id, after, signal);
      if (first.status === 404) return null;
      if (!first.ok) throw new Error(`gateway GET events returned ${first.status}`);
      return follow(id, first, after, signal);
    },
  };
}

/** The envelopes in an SSE body, in order. Comments and other fields are skipped. */
async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<Envelope> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += decoder.decode(value, { stream: true });
    let end: number;
    while ((end = buffer.indexOf("\n\n")) !== -1) {
      const frame = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      const data = frame
        .split("\n")
        .filter((line) => line.startsWith("data:"))
        .map((line) => line.slice(5).trimStart())
        .join("\n");
      const envelope = data && parseEnvelope(data);
      if (envelope) yield envelope;
    }
  }
}

function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => (clearTimeout(timer), resolve()), { once: true });
  });
}
