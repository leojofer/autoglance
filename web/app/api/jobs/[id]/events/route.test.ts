import { expect, test } from "bun:test";
import { GET } from "./route";

/** A demo job created long ago, so its whole log is already available. */
const PAST_JOB = "demo-1-a";

async function readFrames(headers: HeadersInit, id = PAST_JOB): Promise<{ status: number; frames: string[] }> {
  const request = new Request(`http://test/api/jobs/${id}/events`, { headers });
  const response = await GET(request, { params: Promise.resolve({ id }) });
  if (!response.body) return { status: response.status, frames: [] };
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let text = "";
  while (!text.includes('"page.captured"')) {
    const { value, done } = await reader.read();
    if (done) break;
    text += value;
  }
  await reader.cancel();
  return { status: response.status, frames: text.split("\n\n").filter(Boolean) };
}

test("streams every envelope with its seq as the SSE id", async () => {
  const { status, frames } = await readFrames({});
  expect(status).toBe(200);
  expect(frames[0]).toBe("retry: 2000");
  expect(frames.slice(1).map((f) => f.split("\n")[0])).toEqual(["id: 1", "id: 2", "id: 3"]);
});

test("resumes after Last-Event-ID", async () => {
  const { frames } = await readFrames({ "last-event-id": "2" });
  expect(frames.slice(1).map((f) => f.split("\n")[0])).toEqual(["id: 3"]);
});

test("an unknown job is a 404", async () => {
  const { status } = await readFrames({}, "nope");
  expect(status).toBe(404);
});
