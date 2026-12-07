import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const distFile = path.resolve(__dirname, "../dist/index.js");
const distCode = fs.readFileSync(distFile, "utf8");

const server = http.createServer((req, res) => {
  if (req.url === "/dist/index.js") {
    res.writeHead(200, { "Content-Type": "application/javascript" });
    res.end(distCode);
    return;
  }
  res.writeHead(200, { "Content-Type": "text/html" });
  res.end(`<!doctype html><html><body><script type="module">
    import { createRTFSParser } from "/dist/index.js";
    const globals = new Map();
    const pyodide = {
      async loadPackage() {},
      globals: { set(k, v) { globals.set(k, v); } },
      async runPythonAsync(code) {
        if (code.includes("micropip.install")) return undefined;
        if (code.includes("model_dump_json")) {
          return JSON.stringify({ metadata: { title: globals.get("_rtfs_title") }, scenes: [{ scene_number: 1 }] });
        }
        return "INT. LAB - DAY";
      }
    };
    const parser = await createRTFSParser(pyodide);
    const doc = await parser.parseFountain("INT. LAB - DAY", "Smoke");
    const exported = await parser.exportFountain(JSON.stringify(doc));
    window.__smokeResult = { title: doc.metadata.title, scenes: doc.scenes.length, exported };
  </script></body></html>`);
});

await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const { port } = server.address();

const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  await page.goto(`http://127.0.0.1:${port}/`);
  await page.waitForFunction(() => Boolean(window.__smokeResult));
  const result = await page.evaluate(() => window.__smokeResult);
  assert.equal(result.title, "Smoke");
  assert.equal(result.scenes, 1);
  assert.equal(result.exported, "INT. LAB - DAY");
  console.log("Playwright WASM smoke test passed:", result);
} finally {
  await browser.close();
  server.close();
}
