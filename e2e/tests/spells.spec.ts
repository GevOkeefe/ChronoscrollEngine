import { act, createGame, expect, makeCharacter, story, test } from "../play";
import { expectTidy } from "../tidy";

test("a Cleric's Bless shows on the page and in the dice", async ({ page }) => {
  await createGame(page, "The Quiet Chapel");
  await makeCharacter(page, "Mira", "Cleric", 5);
  await act(page, "I explore the passage.");
  const fight = page.getByRole("region", { name: "Combat" });
  await expect(fight).toBeVisible();

  const kind = page.getByLabel("Action type");
  const go = page.getByRole("button", { name: "Take action" });
  const held = page.getByText("Concentrating on Bless");
  const turn = async () => {
    const before = await story(page).count();
    await go.click();
    await expect(story(page)).toHaveCount(before + 1);
  };
  const blessedRoll = page.locator(".dice-log li", { hasText: /attacks Goblin.*\+ [1-4] bless =/ });
  // A goblin's blow may break the concentration before the strike; then it is cast again.
  for (let round = 0; round < 6 && await blessedRoll.count() === 0; round++) {
    if (!await held.isVisible()) {
      await kind.selectOption({ label: "Cast a spell" });
      await page.getByLabel("Spell", { exact: true }).selectOption({ label: "Bless" });
      await expect(page.getByText("+1d4 to attack rolls")).toBeVisible();
      await expectTidy(page, "casting bless");
      await turn();
      if (await held.isVisible()) await expectTidy(page, "blessed");
      continue;
    }
    await kind.selectOption({ label: "Attack" });
    await turn();
  }
  await expect(blessedRoll.first()).toBeVisible();

  if (await held.isVisible()) {
    await page.getByRole("button", { name: "Stop concentrating on Bless" }).click();
    await expect(held).toBeHidden();
  }
});

test("a Sorcerer lets the server cast Shield", async ({ page }) => {
  await createGame(page, "The Quiet Tower");
  await makeCharacter(page, "Ilse", "Sorcerer", 5);
  await page.getByRole("tab", { name: "Spells" }).click();
  const box = page.getByLabel(/Cast Shield when it would stop a hit/);
  await expect(box).not.toBeChecked();
  await box.click(); // the tick appears once the server has agreed
  await expect(box).toBeChecked();
  await expectTidy(page, "shield switched on");
  await page.reload();
  await page.getByRole("tab", { name: "Spells" }).click();
  await expect(box).toBeChecked();

  await page.getByLabel("Action type").selectOption({ label: "Cast a spell" });
  await page.getByLabel("Spell", { exact: true }).selectOption({ label: "Shield" });
  await expect(page.getByText("Shield is a reaction.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Take action" })).toBeDisabled();
  await expectTidy(page, "shield is not cast as an action");
});
