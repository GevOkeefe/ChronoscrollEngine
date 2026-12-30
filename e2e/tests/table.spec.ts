import { act, createGame, expect, joinGame, makeCharacter, story, test } from "../play";
import { expectTidy } from "../tidy";

// The old join code and the removed seat are refused on purpose.
test.use({ allowed: /status of 40[134]/ });

test("two players share a table until the host shows one the door", async ({ page: host, seat }) => {
  const code = await createGame(host, "Two at the Table");
  await makeCharacter(host, "Ada", "Cleric");
  const guest = await seat();
  await joinGame(guest, code);
  await makeCharacter(guest, "Bo", "Rogue");
  await expect(host.locator(".party")).toContainText("Bo, Rogue 1");

  // Each sees the other's turn without reloading.
  await act(host, "I look around.");
  await expect(story(guest).last()).toContainText("Ada: I look around.");
  await act(guest, "I look at Ada.");
  await expect(story(host).last()).toContainText("Bo: I look at Ada.");

  await host.getByLabel("Message to the party").fill("Shall we go down?");
  await host.getByRole("button", { name: "Send" }).click();
  await expect(guest.getByRole("region", { name: "Party chat" })).toContainText("Host: Shall we go down?");
  await expectTidy(host, "table");

  await guest.getByRole("button", { name: "Settings" }).click();
  const settings = guest.getByRole("dialog", { name: "Settings" });
  await expect(settings).toContainText("Dungeon Master: AI");
  await expect(settings.getByRole("button", { name: "New code" })).toHaveCount(0);
  await expect(settings.getByRole("region", { name: "Dungeon Master" }).locator("select")).toHaveCount(0);
  await expect(settings.getByLabel("Turn timer")).toHaveCount(0);
  await expectTidy(guest, "a guest's settings");
  await guest.keyboard.press("Escape");
  await expect(settings).toBeHidden();

  await host.getByRole("button", { name: "Settings" }).click();
  await host.getByLabel("Turn timer").selectOption({ label: "5 minutes" });
  await expect(host.getByLabel("Turn timer")).toBeEnabled();
  await expectTidy(host, "the host's settings");
  await host.getByRole("button", { name: "New code" }).click();
  const question = host.getByRole("alertdialog");
  await expectTidy(host, "a question");
  await question.getByRole("button", { name: "New code" }).click();
  await expect(host.locator(".join-code strong")).not.toHaveText(code);
  await host.getByRole("dialog", { name: "Settings" }).getByRole("button", { name: "Close" }).click();
  const stranger = await seat();
  await joinGame(stranger, code);
  await expect(stranger.getByRole("alert")).toContainText("No game with that join code");

  await host.getByRole("button", { name: "Remove Guest" }).click();
  await host.getByRole("alertdialog").getByRole("button", { name: "Remove" }).click();
  await expect(guest.getByText("The host removed you from this game.")).toBeVisible();
  await expect(host.locator(".party")).not.toContainText("Bo");
});
