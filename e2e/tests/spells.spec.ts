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
