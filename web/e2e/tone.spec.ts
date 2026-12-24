// Spec 007: the tone panel.
import { expect, test, type Page } from "@playwright/test";
import { choose, makeReport, panel, reportList } from "./helpers";

const toneButton = (page: Page) => page.getByRole("button", { name: "Tone", exact: true });
const heading = (page: Page) => panel(page).getByRole("heading", { name: "Tone", exact: true });
const company = (page: Page) => panel(page).getByRole("region", { name: "Company tone" });
const personal = (page: Page) => panel(page).getByRole("region", { name: "My tone" });
const field = (page: Page) => company(page).getByRole("textbox", { name: "Company tone" });
const save = (page: Page) => company(page).getByRole("button", { name: "Save" });
const builtIn = (page: Page) => company(page).getByRole("button", { name: "Use built-in" });
const myField = (page: Page) => personal(page).getByRole("textbox", { name: "My tone" });
const mySave = (page: Page) => personal(page).getByRole("button", { name: "Save" });
const remove = (page: Page) => personal(page).getByRole("button", { name: "Remove" });
const close = (page: Page) => panel(page).getByRole("button", { name: "Close" });
// The first status line of a part is the one for saving, the second the one for the preview.
const done = (page: Page) => company(page).getByRole("status").first();
const myDone = (page: Page) => personal(page).getByRole("status").first();
const preview = (page: Page) => company(page).getByRole("button", { name: "Preview" });
const history = (page: Page) => company(page).getByText("History", { exact: true });
const versions = (page: Page) => company(page).getByRole("list", { name: "Company tone versions" }).getByRole("listitem");
const EXAMPLE = "Example with made-up figures";
const LIVE = "is now live for everyone without a personal tone.";

async function open(page: Page, name = "CEO") {
  await choose(page, name);
  await toneButton(page).click();
  await expect(heading(page)).toBeFocused();
}

async function switchTo(page: Page, name: string) {
  await page.getByRole("button", { name: /Executive:/ }).click();
  await page.getByRole("menuitemradio", { name: new RegExp(`^${name}`) }).click();
}

// Tones are kept for all tests, so each starts and ends with none.
async function reset({ page, baseURL }: { page: Page; baseURL?: string }) {
  for (const path of ["ceo/tone/company", "ceo/tone/personal", "diesel_manager/tone/personal"]) {
    const answer = await page.request.post(`/api/agent/${path}`, {
      headers: { origin: baseURL! },
      data: { text: null },
    });
    expect(answer.status()).toBe(200);
  }
}
test.beforeEach(reset);
test.afterEach(reset);

test("the CEO changes the company tone, a manager reads it, and the CEO goes back to the built-in one", async ({ page }) => {
  await open(page);
  await expect(panel(page)).toContainText("Your replies now use the built-in tone.");
  await expect(panel(page)).toContainText("Everyone can read this. Do not include results.");
  await expect(save(page)).toBeDisabled();
  await expect(builtIn(page)).toBeHidden();
  await expect(field(page)).toHaveAttribute("maxlength", "500");
  await field(page).fill("**Warm** and direct.");
  await expect(panel(page)).toContainText("20/500");
  await save(page).click();
  await expect(done(page)).toHaveText(`The new company tone ${LIVE}`);
  await expect(panel(page)).toContainText("Your replies now use the company tone.");

  await switchTo(page, "Diesel");
  await expect(panel(page)).toHaveCount(0);
  await toneButton(page).click();
  await expect(panel(page)).toContainText("**Warm** and direct."); // as typed, not as Markdown
  await expect(field(page)).toHaveCount(0);
  await expect(save(page)).toHaveCount(0);
  await expect(builtIn(page)).toHaveCount(0);

  await switchTo(page, "CEO");
  await toneButton(page).click();
  await expect(field(page)).toHaveValue("**Warm** and direct.");
  await builtIn(page).click();
  await expect(done(page)).toHaveText(`The built-in tone ${LIVE}`);
  await expect(field(page)).toHaveValue("");
  await expect(field(page)).toBeFocused();
  await expect(builtIn(page)).toBeHidden();

  await switchTo(page, "Diesel");
  await toneButton(page).click();
  await expect(panel(page)).toContainText("No company tone is set, so the built-in tone is used.");
});

