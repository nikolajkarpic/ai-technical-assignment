// User story 3: reports are deleted only after a clear confirmation.
import { expect, test, type Page } from "@playwright/test";
import { answers, ask, box, choose, makeReport, panel, reportList, sidebar } from "./helpers";

const card = (page: Page) => page.getByRole("main").getByRole("region", { name: /^Delete \d+ reports?\?$/ });
const confirm = (page: Page) => card(page).getByRole("button", { name: "Confirm" });
const cancel = (page: Page) => card(page).getByRole("button", { name: "Cancel" });
const listed = (page: Page, title: string) => reportList(page).getByRole("button", { name: title });
const CANCELLED = "Cancelled. Nothing was deleted.";

async function askToDelete(page: Page) {
  await ask(page, "Please delete all my reports");
  await expect(card(page)).toBeFocused();
  await expect(card(page)).toContainText("This is permanent.");
}

test("Cancel, a reload and a new message delete nothing", async ({ page }) => {
  await choose(page, "Diesel manager");
  const title = await makeReport(page);

  await askToDelete(page);
  const entry = card(page).getByRole("listitem").filter({ hasText: title });
  await expect(entry).toContainText(/\d:\d\d/); // when it was saved: versions of a report share its title
  await cancel(page).click();
  await expect(answers(page).last()).toContainText(CANCELLED);
  await expect(card(page)).toBeHidden();
  await expect(box(page)).toBeFocused();
  await expect(listed(page, title)).toBeVisible();

  await askToDelete(page);
  await page.reload();
  await expect(answers(page).last()).toContainText(CANCELLED);
  await expect(card(page)).toBeHidden();
  await expect(listed(page, title)).toBeVisible();

  await askToDelete(page);
  await ask(page, "Never mind that");
  await expect(answers(page).last()).toContainText("You asked: Never mind that");
  await expect(card(page)).toBeHidden();
  await expect(answers(page).nth(-2)).toContainText(CANCELLED);
  await expect(listed(page, title)).toBeVisible();
});

test("a report saved before the list stays mentioned, unless it was deleted", async ({ page }) => {
  await choose(page, "Diesel manager");
  const saveAndDelete = async () => {
    await ask(page, "Save the figures, then delete all my reports");
    await expect(card(page)).toBeFocused();
    await expect(page.getByRole("main")).toContainText("Saved to your reports");
  };

  await saveAndDelete();
  await cancel(page).click();
  await expect(answers(page).last()).toContainText(CANCELLED);
  await expect(answers(page).last()).toContainText("Saved to your reports");

  await saveAndDelete();
  await ask(page, "Never mind that");
  await expect(answers(page).last()).toContainText("You asked: Never mind that");
  await expect(answers(page).nth(-2)).toContainText(CANCELLED);
  await expect(answers(page).nth(-2)).toContainText("Saved to your reports");

  await saveAndDelete();
  await confirm(page).click();
  await expect(answers(page).last()).toContainText(/Deleted \d+ reports?\./);
  await expect(answers(page).last()).not.toContainText("Saved to your reports");
});

test("Confirm deletes what was listed, and an open report closes", async ({ page }) => {
  await choose(page, "Diesel manager");
  const title = await makeReport(page);
  await askToDelete(page);
  // Reading a report leaves the list waiting.
  await listed(page, title).click();
  await expect(panel(page).getByRole("heading", { name: title })).toBeVisible();
  await confirm(page).click();
  await expect(answers(page).last()).toContainText(/Deleted \d+ reports?\./);
  await expect(panel(page)).toBeHidden();
  await expect(sidebar(page).getByText("No saved reports yet.")).toBeVisible();
  await expect(box(page)).toBeFocused();
});

test("more than 10 reports need the number", async ({ page }) => {
  await choose(page, "Calvin Klein manager");
  await askToDelete(page);
  const count = await card(page).getByRole("listitem").count();
  expect(count).toBeGreaterThan(10);
  const number = card(page).getByRole("textbox", { name: `Type ${count} to confirm` });
  await expect(confirm(page)).toBeDisabled();
  await number.fill(String(count - 1));
  await expect(confirm(page)).toBeDisabled();
  await number.press("Enter");
  await expect(card(page)).toBeVisible();

  // A lost connection leaves the card usable.
  await page.route("**/deletions/*", (route) => route.abort(), { times: 1 });
  await number.fill(String(count));
  await confirm(page).click();
  await expect(card(page).getByRole("alert")).toContainText("cannot be reached");
  await expect(confirm(page)).toBeEnabled();

  await confirm(page).click();
  await expect(answers(page).last()).toContainText(`Deleted ${count} reports.`);
  await expect(sidebar(page).getByText("No saved reports yet.")).toBeVisible();
});
