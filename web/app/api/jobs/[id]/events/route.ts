import { jobSource } from "@/lib/jobs/source";

const KEEPALIVE_MS = 15_000;

export async function GET(request: Request, ctx: RouteContext<"/api/jobs/[id]/events">) {
  const { id } = await ctx.params;
  const lastEventId = Number(request.headers.get("last-event-id") ?? "-1");
  const after = Number.isInteger(lastEventId) ? lastEventId : -1;

  const abort = new AbortController();
  request.signal.addEventListener("abort", () => abort.abort(), { once: true });
  const events = await jobSource().events(id, after, abort.signal);
  if (!events) return new Response("Unknown job", { status: 404 });

  const encoder = new TextEncoder();
  let keepalive: ReturnType<typeof setInterval> | undefined;
  const stream = new ReadableStream<Uint8Array>({
    async start(controller) {
      const send = (text: string) => controller.enqueue(encoder.encode(text));
      send("retry: 2000\n\n");
      keepalive = setInterval(() => send(": keepalive\n\n"), KEEPALIVE_MS);
      try {
        for await (const envelope of events) {
          send(`id: ${envelope.seq}\ndata: ${JSON.stringify(envelope)}\n\n`);
        }
      } finally {
        clearInterval(keepalive);
        if (!abort.signal.aborted) controller.close();
      }
    },
    cancel() {
      clearInterval(keepalive);
      abort.abort();
    },
  });

  return new Response(stream, {
    headers: {
      "content-type": "text/event-stream; charset=utf-8",
      "cache-control": "no-cache, no-transform",
      "x-accel-buffering": "no",
    },
  });
}
