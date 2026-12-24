// Spec 003, user story 5: the offer to always use a style that is asked for again and again.
import { expect, test } from "@playwright/test";
import { answers, ask, choose } from "./helpers";

test("the third request brings the offer once, also after reopening", async ({ page }) => {
  await choose(page, "CEO");
  await page.getByRole("button", { name: "New chat" }).first().click();
  await expect(answers(page)).toHaveCount(0);
  const offer = page.getByText("You often ask for tables. Should I always use them? Just say yes.");
  for (const number of [1, 2, 3]) {
    await expect(offer).toHaveCount(0);
    await ask(page, `Offer me columns ${number}`);
    await expect(answers(page)).toHaveCount(number);
    await expect(answers(page).last().getByRole("button", { name: "Good answer" })).toBeVisible();
  }
  await expect(offer).toHaveCount(1);
  await expect(answers(page).last()).toContainText("Just say yes.");

  await page.reload();
  await expect(answers(page)).toHaveCount(3);
  await expect(offer).toHaveCount(1);
  await expect(answers(page).last()).toContainText("Just say yes.");
});
