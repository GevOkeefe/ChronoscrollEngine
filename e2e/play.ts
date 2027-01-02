import { test as base, expect, type BrowserContext, type Page } from "@playwright/test";

/** Fails a test for anything that went wrong on a page, even if nobody looked for it. */
function listen(page: Page, problems: string[], allowed: RegExp | null) {
  const note = (text: string) => {
    if (!allowed?.test(text)) problems.push(text);
  };
  page.on("pageerror", (error) => note(`page error: ${error.message}`));
  page.on("console", (message) => {
    if (message.type() === "error") note(`console: ${message.text()} (${message.location().url})`);
  });
}

type Fixtures = { allowed: RegExp | null; problems: string[]; seat: () => Promise<Page> };

export const test = base.extend<Fixtures>({
  /** Problems a test causes on purpose. */
  allowed: [null, { option: true }],
  problems: async ({}, use) => {
    const problems: string[] = [];
    await use(problems);
    expect(problems, "nothing may go wrong on any page").toEqual([]);
  },
  page: async ({ page, problems, allowed }, use) => {
    listen(page, problems, allowed);
    await use(page);
  },
  /** Another player, in a browser of their own. */
  seat: async ({ browser, problems, allowed, baseURL }, use) => {
    const opened: BrowserContext[] = [];
    await use(async () => {
      const context = await browser.newContext({ baseURL });
      opened.push(context);
      const page = await context.newPage();
      listen(page, problems, allowed);
      return page;
    });
    for (const context of opened) await context.close();
  },
});

export { expect };

export const story = (page: Page) => page.locator(".log article:not(.pending)");
export const hitPoints = (page: Page) => page.getByTestId("hp");

export async function createGame(page: Page, title: string) {
  await page.goto("/");
  await page.getByLabel("Your name").fill("Host");
  await page.getByLabel("Adventure title").fill(title);
  await page.getByRole("button", { name: "Create game" }).click();
  await expect(page.getByRole("heading", { name: title })).toBeVisible();
  return (await page.locator(".join-code strong").textContent())!;
}

export async function joinGame(page: Page, code: string) {
  await page.goto("/");
  await page.getByLabel("Your name").fill("Guest");
  await page.getByLabel("Join code").fill(code);
  await page.getByRole("button", { name: "Join", exact: true }).click();
}

/** The five steps of the creator, taking every suggestion. `look` is called on each step. */
export async function makeCharacter(
  page: Page, name: string, className: string, level = 1,
  look: (step: string) => Promise<void> = async () => undefined,
) {
  const suggested = page.getByRole("button", { name: `Suggested for a ${className}` });
  const next = page.getByRole("button", { name: /^Next: / });
  await page.getByLabel("Character name").fill(name);
  await page.getByLabel("Class", { exact: true }).selectOption({ label: className });
  await page.getByLabel("Level").fill(String(level));
  await look("creator: identity");
  await next.click();
  await page.getByRole("button", { name: /^Roll dice/ }).click();
  await expect(page.getByLabel("STR roll")).toBeVisible();
  await suggested.click();
  await look("creator: abilities");
  await next.click();
  await suggested.click();
  await look("creator: choices");
  await next.click();
  await suggested.click();
  await expect(page.getByText("In your pack: nothing yet.")).toHaveCount(0);
  await look("creator: equipment");
  await next.click();
  await expect(hitPoints(page)).toBeVisible();
  const promised = await hitPoints(page).textContent();
  await look("creator: review");
  await page.getByRole("button", { name: "Enter the adventure" }).click();
  await expect(page.getByRole("form", { name: "Your action" })).toBeVisible();
  await expect(hitPoints(page)).toHaveText(promised!); // the sheet that was previewed
}

/** A turn in a fight stays open after the action while a bonus action is left: end it. */
export async function endTurn(page: Page) {
  const end = page.getByRole("button", { name: "End turn" });
  if (!await end.isVisible()) return;
  await end.click();
  await expect(end).toBeHidden();
}

export async function act(page: Page, text: string) {
  const before = await story(page).count();
  await page.getByLabel("Action description").fill(text);
  await page.getByRole("button", { name: "Take action" }).click();
  await expect(story(page)).toHaveCount(before + 1);
}
