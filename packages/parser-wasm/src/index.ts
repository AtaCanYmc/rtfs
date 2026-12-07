export interface PyodideLike {
  loadPackage(names: string | string[]): Promise<void>;
  runPythonAsync(code: string): Promise<unknown>;
  globals: {
    set(key: string, value: unknown): void;
  };
}

export interface RTFSWasmParser {
  parseFountain(content: string, title?: string): Promise<Record<string, unknown>>;
  parseFdx(xmlContent: string, title?: string): Promise<Record<string, unknown>>;
  parseTranscript(content: string, title?: string): Promise<Record<string, unknown>>;
  exportFountain(docJson: string): Promise<string>;
  exportFdx(docJson: string): Promise<string>;
}

export async function createRTFSParser(pyodide: PyodideLike): Promise<RTFSWasmParser> {
  await pyodide.loadPackage("micropip");
  await pyodide.runPythonAsync(`
import micropip
await micropip.install("pyrtfs", deps=False)
from rtfs.core.models import RawScript, ScriptDocument, ScriptMetadata
from rtfs.parsers.fountain import FountainParser
from rtfs.parsers.fdx import FdxParser
from rtfs.parsers.transcript import TranscriptParser
from rtfs.exporters.fountain_exp import export_fountain
from rtfs.exporters.fdx_exp import export_fdx
  `);

  async function runParse(
    parserClass: string,
    contentType: string,
    content: string,
    title: string,
  ): Promise<Record<string, unknown>> {
    pyodide.globals.set("_rtfs_input", content);
    pyodide.globals.set("_rtfs_title", title);
    const jsonStr = (await pyodide.runPythonAsync(`
meta = ScriptMetadata(title=_rtfs_title, source="wasm", url="wasm://local")
doc = ${parserClass}().parse(RawScript(content=_rtfs_input, content_type="${contentType}", metadata=meta))
doc.model_dump_json()
    `)) as string;
    return JSON.parse(jsonStr) as Record<string, unknown>;
  }

  return {
    parseFountain: (content, title = "Untitled") =>
      runParse("FountainParser", "fountain", content, title),
    parseFdx: (xmlContent, title = "Untitled") =>
      runParse("FdxParser", "fdx", xmlContent, title),
    parseTranscript: (content, title = "Untitled") =>
      runParse("TranscriptParser", "text", content, title),
    async exportFountain(docJson: string): Promise<string> {
      pyodide.globals.set("_rtfs_doc_json", docJson);
      return (await pyodide.runPythonAsync(
        `export_fountain(ScriptDocument.model_validate_json(_rtfs_doc_json))`,
      )) as string;
    },
    async exportFdx(docJson: string): Promise<string> {
      pyodide.globals.set("_rtfs_doc_json", docJson);
      return (await pyodide.runPythonAsync(
        `export_fdx(ScriptDocument.model_validate_json(_rtfs_doc_json))`,
      )) as string;
    },
  };
}
