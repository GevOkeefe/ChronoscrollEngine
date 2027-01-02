import { createGame, expect, joinGame, makeCharacter, test } from "../play";
import { expectTidy } from "../tidy";

test("a goblin slips away, cannot be attacked, and is found", async ({ page: host, seat }) => {
  const code = await createGame(host, "The Thicket");
  await host.getByRole("button", { name: "Settings" }).click();
  const settings = host.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("combobox", { name: "Dungeon Master" }).selectOption({ label: "Host (you)" });
  await settings.getByRole("button", { name: "Close" }).click();
  const player = await seat();
  await joinGame(player, code);
  await makeCharacter(player, "Brum", "Fighter", 5);

  const panel = host.getByRole("region", { name: "Dungeon Master" });
  const tool = panel.getByLabel("Action", { exact: true });
  const combat = player.getByRole("region", { name: "Combat" });
  const line = player.locator(".dice-log li");
  const gone = combat.getByText("out of sight");
  const moved = async (step: () => Promise<void>) => {
    const before = await line.count();
    await step();
    await expect.poll(() => line.count()).toBeGreaterThan(before);
  };
  const who = async () => {
    let name = "";
    await expect.poll(async () => {
      name = /(Brum|Goblin \d+)’s turn/.exec(await combat.innerText())?.[1] ?? "";
      return name;
    }).not.toBe("");
    return name;
  };
  const take = async (option: string) => {
    await player.getByLabel("Action type").selectOption({ label: option });
    await moved(() => player.getByRole("button", { name: "Take action" }).click());
  };
  const meet = async () => {
    await tool.selectOption({ label: "Add monsters" });
    await panel.getByLabel("Find a creature").fill("goblin");
    await panel.getByRole("listbox", { name: "Creature" }).selectOption("goblin");
    for (let n = 0; n < 2; n++) await moved(() => panel.getByRole("button", { name: "Do it" }).click());
    await expect(combat).toBeVisible();
  };

  const fell = async () => {
    await tool.selectOption({ label: "Harm a monster" });
    await panel.getByLabel("Dice").fill("20d10");
    for (let n = 0; n < 2; n++) await moved(() => panel.getByRole("button", { name: "Do it" }).click());
    await expect(combat).toBeHidden();
  };
  /** A check the Dungeon Master asks for is a search as well, and costs no action. */
  const askForChecks = async () => {
    await tool.selectOption({ label: "Ask one character to roll" });
    await panel.getByLabel("Skill").selectOption("perception");
    await panel.getByLabel("Advantage").selectOption("advantage");
    for (let n = 0; n < 15 && !(await found.count()); n++) {
      await moved(() => panel.getByRole("button", { name: "Do it" }).click());
    }
  };

  // The dice are real: pairs of goblins come and try until one that hid is found.
  const found = line.filter({ hasText: /^Brum finds Goblin/ });
  await meet();
  let looked = false;
  let pairs = 1;
  for (let step = 0; step < 120 && !(await found.count()); step++) {
    if (await who() === "Brum") {
      if (await gone.count()) {
        if (!looked) {
          await player.getByLabel("Action type").selectOption({ label: "Attack" });
          await expect(player.getByLabel("Target").locator("option")).toHaveCount(1);
          await player.getByLabel("Action type").selectOption({ label: "Search for hidden creatures" });
          await expectTidy(player, "a hidden creature");
          await expectTidy(host, "a hidden creature, in the Dungeon Master's panel");
          looked = true;
        }
        await take("Search for hidden creatures");
        if (await gone.count()) await askForChecks();
      } else await take("Hold back");
    } else {
      await moved(() => panel.getByRole("button", { name: "Attack", exact: true }).click());
      const tried = await line.filter({ hasText: /slips away|slip away/ }).count();
      // Both have had their one try: two others take the field.
      if (tried >= 2 * pairs && !(await gone.count())) {
        await fell();
        await meet();
        pairs++;
      }
    }
    if (await player.getByText("You are dying").count()) {
      await tool.selectOption({ label: "Heal a character" });
      await panel.getByLabel("Dice").fill("10d10");
      await moved(() => panel.getByRole("button", { name: "Do it" }).click());
    }
  }
  expect(looked).toBe(true);
  await expect(found.first()).toBeVisible();
  await expect(gone).toHaveCount(0);
});
