/* Pyodide Web Worker powered by rtfs-parser-wasm (npm) */
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v0.27.2/full/pyodide.mjs";
import { createRTFSParser } from "https://cdn.jsdelivr.net/npm/rtfs-parser-wasm@0.1.12/dist/index.js"; // x-release-please-version

let runtimeReady = null;

async function ensureRuntime() {
  if (runtimeReady) return runtimeReady;
  runtimeReady = (async () => {
    self.postMessage({ type: "status", message: "Loading Pyodide WebAssembly..." });
    const pyodide = await loadPyodide();
    self.postMessage({ type: "status", message: "Installing pydantic & rtfs-parser-wasm..." });
    await pyodide.loadPackage("micropip");
    const micropip = pyodide.pyimport("micropip");
    try {
      await micropip.install("pydantic");
    } finally {
      if (typeof micropip.destroy === "function") {
        micropip.destroy();
      }
    }
    const rtfs = await createRTFSParser(pyodide);
    await pyodide.runPythonAsync(`
from dataclasses import asdict
from rtfs.exporters.stats_exp import compute_stats, export_stats_mermaid
    `);
    self.postMessage({ type: "ready" });
    return { pyodide, rtfs };
  })().catch((err) => {
    runtimeReady = null;
    throw err;
  });
  return runtimeReady;
}

self.onmessage = async (event) => {
  const { id, type, content, format, title } = event.data || {};
  if (type === "init") {
    try {
      await ensureRuntime();
    } catch (err) {
      self.postMessage({ id, ok: false, error: String(err) });
    }
    return;
  }

  if (type === "parse") {
    try {
      const { pyodide, rtfs } = await ensureRuntime();
      const fmt = String(format || "fountain").trim().toLowerCase();
      const safeTitle = title || "Untitled";

      let doc;
      if (fmt === "fdx") {
        doc = await rtfs.parseFdx(content || "", safeTitle);
      } else if (fmt === "txt") {
        doc = await rtfs.parseTranscript(content || "", safeTitle);
      } else {
        doc = await rtfs.parseFountain(content || "", safeTitle);
      }

      const astJson = JSON.stringify(doc, null, 2);
      const [fountain, fdx] = await Promise.all([
        rtfs.exportFountain(astJson),
        rtfs.exportFdx(astJson),
      ]);

      pyodide.globals.set("_rtfs_ast_json", astJson);
      const analyticsJson = await pyodide.runPythonAsync(`
import json
_doc = ScriptDocument.model_validate_json(_rtfs_ast_json)
_stats = compute_stats(_doc)
json.dumps({"stats": asdict(_stats), "mermaid": export_stats_mermaid(_stats)}, ensure_ascii=False)
      `);
      const analytics = JSON.parse(analyticsJson);

      self.postMessage({
        id,
        ok: true,
        result: {
          astJson,
          fountain,
          fdx,
          stats: analytics.stats,
          mermaid: analytics.mermaid,
        },
      });
    } catch (err) {
      self.postMessage({ id, ok: false, error: err && err.message ? err.message : String(err) });
    }
  }
};
