import { AxeBuilder } from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { login } from "./helpers";

const PAGES = [
  "/",
  "/datenimport",
  "/datensaetze",
  "/datenqualitaet",
  "/dubletten",
  "/migrationsbereitschaft",
  "/fehlerbearbeitung",
  "/fehlerbearbeitung?ansicht=vorschlaege",
  "/ki-assistent",
  "/berichte",
  "/einstellungen",
  "/einstellungen?ansicht=regeln",
  "/einstellungen?ansicht=protokoll",
];

async function expectAccessible(page: Page): Promise<void> {
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.waitForLoadState("networkidle");
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(violations.map(({ id, nodes }) => `${id}: ${nodes[0]?.html}`)).toEqual([]);
}

test("die Anmeldung ist barrierefrei bedienbar", async ({ page }) => {
  await page.goto("/login");
  await expectAccessible(page);
});

for (const [name, viewport] of [
  ["Desktop", { width: 1440, height: 900 }],
  ["Smartphone", { width: 375, height: 812 }],
] as const) {
  test(`alle Seiten sind barrierefrei und passen in die Breite: ${name}`, async ({ page }) => {
    test.setTimeout(180_000);
    await page.setViewportSize(viewport);
    await login(page, "admin");
    for (const path of PAGES) {
      await test.step(path, async () => {
        await page.goto(path);
        await expectAccessible(page);
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(overflow).toBeLessThanOrEqual(0);
      });
    }
  });
}

test("mit der Tastatur zum Inhalt springen", async ({ page }) => {
  await login(page, "admin");
  await page.goto("/datenqualitaet");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.keyboard.press("Tab");
  const skipLink = page.getByRole("link", { name: "Zum Inhalt springen" });
  await expect(skipLink).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("main")).toBeFocused();
});
