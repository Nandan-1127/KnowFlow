import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";

const FIXTURE = path.join(path.dirname(fileURLToPath(import.meta.url)), "fixtures", "retry-policy.txt");
const QUESTION = "How many times does the Aurora scheduler retry a failed job?";

// One path through the product: register, log in, create a knowledge base, upload, ask, check the answer.
// No LLM key is expected, so the answer must be the extractive fallback. It does not judge answer quality.
test("register, upload a txt, ask a question, get a cited extractive answer", async ({ page }) => {
  const unique = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  const email = `e2e-${unique}@example.com`;
  const password = "Smoke-test-pass-1";
  const kbName = `E2E KB ${unique}`;

  // Register (does not sign in), then log in.
  await page.goto("/register");
  await page.locator("#register-email").fill(email);
  await page.locator("#register-password").fill(password);
  await page.locator("#register-confirm").fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText("is registered")).toBeVisible();
  await page.getByRole("link", { name: "Log in" }).click();
  await page.locator("#login-email").fill(email);
  await page.locator("#login-password").fill(password);
  await page.getByRole("button", { name: "Log in" }).click();

  // Create a knowledge base on the hashed-128 embedding (no model download).
  await page.getByRole("link", { name: "Knowledge Bases" }).first().click();
  await page.getByTestId("kb-new").click();
  await page.getByTestId("kb-name").fill(kbName);
  await page.getByTestId("kb-embedding").selectOption("hashed-128");
  await page.getByTestId("kb-create-submit").click();
  await page.getByTestId("kb-card").filter({ hasText: kbName }).click();

  // Upload the txt and wait until the document is ready.
  await page.getByTestId("doc-file-input").setInputFiles(FIXTURE);
  const row = page.getByTestId("doc-row").filter({ hasText: "retry-policy.txt" });
  await expect(row).toBeVisible();
  await expect(row.getByTestId("doc-status")).toHaveText(/ready/i, { timeout: 90_000 });

  // The assistant only offers knowledge bases whose status is ready: wait for that on the list.
  await page.getByRole("link", { name: "Knowledge Bases" }).first().click();
  await expect(page.getByTestId("kb-card").filter({ hasText: kbName })).toContainText(/ready/i, { timeout: 60_000 });

  // Ask a question the txt answers.
  await page.getByRole("link", { name: "Assistant" }).first().click();
  await page.getByTestId("assistant-start").click();
  await page.getByTestId("assistant-input").fill(QUESTION);
  await page.getByTestId("assistant-send").click();

  const answer = page.getByTestId("assistant-answer");
  await expect(answer).toBeVisible({ timeout: 90_000 });
  await expect(answer.getByTestId("assistant-answer-text")).not.toHaveText("");
  await expect(answer.getByTestId("assistant-citation").first()).toBeVisible();
  await expect(answer.getByText("extractive answer (no LLM)")).toBeVisible({ timeout: 30_000 });
});
