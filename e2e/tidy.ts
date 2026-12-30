import { expect, type Page } from "@playwright/test";

const WIDE = { width: 1280, height: 900 };
const NARROW = { width: 390, height: 844 };

/** What is wrong with the layout as it stands, in words. */
function flaws(): string[] {
  const found: string[] = [];
  const name = (e: Element) => {
    const text = (e.getAttribute("aria-label") ?? e.textContent ?? "").trim().replace(/\s+/g, " ");
    return `<${e.tagName.toLowerCase()} class="${e.getAttribute("class") ?? ""}"> "${text.slice(0, 40)}"`;
  };
  type Color = [number, number, number, number];
  const colors = (css: string): Color[] => (css.match(/rgba?\([^)]+\)/g) ?? []).map((c) => {
    const [r, g, b, a = 1] = c.match(/[\d.]+/g)!.map(Number);
    return [r, g, b, a];
  });
  const over = (top: Color, under: Color): Color =>
    [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat(1) as Color;
  /** What lies behind an element: every colour and gradient up to the page, laid on each other. */
  const behind = (e: Element): Color => {
    const layers: Color[] = [];
    for (let at: Element | null = e; at; at = at.parentElement) {
      const style = getComputedStyle(at);
      const stops = colors(style.backgroundImage);
      if (stops.length) {
        layers.push([0, 1, 2, 3].map((i) => stops.reduce((sum, c) => sum + c[i], 0) / stops.length) as Color);
      }
      layers.push(colors(style.backgroundColor)[0]);
      if (layers.some((c) => c[3] === 1)) break;
    }
    return layers.reverse().reduce((under, top) => over(top, under), [255, 255, 255, 1] as Color);
  };
  const light = (c: Color) => [0.2126, 0.7152, 0.0722].reduce((sum, weight, i) => {
    const v = c[i] / 255;
    return sum + weight * (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  }, 0);
  /** 1 is invisible, 21 is black on white; below 3 even large text is hard to read. */
  const contrast = (e: Element) => {
    const ground = behind(e);
    const [a, b] = [light(over(colors(getComputedStyle(e).color)[0], ground)), light(ground)];
    return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
  };
  if (document.documentElement.scrollWidth > innerWidth) found.push("the page scrolls sideways");
  for (const e of document.querySelectorAll<HTMLElement>("body *")) {
    if (!e.checkVisibility() || e.closest("option, svg")) continue;
    const box = e.getBoundingClientRect();
    if (/auto|scroll/.test(getComputedStyle(e).overflowX) && e.scrollWidth > e.clientWidth + 1
      && !["SELECT", "TEXTAREA", "INPUT"].includes(e.tagName)) {
      found.push(`${name(e)} scrolls sideways`);
    }
    if (["BUTTON", "INPUT", "SELECT", "TEXTAREA"].includes(e.tagName)
      && (box.left < -1 || box.right > innerWidth + 1)) {
      found.push(`${name(e)} is partly outside the window`);
    }
    const speaks = [...e.childNodes].some((n) => n.nodeType === Node.TEXT_NODE && n.textContent!.trim());
    if (speaks && !e.closest(":disabled") && contrast(e) < 3) {
      found.push(`${name(e)} can hardly be read (contrast ${contrast(e).toFixed(1)})`);
    }
    if (e.tagName === "BUTTON" && e.textContent) {
      const text = document.createRange();
      text.selectNodeContents(e);
      const words = text.getBoundingClientRect();
      if (words.left < box.left - 1 || words.right > box.right + 1
        || words.top < box.top - 1 || words.bottom > box.bottom + 1) {
        found.push(`the text of ${name(e)} spills out of the button`);
      }
    }
  }
  return [...new Set(found)];
}

/** Look at the current screen wide and narrow, dark and light, in each of its views. */
export async function expectTidy(page: Page, screen: string) {
  const theme = await page.evaluate(() => document.documentElement.dataset.theme ?? "dark");
  for (const [size, viewport] of [["narrow", NARROW], ["wide", WIDE]] as const) {
    await page.setViewportSize(viewport);
    // On a phone the game shows one column at a time, unless a window covers it.
    const views = page.getByRole("navigation", { name: "Show" }).getByRole("button");
    const covered = await page.locator("[aria-modal=true]").count();
    const count = size === "narrow" && !covered ? await views.count() : 0;
    for (let view = 0; view < Math.max(1, count); view++) {
      if (count) await views.nth(view).click();
      for (const shade of ["light", "dark"]) {
        await page.evaluate((to) => { document.documentElement.dataset.theme = to; }, shade);
        const where = `${screen}, ${size}, ${shade}${count ? `, view ${view + 1}` : ""}`;
        expect.soft(await page.evaluate(flaws), where).toEqual([]);
      }
    }
    if (count) await views.first().click();
  }
  await page.evaluate((to) => { document.documentElement.dataset.theme = to; }, theme);
}
