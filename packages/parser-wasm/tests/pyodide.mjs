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

const secondParser = await createRTFSParser(pyodide);
const [first, second, legacy] = await Promise.all([
  rtfs.parseV2("INT. KITCHEN - NIGHT\n\nSteam.", "fountain", "First"),
  secondParser.parseV2("EXT. GARDEN - DAY\n\nRain.", "fountain", "Second"),
  rtfs.parseFountain("INT. STUDY - DAY\n\nBooks.", "Legacy"),
]);
assert.deepEqual(
  [first.document, second.document, legacy].map((d) => [d.metadata.title, d.scenes[0].heading]),
  [["First", "INT. KITCHEN - NIGHT"], ["Second", "EXT. GARDEN - DAY"], ["Legacy", "INT. STUDY - DAY"]],
);

const [firstExport, secondExport] = await Promise.all([
  rtfs.exportV2(JSON.stringify(first.document), "fountain"),
  secondParser.exportV2(JSON.stringify(second.document), "fdx"),
]);
assert.match(firstExport.content, /INT\. KITCHEN - NIGHT/);
assert.doesNotMatch(firstExport.content, /GARDEN/);
assert.match(secondExport.content, /EXT\. GARDEN - DAY/);
assert.doesNotMatch(secondExport.content, /KITCHEN/);

await assert.rejects(rtfs.exportV2("invalid JSON", "json"));
assert.equal((await rtfs.parseV2(fountain, "fountain", "After error")).document.metadata.title, "After error");

console.log("Live Pyodide test passed: v1 parse/export and concurrent v2 calls");
