// Live integration test: real Pyodide runtime + pyrtfs (needs network).
// Unlike smoke.mjs (fake Pyodide), this exercises actual Fountain/FDX parsing.
// Set RTFS_WHEEL=/path/to/pyrtfs-*.whl to test a local build instead of PyPI.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { loadPyodide } from "pyodide";
import { createRTFSParser } from "../dist/index.js";

const pyodide = await loadPyodide();
await pyodide.loadPackage("pydantic");
if (process.env.RTFS_WHEEL) {
  pyodide.unpackArchive(new Uint8Array(readFileSync(process.env.RTFS_WHEEL)), "zip");
}
const rtfs = await createRTFSParser(pyodide);

const fountain = `INT. KITCHEN - NIGHT

Ana stares at the kettle.

ANA
It never boils when you watch it.

CUT TO:

EXT. GARDEN - DAY

Rain.
`;

const doc = await rtfs.parseFountain(fountain, "Kettle");
assert.equal(doc.metadata.title, "Kettle");
assert.equal(doc.scenes.length, 2, "fountain scenes");
const dlg = doc.scenes[0].elements.find((e) => e.type === "dialogue");
assert.ok(dlg, "fountain dialogue");
assert.equal(dlg.character, "ANA");

const fdx = await rtfs.exportFdx(JSON.stringify(doc));
assert.match(fdx, /<FinalDraft/);
const back = await rtfs.parseFdx(fdx, "Kettle");
assert.equal(back.scenes.length, 2, "fdx round-trip scenes");
assert.ok(
  back.scenes[0].elements.some((e) => e.type === "dialogue" && e.character === "ANA"),
  "fdx dialogue",
);

const fountainOut = await rtfs.exportFountain(JSON.stringify(back));
assert.match(fountainOut, /INT\. KITCHEN - NIGHT/);

const transcript = await rtfs.parseTranscript("ZELDA: Did you order pie?\nMARCUS: Twice.\n", "Transcript");
assert.equal(transcript.metadata.title, "Transcript");
assert.ok(
  transcript.scenes[0].elements.some((e) => e.type === "dialogue" && e.character === "ZELDA"),
  "transcript dialogue (selectolax must stay a lazy import)",
);

console.log("Live Pyodide test passed: fountain + fdx + transcript parse/export");
