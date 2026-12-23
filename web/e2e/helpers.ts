import { expect, type Page } from "@playwright/test";

export const box = (page: Page) => page.getByRole("textbox", { name: "Your question" });
export const send = (page: Page) => page.getByRole("button", { name: "Send" });
export const stop = (page: Page) => page.getByRole("button", { name: "Stop", exact: true });
export const progress = (page: Page) => page.getByRole("list", { name: "Progress" });
export const said = (page: Page) => page.getByRole("article").filter({ hasText: "You:" });
export const answers = (page: Page) => page.getByRole("article").filter({ hasText: "Assistant:" });
export const sidebar = (page: Page) => page.getByRole("navigation", { name: "Chats and reports" });
export const chatList = (page: Page) => sidebar(page).getByRole("list", { name: "Chats" });
export const reportList = (page: Page) => sidebar(page).getByRole("list", { name: "Reports" });
export const panel = (page: Page) => page.getByRole("complementary");

export async function choose(page: Page, name = "CEO") {
  await page.goto("/");
  await page.getByRole("button", { name: new RegExp(`^${name}`) }).click();
  await expect(box(page)).toBeVisible();
}

export async function ask(page: Page, text: string) {
  await box(page).fill(text);
  await box(page).press("Enter");
}

/** Saves a report, so that a test does not depend on what others left. Returns its title. */
export async function makeReport(page: Page) {
  await ask(page, "Create a report");
  await expect(answers(page).last()).toContainText("Saved to your reports");
  const title = await answers(page).last().getByRole("heading", { level: 3 }).innerText();
  await expect(reportList(page).getByRole("button", { name: title })).toBeVisible();
  return title;
}
