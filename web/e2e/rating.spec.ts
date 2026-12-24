// Spec 003, user story 3: rating an answer.
import { expect, test, type Locator, type Page } from "@playwright/test";
import { answers, ask, chatList, choose, progress } from "./helpers";

const good = (answer: Locator) => answer.getByRole("button", { name: "Good answer" });
const bad = (answer: Locator) => answer.getByRole("button", { name: "Bad answer" });
const comment = (answer: Locator) => answer.getByRole("textbox", { name: /What was wrong/ });
const sendComment = (answer: Locator) => answer.getByRole("button", { name: "Send" });

async function pressed(answer: Locator, isGood: boolean, isBad: boolean) {
  await expect(good(answer)).toHaveAttribute("aria-pressed", String(isGood));
  await expect(bad(answer)).toHaveAttribute("aria-pressed", String(isBad));
}

/** A new chat with one answer. Its words make the chat findable in the list. */
async function answered(page: Page, text: string) {
  await choose(page, "CEO");
  await page.getByRole("button", { name: "New chat" }).first().click();
  await expect(answers(page)).toHaveCount(0);
  await ask(page, text);
  await expect(answers(page).last()).toContainText(`You asked: ${text}`);
  return answers(page).first(); // stays this answer when more follow
}

/** The next click is stored by the time this resolves. */
async function stored(page: Page, click: () => Promise<void>) {
  const response = page.waitForResponse((response) => response.url().endsWith("/rating"));
  await click();
  expect((await response).status()).toBe(200);
}

test("a rating is chosen, changed and removed, and is there after reopening and reloading", async ({ page }) => {
  const answer = await answered(page, "Rate me twice");
  await pressed(answer, false, false);
  await stored(page, () => good(answer).click());
  await pressed(answer, true, false);
  await expect(good(answer).locator("svg")).toHaveAttribute("fill", "currentColor"); // not by colour alone

  // Another chat and back: the chat is loaded again.
  const open = async (name: RegExp) => chatList(page).getByRole("button", { name }).click();
  await open(/^Company revenue/);
  await expect(answers(page).first()).toContainText("The company is doing well.");
  await open(/^Rate me twice/);
  await pressed(answers(page).last(), true, false);

  await stored(page, () => bad(answers(page).last()).click());
  await pressed(answers(page).last(), false, true);
  await expect(comment(answers(page).last())).toBeVisible();
  await page.reload();
  await pressed(answers(page).last(), false, true);
  await expect(comment(answers(page).last())).toBeHidden();

  await stored(page, () => bad(answers(page).last()).click());
  await pressed(answers(page).last(), false, false);
  await page.reload();
  await pressed(answers(page).last(), false, false);
});

test("a comment can be sent after bad, and choosing good closes the field", async ({ page }) => {
  const answer = await answered(page, "Comment on me");
  await stored(page, () => bad(answer).click());
  await expect(comment(answer)).toHaveAttribute("maxlength", "1000");
  await expect(sendComment(answer)).toBeDisabled();
  await stored(page, () => good(answer).click());
  await expect(comment(answer)).toBeHidden();

  await stored(page, () => bad(answer).click());
  await comment(answer).fill("The wrong month");
  const request = page.waitForRequest((request) => request.url().endsWith("/rating"));
  await stored(page, () => sendComment(answer).click());
  expect((await request).postDataJSON()).toEqual({ rating: "bad", comment: "The wrong month" });
  await expect(answer).toContainText("Thank you");
  await expect(comment(answer)).toBeHidden();
  await expect(bad(answer)).toBeFocused();
  await pressed(answer, false, true);
});

test("if storing fails, the earlier state comes back and the comment is kept", async ({ page }) => {
  const answer = await answered(page, "Break my rating");
  await stored(page, () => good(answer).click());
  const down = (route: any) => route.fulfill({ status: 503, json: { message: "Storage is not working." } });
  await page.route("**/rating", down);
  await bad(answer).click();
  await expect(answer.getByRole("alert")).toHaveText("Your rating was not saved. Storage is not working.");
  await pressed(answer, true, false);
  await expect(comment(answer)).toBeHidden();

  await page.unroute("**/rating");
  await stored(page, () => bad(answer).click());
  await expect(answer.getByRole("alert")).toBeHidden();
  await comment(answer).fill("Keep these words");
  await page.route("**/rating", down);
  await sendComment(answer).click();
  await expect(answer.getByRole("alert")).toContainText("not saved");
  await expect(comment(answer)).toHaveValue("Keep these words");
  await expect(answer).not.toContainText("Thank you");
  await pressed(answer, false, true);
});

test("an answer can be rated with the keyboard while another question runs", async ({ page }) => {
  const answer = await answered(page, "Keyboard rating");
  await ask(page, "A slow one");
  await expect(progress(page)).toBeVisible();
  await stored(page, () => bad(answer).press("Enter"));
  await expect(bad(answer)).toBeFocused();
  await page.keyboard.press("Tab"); // the field
  await page.keyboard.type("Too short");
  await page.keyboard.press("Tab"); // Send
  await stored(page, () => page.keyboard.press("Enter"));
  await expect(answer).toContainText("Thank you");
  await stored(page, () => good(answer).press("Space"));
  await pressed(answer, true, false);
  await expect(answers(page).last()).toContainText("The slow answer is ready.", { timeout: 10_000 });
  await pressed(answer, true, false);
});

test("a question back and a failure cannot be rated, also after reopening", async ({ page }) => {
  await choose(page, "CEO");
  await page.getByRole("button", { name: "New chat" }).first().click();
  await expect(answers(page)).toHaveCount(0);
  await ask(page, "Give me choices");
  await expect(answers(page).last()).toContainText("Which period do you mean?");
  await ask(page, "Now fail");
  await expect(answers(page).last()).toContainText("Could not answer");
  const rating = page.getByRole("button", { name: /^(Good|Bad) answer$/ });
  await expect(rating).toHaveCount(0);
  await page.reload();
  await expect(answers(page)).toHaveCount(2);
  await expect(rating).toHaveCount(0);
});
