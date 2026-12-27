import { expect, type Page, test } from "@playwright/test";
import { brokenAccount, corruptedFiles, existingPartner, openAs, openPage, selectDataset } from "./helpers";

const FINISHED = "Datenqualitätsprüfung abgeschlossen";
/** The worker analyses about 7,000 records. */
const ANALYSIS = { timeout: 180_000 };

async function filterFindings(page: Page, account: string): Promise<void> {
  await page.getByLabel("Regel", { exact: true }).selectOption("DQ-003");
  await page.getByLabel("Suche", { exact: true }).fill(account);
}

test("vom Import über Prüfung und Korrektur bis zum Bericht", async ({ browser }) => {
  test.setTimeout(600_000);
  const dataset = `E2E Stammdaten ${Date.now()}`;
  const account = brokenAccount();
  const partner = existingPartner();
  const files = corruptedFiles();
  const consultant = await openAs(browser, "consultant");

  await test.step("Dateien hochladen und Prüfergebnis der Zeilen ansehen", async () => {
    await openPage(consultant, "Datenimport");
    await consultant.getByLabel("Name des Datenbestands").fill(dataset);
    await consultant.getByLabel("Dateien auswählen").setInputFiles(files);
    await expect(consultant.getByRole("list", { name: "Ausgewählte Dateien" }).getByRole("listitem")).toHaveCount(
      files.length,
    );
    await consultant.getByRole("button", { name: "Dateien prüfen" }).click();
    await expect(consultant.getByRole("heading", { level: 1, name: `Import in „${dataset}“` })).toBeVisible({
      timeout: 60_000,
    });
    await expect(consultant.getByRole("article", { name: "contract_accounts.csv" })).toBeVisible();
  });

  await test.step("Import übernehmen", async () => {
    const onlyValidRows = consultant.getByLabel("Nur die gültigen Zeilen übernehmen");
    if (await onlyValidRows.isVisible()) await onlyValidRows.check();
    await consultant.getByRole("button", { name: "Import übernehmen" }).click();
    await expect(consultant.getByText("Import als Version 1 übernommen")).toBeVisible({ timeout: 60_000 });
  });

  await test.step("Prüfung starten", async () => {
    await consultant.getByLabel("Stichtag").fill("2026-01-01");
    await consultant.getByRole("button", { name: "Prüfung starten" }).click();
    await openPage(consultant, "Übersicht");
    await expect(consultant.getByLabel("Datenbestand", { exact: true }).locator("option:checked")).toHaveText(dataset);
    await expect(consultant.getByRole("heading", { name: FINISHED })).toBeVisible(ANALYSIS);
    await expect(consultant.getByRole("link", { name: /Kritische Befunde/ })).toBeVisible();
  });

  await test.step("Datenbestand für die anderen Rollen freigeben", async () => {
    await openPage(consultant, "Datensätze");
    await consultant.getByRole("button", { name: "Zugriff verwalten" }).click();
    const dialog = consultant.getByRole("dialog", { name: "Zugriff verwalten" });
    await expect(dialog.getByRole("checkbox").first()).toBeVisible();
    for (const person of await dialog.getByRole("checkbox").all()) await person.check();
    await dialog.getByRole("button", { name: "Zugriff speichern" }).click();
    await expect(dialog).toBeHidden();
  });

  const steward = await openAs(browser, "steward");
  await selectDataset(steward, dataset);

  await test.step("Dublette prüfen und bestätigen", async () => {
    await openPage(steward, "Dublettenprüfung");
    await steward.getByRole("list", { name: "Dublettenkandidaten" }).getByRole("button").first().click();
    await expect(steward.getByText("keine Wahrscheinlichkeit", { exact: false })).toBeVisible();
    await steward.getByRole("button", { name: "In Prüfung nehmen" }).click();
    await steward.getByRole("button", { name: "Entscheidung speichern" }).click();
    await steward.getByRole("button", { name: "Als Dublette bestätigen" }).click();
    await steward.getByLabel("Begründung").fill("Name und Anschrift stimmen überein.");
    await steward.getByRole("button", { name: "Entscheidung speichern" }).click();
    await expect(steward.getByRole("dialog")).toBeHidden();
    await expect(steward.getByRole("button", { name: "Als erledigt markieren" })).toBeVisible();
  });

  let issuePath = "";
  await test.step("Korrektur vorschlagen", async () => {
    await openPage(steward, "Fehlerbearbeitung");
    await filterFindings(steward, account);
    await steward.getByRole("link", { name: `Befund DQ-003 zu ${account} öffnen` }).click();
    await steward.getByRole("button", { name: "Korrektur vorschlagen" }).click();
    const dialog = steward.getByRole("dialog", { name: "Korrektur vorschlagen" });
    await dialog.getByLabel("Zu änderndes Feld").selectOption({ label: "GP-Nummer" });
    await dialog.getByLabel("Neuer Wert").fill(partner);
    await dialog.getByLabel("Begründung").fill("Zuordnung laut Vertragsunterlagen geklärt.");
    await dialog.getByRole("button", { name: "Vorschlag speichern" }).click();
    await expect(dialog).toBeHidden();
    // Four eyes: the author may not approve the proposal.
    await expect(steward.getByRole("button", { name: "Vorschlag freigeben" })).toHaveCount(0);
    issuePath = new URL(steward.url()).pathname;
  });

  const city = "Neustadt Nord";
  await test.step("Datensatz ohne Befund ändern", async () => {
    await openPage(steward, "Datensätze");
    await steward.getByLabel("Suche", { exact: true }).fill(partner);
    await steward.getByRole("button", { name: `Geschäftspartner ${partner} ändern` }).click();
    const dialog = steward.getByRole("dialog", { name: "Datensatz ändern" });
    await dialog.getByLabel("Zu änderndes Feld").selectOption({ label: "Ort" });
    await dialog.getByLabel("Neuer Wert").fill(city);
    await dialog.getByLabel("Begründung").fill("Schreibweise vereinheitlicht.");
    await dialog.getByRole("button", { name: "Vorschlag speichern" }).click();
    await expect(dialog).toBeHidden();
  });

  await test.step("Vorschläge durch eine zweite Person freigeben", async () => {
    const reviewer = await openAs(browser, "reviewer");
    await reviewer.goto(issuePath);
    await reviewer.getByRole("button", { name: "Vorschlag freigeben" }).click();
    await reviewer.getByRole("button", { name: "Freigabe bestätigen" }).click();
    await expect(reviewer.getByRole("dialog")).toBeHidden();
    await expect(reviewer.getByRole("button", { name: "Vorschlag freigeben" })).toHaveCount(0);

    await openPage(reviewer, "Fehlerbearbeitung");
    await reviewer.getByRole("tab", { name: "Änderungsvorschläge" }).click();
    const change = reviewer.getByRole("listitem").filter({ hasText: city });
    await expect(change.getByText("Änderung ohne Befund")).toBeVisible();
    await change.getByRole("button", { name: "Vorschlag freigeben" }).click();
    await reviewer.getByRole("button", { name: "Freigabe bestätigen" }).click();
    await expect(reviewer.getByText("Keine Vorschläge mit diesem Status")).toBeVisible();
    await reviewer.context().close();
  });

  await test.step("Bereinigte Version erstellen", async () => {
    await openPage(steward, "Fehlerbearbeitung");
    await steward.getByRole("button", { name: "Bereinigte Version erstellen" }).click();
    await steward.getByRole("button", { name: "Version erstellen", exact: true }).click();
    await expect(steward.getByText("Version 2 wurde mit 2 Korrekturen erstellt")).toBeVisible({ timeout: 60_000 });

    // The new version carries the change, the previous one keeps the old value.
    await openPage(steward, "Datensätze");
    await steward.getByLabel("Suche", { exact: true }).fill(partner);
    const row = steward.getByRole("row").filter({ hasText: partner });
    await expect(row.getByText(city)).toBeVisible();
    await steward.getByLabel("Angezeigte Version").selectOption({ index: 1 });
    await expect(row).toBeVisible();
    await expect(row.getByText(city)).toHaveCount(0);
    await steward.context().close();
  });

  await test.step("Bereinigte Version prüfen: der Befund ist behoben", async () => {
    await openPage(consultant, "Datenqualität");
    await consultant.getByRole("button", { name: "Neue Prüfung" }).click();
    const dialog = consultant.getByRole("dialog", { name: "Neue Prüfung" });
    await dialog.getByLabel("Stichtag").fill("2026-01-01");
    await dialog.getByRole("button", { name: "Prüfung starten" }).click();
    await expect(dialog).toBeHidden();
    await expect(consultant.getByRole("heading", { name: "Befunde aus Version 2" })).toBeVisible(ANALYSIS);
    await filterFindings(consultant, account);
    await expect(consultant.getByText("Keine Befunde gefunden")).toBeVisible();
  });

  await test.step("Mitarbeiter lesen den freigegebenen Bestand und ändern nichts", async () => {
    const employee = await openAs(browser, "employee");
    await selectDataset(employee, dataset);
    const navigation = employee.getByRole("navigation", { name: "Hauptnavigation" });
    await expect(navigation.getByRole("link", { name: "KI-Assistent" })).toHaveCount(0);

    await openPage(employee, "Datensätze");
    await expect(employee.getByRole("table")).toBeVisible();
    await expect(employee.getByRole("button", { name: /ändern$|löschen|Zugriff verwalten|einblenden/ })).toHaveCount(0);

    await openPage(employee, "Datenimport");
    await expect(employee.getByRole("button", { name: "Dateien prüfen" })).toHaveCount(0);

    await openPage(employee, "Fehlerbearbeitung");
    await employee.getByRole("link", { name: /^Befund .* öffnen$/ }).first().click();
    await expect(employee.getByRole("heading", { name: "Nachweis" })).toBeVisible();
    await expect(employee.getByRole("button", { name: /vorschlagen|speichern|nehmen|freigeben|ablehnen/ })).toHaveCount(0);

    await openPage(employee, "Berichte");
    await expect(employee.getByRole("heading", { level: 1, name: "Berichte" })).toBeVisible();
    await expect(employee.getByRole("button", { name: /Bericht erstellen|löschen/ })).toHaveCount(0);

    await openPage(employee, "Einstellungen");
    await expect(employee.getByRole("tab", { name: /Benutzer|Protokoll/ })).toHaveCount(0);
    await employee.context().close();
  });

  await test.step("Migrationsbereitschaft ansehen", async () => {
    await openPage(consultant, "Migrationsbereitschaft");
    await expect(consultant.getByRole("heading", { name: "Bei Prüfung" })).toBeVisible();
    await expect(consultant.getByRole("heading", { name: "Nach Review" })).toBeVisible();
    await expect(consultant.getByText("Nacharbeit erforderlich").first()).toBeVisible();
    await expect(consultant.getByRole("table", { name: "Bestandteile des Scores" })).toBeVisible();
  });

  await test.step("Bericht erstellen und herunterladen", async () => {
    await openPage(consultant, "Berichte");
    await consultant.getByLabel("Berichtsart").selectOption({ label: "Datenqualitätsbericht" });
    await consultant.getByLabel("Format").selectOption({ label: "HTML" });
    await consultant.getByRole("button", { name: "Bericht erstellen" }).click();
    const reports = consultant.getByRole("table", { name: "Erstellte Berichte" });
    const downloading = consultant.waitForEvent("download");
    await reports.getByRole("button", { name: /herunterladen$/ }).first().click();
    const download = await downloading;
    expect(download.suggestedFilename()).toMatch(/\.html$/);
    expect(await download.failure()).toBeNull();
  });

  await consultant.context().close();
});
