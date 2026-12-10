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

export interface ParseDiagnostic {
  severity: "info" | "warning" | "error";
  code: string;
  message: string;
}

export interface ParseResultV2 {
  document: Record<string, unknown>;
  diagnostics: ParseDiagnostic[];
  parser_name: string;
  parser_version: string;
  native_v2: boolean;
  completeness?: number | null;
  confidence?: number | null;
}

export interface ExportLoss {
  code: string;
  message: string;
  severity: "info" | "warning" | "error";
  category: "semantic" | "provenance" | "normalization";
  scene_number?: number | null;
  element_id?: string | null;
  field_path?: string | null;
}

export interface ExportResultV2 {
  content: string;
  format: "json" | "fountain" | "fdx" | "txt";
  media_type: string;
  losses: ExportLoss[];
  schema_version: string;
}

export type WasmFormatV2 = "fountain" | "fdx" | "html" | "text";
export type WasmExportFormatV2 = "json" | "fountain" | "fdx" | "txt";

export interface RTFSWasmParser {
  parseFountain(content: string, title?: string, opts?: ParseOptions): Promise<ScriptDocument>;
  parseFdx(xmlContent: string, title?: string, opts?: ParseOptions): Promise<ScriptDocument>;
  parseTranscript(content: string, title?: string, opts?: ParseOptions): Promise<ScriptDocument>;
  exportFountain(docJson: string): Promise<string>;
  exportFdx(docJson: string): Promise<string>;
  parseV2(
    content: string,
    format: WasmFormatV2,
    title?: string,
    opts?: ParseOptions,
  ): Promise<ParseResultV2>;
  exportV2(
    docV2Json: string,
    format: WasmExportFormatV2,
    strict?: boolean,
  ): Promise<ExportResultV2>;
}

const DEFAULT_MAX_INPUT_BYTES = 10 * 1024 * 1024;
const pendingPythonRuns = new WeakMap<PyodideLike, Promise<void>>();

function runPython(
  pyodide: PyodideLike,
  code: string,
  globals: Record<string, string> = {},
): Promise<unknown> {
  // A Pyodide instance shares globals across every parser created from it.
  const run = (pendingPythonRuns.get(pyodide) ?? Promise.resolve()).then(() => {
    for (const [key, value] of Object.entries(globals)) {
      pyodide.globals.set(key, value);
    }
    return pyodide.runPythonAsync(code);
  });
  pendingPythonRuns.set(pyodide, run.then(() => {}, () => {}));
  return run;
}

export async function createRTFSParser(
  pyodide: PyodideLike,
  options: RTFSWasmOptions = {},
): Promise<RTFSWasmParser> {
  const maxInputBytes = options.maxInputBytes ?? DEFAULT_MAX_INPUT_BYTES;
  await pyodide.loadPackage("micropip");
  await runPython(pyodide, `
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
    const jsonStr = (await runPython(pyodide, `
meta = ScriptMetadata(title=_rtfs_title, source="wasm", url="wasm://local")
doc = ${parserClass}().parse(RawScript(content=_rtfs_input, content_type="${contentType}", metadata=meta))
doc.model_dump_json()
    `, { _rtfs_input: content, _rtfs_title: title })) as string;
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
      return (await runPython(
        pyodide,
        `export_fountain(ScriptDocument.model_validate_json(_rtfs_doc_json))`,
        { _rtfs_doc_json: docJson },
      )) as string;
    },
    async exportFdx(docJson: string): Promise<string> {
      return (await runPython(
        pyodide,
        `export_fdx(ScriptDocument.model_validate_json(_rtfs_doc_json))`,
        { _rtfs_doc_json: docJson },
      )) as string;
    },
    async parseV2(
      content: string,
      format: WasmFormatV2,
      title = "Untitled",
      opts?: ParseOptions,
    ): Promise<ParseResultV2> {
      if (opts?.signal?.aborted) {
        throw new RTFSWasmError("Parse aborted");
      }
      if ((format as string) === "pdf") {
        throw new RTFSWasmError("PDF parsing is not supported in browser WASM");
      }
      const parserMap: Record<WasmFormatV2, [string, string]> = {
        fountain: ["rtfs.parsers.fountain_v2", "FountainParserV2"],
        fdx: ["rtfs.parsers.fdx_v2", "FdxParserV2"],
        html: ["rtfs.parsers.html_v2", "HtmlScreenplayParserV2"],
        text: ["rtfs.parsers.transcript_v2", "TranscriptParserV2"],
      };
      const entry = parserMap[format];
      if (!entry) {
        throw new RTFSWasmError(`Unsupported WASM v2 format: ${String(format)}`);
      }
      const byteLen = new TextEncoder().encode(content).byteLength;
      if (byteLen > maxInputBytes) {
        throw new RTFSWasmError(
          `Input size (${byteLen} bytes) exceeds maxInputBytes (${maxInputBytes})`,
        );
      }
      const [modName, clsName] = entry;
      const jsonStr = (await runPython(pyodide, `
from ${modName} import ${clsName}
meta = ScriptMetadata(title=_rtfs_title, source="wasm", url="wasm://local")
res = ${clsName}().parse_v2(RawScript(content=_rtfs_input, content_type="${format}", metadata=meta))
res.model_dump_json()
      `, { _rtfs_input: content, _rtfs_title: title })) as string;
      return JSON.parse(jsonStr) as ParseResultV2;
    },
    async exportV2(
      docV2Json: string,
      format: WasmExportFormatV2,
      strict = false,
    ): Promise<ExportResultV2> {
      const fnMap: Record<WasmExportFormatV2, string> = {
        json: "export_json_v2",
        fountain: "export_fountain_v2",
        fdx: "export_fdx_v2",
        txt: "export_txt_v2",
      };
      const fnName = fnMap[format];
      if (!fnName) {
        throw new RTFSWasmError(`Unsupported WASM v2 export format: ${String(format)}`);
      }
      const strictArg = format === "json" ? "" : `, strict=${strict ? "True" : "False"}`;
      const jsonStr = (await runPython(pyodide, `
from rtfs.exporters.v2 import load_json_v2, ${fnName}
_doc_v2 = load_json_v2(_rtfs_doc_v2_json)
${fnName}(_doc_v2${strictArg}).model_dump_json()
      `, { _rtfs_doc_v2_json: docV2Json })) as string;
      return JSON.parse(jsonStr) as ExportResultV2;
    },
  };
}
