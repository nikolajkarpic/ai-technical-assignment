// Run with `npm test`. Its alias replaces the package that stops use outside Next.js.
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";

import { listExecutives, refuseForeign, signToken } from "./server";

test("only entries with clear access are offered", () => {
  const file = path.join(mkdtempSync(path.join(tmpdir(), "executives-")), "executives.toml");
  process.env.EXECUTIVES_PATH = file;
  writeFileSync(
    file,
    `[executives.all]\nall_brands = true
     [executives.some]\nname = "Some"\nbrands = ["Diesel"]
     [executives.both]\nall_brands = true\nbrands = ["Diesel"]
     [executives.text]\nall_brands = "true"\nbrands = ["Diesel"]
     [executives.empty]\nbrands = []
     [executives.blank]\nbrands = ["Diesel", " "]
     [executives.number]\nbrands = [1]
     [executives.none]\nname = "None"
     [executives." all"]\nall_brands = true`,
  );
  assert.deepEqual(listExecutives(), [
    { id: "all", name: "all", all_brands: true, brands: [] },
    { id: "some", name: "Some", all_brands: false, brands: ["Diesel"] },
  ]);
});

test("the file named in .env is used, relative to the repository root as in the API", () => {
  const root = mkdtempSync(path.join(tmpdir(), "root-"));
  mkdirSync(path.join(root, "web"));
  writeFileSync(path.join(root, ".env"), "EXECUTIVES_PATH=custom.toml\n");
  writeFileSync(path.join(root, "executives.toml"), "[executives.d]\nall_brands = true");
  writeFileSync(path.join(root, "custom.toml"), '[executives.d]\nbrands = ["Diesel"]');
  const before = process.cwd();
  process.chdir(path.join(root, "web"));
  try {
    const expected = [{ id: "d", name: "d", all_brands: false, brands: ["Diesel"] }];
    delete process.env.EXECUTIVES_PATH;
    assert.deepEqual(listExecutives(), expected);
    process.env.EXECUTIVES_PATH = "custom.toml";
    assert.deepEqual(listExecutives(), expected);
  } finally {
    process.chdir(before);
    delete process.env.EXECUTIVES_PATH;
  }
});

test("a # and a ${NAME} inside a value of .env are read as in the API", () => {
  const root = mkdtempSync(path.join(tmpdir(), "root-"));
  mkdirSync(path.join(root, "web"));
  writeFileSync(path.join(root, "a#b.toml"), "[executives.d]\nall_brands = true");
  const before = process.cwd();
  process.chdir(path.join(root, "web"));
  try {
    delete process.env.EXECUTIVES_PATH;
    const values = ["a#b.toml", "a#b.toml # a note", '"a#b.toml" # a note', "'a#b.toml'", "${FOLDER}/a#b.toml"];
    for (const value of values) {
      writeFileSync(path.join(root, ".env"), `FOLDER=${root}\nEXECUTIVES_PATH=\nEXECUTIVES_PATH=${value}\r\nOTHER=1\n`);
      assert.equal(listExecutives()[0]?.id, "d", value);
    }
  } finally {
    process.chdir(before);
  }
});

test("a short secret is refused and not shown", () => {
  process.env.WEB_JWT_SECRET = "too-short";
  assert.throws(
    () => signToken({ id: "ceo", name: "CEO", all_brands: true, brands: [] }),
    (error: Error) => error.message.includes("WEB_JWT_SECRET") && !error.message.includes("too-short"),
  );
});

test("only the secret is taken from .env, and the token holds the scope", async () => {
  const root = mkdtempSync(path.join(tmpdir(), "root-"));
  mkdirSync(path.join(root, "web"));
  writeFileSync(path.join(root, ".env"), `TEST_AI_KEY=private\nWEB_JWT_SECRET=${"s".repeat(32)}\n`);
  delete process.env.WEB_JWT_SECRET;
  const before = process.cwd();
  process.chdir(path.join(root, "web"));
  const token = await signToken({ id: "d", name: "D", all_brands: false, brands: ["Diesel"] });
  process.chdir(before);

  assert.equal(process.env.TEST_AI_KEY, undefined);
  assert.equal(process.env.WEB_JWT_SECRET, undefined);
  const { iat, exp, ...claims } = JSON.parse(Buffer.from(token.split(".")[1], "base64url").toString());
  assert.ok(exp - iat > 0 && exp - iat <= 60);
  assert.deepEqual(claims, {
    iss: "retail-web",
    aud: "retail-agent-api",
    sub: "d",
    name: "D",
    brands: ["Diesel"],
  });
});

test("requests from other websites are refused", () => {
  const status = (method: string, headers: Record<string, string>) =>
    refuseForeign(new Request("http://localhost:3000/api", { method, headers }))?.status;
  const json = { "content-type": "application/json" };
  const host = "127.0.0.1:3000";

  assert.equal(status("GET", { host }), undefined);
  assert.equal(status("POST", { host, origin: `http://${host}`, ...json }), undefined);
  assert.equal(status("POST", { host, ...json }), 403);
  assert.equal(status("POST", { host, origin: "null", ...json }), 403);
  assert.equal(status("POST", { host, origin: "http://127.0.0.1:4000", ...json }), 403);
  assert.equal(status("POST", { host, origin: `http://${host}`, "content-type": "text/plain" }), 403);
  assert.equal(status("GET", { host: "evil.example:3000" }), 403);
  assert.equal(status("POST", { host: "evil.example", origin: "http://evil.example", ...json }), 403);
  process.env.WEB_HOSTS = "web, chat.example";
  assert.equal(status("GET", { host: "chat.example" }), undefined);
});
