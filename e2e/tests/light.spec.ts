import { createGame, expect, joinGame, makeCharacter, test } from "../play";
import { expectTidy } from "../tidy";

test("the party puts its light out in a mine, and a bag of tricks sends help", async ({ page: host, seat }) => {
  const code = await createGame(host, "The Lightless Mine");
  await host.getByRole("button", { name: "Settings" }).click();
  const settings = host.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("combobox", { name: "Dungeon Master" }).selectOption({ label: "Host (you)" });
  await settings.getByRole("button", { name: "Close" }).click();
  const player = await seat();
  await joinGame(player, code);
  await makeCharacter(player, "Bo", "Fighter", 5);

  const place = host.getByRole("group", { name: "Where the party is" });
  await place.getByRole("button", { name: "Change the place" }).click();
  await place.getByLabel("Name of the place").fill("the Lower Galleries of the Old Silver Mine");
  await place.getByLabel("Kind of place").selectOption({ label: "Underground" });
  await place.getByRole("button", { name: "Save" }).click();
  const line = player.getByRole("group", { name: "Where the party is" });
  await expect(line).toContainText("dark");
  await expect(line).toContainText("Bo has a light");
  await expectTidy(player, "a light in the dark");
  await line.getByRole("button", { name: "Put out the light" }).click();
  await expect(line).toContainText("the light is out");
  await expect(line).toContainText("Bo cannot see");
  await expectTidy(player, "without a light");
  await place.getByRole("button", { name: "Change the place" }).click();
  await expectTidy(host, "correcting the light");
  await place.getByLabel("Light", { exact: true }).selectOption({ label: "Lamps or moonlight" });
  await place.getByRole("button", { name: "Save" }).click();
  await expect(line).toContainText("lamps or moonlight");
  await expect(line.getByRole("button")).toHaveCount(0);

  const panel = host.getByRole("region", { name: "Dungeon Master" });
  await panel.getByLabel("Action", { exact: true }).selectOption({ label: "Give an item" });
  await panel.getByLabel("Item", { exact: true }).fill("Gray Bag of Tricks");
  await panel.getByRole("button", { name: "Do it" }).click();
  await player.getByLabel("Action type").selectOption({ label: "Use an item" });
  await player.getByLabel("Item", { exact: true }).selectOption({ label: "Gray Bag of Tricks" });
  await player.getByRole("button", { name: "Take action" }).click();
  const friends = player.getByRole("region", { name: "Companions" });
  await expect(friends).toContainText("Summoned of Bo");
  await expectTidy(player, "a summoned beast");
});