test("a refused text and a failing save show the reason and keep the text", async ({ page }) => {
  await open(page);
  await field(page).fill("Write the way John Smith talks.");
  await save(page).click();
  await expect(panel(page).getByRole("alert")).toContainText("Names of people");
  await expect(field(page)).toHaveValue("Write the way John Smith talks.");
  await expect(done(page)).toBeEmpty();

  const message = "Your chats and reports cannot be reached right now.";
  await page.route("**/tone/company", (route) => route.fulfill({ status: 503, json: { message } }));
  await field(page).fill("Keep these words.");
  await save(page).click();
  await expect(panel(page).getByRole("alert")).toHaveText(message);
  await expect(field(page)).toHaveValue("Keep these words.");

  await page.unroute("**/tone/company");
  await save(page).click();
  await expect(done(page)).toContainText(LIVE);
  await expect(panel(page).getByRole("alert")).toHaveCount(0);
});

test("a manager sets, reloads and removes a personal tone", async ({ page }) => {
  await open(page, "Diesel");
  await expect(mySave(page)).toBeDisabled();
  await expect(remove(page)).toBeHidden();
  await expect(myField(page)).toHaveAttribute("maxlength", "500");
  await myField(page).fill("keep it brief and plain.");
  await expect(personal(page)).toContainText("24/500");
  await mySave(page).click();
  await expect(myDone(page)).toHaveText("Your tone applies from the next message in all of your chats.");
  await expect(panel(page)).toContainText("Your replies now use your personal tone.");

  await page.reload();
  await toneButton(page).click();
  await expect(myField(page)).toHaveValue("keep it brief and plain.");
  await expect(panel(page)).toContainText("Your replies now use your personal tone.");
  await remove(page).click();
  await expect(myDone(page)).toHaveText("Your personal tone is removed. The built-in tone applies again from your next message.");
  await expect(panel(page)).toContainText("Your replies now use the built-in tone.");
  await expect(myField(page)).toHaveValue("");
  await expect(myField(page)).toBeFocused();
  await expect(remove(page)).toBeHidden();
});

test("a CEO with a personal tone is told so, unsaved text survives, and a save is sent only once", async ({ page }) => {
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  let posts = 0;
  await page.route("**/tone/company", async (route) => {
    posts++;
    await held;
    await route.continue();
  });
  await open(page);
  await field(page).fill("formal and calm.");
  await myField(page).fill("keep it brief.");
  await mySave(page).click();
  await expect(myDone(page)).toContainText("in all of your chats");
  await expect(field(page)).toHaveValue("formal and calm.");

  await myField(page).fill("not saved yet.");
  await save(page).press("Enter");
  await expect(save(page)).toHaveAttribute("aria-disabled", "true");
  await page.keyboard.press("Enter");
  await expect(save(page)).toBeFocused();
  release();
  await expect(done(page)).toContainText("you will not see it in your own replies");
  await expect(panel(page)).toContainText("Your replies now use your personal tone.");
  await expect(myField(page)).toHaveValue("not saved yet.");
  expect(posts).toBe(1);

  await remove(page).click();
  await expect(myDone(page)).toContainText("The company tone applies again");
  await expect(panel(page)).toContainText("Your replies now use the company tone.");
});

test("a late answer for another executive does not show", async ({ page }) => {
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route("**/agent/ceo/tone", async (route) => {
    await held;
    await route.fulfill({ json: { personal: null, company: null, can_change_company: true } });
  });
  await open(page);
  await switchTo(page, "Diesel");
  await expect(panel(page)).toHaveCount(0);
  await toneButton(page).click();
  await expect(panel(page)).toContainText("No company tone is set");
  const late = page.waitForResponse("**/agent/ceo/tone");
  release();
  await late;
  await expect(panel(page)).toContainText("No company tone is set");
  await expect(field(page)).toHaveCount(0);
});

