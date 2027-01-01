import { act, createGame, expect, joinGame, makeCharacter, test } from "../play";
import { expectTidy } from "../tidy";

test("a spell's effect is chosen, a scroll is copied, and a cursed axe stays", async ({ page: host, seat }) => {
  const code = await createGame(host, "The Hexed Library");
  await host.getByRole("button", { name: "Settings" }).click();
  const settings = host.getByRole("dialog", { name: "Settings" });
  const master = settings.getByRole("combobox", { name: "Dungeon Master" });
  await master.selectOption({ label: "Host (you)" });
  const player = await seat();
  await joinGame(player, code);
  await makeCharacter(player, "Bo", "Cleric", 5);

  const give = (tool: string, list: object[]) => host.evaluate(async ({ tool, list }) => {
    const { token, sessionId } = JSON.parse(sessionStorage.getItem("chronoscroll.seat")!);
    const headers = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
    const url = `/api/session/${sessionId}`;
    const { state } = await (await fetch(url, { headers })).json();
    for (const args of list) {
      const answer = await fetch(`${url}/dm/act`, {
        method: "POST", headers,
        body: JSON.stringify({ tool, args: { character_id: state.characters.at(-1).id, ...args } }),
      });
      if (!answer.ok) throw new Error(await answer.text());
    }
  }, { tool, list });
  const thing = (name: string, item_type = "gear") => ({ name, quantity: 1, item_type });
  await give("grant_item", [
    thing("Scroll of Enhance Ability"), thing("Berserker Axe (Greataxe)", "weapon"),
  ]);
  await master.selectOption({ label: "AI" });

  await player.getByRole("tab", { name: "Bag" }).click();
  await player.getByRole("button", { name: "Use Spell Scroll (Enhance Ability)" }).click();
  await player.getByLabel("Effect").selectOption({ label: "Owl's Wisdom" });
  await expect(player.getByText("advantage on WIS checks")).toBeVisible();
  await expectTidy(player, "choosing an effect");
  await act(player, "I ask for an owl's eyes.");
  await expect(player.locator(".dice-log li", { hasText: "as wise as an owl" })).toBeVisible();

  await player.getByRole("button", { name: "Attune: Berserker Axe (Greataxe)" }).click();
  const letGo = player.getByRole("button", { name: "Let go: Berserker Axe (Greataxe)" });
  await expect(letGo).toBeVisible();
  await expect(player.getByText(/^Cursed: /)).toHaveCount(0);
  await letGo.click();
  await expect(player.getByText(/^Cursed: /)).toBeVisible();
  await expect(letGo).toBeVisible();
  await expectTidy(player, "a cursed axe in the bag");
});

test("a wizard copies a scroll into the spellbook", async ({ page: host, seat }) => {
  const code = await createGame(host, "The Copyist");
  await host.getByRole("button", { name: "Settings" }).click();
  const settings = host.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("combobox", { name: "Dungeon Master" }).selectOption({ label: "Host (you)" });
  const player = await seat();
  await joinGame(player, code);
  await makeCharacter(player, "Bo", "Wizard", 5);
  await host.evaluate(async () => {
    const { token, sessionId } = JSON.parse(sessionStorage.getItem("chronoscroll.seat")!);
    const headers = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
    const url = `/api/session/${sessionId}`;
    const { state } = await (await fetch(url, { headers })).json();
    const character_id = state.characters[0].id;
    for (const [tool, args] of [
      ["grant_item", { name: "Scroll of Gust of Wind", quantity: 1, item_type: "gear" }],
      ["change_gold", { amount_gp: 200, reason: "a patron" }],
    ] as const) {
      const answer = await fetch(`${url}/dm/act`, {
        method: "POST", headers, body: JSON.stringify({ tool, args: { character_id, ...args } }),
      });
      if (!answer.ok) throw new Error(await answer.text());
    }
  });
  await player.getByRole("tab", { name: "Bag" }).click();
  await player.getByRole("button", { name: "Copy into spellbook: Spell Scroll (Gust of Wind)" }).click();
  const question = player.getByRole("alertdialog");
  await expect(question).toContainText("costs 50 gp"); // an Evoker pays half for evocation
  await expect(question).toContainText("DC 12");
  await expectTidy(player, "asking before copying");
  await question.getByRole("button", { name: "Copy it" }).click();
  await expect(player.locator(".dice-log li", { hasText: "arcana check to copy" })).toBeVisible();
  await expect(player.getByRole("button", { name: /Copy into spellbook/ })).toHaveCount(0);
});
