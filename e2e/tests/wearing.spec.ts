import { act, createGame, expect, makeCharacter, test } from "../play";
import { expectTidy } from "../tidy";

test("armor counts only while it is worn, and in a fight only the shield can change", async ({ page }) => {
  await createGame(page, "The Armory");
  // A paladin's Dexterity gets one of the lowest rolls. With 18 in it, ring mail would add nothing.
  await makeCharacter(page, "Ada", "Paladin", 5);
  const armorClass = page.locator(".stat", { hasText: "Armor" }).locator("strong");
  const dressed = Number(await armorClass.textContent());

  await page.getByRole("tab", { name: "Bag" }).click();
  const worn = page.getByRole("list", { name: "Worn" });
  const suit = worn.getByRole("listitem").filter({ hasText: "Armor:" });
  await expect(suit).toHaveCount(1); // new characters start dressed
  await expectTidy(page, "bag");
  const button = suit.getByRole("button", { name: /^Take off/ });
  const name = (await button.getAttribute("aria-label"))!.replace("Take off: ", "");
  await button.click();
  await expect(suit).toHaveCount(0);
  await expect.poll(async () => Number(await armorClass.textContent())).toBeLessThan(dressed);

  await page.getByRole("button", { name: `Put on: ${name}` }).click();
  await expect(suit).toHaveCount(1);
  await expect(armorClass).toHaveText(String(dressed));

  await act(page, "I explore the passage.");
  await expect(page.getByRole("region", { name: "Combat" })).toBeVisible();
  await expect(page.getByText("In a fight only a shield can be put on or away")).toBeVisible();
  await expect(page.getByRole("button", { name: `Take off: ${name}` })).toHaveCount(0);
  await expectTidy(page, "bag in a fight");
});
