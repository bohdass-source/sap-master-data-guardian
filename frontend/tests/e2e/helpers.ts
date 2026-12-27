import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { type Browser, expect, type Page } from "@playwright/test";

export type DemoUser = "admin" | "consultant" | "steward" | "reviewer" | "auditor" | "employee";

const DATA = path.resolve(__dirname, "../../../data");

export async function login(page: Page, user: DemoUser): Promise<void> {
  const password = process.env.E2E_PASSWORD;
  if (!password) throw new Error("Set E2E_PASSWORD to the password of the demo users.");
  await page.goto("/login");
  await page.getByLabel("Benutzername").fill(user);
  await page.getByLabel("Passwort", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Anmelden" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Übersicht" })).toBeVisible();
}

/** A separate browser session, so that several roles can work one after the other. */
export async function openAs(browser: Browser, user: DemoUser): Promise<Page> {
  const context = await browser.newContext();
  const page = await context.newPage();
  await login(page, user);
  return page;
}

export async function openPage(page: Page, name: string): Promise<void> {
  await page.getByRole("navigation", { name: "Hauptnavigation" }).getByRole("link", { name, exact: true }).click();
}

export async function selectDataset(page: Page, name: string): Promise<void> {
  await page.getByLabel("Datenbestand", { exact: true }).selectOption({ label: name });
}

export function corruptedFiles(): string[] {
  const directory = path.join(DATA, "synthetic/corrupted");
  return readdirSync(directory)
    .filter((name) => name.endsWith(".csv"))
    .map((name) => path.join(directory, name));
}

/** The first contract account whose business partner is known to be missing. */
export function brokenAccount(): string {
  const manifest = JSON.parse(readFileSync(path.join(DATA, "expected_findings/manifest.json"), "utf8")) as {
    expected_findings: { rule_code: string; entity_id: string }[];
  };
  const finding = manifest.expected_findings.find((item) => item.rule_code === "DQ-003");
  if (!finding) throw new Error("The manifest contains no DQ-003 finding.");
  return finding.entity_id;
}

/** Key of a business partner that exists in the uploaded data. */
export function existingPartner(): string {
  const csv = readFileSync(path.join(DATA, "synthetic/corrupted/business_partners.csv"), "utf8");
  const key = csv.split(/\r?\n/)[1]?.split(";")[0];
  if (!key) throw new Error("business_partners.csv is empty.");
  return key;
}
