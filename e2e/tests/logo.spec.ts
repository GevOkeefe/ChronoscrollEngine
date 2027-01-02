import { createGame, expect, test } from "../play";

test("the logo is in the tab, on the start page and beside the game's title", async ({ page }) => {
  await page.goto("/");
  // An unknown path answers with the page itself, so a missing picture would not be an error.
  for (const file of ["/favicon.svg", "/logo.svg"]) {
    const answer = await page.request.get(file);
    expect(answer.headers()["content-type"]).toContain("image/svg+xml");
  }
  await expect(page.locator('link[rel="icon"]')).toHaveAttribute("href", "/favicon.svg");
  const drawn = (selector: string) => page.locator(selector).evaluate(
    async (image: HTMLImageElement) => { await image.decode(); return image.naturalWidth > 0; });
  expect(await drawn(".lobby > .logo")).toBe(true);

  await createGame(page, "The Sunken Vault");
  await expect(page.getByRole("heading", { level: 1, name: "The Sunken Vault", exact: true })).toBeVisible();
  expect(await drawn("header h1 img")).toBe(true);
});
