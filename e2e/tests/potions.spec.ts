import { act, createGame, expect, joinGame, makeCharacter, test } from "../play";
import { expectTidy } from "../tidy";

test("a potion changes the sheet, and a scroll is read from the bag", async ({ page: host, seat }) => {
  const code = await createGame(host, "The Alchemist");
  await host.getByRole("button", { name: "Settings" }).click();
  const settings = host.getByRole("dialog", { name: "Settings" });
  const master = settings.getByRole("combobox", { name: "Dungeon Master" });
  await master.selectOption({ label: "Host (you)" });
  const player = await seat();
  await joinGame(player, code);
  await makeCharacter(player, "Bo", "Wizard", 5);

  // The host hands things over through the same tool as the Dungeon Master's panel.
  await host.evaluate(async (names) => {
    const { token, sessionId } = JSON.parse(sessionStorage.getItem("chronoscroll.seat")!);
    const headers = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
    const url = `/api/session/${sessionId}`;
    const { state } = await (await fetch(url, { headers })).json();
    for (const name of names) {
      const answer = await fetch(`${url}/dm/act`, {
        method: "POST", headers,
        body: JSON.stringify({ tool: "grant_item", args: {
          character_id: state.characters[0].id, name, quantity: 1, item_type: "gear" } }),
      });
      if (!answer.ok) throw new Error(await answer.text());
    }
  }, ["Potion of Hill Giant Strength", "Scroll of Detect Magic", "Scroll of Bless"]);
  await master.selectOption({ label: "AI" });

  await player.getByRole("tab", { name: "Bag" }).click();
  await expect(player.getByText(/Bless is not on the wizard spell list/)).toBeVisible();
  await expectTidy(player, "a bag of potions and scrolls");
  await player.getByRole("button", { name: "Use Potion of Hill Giant Strength" }).click();
  await expectTidy(player, "about to drink");
  await act(player, "I drink it in one gulp.");
  await expect(player.locator(".dice-log li", { hasText: "as strong as a hill giant" })).toBeVisible();
  await player.getByRole("tab", { name: "Stats" }).click();
  await expect(player.getByText("21", { exact: true })).toBeVisible();

  await player.getByRole("tab", { name: "Bag" }).click();
  await player.getByRole("button", { name: "Use Spell Scroll (Detect Magic)" }).click();
  await act(player, "I read the old words aloud.");
  await expect(player.getByRole("button", { name: /Throw away one Spell Scroll \(Detect/ })).toHaveCount(0);
});
