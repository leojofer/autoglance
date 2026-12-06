import { jobSource } from "@/lib/jobs/source";
import { parseTargetUrl } from "@/lib/target-url";

export async function POST(request: Request) {
  const body: unknown = await request.json().catch(() => null);
  const input = (body as { url?: unknown } | null)?.url;
  const target = parseTargetUrl(typeof input === "string" ? input : "");
  if (!target.ok) return Response.json({ error: target.message }, { status: 400 });
  const id = await jobSource().create(target.url);
  return Response.json({ id }, { status: 201 });
}
