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
import importlib.util
import micropip
async def _install_pyrtfs():
    try:
        await micropip.install("pyrtfs", deps=False)
    except Exception:
        # e.g. micropip 0.8 (Pyodide 0.27) cannot install PyPI wheels with deps=False;
        # unpack the pure-Python wheel straight into site-packages instead.
        import site
        from pyodide.http import pyfetch
        meta = await (await pyfetch("https://pypi.org/pypi/pyrtfs/json")).json()
        whl = next(u["url"] for u in meta["urls"] if u["packagetype"] == "bdist_wheel")
        await (await pyfetch(whl)).unpack_archive(
            extract_dir=site.getsitepackages()[0], format="zip"
        )
if importlib.util.find_spec("rtfs") is None:  # skip if caller preinstalled pyrtfs
    await _install_pyrtfs()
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
