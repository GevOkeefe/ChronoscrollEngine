import { act, createGame, expect, makeCharacter, story, test } from "../play";
import { expectTidy } from "../tidy";

test("a Warlock swaps a spell and casts the new one", async ({ page }) => {
  await createGame(page, "The Old Bargain");
  await makeCharacter(page, "Morr", "Warlock", 5);
  await page.getByRole("tab", { name: "Spells" }).click();
  const swap = page.locator("details.swap");
  await expect(swap).toHaveCount(1); // no invocation is chosen yet
  await swap.getByText("Swap a spell").click();
  await expectTidy(page, "swapping a spell");

  const learn = swap.getByLabel("Learn instead");
  const names = await learn.locator("option").allTextContents();
  const wanted = names.find((name) => /\(level [123]\)/.test(name)) ?? "";
  await swap.getByLabel("Give up").selectOption({ index: 1 });
  await learn.selectOption({ label: wanted });
  await swap.getByRole("button", { name: "Swap" }).click();
  await expect(swap).toHaveCount(0);
  const spell = wanted.replace(/ \(.*/, "");
  await expect(page.locator(".spells li", { hasText: spell }).first()).toBeVisible();
  await page.reload(); // it is kept, and spent for this level
  await page.getByRole("tab", { name: "Spells" }).click();
  await expect(page.locator(".spells li", { hasText: spell }).first()).toBeVisible();
  await expect(swap).toHaveCount(0);

  const panel = page.getByLabel("Choose your features", { exact: true });
  await panel.getByRole("radio", { name: /Pact of the Blade/ }).check();
  await panel.getByRole("button", { name: "Choose for good" }).click();
  await panel.getByRole("checkbox", { name: /Thief of Five Fates/ }).check();
  await panel.getByRole("checkbox", { name: /Mire the Mind/ }).check();
  await panel.getByRole("checkbox", { name: /Sign of Ill Omen/ }).check();
  await panel.getByRole("button", { name: "Choose for good" }).click();
  await expect(page.locator(".spells li", { hasText: "once a day" })).toHaveCount(3);
  await expect(swap.getByText("Swap an invocation")).toBeVisible();
  await expectTidy(page, "spells of invocations");

  await act(page, "I explore the old road");
  const before = await story(page).count();
  await page.getByRole("button", { name: "Cast Bane" }).click();
  await page.getByRole("button", { name: "Take action" }).click();
  await expect(story(page)).toHaveCount(before + 1);
  await expect(page.locator(".dice-log li", { hasText: "Morr casts Bane" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Cast Bane" })).toHaveCount(0);
});
