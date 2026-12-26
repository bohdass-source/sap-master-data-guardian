import { expect, test } from "@playwright/test";
import { login, openPage, selectDataset } from "./helpers";

test("der Browserverlauf stellt Suche und Datenbestand wieder her", async ({ page }) => {
  await login(page, "consultant");
  const names = [`Verlauf A ${Date.now()}`, `Verlauf B ${Date.now()}`];
  // Two assessed data sets, created through the API of the signed-in session.
  await page.evaluate(async (titles) => {
    const call = async (path: string, token: string, body?: unknown) => {
      const response = await fetch(`/api/v1${path}`, {
        method: body ? "POST" : "GET",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": token },
        body: body ? JSON.stringify(body) : undefined,
      });
      if (!response.ok) throw new Error(`${path}: ${response.status} ${await response.text()}`);
      return response.json();
    };
    const token = (await call("/auth/me", "")).csrf_token;
    const profiles = await call("/profiles", token);
    for (const name of titles) {
      const job = await call("/imports/from-source", token, { source: "synthetic_corrupted", dataset_name: name });
      const committed = await call(`/imports/${job.id}/commit`, token, {});
      const run = await call("/assessments", token, {
        snapshot_id: committed.snapshot_id,
        profile_id: profiles[0].id,
      });
      for (;;) {
        const { status } = await call(`/assessments/${run.id}`, token);
        if (status === "completed") break;
        if (status === "failed") throw new Error("assessment failed");
        await new Promise((resolve) => setTimeout(resolve, 500));
      }
    }
  }, names);
  await page.reload();

  await selectDataset(page, names[0]!);
  await openPage(page, "Fehlerbearbeitung");
  await page.goto("/fehlerbearbeitung?suche=MALO-0000329");
  const search = page.getByRole("searchbox");
  await expect(search).toHaveValue("MALO-0000329");
  await openPage(page, "Fehlerbearbeitung");
  await expect(search).toHaveValue("");
  await page.goBack();
  await expect(search).toHaveValue("MALO-0000329");
  await page.waitForTimeout(700); // longer than the pause before a search is reported
  await expect(page).toHaveURL(/suche=MALO-0000329/);

  await openPage(page, "Dublettenprüfung");
  await page.getByRole("list", { name: "Dublettenkandidaten" }).getByRole("button").first().click();
  await expect(page.getByRole("heading", { name: /^Vergleich / })).toBeVisible();
  await selectDataset(page, names[1]!);
  await expect(page.getByRole("heading", { name: /^Vergleich / })).toBeHidden();
  await page.goBack();
  await expect(page.getByRole("heading", { name: /^Vergleich / })).toBeVisible();
  await expect(page.getByLabel("Datenbestand", { exact: true }).locator("option:checked")).toHaveText(names[0]!);
});
