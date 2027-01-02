import { act, createGame, expect, joinGame, makeCharacter, story, test } from "../play";
import { expectTidy } from "../tidy";

test("the party agrees on a trip to a place it knows", async ({ page: host, seat }) => {
  const code = await createGame(host, "There and Back");
  await makeCharacter(host, "Ada", "Fighter", 2);
  await host.getByRole("button", { name: "Settings" }).click();
  const model = host.getByLabel(/^DM model/);
  await model.selectOption({ label: "stand-in" });
  await expect(model).toBeEnabled();
  const encounters = host.getByLabel("Encounters on the road");
  await encounters.selectOption("off");
  await expect(encounters).toBeEnabled();
  await host.getByRole("dialog").getByRole("button", { name: "Close" }).click();
  const player = await seat();
  await joinGame(player, code);
  await makeCharacter(player, "Bo", "Cleric", 1);

  const line = host.getByRole("group", { name: "Where the party is" });
  const places = host.getByRole("region", { name: "Known places" });
  await expect(places).toHaveCount(0);
  await act(host, "I enter the Old Mine beyond the Crooked River.");
  await expect(line).toContainText("The Old Mine beyond the Crooked River");
  await act(host, "I sit down in the Gilded Flagon.");
  await expect(line).toContainText("The Gilded Flagon");
  await expect(places.getByRole("listitem")).toHaveCount(2);
  await expect(places.getByRole("listitem").first()).toContainText("you are here");
  await expectTidy(host, "the known places");
  await expect(line).toContainText(/Day 1, \w+/);

  await places.getByRole("button", { name: "Open the map" }).click();
  const map = host.getByRole("dialog", { name: "Map" });
  await expect(map.getByRole("button", { name: /^the Gilded Flagon, .*you are here$/ })).toBeVisible();
  await map.getByRole("button", { name: /^the Old Mine beyond the Crooked River/ }).click();
  await expect(map.getByRole("button", { name: /^Travel to the Old Mine/ })).toBeVisible();
  await expectTidy(host, "the map");
  await map.getByText("Correct the distances").click();
  const hours = map.getByLabel(/^Hours from /);
  await hours.fill("7");
  await map.getByRole("button", { name: "Save" }).click();
  await expect(map.getByText("7 h", { exact: true })).toBeVisible();
  await expectTidy(host, "correcting the map");
  await host.screenshot({ path: "results/map.png" });
  await map.getByRole("button", { name: "Close" }).click();

  const theirs = player.getByRole("region", { name: "Known places" });
  await theirs.getByRole("button", { name: "Travel to the Old Mine beyond the Crooked River" }).click();
  await expect(places).toContainText("The party may travel to the Old Mine");
  await expect(places).toContainText("about 7 hours");
  await expect(host.getByText("Bo suggests travelling to the Old Mine")).toBeVisible();
  await expectTidy(host, "a trip to agree on");
  await theirs.getByRole("button", { name: "I’m coming" }).click();
  await expect(places).toContainText("Bo: ready");
  await places.getByRole("button", { name: "I’m coming" }).click();

  await expect(story(host)).toHaveCount(3);
  await expect(story(host).last()).toContainText("The party travels to the Old Mine beyond the Crooked River.");
  await expect(story(host).last()).toContainText("The party reaches the Old Mine");
  await expect(line).toContainText("The Old Mine beyond the Crooked River");
  await expect(places.getByRole("listitem").first()).toContainText("the Old Mine");
  await expectTidy(player, "after the trip");

  await places.getByRole("button", { name: "Remove the Gilded Flagon from the list" }).click();
  await host.getByRole("alertdialog").getByRole("button", { name: "Remove" }).click();
  await expect(theirs.getByRole("listitem")).toHaveCount(1);
});
