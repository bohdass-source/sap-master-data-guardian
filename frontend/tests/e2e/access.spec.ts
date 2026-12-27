import { expect, test } from "@playwright/test";
import { login, openPage } from "./helpers";

test("ohne Anmeldung führt jede Seite zur Anmeldung und danach zurück", async ({ page }) => {
  await page.goto("/berichte");
  await expect(page).toHaveURL(/\/login\?weiter=%2Fberichte$/);
  await page.getByLabel("Benutzername").fill("auditor");
  await page.getByLabel("Passwort", { exact: true }).fill(process.env.E2E_PASSWORD ?? "");
  await page.getByRole("button", { name: "Anmelden" }).click();
  await expect(page).toHaveURL(/\/berichte$/);
});

test("falsches Passwort wird auf Deutsch gemeldet", async ({ page }) => {
  await page.goto("/login");
  // An unknown name, so that no demo account gets locked.
  await page.getByLabel("Benutzername").fill("unbekannt");
  await page.getByLabel("Passwort", { exact: true }).fill("kein-gueltiges-passwort");
  await page.getByRole("button", { name: "Anmelden" }).click();
  await expect(page.getByRole("alert").filter({ hasText: /\S/ })).toBeVisible();
  await expect(page).toHaveURL(/\/login$/);
});

test("Revision sieht Ergebnisse und Protokoll, aber keine schreibenden Aktionen", async ({ page }) => {
  await login(page, "auditor");
  await expect(page.getByRole("button", { name: /Neue Prüfung|Prüfung starten/ })).toHaveCount(0);

  await openPage(page, "Datenimport");
  await expect(page.getByRole("heading", { name: "Importverlauf" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Dateien prüfen" })).toHaveCount(0);

  await openPage(page, "Fehlerbearbeitung");
  await expect(page.getByRole("heading", { level: 1, name: "Fehlerbearbeitung" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Bereinigte Version erstellen" })).toHaveCount(0);

  await openPage(page, "Berichte");
  await expect(page.getByRole("heading", { level: 1, name: "Berichte" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Bericht erstellen" })).toHaveCount(0);

  await expect(
    page.getByRole("navigation", { name: "Hauptnavigation" }).getByRole("link", { name: "KI-Assistent" }),
  ).toHaveCount(0);

  await openPage(page, "Einstellungen");
  const sections = page.getByRole("tablist", { name: "Bereich der Einstellungen" });
  await expect(sections.getByRole("tab", { name: "Benutzer" })).toHaveCount(0);
  await sections.getByRole("tab", { name: "Regeln" }).click();
  await expect(page.getByRole("table", { name: "Prüfregeln" })).toBeVisible();
  await expect(page.getByRole("button", { name: /bearbeiten$/ })).toHaveCount(0);
  await sections.getByRole("tab", { name: "Protokoll" }).click();
  await expect(page.getByRole("table", { name: "Protokoll" })).toBeVisible();
});

test("SAP-Beratung hat dieselben Einstellungen wie die Administration", async ({ page }) => {
  await login(page, "consultant");
  await openPage(page, "Einstellungen");
  for (const name of ["Benutzer", "Regeln", "Protokoll"]) {
    await expect(page.getByRole("tab", { name, exact: true })).toBeVisible();
  }
});

test("nach dem Ende der Sitzung nennt die Anmeldung den Grund", async ({ page }) => {
  await login(page, "auditor");
  await page.route("**/api/v1/datasets?*", (route) =>
    route.fulfill({ status: 401, json: { error: { code: "unauthorized", message: "Sitzung abgelaufen" } } }),
  );
  await page.reload();
  await expect(page.getByText("Ihre Sitzung wurde beendet")).toBeVisible();
});

test("ein nicht verfügbarer Datenbestand wird nicht durch einen anderen ersetzt", async ({ page }) => {
  await login(page, "auditor");
  await page.goto("/berichte?datenbestand=00000000-0000-4000-8000-000000000000");
  await expect(page.getByText("Dieser Datenbestand ist nicht verfügbar")).toBeVisible();
});

for (const target of ["/.//example.org/login", "//example.org", "/\\example.org"]) {
  test(`Rücksprungziel ${target} verlässt die Anwendung nicht`, async ({ page }) => {
    const password = process.env.E2E_PASSWORD ?? "";
    const foreign: string[] = [];
    await page.route((url) => url.hostname === "example.org", (route) => {
      foreign.push(route.request().url());
      return route.abort();
    });
    await page.goto(`/login?weiter=${encodeURIComponent(target)}`);
    await page.getByLabel("Benutzername").fill("auditor");
    await page.getByLabel("Passwort", { exact: true }).fill(password);
    await page.getByRole("button", { name: "Anmelden" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Übersicht" })).toBeVisible();
    expect(foreign).toEqual([]);
  });
}
