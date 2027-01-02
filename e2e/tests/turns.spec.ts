import type { Page } from "@playwright/test";
import { createGame, expect, joinGame, makeCharacter, test } from "../play";
import { expectTidy } from "../tidy";

test("reactions are asked for, a miss is rolled again and a turn has a second half", async ({ page: host, seat }) => {
  test.setTimeout(150_000);
  const code = await createGame(host, "The Broken Bridge");
  await host.getByRole("button", { name: "Settings" }).click();
  const settings = host.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("combobox", { name: "Dungeon Master" }).selectOption({ label: "Host (you)" });
  await settings.getByRole("button", { name: "Close" }).click();
  const players = { Wyn: await seat(), Vex: await seat() };
  await joinGame(players.Wyn, code);
  await makeCharacter(players.Wyn, "Wyn", "Wizard", 5);
  await joinGame(players.Vex, code);
  await makeCharacter(players.Vex, "Vex", "Rogue", 5);
  const { Wyn, Vex } = players;

  const panel = host.getByRole("region", { name: "Dungeon Master" });
  const tool = panel.getByLabel("Action", { exact: true });
  const attack = panel.getByRole("button", { name: "Attack", exact: true });
  const combat = Vex.getByRole("region", { name: "Combat" });
  const line = Vex.locator(".dice-log li");
  const turn = async () => {
    let who = "";
    await expect.poll(async () => {
      who = /(Wyn|Vex|[A-Z][a-z]+ [A-Z]?[a-z]* ?\d)’s turn/.exec(await combat.innerText())?.[1] ?? "";
      return who;
    }).not.toBe("");
    return who;
  };
  const add = async (name: string, key: string) => {
    await tool.selectOption({ label: "Add monsters" });
    await panel.getByLabel("Find a creature").fill(name);
    await panel.getByRole("listbox", { name: "Creature" }).selectOption(key);
    await panel.getByRole("button", { name: "Do it" }).click();
    await expect(combat).toBeVisible();
  };
  const holdBack = async (page: Page) => {
    await page.getByLabel("Action type").selectOption({ label: "Hold back" });
    await page.getByRole("button", { name: "Take action" }).click();
  };
  /** Everybody holds back until it is this one's turn. */
  const until = async (wanted: (who: string) => boolean) => {
    for (let step = 0; step < 12; step++) {
      const who = await turn();
      if (wanted(who)) return;
      if (who === "Wyn" || who === "Vex") await holdBack(players[who]);
      else await panel.getByRole("button", { name: "Hold back" }).click();
      await expect.poll(turn).not.toBe(who);
    }
    throw new Error("That turn never came");
  };
  const monsters = (who: string) => who !== "Wyn" && who !== "Vex";

  // The sheet says what may be asked.
  await Wyn.getByRole("tab", { name: "Combat" }).click();
  await expect(Wyn.getByLabel("Counterspell: when to use it")).toHaveValue("ask");
  await expectTidy(Wyn, "the reactions of a wizard");

  // A creature casts: one player decides, the others see whom they wait for.
  await add("cult fanatic", "cult-fanatic");
  await until(monsters);
  await attack.click();
  const question = Wyn.getByRole("region", { name: "Counterspell" });
  await expect(question).toContainText("casts Hold Person");
  await expect(Vex.getByText("Waiting for Wyn to decide: Counterspell")).toBeVisible();
  await expect(host.getByRole("button", { name: "Don’t wait" })).toBeVisible();
  await expectTidy(Wyn, "a question");
  await expectTidy(Vex, "waiting for somebody's answer");
  await question.getByRole("button").first().click();
  await expect(question).toBeHidden();
  await expect(line.filter({ hasText: /Wyn casts Counterspell/ }).first()).toBeVisible();

  await tool.selectOption({ label: "Harm a monster" });
  await panel.getByLabel("Dice").fill("20d10");
  await panel.getByRole("button", { name: "Do it" }).click();
  await expect(combat).toBeHidden();

  // Inspiration, kept until an attack misses. The dice are real, so that may take a while.
  await tool.selectOption({ label: "Give inspiration" });
  await panel.getByLabel("Character", { exact: true }).selectOption({ label: "Vex" });
  await panel.getByRole("button", { name: "Do it" }).click();
  await expect(Vex.locator(".party").getByText("Inspired")).toBeVisible();
  await add("animated armor", "animated-armor");
  const again = Vex.getByRole("region", { name: "Heroic Inspiration" });
  const end = Vex.getByRole("button", { name: "End turn" });
  let asked = false;
  for (let round = 0; round < 12 && !asked; round++) {
    await until((who) => who === "Vex");
    await Vex.getByLabel("Action type").selectOption({ label: "Attack" });
    await Vex.getByLabel("Weapon").selectOption("Unarmed"); // the armor must stay up
    await Vex.getByRole("button", { name: "Take action" }).click();
    await expect(again.or(end).first()).toBeVisible();
    asked = await again.isVisible();
    if (asked) {
      await expectTidy(Vex, "roll again?");
      await again.getByRole("button", { name: "Roll again" }).click();
      await expect(again).toBeHidden();
    }
    await expect(end).toBeVisible();
    if (asked) {
      await expect(Vex.getByRole("list", { name: "Left in this turn" })).toContainText("Action, used");
      await expectTidy(Vex, "a turn that is still open");
    }
    await end.click();
    await expect.poll(turn).not.toBe("Vex");
  }
  expect(asked).toBe(true);
  await expect(line.filter({ hasText: "Vex spends Heroic Inspiration to roll again" })).toHaveCount(1);
  await expect(Vex.locator(".party").getByText("Inspired")).toHaveCount(0);

  // A blow held back until somebody attacks.
  await until((who) => who === "Vex");
  await Vex.getByLabel("Action type").selectOption({ label: "Ready an action" });
  await expectTidy(Vex, "readying an action");
  await Vex.getByRole("button", { name: "Take action" }).click();
  await expect(line.filter({ hasText: "holds a strike ready for when a creature attacks them" }))
    .toBeVisible();
  await end.click();
  await expect.poll(turn).not.toBe("Vex");
  await until(monsters);
  await panel.getByLabel("Target").selectOption({ index: 1 });
  await attack.click();
  await expect(line.filter({ hasText: "This is what Vex has waited for" })).toBeVisible();
  await expectTidy(host, "the Dungeon Master after all this");
});
