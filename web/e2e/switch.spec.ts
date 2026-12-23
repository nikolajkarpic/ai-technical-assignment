// User story 2: each executive sees only their own.
import { expect, test, type Page } from "@playwright/test";
import { answers, ask, box, chatList, choose, progress, reportList, said, sidebar, stop } from "./helpers";

const menu = (page: Page) => page.getByRole("banner").getByRole("button", { name: /^Executive:/ });

async function switchTo(page: Page, name: string) {
  await menu(page).click();
  await page.getByRole("menuitemradio", { name: new RegExp(`^${name}`) }).click();
  await expect(menu(page)).toContainText(name);
}

test("switching shows only the other's lists and a new chat", async ({ page }) => {
  await choose(page, "CEO");
  await expect(chatList(page).getByRole("button", { name: /^Company revenue/ })).toBeVisible();
  await chatList(page).getByRole("button", { name: /^Company revenue/ }).click();
  await expect(answers(page).first()).toContainText("The company is doing well.");

  await menu(page).click();
  await expect(page.getByRole("menu")).toContainText("Demo: this is not a login.");
  await expect(page.getByRole("menuitemradio", { name: /^CEO.*All brands/ })).toBeChecked();
  await expect(page.getByRole("menuitemradio", { name: /^Diesel manager.*Diesel$/ })).not.toBeChecked();
  await page.keyboard.press("Escape");

  await switchTo(page, "Diesel manager");
  await expect(chatList(page).getByRole("button", { name: /^Diesel jeans/ })).toBeVisible();
  await expect(sidebar(page).getByText(/Company/)).toHaveCount(0);
  await expect(page.getByRole("article")).toHaveCount(0);
  await expect(box(page)).toBeVisible();

  await page.reload();
  await expect(menu(page)).toContainText("Diesel manager");
  await expect(reportList(page).or(sidebar(page).getByText("No saved reports yet."))).toBeVisible();

  const other = await page.context().newPage();
  await other.goto("/");
  await expect(other.getByText("Choose who you are.")).toBeVisible();
});

test("a running question stays with who asked it", async ({ page }) => {
  await choose(page, "CEO");
  await ask(page, "A slow one for the CEO");
  await expect(progress(page)).toContainText("Checking revenue");

  await switchTo(page, "Diesel manager");
  await expect(progress(page)).toBeHidden();
  await expect(stop(page)).toBeHidden();
  await ask(page, "Me first");
  await expect(answers(page)).toContainText("You asked: Me first");
  await expect(page.getByText(/slow one/i)).toHaveCount(0);

  // It went on, and its answer is in the CEO's chat, which the list names after the question.
  await switchTo(page, "CEO");
  await expect(page.getByRole("article")).toHaveCount(0);
  const chat = chatList(page).getByRole("button", { name: /^A slow one for the CEO/ });
  await expect(async () => {
    await page.reload();
    await expect(chat).toBeVisible({ timeout: 1000 });
  }).toPass({ timeout: 15_000 });
  await chat.click();
  await expect(said(page)).toHaveText([/A slow one for the CEO/]);
  await expect(answers(page)).toHaveText([/The slow answer is ready\./]);
});
