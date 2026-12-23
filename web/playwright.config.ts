import { existsSync } from "node:fs";
import { defineConfig, devices } from "@playwright/test";

// Spare ports, so that a running app (3000, 8000) is neither used nor disturbed.
const WEB = "http://127.0.0.1:3131";
const API = "http://127.0.0.1:8131";
const env = {
  WEB_JWT_SECRET: "e2e-only-secret-not-for-any-real-use-0000",
  EXECUTIVES_PATH: "executives.toml", // not the one a developer's .env may name
  AGENT_API_URL: API,
  PYDANTIC_AI_NO_BANNER: "1",
};
const server = { env, reuseExistingServer: false, gracefulShutdown: { signal: "SIGTERM" as const, timeout: 5000 } };
// The fake API runs in the repository root.
const python = process.env.PYTHON || (existsSync("../.venv/bin/python") ? ".venv/bin/python" : "python3");

export default defineConfig({
  testDir: "e2e",
  // One server, and one running question per executive: tests of the same executive must not overlap.
  workers: 1,
  forbidOnly: !!process.env.CI,
  use: { ...devices["Desktop Chrome"], baseURL: WEB, trace: "retain-on-failure" },
  webServer: [
    { ...server, cwd: "..", command: `exec ${python} -m tests.fake_api`, url: `${API}/health`, env: { ...env, PORT: "8131" } },
    { ...server, command: "exec node_modules/.bin/next start -H 127.0.0.1 -p 3131", url: WEB },
  ],
});
