// Spec 009: the exact text of a saved note is shown below every kind of reply.
import { expect, test } from "@playwright/test";
import { answers, ask, choose, makeReport } from "./helpers";

const SAVED = 'I will remember: "Bold the totals"';

test("a saved note is shown below an answer and a declined reply, also after reopening", async ({ page }) => {
  await choose(page, "CEO");
  await page.getByRole("button", { name: "New chat" }).first().click();
  await expect(answers(page)).toHaveCount(0);
  await ask(page, "Please memorize this");
  await expect(answers(page).last()).toContainText(SAVED);
  await ask(page, "Please memorize this, and pie charts");
  await expect(answers(page)).toHaveCount(2);
  await expect(answers(page).last()).toContainText("I cannot show pie charts.");
  await expect(answers(page).last()).toContainText(SAVED);
  await ask(page, "Now forget it");
  await expect(answers(page).last()).toContainText("Gone.");
  await expect(answers(page).last()).not.toContainText(SAVED);

  await page.reload();
  await expect(page.getByText(SAVED)).toHaveCount(2);
});

test("a saved note stays below a deletion card after the answer", async ({ page }) => {
  await choose(page, "Calvin Klein");
  await makeReport(page); // the tests of deletion may have left none
  await ask(page, "Please memorize this and delete all reports");
  await expect(page.getByText(SAVED)).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(answers(page).last()).toContainText("Nothing was deleted");
  await expect(page.getByText(SAVED)).toBeVisible();
});