test("the tone panel and a report replace each other", async ({ page }) => {
  await choose(page);
  const title = await makeReport(page);
  const entry = reportList(page).getByRole("button", { name: title });
  await entry.click();
  await expect(panel(page)).toContainText(title);
  await toneButton(page).click();
  await expect(panel(page)).toHaveCount(1);
  await expect(heading(page)).toBeFocused();
  await entry.click();
  await expect(panel(page)).toHaveCount(1);
  await expect(panel(page).getByRole("heading", { level: 2 })).toHaveText(title);
  await expect(toneButton(page)).toHaveAttribute("aria-expanded", "false");
});

test("everything works with the keyboard, and closing returns the focus to the button", async ({ page }) => {
  await choose(page);
  await toneButton(page).press("Enter");
  await expect(heading(page)).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(panel(page)).toHaveCount(0);
  await expect(toneButton(page)).toBeFocused();

  await page.keyboard.press("Space");
  await expect(heading(page)).toBeFocused();
  await expect(field(page)).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(close(page)).toBeFocused();
  await page.keyboard.press("Tab"); // the scrolling part
  await page.keyboard.press("Tab");
  await expect(myField(page)).toBeFocused();
  await page.keyboard.press("Tab"); // Preview and Save are disabled while the field is empty
  await expect(field(page)).toBeFocused();
  await page.keyboard.type("Calm and clear.");
  await page.keyboard.press("Tab");
  await expect(preview(page)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(company(page)).toContainText(EXAMPLE);
  await expect(preview(page)).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(save(page)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(done(page)).toContainText(LIVE);
  await expect(save(page)).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(builtIn(page)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(done(page)).toContainText("The built-in tone");
  await expect(field(page)).toBeFocused();
  await history(page).press("Enter");
  await company(page).getByRole("button", { name: /^Restore version/ }).first().press("Enter");
  await expect(done(page)).toContainText("is restored and is now live");
  await close(page).press("Enter");
  await expect(panel(page)).toHaveCount(0);
  await expect(toneButton(page)).toBeFocused();
});

test("the CEO restores an earlier tone from the history", async ({ page }) => {
  await open(page);
  await field(page).fill("first and formal.");
  await save(page).click();
  await expect(done(page)).toContainText(LIVE);
  await history(page).click();
  await expect(versions(page).first()).toContainText("first and formal.");
  await expect(versions(page).first()).toContainText("Live");
  await expect(versions(page).first().getByRole("button")).toHaveCount(0);
  const first = (await versions(page).first().innerText()).match(/Version (\d+)/)![1];

  await field(page).fill("second and relaxed.");
  await save(page).click();
  await expect(versions(page).first()).toContainText("second and relaxed.");
  await builtIn(page).click();
  await expect(versions(page).first()).toContainText("Built-in tone");

  await company(page).getByRole("button", { name: `Restore version ${first}`, exact: true }).click();
  await expect(done(page)).toContainText(`Version ${first} is restored and is now live`);
  await expect(versions(page).first()).toContainText(`restored from ${first}`);
  await expect(versions(page).first()).toContainText("Live");
  await expect(field(page)).toHaveValue("first and formal.");
  await expect(panel(page)).toContainText("Your replies now use the company tone.");

  // Text that is not saved survives a restore, and the status line says so.
  await field(page).fill("not saved yet.");
  await versions(page).filter({ hasText: "second and relaxed." }).first().getByRole("button").click();
  await expect(done(page)).toContainText("The field still has your unsaved text.");
  await expect(versions(page).first()).toContainText("second and relaxed.");
  await expect(field(page)).toHaveValue("not saved yet.");

  // Messages about an earlier step go away: a refusal after a restore, and which tone applies after another change.
  await field(page).fill("Write like Warren Buffett.");
  await save(page).click();
  await expect(company(page).getByRole("alert")).toBeVisible();
  await company(page).getByRole("button", { name: `Restore version ${first}`, exact: true }).click();
  await expect(done(page)).toContainText(`Version ${first} is restored`);
  await expect(company(page).getByRole("alert")).toHaveCount(0);
  await myField(page).fill("mine for now.");
  await mySave(page).click();
  await expect(myDone(page)).toContainText("Your tone applies");
  await expect(done(page)).toBeEmpty();
  await remove(page).click();
  await expect(myDone(page)).toContainText("The company tone applies again");
  await versions(page).filter({ hasText: "second and relaxed." }).first().getByRole("button").click();
  await expect(done(page)).toContainText("is restored and is now live");
  await expect(myDone(page)).toBeEmpty();

  await switchTo(page, "Diesel");
  await toneButton(page).click();
  await expect(panel(page)).toContainText("second and relaxed.");
  await expect(panel(page).getByText("History", { exact: true })).toHaveCount(0);
});

test("a preview shows both tones, saves nothing and goes away when the text changes", async ({ page }) => {
  await open(page, "Diesel");
  const button = personal(page).getByRole("button", { name: "Preview" });
  await expect(button).toBeDisabled();
  await myField(page).fill("keep it brief.");
  await button.click();
  await expect(personal(page)).toContainText(EXAMPLE);
  await expect(personal(page).getByRole("heading", { name: "Current tone" })).toBeVisible();
  await expect(personal(page).getByRole("heading", { name: "New tone" })).toBeVisible();
  await expect(personal(page)).toContainText("Said this way: keep it brief.");
  await expect(personal(page).locator("strong", { hasText: "$48,200" })).toHaveCount(2); // as Markdown
  await expect(panel(page)).toContainText("Your replies now use the built-in tone.");

  await myField(page).fill("keep it calm.");
  await expect(personal(page)).not.toContainText(EXAMPLE);
  await expect(personal(page)).not.toContainText("Said this way");
});

test("a preview that fails or is still loading does not stop Save", async ({ page }) => {
  await open(page);
  await field(page).fill("fail in style.");
  await preview(page).click();
  await expect(company(page).getByRole("alert")).toContainText("The preview is not available right now");
  await save(page).click();
  await expect(done(page)).toContainText(LIVE);

  let posts = 0;
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route("**/tone/preview", async (route) => {
    const late = ++posts === 1;
    if (late) await held;
    // The first request is aborted by the page, so it may be gone.
    await route.fulfill({ json: { current: "Old.", new: late ? "Late answer." : "Fresh answer." } }).catch(() => {});
  });
  await field(page).fill("slow words.");
  await preview(page).click();
  await expect(preview(page)).toHaveAttribute("aria-disabled", "true");
  await preview(page).press("Enter"); // no second request
  const aborted = page.waitForEvent("requestfailed", (request) => request.url().endsWith("/tone/preview"));
  await field(page).fill("other words.");
  await aborted; // so the late answer cannot arrive
  await preview(page).click();
  await expect(company(page)).toContainText("Fresh answer.");
  release();
  await field(page).press("End"); // the text is the same, so the preview stays
  await expect(company(page)).not.toContainText("Late answer.");
  expect(posts).toBe(2);

  await page.unroute("**/tone/preview");
  await page.route("**/tone/preview", () => {}); // never answers
  await field(page).fill("still loading.");
  await preview(page).click();
  await expect(company(page)).toContainText("Making the preview");
  await save(page).click();
  await expect(done(page)).toContainText(LIVE);
  await expect(company(page)).not.toContainText("Making the preview");
});

test("on a small screen the button fits and the panel covers the chat", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  await open(page);
  await expect(toneButton(page)).toBeInViewport({ ratio: 1 });
  await expect(page.getByRole("button", { name: /Executive:/ })).toBeInViewport({ ratio: 1 });
  await expect(page.getByRole("textbox", { name: "Your question" })).toBeHidden();
  await page.getByRole("button", { name: "New chat" }).first().click();
  await expect(panel(page)).toHaveCount(0);
});
