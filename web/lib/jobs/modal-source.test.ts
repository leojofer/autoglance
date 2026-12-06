import { describe, expect, test } from "bun:test";
import type { Envelope } from "@/lib/analysis/pending-events";
import { createModalSource } from "./modal-source";

const JOB = "0123456789abcdef0123";
const NOW = 1_700_000_000_000;

const found = (seq: number): Envelope => ({ seq, event: { t: "page.found", title: `t${seq}`, favicon: null } });
const done = (seq: number): Envelope => ({ seq, event: { t: "done", report: "https://art/r.json" } });

function sse(envelopes: Envelope[]): string {
  return "retry: 2000\n\n: keepalive\n\n" + envelopes.map((e) => `id: ${e.seq}\ndata: ${JSON.stringify(e)}\n\n`).join("");
}

/** A body that arrives in small pieces, so frames split across chunks. */
function chunked(text: string, size = 7): ReadableStream<Uint8Array> {
  const bytes = new TextEncoder().encode(text);
  let i = 0;
  return new ReadableStream({
    pull(controller) {
      if (i >= bytes.length) return controller.close();
      controller.enqueue(bytes.slice(i, (i += size)));
    },
  });
}

function fakeGateway(responses: ((url: URL) => Response)[]) {
  const requests: { url: URL; init: RequestInit }[] = [];
  const fetch = (async (input: string, init: RequestInit) => {
    const url = new URL(input);
    requests.push({ url, init });
    return responses[Math.min(requests.length - 1, responses.length - 1)](url);
  }) as unknown as typeof globalThis.fetch;
  return { fetch, requests };
}

async function collect(events: AsyncIterable<Envelope>): Promise<number[]> {
  const seqs: number[] = [];
  for await (const e of events) seqs.push(e.seq);
  return seqs;
}

const source = (fetch: typeof globalThis.fetch) =>
  createModalSource({ url: "https://gw.example/", secret: "s3cret", fetch, now: () => NOW, retryMs: 0 });

describe("modal source", () => {
  test("signs requests the way the gateway verifies them", async () => {
    const gw = fakeGateway([() => Response.json({ id: JOB }, { status: 201 })]);
    expect(await source(gw.fetch).create("https://linear.app")).toBe(JOB);
    const { url, init } = gw.requests[0];
    expect(url.href).toBe("https://gw.example/jobs");
    const headers = init.headers as Record<string, string>;
    expect(headers["x-autoglance-timestamp"]).toBe("1700000000");
    // From modal_app.gateway.sign("s3cret", "1700000000", "POST", "/jobs", b'{"url":"https://linear.app"}').
    expect(headers["x-autoglance-signature"]).toBe("729536cb8c831f2966de83f82839e7f0e3ab6ecb57e66c3b2254f6c80de452fc");
  });

  test("streams envelopes after the given seq until a terminal event", async () => {
    const gw = fakeGateway([() => new Response(chunked(sse([found(2), found(3), done(4)])))]);
    const events = await source(gw.fetch).events(JOB, 1, new AbortController().signal);
    expect(await collect(events!)).toEqual([2, 3, 4]);
    expect(gw.requests[0].url.search).toBe("?after=1");
  });

  test("reopens a stream the gateway closed early, after the last seq", async () => {
    const gw = fakeGateway([
      () => new Response(chunked(sse([found(0), found(1)]))),
      () => new Response(chunked(sse([found(2), done(3)]))),
    ]);
    const events = await source(gw.fetch).events(JOB, -1, new AbortController().signal);
    expect(await collect(events!)).toEqual([0, 1, 2, 3]);
    expect(gw.requests.map((r) => r.url.search)).toEqual(["?after=-1", "?after=1"]);
  });

  test("retries after a failed reconnect", async () => {
    const gw = fakeGateway([
      () => new Response(sse([found(0)])),
      () => new Response("busy", { status: 503 }),
      () => new Response(sse([done(1)])),
    ]);
    const events = await source(gw.fetch).events(JOB, -1, new AbortController().signal);
    expect(await collect(events!)).toEqual([0, 1]);
  });

  test("unknown jobs are null", async () => {
    const gw = fakeGateway([() => new Response("Unknown job", { status: 404 })]);
    expect(await source(gw.fetch).events(JOB, -1, new AbortController().signal)).toBeNull();
    expect(await source(gw.fetch).events("../admin", -1, new AbortController().signal)).toBeNull();
    expect(gw.requests).toHaveLength(1);
  });
});
