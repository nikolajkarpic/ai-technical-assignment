import { listExecutives, problem, refuseForeign, SetupError, signToken } from "@/lib/server";

export const dynamic = "force-dynamic";

const MAX_BODY_BYTES = 64 * 1024;
const SEGMENT = /^[A-Za-z0-9_-]+$/; // no dots, slashes or escapes, so a path cannot leave the API

type Context = { params: Promise<{ executive: string; path: string[] }> };

/** The body, or null if it is too large. Counted while reading, because Content-Length can be missing. */
async function readBody(request: Request): Promise<Buffer | null> {
  const chunks: Uint8Array[] = [];
  let size = 0;
  const reader = request.body?.getReader();
  for (let part = await reader?.read(); part && !part.done; part = await reader?.read()) {
    size += part.value.byteLength;
    if (size > MAX_BODY_BYTES) return null;
    chunks.push(part.value);
  }
  return Buffer.concat(chunks);
}

async function forward(request: Request, { params }: Context): Promise<Response> {
  const refused = refuseForeign(request);
  if (refused) return refused;

  const { executive: id, path } = await params;
  if (!path.every((segment) => SEGMENT.test(segment))) return problem(404, "This page does not exist.");

  let token: string;
  try {
    const executive = listExecutives().find((entry) => entry.id === id);
    if (!executive) return problem(404, "This executive does not exist.");
    token = await signToken(executive);
  } catch (error) {
    if (error instanceof SetupError) return problem(500, error.message);
    throw error;
  }

  try {
    const headers: Record<string, string> = { authorization: `Bearer ${token}` };
    let body: Buffer | undefined;
    if (request.method === "POST") {
      const read = await readBody(request);
      if (!read) return problem(413, "This message is too long.");
      if (read.length > 0) {
        body = read;
        headers["content-type"] = "application/json";
      }
    }

    const base = process.env.AGENT_API_URL || "http://127.0.0.1:8000";
    const answer = await fetch(new URL(`/${path.join("/")}`, base), {
      method: request.method,
      headers,
      body: body as BodyInit | undefined,
      signal: request.signal,
      redirect: "manual",
      cache: "no-store",
    });

    const type = answer.headers.get("content-type") ?? "application/json";
    const isStream = type.startsWith("text/event-stream");
    return new Response(answer.body, {
      status: answer.status,
      // no-transform: compressing the stream would hold events back.
      headers: { "content-type": type, "cache-control": isStream ? "no-cache, no-transform" : "no-store" },
    });
  } catch {
    // The browser left, so nobody reads this answer.
    if (request.signal.aborted) return new Response(null, { status: 499 });
    return problem(502, "The assistant cannot be reached. Check that the agent API is running, then try again.");
  }
}

export { forward as GET, forward as POST };
