/**
 * Capture screenshots of the Detective Board's key UI states, for visual
 * regression checks after CSS/JS changes. Requires the API server running
 * at http://127.0.0.1:8000 and the local model reachable.
 *
 *   npm install --no-save playwright
 *   npx --yes playwright install chromium
 *   node scripts/ui_snapshots.mjs [output_dir]
 */
import { chromium } from "playwright";
import { mkdirSync } from "fs";

const BASE = "http://127.0.0.1:8000/";
const outDir = process.argv[2] || "ui_snapshots";
mkdirSync(outDir, { recursive: true });

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1500, height: 950 } });
page.on("pageerror", (err) => console.log("PAGE ERROR:", err.message));

async function shot(name) {
  await page.waitForTimeout(250);
  await page.screenshot({ path: `${outDir}/${name}.png` });
  console.log("saved", name);
}

await page.goto(BASE, { waitUntil: "networkidle" });
await shot("01_home");

// Seeded case with a validated finding
await page.click("#run-case-btn");
await shot("02_loading");
await page.waitForSelector(".case-card, .state-card.success", { timeout: 60000 });
await shot("03_seeded_result_with_issue");

// Clean seeded case -> "No Issues Found"
await page.selectOption("#case-select", "flaskcart-clean-001");
await page.click("#run-case-btn");
await page.waitForSelector(".state-card.success, .case-card", { timeout: 60000 });
await shot("04_clean_result");

// Judge Challenge Mode -> a hallucination gets suppressed
await page.click("#challenge-btn");
await page.fill("#challenge-input", "def divide(a, b):\n    return a / b\n");
await shot("05_challenge_panel");
await page.click("#challenge-run-btn");
await page.waitForFunction(
  () => document.querySelector("#case-list") && document.querySelector("#case-list").children.length > 0,
  { timeout: 60000 }
);
await shot("06_challenge_suppressed_finding");

// Local Repo panel -> real custom-repo review
await page.click("#localrepo-btn");
await page.fill(
  "#localrepo-path",
  "C:\\Users\\peeta\\Desktop\\AI PR Review\\custom-demo-repos\\auth-gateway"
);
await page.fill("#localrepo-base-ref", "8abc23a3017bd9febee385a6b6025848f29136ab");
await page.fill("#localrepo-head-ref", "d7dbf675f26a87b9b0c01895f8c1b8f1aa27a98a");
await page.click("#localrepo-check-btn");
await shot("07_localrepo_check");
await page.click("#localrepo-run-btn");
await page.waitForSelector(".case-card, .state-card.success", { timeout: 60000 });
await shot("08_localrepo_result");

// Error state: bad local repo path
await page.fill("#localrepo-path", "Z:\\definitely\\not\\a\\repo");
await page.click("#localrepo-run-btn");
await page.waitForSelector(".state-card.error", { timeout: 15000 });
await shot("09_error_state");

await browser.close();
console.log("done ->", outDir);
