// User story 4: earlier chats and saved reports.
import { expect, test } from "@playwright/test";
import {
  answers, ask, box, chatList, choose, makeReport, panel, progress, reportList, said, send, sidebar, stop,
} from "./helpers";

test("an earlier chat can be opened and continued", async ({ page }) => {
  await choose(page, "CEO");
  const seeded = chatList(page).getByRole("button", { name: /^Company revenue/ });
  await seeded.click();
  await expect(said(page).first()).toContainText("How is the company doing?");
  await expect(seeded).toHaveAttribute("aria-current", "true");
  await ask(page, "And since then?");
  await expect(answers(page).last()).toContainText("You asked: And since then?");
});

test("a new report appears in the list and opens beside the chat", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await choose(page, "CEO");
  const title = await makeReport(page);
  await box(page).fill("half a question");
  const entry = reportList(page).getByRole("button", { name: title });
  await entry.click();
  await expect(panel(page).getByRole("heading", { name: title })).toBeFocused();
  await expect(panel(page).getByRole("table")).toBeVisible();
  await expect(box(page)).toHaveValue("half a question"); // the chat was not started afresh
  await panel(page).getByRole("button", { name: "Copy" }).click();
  await expect(panel(page).getByRole("status")).toHaveText("Copied");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain(`# ${title}`);
  await panel(page).getByRole("button", { name: "Close" }).click();
  await expect(panel(page)).toBeHidden();
  await expect(entry).toBeFocused();
});

test("another chat can be read while a question runs", async ({ page }) => {
  await choose(page, "CEO");
  await ask(page, "Remember this chat");
  await expect(answers(page)).toContainText("You asked: Remember this chat");
  await ask(page, "One more slow one");
  await expect(progress(page)).toContainText("Checking revenue");
  await chatList(page).getByRole("button", { name: /^Company revenue/ }).click();
  await expect(said(page).first()).toContainText("How is the company doing?");
  await expect(page.getByText('A question is still running in the chat "Remember this chat"')).toBeVisible();
  await box(page).fill("Not now");
  await expect(send(page)).toBeDisabled();
  await expect(stop(page)).toBeHidden();

  await chatList(page).getByRole("button", { name: /^Remember this chat/ }).click();
  await expect(answers(page).last()).toContainText("The slow answer is ready.", { timeout: 10_000 });
  await expect(said(page)).toHaveText([/Remember this chat/, /One more slow one/]);
  await expect(answers(page).filter({ hasText: "The slow answer is ready." })).toHaveCount(1);
});

test("a report can be opened and closed with the keyboard only", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /^CEO/ }).press("Enter");
  await expect(box(page)).toBeFocused();
  await page.keyboard.type("Create a report");
  await page.keyboard.press("Enter");
  await expect(answers(page).last()).toContainText("Saved to your reports");
  const title = await answers(page).last().getByRole("heading", { level: 3 }).innerText();
  const entry = reportList(page).getByRole("button", { name: title });
  await expect(entry).toBeVisible();
  // Back through the page from the message box to the sidebar.
  await expect(async () => {
    await page.keyboard.press("Shift+Tab");
    await expect(entry).toBeFocused({ timeout: 100 });
  }).toPass({ intervals: [0] });
  await page.keyboard.press("Enter");
  await expect(panel(page).getByRole("heading", { name: title })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(panel(page)).toBeHidden();
  await expect(entry).toBeFocused();
});

test("on a phone the lists are behind a button", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await choose(page, "CEO");
  const toggle = page.getByRole("button", { name: "Chats and reports" });
  await expect(sidebar(page)).toBeHidden();
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await page.keyboard.press("Escape");
  await expect(sidebar(page)).toBeHidden();
  await expect(toggle).toBeFocused();
  await toggle.click();
  await chatList(page).getByRole("button", { name: /^Company revenue/ }).click();
  await expect(sidebar(page)).toBeHidden();
  await expect(said(page).first()).toContainText("How is the company doing?");
});

test("on a phone the open chat in the lists leads back from a report", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await choose(page, "CEO");
  const toggle = page.getByRole("button", { name: "Chats and reports" });
  await ask(page, "Create a report");
  await expect(answers(page).last()).toContainText("Saved to your reports");
  await box(page).fill("half a question");
  await toggle.click();
  await reportList(page).getByRole("button").first().click();
  await expect(panel(page)).toBeVisible();
  await expect(box(page)).toBeHidden(); // the report covers the chat
  await toggle.click();
  await chatList(page).locator("[aria-current]").click();
  await expect(panel(page)).toBeHidden();
  await expect(box(page)).toHaveValue("half a question"); // the same chat, not opened again
});
