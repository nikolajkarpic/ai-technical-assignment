import "server-only";

import { readFileSync } from "node:fs";
import path from "node:path";
import { parseEnv } from "node:util";

import { SignJWT } from "jose";
import { parse } from "smol-toml";

export type Executive = { id: string; name: string; all_brands: boolean; brands: string[] };

/** The server is not set up correctly. The message is written for the person using the page. */
export class SetupError extends Error {}

const MIN_SECRET_CHARS = 32;
const TOKEN_LIFETIME_S = 50; // the API accepts at most 60

// npm scripts run in web/, so the repository root is one level up.
const inRoot = (file: string) => path.resolve(/* turbopackIgnore: true */ process.cwd(), "..", file);

/** From the environment, or else from the repository's .env, like the API. Take only values that are needed here:
 * the web server has no use for the AI keys in the same file. */
function setting(name: "EXECUTIVES_PATH" | "WEB_JWT_SECRET"): string | undefined {
  if (process.env[name]) return process.env[name];
  try {
    const text = readFileSync(inRoot(".env"), "utf8");
    const line = new RegExp(`^[ \\t]*(?:export[ \\t]+)?${name}[ \\t]*=[ \\t]*(.*)$`, "gm");
    const raw = [...text.matchAll(line)].at(-1)?.[1];
    // parseEnv ends a value without quotes at any "#". The API's parser needs a space before it.
    const values = parseEnv(text);
    const value = raw && !/^['"]/.test(raw) ? raw.replace(/\s+#.*$/, "").trim() : values[name];
    // The API's parser also fills in ${HOME} and other values of the file.
    return value?.replace(/\$\{(\w+)\}/g, (_, other: string) => values[other] ?? process.env[other] ?? "");
  } catch {
    return undefined; // no .env file is the same as no value
  }
}

export function problem(status: number, message: string): Response {
  return Response.json({ message }, { status, headers: { "cache-control": "no-store" } });
}

const isText = (value: unknown): value is string => typeof value === "string" && value.trim() !== "";

/** Same meaning as `_to_scope` in assistant/config.py. Anything unexpected gives no access. */
function toExecutive(id: string, entry: unknown): Executive | null {
  if (!id || id !== id.trim() || typeof entry !== "object" || entry === null) return null;
  const { name = id, all_brands = false, brands } = entry as Record<string, unknown>;
  if (!isText(name)) return null;
  if (all_brands === true && brands === undefined) return { id, name, all_brands, brands: [] };
  if (all_brands === false && Array.isArray(brands) && brands.length > 0 && brands.every(isText)) {
    return { id, name, all_brands, brands };
  }
  return null;
}

/** The executives that have access. */
export function listExecutives(): Executive[] {
  let entries: unknown;
  try {
    const file = inRoot(setting("EXECUTIVES_PATH") || "executives.toml"); // an absolute path stays as it is
    entries = parse(readFileSync(/* turbopackIgnore: true */ file, "utf8")).executives;
  } catch {
    throw new SetupError("The list of executives cannot be read. Check executives.toml.");
  }
  return Object.entries(entries ?? {}).flatMap(([id, entry]) => toExecutive(id, entry) ?? []);
}

function readSecret(): Uint8Array {
  const secret = setting("WEB_JWT_SECRET");
  if (!secret || secret.length < MIN_SECRET_CHARS) {
    throw new SetupError(
      `WEB_JWT_SECRET is missing or shorter than ${MIN_SECRET_CHARS} characters. ` +
        "Create one with `openssl rand -hex 32` and put it in .env.",
    );
  }
  return new TextEncoder().encode(secret);
}

/** Proves to the agent API who is asking. Checked by assistant/identity.py. */
export function signToken({ id, name, all_brands, brands }: Executive): Promise<string> {
  const now = Math.floor(Date.now() / 1000);
  return new SignJWT({ name, ...(all_brands ? { all_brands } : { brands }) })
    .setProtectedHeader({ alg: "HS256" })
    .setIssuer("retail-web")
    .setAudience("retail-agent-api")
    .setSubject(id)
    .setIssuedAt(now)
    .setExpirationTime(now + TOKEN_LIFETIME_S)
    .sign(readSecret());
}

/** Refuses requests that another website could have sent. Returns null if the request is fine. */
export function refuseForeign(request: Request): Response | null {
  // DNS rebinding: another site can point its own name at 127.0.0.1. Its Origin then matches its Host, so
  // comparing the two is not enough. Its name is still in Host, so only known names are accepted, also for GET.
  const known = ["localhost", "127.0.0.1", ...(process.env.WEB_HOSTS ?? "").split(",")];
  const host = request.headers.get("host")?.toLowerCase() ?? "";
  const name = /^([a-z0-9.-]+)(:\d+)?$/.exec(host)?.[1];
  if (!name || !known.some((entry) => entry.trim().toLowerCase() === name)) {
    return problem(403, "This address is not allowed. Open the page at localhost or 127.0.0.1.");
  }
  if (request.method !== "POST") return null;

  // request.url can hold another host name than the browser used, so only its protocol is taken.
  const own = new URL(`${new URL(request.url).protocol}//${host}`).origin;
  if (request.headers.get("origin") !== own) {
    return problem(403, "This request did not come from this page. Reload the page and try again.");
  }
  // A plain form on another site cannot send JSON.
  if (request.headers.get("content-type")?.split(";")[0].trim().toLowerCase() !== "application/json") {
    return problem(403, "Only JSON requests are accepted.");
  }
  return null;
}
