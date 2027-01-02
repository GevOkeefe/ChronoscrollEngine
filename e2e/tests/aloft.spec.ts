import { act, createGame, expect, joinGame, makeCharacter, test } from "../play";
import { expectTidy } from "../tidy";

test("a potion lifts a hero into the air", async ({ page: host, seat }) => {
  const code = await createGame(host, "Above the Rooftops");
  await host.getByRole("button", { name: "Settings" }).click();
  const settings = host.getByRole("dialog", { name: "Settings" });
  const master = settings.getByRole("combobox", { name: "Dungeon Master" });
  await master.selectOption({ label: "Host (you)" });
  const player = await seat();
  await joinGame(player, code);
  await makeCharacter(player, "Bo", "Fighter", 3);
  await host.evaluate(async () => {
    const { token, sessionId } = JSON.parse(sessionStorage.getItem("chronoscroll.seat")!);
    const headers = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
    const url = `/api/session/${sessionId}`;
    const { state } = await (await fetch(url, { headers })).json();
    const answer = await fetch(`${url}/dm/act`, {
      method: "POST", headers,
      body: JSON.stringify({ tool: "grant_item", args: {
        character_id: state.characters[0].id, name: "Potion of Flying", quantity: 1, item_type: "gear" } }),
    });
    if (!answer.ok) throw new Error(await answer.text());
  });
  await master.selectOption({ label: "AI" });

  await player.getByRole("tab", { name: "Bag" }).click();
  await player.getByRole("button", { name: "Use Potion of Flying" }).click();
  await act(player, "I drink it and push off from the roof.");
  await expect(player.getByText("In the air")).toBeVisible();
  await expectTidy(player, "a hero in the air");
});

test("a Cleric's weapon of light strikes again without a slot", async ({ page: host, seat }) => {
  const code = await createGame(host, "The Weapon of Light");
  await host.getByRole("button", { name: "Settings" }).click();
  const settings = host.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("combobox", { name: "Dungeon Master" }).selectOption({ label: "Host (you)" });
  await settings.getByRole("button", { name: "Close" }).click();
  const player = await seat();
  await joinGame(player, code);
  await makeCharacter(player, "Mira", "Cleric", 5);

  const panel = host.getByRole("region", { name: "Dungeon Master" });
  await panel.getByLabel("Find a creature").fill("ogre");
  await panel.getByRole("listbox", { name: "Creature" }).selectOption("ogre");
  await panel.getByRole("button", { name: "Do it" }).click();
  const combat = player.getByRole("region", { name: "Combat" });
  await expect(combat).toBeVisible();

  const kind = player.getByLabel("Action type");
  const attack = panel.getByRole("button", { name: "Attack", exact: true });
  const mine = combat.getByText("Mira’s turn");
  const line = player.locator(".dice-log li");
  const again = line.filter({ hasText: /strikes again with Spiritual Weapon/ });
  const moved = async (step: () => Promise<void>) => {
    const before = await line.count();
    await step();
    await expect.poll(() => line.count()).toBeGreaterThan(before);
  };
  const press = (name: string | RegExp) => moved(() => player.getByRole("button", { name }).click());
  let cast = false;
  for (let n = 0; n < 12 && await again.count() === 0; n++) {
    await expect.poll(async () => await attack.isVisible() !== await mine.isVisible()).toBe(true);
    if (await attack.isVisible()) {
      await moved(() => attack.click());
      continue;
    }
    if (cast) {
      await kind.selectOption({ label: "Strike again with a spell" });
      await expectTidy(player, "striking again");
      await press(/bonus action/);
    } else {
      await kind.selectOption({ label: "Cast a spell" });
      await player.getByLabel("Spell", { exact: true }).selectOption({ label: "Spiritual Weapon" });
      await expectTidy(player, "casting a weapon of light");
      await press("Cast (bonus action)");
      cast = true;
      await kind.selectOption({ label: "Hold back" });
      await press("Take action");
    }
  }
  await expect(again.first()).toBeVisible();
});
