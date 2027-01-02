import { act, createGame, expect, makeCharacter, story, test } from "../play";
import { expectTidy } from "../tidy";

test.use({ allowed: /status of 502/ }); // the turn that is stopped

test("a model's reply is shown as it is written, can be stopped, and is remembered", async ({ page }) => {
  await createGame(page, "The Drowned Chapel");
  await makeCharacter(page, "Ada", "Wizard");
  await page.getByRole("button", { name: "Settings" }).click();
  const model = page.getByLabel(/^DM model/);
  await model.selectOption({ label: "stand-in" });
  await expect(model).toBeEnabled();
  const encounters = page.getByLabel("Encounters on the road");
  await expect(encounters).toHaveValue("sometimes");
  await encounters.selectOption("often");
  await expect(encounters).toBeEnabled();
  await page.reload(); // the server keeps it
  await page.getByRole("button", { name: "Settings" }).click();
  await expect(encounters).toHaveValue("often");
  await expectTidy(page, "the settings");
  await encounters.selectOption("off"); // the rest of this story is quiet
  await expect(encounters).toBeEnabled();
  await page.getByRole("dialog").getByRole("button", { name: "Close" }).click();

  const draft = page.locator(".pending .narrative");
  await page.getByLabel("Action description").fill("I step inside.");
  await page.getByRole("button", { name: "Take action" }).click();
  await expect(draft).not.toBeEmpty();
  const early = (await draft.textContent())!;
  await expect(story(page)).toHaveCount(1);
  const whole = (await story(page).last().locator(".narrative").textContent())!;
  expect(whole.startsWith(early.trim())).toBe(true);
  expect(whole.length).toBeGreaterThan(early.trim().length); // it was seen before it was done

  await page.getByLabel("Action description").fill("I wait patiently.");
  await page.getByRole("button", { name: "Take action" }).click();
  await expect(draft).not.toBeEmpty();
  await expectTidy(page, "a reply being written");
  await page.getByRole("button", { name: "Stop this answer" }).click();
  await expect(page.getByText("The host stopped this turn.").first()).toBeVisible();
  await expect(draft).toHaveCount(0);
  await expect(story(page)).toHaveCount(1); // nothing of it was kept

  const journal = page.getByRole("region", { name: "Journal" });
  await expect(journal).toContainText("Nothing written yet");
  for (const turn of ["I light a torch.", "I ask Mira about the bell.", "I go down.", "I listen."]) {
    await act(page, turn);
  }
  await expect(journal).toContainText("Mira Vale: Keeper of the chapel");
  await expectTidy(page, "a written journal");
  await journal.getByRole("button", { name: "Remove Old Tom from the journal" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Remove" }).click();
  await expect(journal).not.toContainText("Old Tom");
});
