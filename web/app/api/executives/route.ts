import { listExecutives, problem, refuseForeign, SetupError } from "@/lib/server";

export const dynamic = "force-dynamic"; // read the file for each request, not once at build time

export function GET(request: Request): Response {
  const refused = refuseForeign(request);
  if (refused) return refused;
  try {
    return Response.json(listExecutives(), { headers: { "cache-control": "no-store" } });
  } catch (error) {
    if (error instanceof SetupError) return problem(500, error.message);
    throw error;
  }
}
