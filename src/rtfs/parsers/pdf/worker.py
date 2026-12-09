from __future__ import annotations

import asyncio
import multiprocessing
import os
import tempfile
import time
from collections.abc import Callable
from multiprocessing.process import BaseProcess
from pathlib import Path

from rtfs.core.cache.base import decode_raw_script, encode_raw_script
from rtfs.core.exceptions import ParseError, ResourceLimitError
from rtfs.core.models import RawScript, ScriptDocument
from rtfs.core.models_v2 import ParseResult
from rtfs.parsers.pdf.parser import PdfScreenplayParser
from rtfs.parsers.pdf.v2 import PdfScreenplayParserV2


def _pdf_worker_v2_main(raw_json_path: str, out_json_path: str, err_path: str) -> None:
    """Top-level spawn-compatible worker entry point for isolated native PDF v2 parsing."""
    try:
        raw_bytes = Path(raw_json_path).read_bytes()
        raw = decode_raw_script(raw_bytes)
        res = PdfScreenplayParserV2().parse_v2(raw)
        Path(out_json_path).write_text(res.model_dump_json(), encoding="utf-8")
    except Exception as exc:
        Path(err_path).write_text(f"{type(exc).__name__}: {exc}", encoding="utf-8")
        raise SystemExit(2) from exc


def _pdf_worker_main(raw_json_path: str, out_json_path: str, err_path: str) -> None:
    """Top-level spawn-compatible worker entry point for isolated PDF parsing."""
    try:
        raw_bytes = Path(raw_json_path).read_bytes()
        raw = decode_raw_script(raw_bytes)
        doc = PdfScreenplayParser().parse(raw)
        Path(out_json_path).write_text(doc.model_dump_json(), encoding="utf-8")
    except Exception as exc:
        Path(err_path).write_text(f"{type(exc).__name__}: {exc}", encoding="utf-8")
        raise SystemExit(2) from exc


