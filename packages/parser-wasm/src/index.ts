export interface PyodideLike {
  loadPackage(names: string | string[]): Promise<void>;
  runPythonAsync(code: string): Promise<unknown>;
  globals: {
    set(key: string, value: unknown): void;
  };
}

export interface ScriptMetadata {
  title: string;
  year?: number | null;
  media_type?: "movie" | "tv";
  writers?: string[];
  source: string;
  format?: "screenplay" | "transcript";
  url: string;
}

export interface ActionElement {
  type: "action";
  text: string;
}

export interface DialogueElement {
  type: "dialogue";
  character: string;
  parenthetical?: string | null;
  lines: string;
  dual?: boolean;
}

export interface TransitionElement {
  type: "transition";
  text: string;
}

export type SceneElement = ActionElement | DialogueElement | TransitionElement;

export interface Scene {
  scene_number: number;
  heading: string;
  location?: string | null;
  time_of_day?: string | null;
  elements: SceneElement[];
}

export interface ScriptDocument {
  metadata: ScriptMetadata;
  scenes: Scene[];
}

export class RTFSWasmError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "RTFSWasmError";
  }
}

export interface RTFSWasmOptions {
  maxInputBytes?: number;
}

export interface ParseOptions {
  signal?: AbortSignal;
}

export interface RTFSWasmParser {
  parseFountain(content: string, title?: string, opts?: ParseOptions): Promise<ScriptDocument>;
  parseFdx(xmlContent: string, title?: string, opts?: ParseOptions): Promise<ScriptDocument>;
  parseTranscript(content: string, title?: string, opts?: ParseOptions): Promise<ScriptDocument>;
  exportFountain(docJson: string): Promise<string>;
  exportFdx(docJson: string): Promise<string>;
}

const DEFAULT_MAX_INPUT_BYTES = 10 * 1024 * 1024;

export async function createRTFSParser(
  pyodide: PyodideLike,
  options: RTFSWasmOptions = {},
): Promise<RTFSWasmParser> {
  const maxInputBytes = options.maxInputBytes ?? DEFAULT_MAX_INPUT_BYTES;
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
    opts?: ParseOptions,
  ): Promise<ScriptDocument> {
    if (opts?.signal?.aborted) {
      throw new RTFSWasmError("Parse aborted");
    }
    const byteLen = new TextEncoder().encode(content).byteLength;
    if (byteLen > maxInputBytes) {
      throw new RTFSWasmError(
        `Input size (${byteLen} bytes) exceeds maxInputBytes (${maxInputBytes})`,
      );
    }
    pyodide.globals.set("_rtfs_input", content);
    pyodide.globals.set("_rtfs_title", title);
    const jsonStr = (await pyodide.runPythonAsync(`
meta = ScriptMetadata(title=_rtfs_title, source="wasm", url="wasm://local")
doc = ${parserClass}().parse(RawScript(content=_rtfs_input, content_type="${contentType}", metadata=meta))
doc.model_dump_json()
    `)) as string;
    if (opts?.signal?.aborted) {
      throw new RTFSWasmError("Parse aborted");
    }
    return JSON.parse(jsonStr) as ScriptDocument;
  }

  return {
    parseFountain: (content, title = "Untitled", opts) =>
      runParse("FountainParser", "fountain", content, title, opts),
    parseFdx: (xmlContent, title = "Untitled", opts) =>
      runParse("FdxParser", "fdx", xmlContent, title, opts),
    parseTranscript: (content, title = "Untitled", opts) =>
      runParse("TranscriptParser", "text", content, title, opts),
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
