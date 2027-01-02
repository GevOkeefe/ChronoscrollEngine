import { createGame, expect, joinGame, makeCharacter, test } from "../play";
import { expectTidy } from "../tidy";

test("the Dungeon Master names the place and everyone sees it", async ({ page: host, seat }) => {
  const code = await createGame(host, "The Drowned Road");
  await host.getByRole("button", { name: "Settings" }).click();
  const settings = host.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("combobox", { name: "Dungeon Master" }).selectOption({ label: "Host (you)" });
  await settings.getByRole("button", { name: "Close" }).click();
  const player = await seat();
  await joinGame(player, code);
  await makeCharacter(player, "Bo", "Fighter", 1);

  const line = player.getByRole("group", { name: "Where the party is" });
  await expect(line).toBeHidden();
  const place = host.getByRole("group", { name: "Where the party is" });
  await expect(place).toContainText("No place set");
  await place.getByRole("button", { name: "Change the place" }).click();
  await expectTidy(host, "naming the place");
  await place.getByLabel("Name of the place").fill("the Sunken Abbey of Saint Orlan the Unwashed");
  await place.getByLabel("Kind of place").selectOption({ label: "Swamp" });
  await place.getByRole("button", { name: "Save" }).click();
  await expect(line).toContainText("The Sunken Abbey of Saint Orlan the Unwa");
  await expect(line).toContainText("swamp");
  await expect(line.getByRole("button")).toHaveCount(0);
  await expectTidy(player, "the place above the story");
});
