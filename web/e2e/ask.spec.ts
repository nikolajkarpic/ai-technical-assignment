// User story 1: ask questions in the browser. The scripted models of tests/fake_api.py answer by keyword.
import { expect, test, type Page } from "@playwright/test";

const box = (page: Page) => page.getByRole("textbox", { name: "Your question" });
const send = (page: Page) => page.getByRole("button", { name: "Send" });
const stop = (page: Page) => page.getByRole("button", { name: "Stop", exact: true });
const progress = (page: Page) => page.getByRole("list", { name: "Progress" });
const said = (page: Page) => page.getByRole("article").filter({ hasText: "You:" });
const answers = (page: Page) => page.getByRole("article").filter({ hasText: "Assistant:" });

async function choose(page: Page, name = "CEO") {
  await page.goto("/");
  await page.getByRole("button", { name: new RegExp(`^${name}`) }).click();
  await expect(box(page)).toBeVisible();
}

async function ask(page: Page, text: string) {
  await box(page).fill(text);
  await box(page).press("Enter");
}

test("the first visit asks who you are", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Choose who you are. Demo: this is not a login.")).toBeVisible();
  await expect(page.getByRole("button", { name: /^CEO.*All brands/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Diesel manager.*Diesel$/ })).toBeVisible();
  await expect(box(page)).toBeHidden();
});

test("an answer with a table is shown as a table", async ({ page }) => {
  await choose(page);
  await ask(page, "Show a table");
  await expect(answers(page).getByRole("table")).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Revenue" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "$2,345" })).toBeVisible();
});

test("an unsafe answer runs nothing, loads nothing and shows no image", async ({ page }) => {
  const hosts = new Set<string>();
  page.on("request", (request) => hosts.add(new URL(request.url()).hostname));
  await choose(page);
  await ask(page, "Run a script");
  await expect(answers(page)).toContainText("Unsafe text follows.");
  await expect(answers(page)).toContainText("pixel"); // the image is only its description
  await expect(page.locator("main img")).toHaveCount(0);
  await page.waitForLoadState("networkidle");
  expect(await page.evaluate(() => "hacked" in window)).toBe(false);
  expect([...hosts]).toEqual(["127.0.0.1"]);
});

test("a choice can be clicked", async ({ page }) => {
  await choose(page);
  await ask(page, "Offer me choices");
  await page.getByRole("button", { name: "Last quarter" }).click();
  await expect(said(page).last()).toContainText("Last quarter");
  await expect(answers(page).last()).toContainText("You asked: Last quarter");
});

test("Stop ends a question without an answer", async ({ page }) => {
  await choose(page);
  await ask(page, "A slow one");
  await expect(progress(page)).toContainText("Checking revenue");
  await stop(page).click();
  await expect(answers(page).getByText("Stopped", { exact: true })).toBeVisible();
  await expect(stop(page)).toBeHidden();
  await expect(page.getByText("The slow answer is ready.")).toBeHidden();
  await ask(page, "And now?");
  await expect(answers(page).last()).toContainText("You asked: And now?");
});

test("a running question survives a reload", async ({ page }) => {
  await choose(page);
  await ask(page, "Another slow one");
  await expect(progress(page)).toContainText("Checking revenue");
  await page.reload();
  await expect(page.getByRole("banner")).toContainText("CEO");
  await expect(said(page)).toHaveText([/Another slow one/]);
  await expect(progress(page)).toContainText("Checking revenue");
  await expect(stop(page)).toBeEnabled();
  await expect(answers(page)).toHaveText([/The slow answer is ready\./], { timeout: 10_000 });
  await expect(said(page)).toHaveCount(1);
  await expect(stop(page)).toBeHidden();
});

test("a person's name is hidden, also after a reload", async ({ page }) => {
  await choose(page);
  await ask(page, "What did John Smith buy?");
  const hidden = async () => {
    await expect(said(page)).toContainText("What did [NAME_1] buy?");
    await expect(page.getByText("John Smith")).toHaveCount(0);
    await expect(page.getByText("[NAME 1]")).toHaveCount(0); // also not in what a screen reader is told
    await expect(answers(page)).toContainText("You asked: What did [NAME_1] buy?");
  };
  await hidden();
  await expect(said(page)).toContainText("Private data was hidden.");
  await page.reload();
  await hidden();
  await expect(said(page)).toContainText("Private data was hidden.");
});

test("a failed question shows a code", async ({ page }) => {
  await choose(page);
  await ask(page, "Please fail");
  await expect(answers(page)).toContainText("Could not answer");
  await expect(answers(page)).toContainText(/Code: \w{6}/);
});

test("a text that is too long cannot be sent", async ({ page }) => {
  await choose(page);
  await box(page).fill("a".repeat(2001));
  await expect(page.getByText("2001 / 2000 characters, too long")).toBeVisible();
  await expect(send(page)).toBeDisabled();
  await box(page).fill("a".repeat(2000));
  await expect(send(page)).toBeEnabled();
});