class PdfWorkerManager:
    """Bounded, spawn-isolated PDF parsing worker manager with timeout and cancellation cleanup."""

    def __init__(
        self,
        *,
        max_workers: int = 2,
        max_pending: int = 16,
        timeout: float = 30.0,
        worker_target: Callable[[str, str, str], None] = _pdf_worker_main,
    ) -> None:
        self.max_workers = max(1, max_workers)
        self.max_pending = max(1, max_pending)
        self.timeout = max(0.05, timeout)
        self._worker_target = worker_target
        self._ctx = multiprocessing.get_context("spawn")
        self._active_procs: set[BaseProcess] = set()
        self._pending = 0
        self._closed = False
        self._sem: asyncio.Semaphore | None = None
        self._sem_loop: asyncio.AbstractEventLoop | None = None

    def _get_semaphore(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if self._sem is None or self._sem_loop is not loop:
            self._sem = asyncio.Semaphore(self.max_workers)
            self._sem_loop = loop
        return self._sem

    @staticmethod
    def _is_alive(proc: BaseProcess) -> bool:
        try:
            return proc.is_alive()
        except ValueError:
            return False

    def _terminate_proc(self, proc: BaseProcess) -> None:
        if self._is_alive(proc):
            proc.terminate()
            proc.join(timeout=0.5)
        if self._is_alive(proc):
            proc.kill()
            proc.join(timeout=0.5)
        if not self._is_alive(proc):
            self._active_procs.discard(proc)
            try:
                proc.close()
            except ValueError:
                pass

    async def parse(self, raw: RawScript) -> ScriptDocument:
        if self._closed:
            raise RuntimeError("PdfWorkerManager is closed")
        if self._pending >= self.max_pending:
            raise ResourceLimitError(
                f"PDF worker queue saturated ({self._pending}/{self.max_pending} pending)."
            )
        self._pending += 1
        sem = self._get_semaphore()
        try:
            async with sem:
                if self._closed:
                    raise RuntimeError("PdfWorkerManager is closed")
                return await self._run_isolated(raw)
        finally:
            self._pending -= 1

    async def _run_isolated(self, raw: RawScript) -> ScriptDocument:
        with tempfile.TemporaryDirectory(prefix="rtfs-pdf-worker-") as tmpdir:
            raw_path = os.path.join(tmpdir, "raw.json")
            out_path = os.path.join(tmpdir, "out.json")
            err_path = os.path.join(tmpdir, "err.txt")
            Path(raw_path).write_bytes(encode_raw_script(raw))

            proc: BaseProcess = self._ctx.Process(
                target=self._worker_target,
                args=(raw_path, out_path, err_path),
            )
            proc.start()
            self._active_procs.add(proc)
            deadline = time.monotonic() + self.timeout
            exitcode: int | None = None
            try:
                while self._is_alive(proc):
                    if self._closed:
                        self._terminate_proc(proc)
                        raise RuntimeError("PdfWorkerManager is closed")
                    if time.monotonic() >= deadline:
                        self._terminate_proc(proc)
                        raise ResourceLimitError(f"PDF parsing timed out after {self.timeout:.2f}s")
                    await asyncio.sleep(0.01)
                if self._closed:
                    self._terminate_proc(proc)
                    raise RuntimeError("PdfWorkerManager is closed")
                proc.join(timeout=0.5)
                exitcode = proc.exitcode
                if not self._is_alive(proc):
                    self._active_procs.discard(proc)
                    try:
                        proc.close()
                    except ValueError:
                        pass
            except BaseException:
                self._terminate_proc(proc)
                raise

            if exitcode != 0:
                detail = (
                    Path(err_path).read_text(encoding="utf-8").strip()
                    if Path(err_path).exists()
                    else f"worker exited with code {exitcode}"
                )
                raise ParseError(f"Isolated PDF worker failed: {detail}")

            if not Path(out_path).exists():
                raise ParseError("Isolated PDF worker produced no output")

            return ScriptDocument.model_validate_json(Path(out_path).read_text(encoding="utf-8"))

    async def parse_v2(self, raw: RawScript) -> ParseResult:
        if self._closed:
            raise RuntimeError("PdfWorkerManager is closed")
        if self._pending >= self.max_pending:
            raise ResourceLimitError(
                f"PDF worker queue saturated ({self._pending}/{self.max_pending} pending)."
            )
        self._pending += 1
        sem = self._get_semaphore()
        try:
            async with sem:
                if self._closed:
                    raise RuntimeError("PdfWorkerManager is closed")
                return await self._run_isolated_v2(raw)
        finally:
            self._pending -= 1

    async def _run_isolated_v2(self, raw: RawScript) -> ParseResult:
        with tempfile.TemporaryDirectory(prefix="rtfs-pdf-v2-worker-") as tmpdir:
            raw_path = os.path.join(tmpdir, "raw.json")
            out_path = os.path.join(tmpdir, "out.json")
            err_path = os.path.join(tmpdir, "err.txt")
            Path(raw_path).write_bytes(encode_raw_script(raw))

            proc: BaseProcess = self._ctx.Process(
                target=_pdf_worker_v2_main,
                args=(raw_path, out_path, err_path),
            )
            proc.start()
            self._active_procs.add(proc)
            deadline = time.monotonic() + self.timeout
            exitcode: int | None = None
            try:
                while self._is_alive(proc):
                    if self._closed:
                        self._terminate_proc(proc)
                        raise RuntimeError("PdfWorkerManager is closed")
                    if time.monotonic() >= deadline:
                        self._terminate_proc(proc)
                        raise ResourceLimitError(
                            f"PDF v2 parsing timed out after {self.timeout:.2f}s"
                        )
                    await asyncio.sleep(0.01)
                if self._closed:
                    self._terminate_proc(proc)
                    raise RuntimeError("PdfWorkerManager is closed")
                proc.join(timeout=0.5)
                exitcode = proc.exitcode
                if not self._is_alive(proc):
                    self._active_procs.discard(proc)
                    try:
                        proc.close()
                    except ValueError:
                        pass
            except BaseException:
                self._terminate_proc(proc)
                raise

            if exitcode != 0:
                detail = (
                    Path(err_path).read_text(encoding="utf-8").strip()
                    if Path(err_path).exists()
                    else f"worker exited with code {exitcode}"
                )
                raise ParseError(f"Isolated PDF v2 worker failed: {detail}")

            if not Path(out_path).exists():
                raise ParseError("Isolated PDF v2 worker produced no output")

            return ParseResult.model_validate_json(Path(out_path).read_text(encoding="utf-8"))

    async def close(self) -> None:
        self._closed = True
        for proc in list(self._active_procs):
            self._terminate_proc(proc)
