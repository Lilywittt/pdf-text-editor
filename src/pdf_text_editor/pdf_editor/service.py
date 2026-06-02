from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import fitz

from pdf_text_editor.pdf_editor.models import (
    PdfDocumentInfo,
    PdfEditRequest,
    PdfEditResponse,
    PdfExportRequest,
    PdfExportResponse,
    PdfPageInfo,
    PdfTextEdit,
    PdfTextSpan,
    PdfUndoRequest,
    PdfUndoResponse,
    PdfUploadResponse,
)
from pdf_text_editor.settings import Settings

FONT_CANDIDATES = {
    "simsun": Path("C:/Windows/Fonts/simsun.ttc"),
    "stzhongsong": Path("C:/Windows/Fonts/STZHONGS.TTF"),
    "dengxian": Path("C:/Windows/Fonts/Deng.ttf"),
    "dengxian-bold": Path("C:/Windows/Fonts/Dengb.ttf"),
    "simhei": Path("C:/Windows/Fonts/simhei.ttf"),
    "msyh": Path("C:/Windows/Fonts/msyh.ttc"),
    "times": Path("C:/Windows/Fonts/times.ttf"),
    "arial": Path("C:/Windows/Fonts/arial.ttf"),
}
MAX_UNDO_STEPS = 50
FILE_PICKER_TIMEOUT_SECONDS = 180


@dataclass(frozen=True)
class SpanContext:
    span: PdfTextSpan
    line_bbox: tuple[float, float, float, float]


class PdfEditorService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def document_info(self, source: str = "1.pdf", zoom: float = 2.0) -> PdfDocumentInfo:
        pdf_path = self._resolve_pdf(source)
        source_ref = self._source_ref(pdf_path)
        version = pdf_path.stat().st_mtime_ns
        with fitz.open(pdf_path) as doc:
            pages: list[PdfPageInfo] = []
            for page_index, page in enumerate(doc):
                spans = [context.span for context in self._extract_spans(page, page_index)]
                pages.append(
                    PdfPageInfo(
                        page_index=page_index,
                        width=float(page.rect.width),
                        height=float(page.rect.height),
                        image_url=(
                            f"/api/pdf-editor/page-image/{page_index}"
                            f"?source={quote(source_ref)}&zoom={zoom}&v={version}"
                        ),
                        spans=spans,
                    )
                )
        return PdfDocumentInfo(
            source=source_ref,
            download_path=pdf_path,
            page_count=len(pages),
            pages=pages,
        )

    def render_page_png(self, source: str, page_index: int, zoom: float = 2.0) -> bytes:
        pdf_path = self._resolve_pdf(source)
        with fitz.open(pdf_path) as doc:
            page = doc[page_index]
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            return pix.tobytes("png")

    def import_original_pdf(self, filename: str, content: bytes) -> PdfUploadResponse:
        if not content:
            return PdfUploadResponse(status="error", reason="empty PDF file")

        safe_name = _safe_pdf_filename(filename, default_stem="document")
        output_path = self._settings.pdf_original_dir.resolve() / safe_name
        temp_path = output_path.with_name(f".{output_path.stem}.upload{output_path.suffix}")

        try:
            with fitz.open(stream=content, filetype="pdf") as doc:
                if doc.needs_pass:
                    return PdfUploadResponse(
                        status="error",
                        reason="password protected PDF is not supported",
                    )
                if doc.page_count < 1:
                    return PdfUploadResponse(status="error", reason="PDF has no pages")
        except (fitz.FileDataError, RuntimeError, ValueError):
            return PdfUploadResponse(status="error", reason="selected file is not a valid PDF")

        output_path.parent.mkdir(parents=True, exist_ok=True)
        if temp_path.exists():
            temp_path.unlink()

        try:
            temp_path.write_bytes(content)
            temp_path.replace(output_path)
            self._clear_working_state(output_path)
        finally:
            if temp_path.exists():
                temp_path.unlink()

        return PdfUploadResponse(
            status="success",
            output_path=output_path,
            source=self._source_ref(output_path),
        )

    def pick_pdf_file(self) -> PdfUploadResponse:
        try:
            selected_path = _open_pdf_file_dialog(self._settings.pdf_original_dir.resolve())
        except RuntimeError as error:
            return PdfUploadResponse(status="error", reason=str(error))

        if selected_path is None:
            return PdfUploadResponse(status="cancelled", reason="file selection cancelled")
        return self.select_pdf_file(selected_path)

    def select_pdf_file(self, selected_path: Path) -> PdfUploadResponse:
        pdf_path = selected_path.resolve()
        if pdf_path.suffix.lower() != ".pdf":
            return PdfUploadResponse(status="error", reason="selected file is not a PDF")
        if not pdf_path.exists():
            return PdfUploadResponse(status="error", reason="selected file does not exist")

        original_dir = self._settings.pdf_original_dir.resolve()
        if pdf_path == original_dir or original_dir in pdf_path.parents:
            return PdfUploadResponse(
                status="success",
                output_path=pdf_path,
                source=self._source_ref(pdf_path),
            )

        try:
            return self.import_original_pdf(pdf_path.name, pdf_path.read_bytes())
        except OSError as error:
            return PdfUploadResponse(
                status="error",
                reason=f"failed to read selected file: {error}",
            )

    def apply_edits(self, request: PdfEditRequest) -> PdfEditResponse:
        if not request.edits:
            return PdfEditResponse(status="error", reason="no edits supplied")

        source_path = self._resolve_pdf(request.source)
        output_path = self._working_output_path(source_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = output_path.with_name(f".{output_path.stem}.tmp{output_path.suffix}")
        if temp_path.exists():
            temp_path.unlink()

        try:
            with fitz.open(source_path) as doc:
                contexts_by_page = {
                    page_index: self._extract_spans(doc[page_index], page_index)
                    for page_index in sorted({edit.page_index for edit in request.edits})
                }

                edited_count = 0
                for edit in request.edits:
                    contexts = contexts_by_page.get(edit.page_index, [])
                    context = next(
                        (item for item in contexts if item.span.id == edit.span_id),
                        None,
                    )
                    if context is None:
                        continue
                    try:
                        self._replace_span(doc[edit.page_index], context, edit)
                    except ValueError as error:
                        return PdfEditResponse(status="error", reason=str(error))
                    edited_count += 1

                if edited_count == 0:
                    return PdfEditResponse(status="error", reason="no matching spans")

                self._push_undo_snapshot(source_path, output_path)
                doc.save(temp_path, garbage=4, deflate=True)

            temp_path.replace(output_path)
        finally:
            if temp_path.exists():
                temp_path.unlink()

        return PdfEditResponse(
            status="success",
            output_path=output_path,
            source=self._source_ref(output_path),
            edited_count=edited_count,
        )

    def undo_last_edit(self, request: PdfUndoRequest) -> PdfUndoResponse:
        source_path = self._resolve_pdf(request.source)
        output_path = self._working_output_path(source_path)
        snapshot_path = self._pop_undo_snapshot(output_path)
        if snapshot_path is None:
            return PdfUndoResponse(status="error", reason="no undo history")

        output_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = output_path.with_name(f".{output_path.stem}.undo{output_path.suffix}")
        if temp_path.exists():
            temp_path.unlink()

        try:
            shutil.copyfile(snapshot_path, temp_path)
            temp_path.replace(output_path)
            snapshot_path.unlink()
        finally:
            if temp_path.exists():
                temp_path.unlink()

        return PdfUndoResponse(
            status="success",
            output_path=output_path,
            source=self._source_ref(output_path),
        )

    def export_final(self, request: PdfExportRequest) -> PdfExportResponse:
        source_path = self._resolve_pdf(request.source)
        final_path = self._final_output_path(source_path, request.filename)
        final_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = final_path.with_name(f".{final_path.stem}.tmp{final_path.suffix}")
        if temp_path.exists():
            temp_path.unlink()

        try:
            shutil.copyfile(source_path, temp_path)
            temp_path.replace(final_path)
        finally:
            if temp_path.exists():
                temp_path.unlink()

        return PdfExportResponse(status="success", output_path=final_path)

    def _replace_span(self, page: fitz.Page, context: SpanContext, edit: PdfTextEdit) -> None:
        span = context.span
        target_origin = None
        if edit.new_text != "":
            target_origin = _target_origin(page, span, edit)

        rect = fitz.Rect(span.bbox)
        page.add_redact_annot(rect + (-0.8, -0.8, 0.8, 0.8), fill=(1, 1, 1), cross_out=False)
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=0, text=0)

        if edit.new_text == "":
            return

        fontfile = self._font_file(span.font)
        color = _pdf_color(span.color)
        font_digest = hashlib.sha1(f"{span.font}|{fontfile}".encode()).hexdigest()[:10]
        fontname = f"editfont_{font_digest}"
        page.insert_text(
            target_origin,
            edit.new_text,
            fontname=fontname,
            fontfile=str(fontfile) if fontfile else None,
            fontsize=span.size,
            color=color,
            overlay=True,
        )

    def _extract_spans(self, page: fitz.Page, page_index: int) -> list[SpanContext]:
        raw = page.get_text("dict")
        contexts: list[SpanContext] = []
        ordinal = 0
        for block in raw.get("blocks", []):
            for line in block.get("lines", []):
                line_bbox = tuple(float(value) for value in line.get("bbox", (0, 0, 0, 0)))
                for span in line.get("spans", []):
                    text = str(span.get("text", ""))
                    if not text.strip():
                        continue
                    span_id = f"p{page_index}-s{ordinal}"
                    ordinal += 1
                    contexts.append(
                        SpanContext(
                            span=PdfTextSpan(
                                id=span_id,
                                page_index=page_index,
                                text=text,
                                bbox=tuple(float(value) for value in span["bbox"]),
                                origin=tuple(float(value) for value in span.get("origin", (0, 0))),
                                font=str(span.get("font", "")),
                                size=float(span.get("size", 11)),
                                color=int(span.get("color", 0)),
                            ),
                            line_bbox=line_bbox,
                        )
                    )
        return contexts

    def _resolve_pdf(self, source: str) -> Path:
        workspace = self._settings.workspace_dir.resolve()
        original_dir = self._settings.pdf_original_dir.resolve()
        working_dir = self._settings.pdf_working_dir.resolve()
        final_dir = self._settings.pdf_final_dir.resolve()

        raw_path = Path(source)
        candidates = []
        if raw_path.is_absolute():
            candidates.append(raw_path)
        else:
            candidates.extend(
                [
                    workspace / raw_path,
                    original_dir / raw_path,
                    working_dir / raw_path,
                    final_dir / raw_path,
                ]
            )

        pdf_path = next(
            (candidate.resolve() for candidate in candidates if candidate.exists()),
            None,
        )
        if pdf_path is None:
            pdf_path = candidates[0].resolve()

        allowed_roots = (workspace, original_dir, working_dir, final_dir)
        allowed = any(
            pdf_path == root or root in pdf_path.parents
            for root in allowed_roots
        )
        if not allowed:
            raise ValueError("PDF path must stay inside the configured PDF directories")
        if pdf_path.suffix.lower() != ".pdf":
            raise ValueError("source must be a PDF")
        if not pdf_path.exists():
            raise FileNotFoundError(pdf_path)
        return pdf_path

    def _working_output_path(self, source_path: Path) -> Path:
        resolved = source_path.resolve()
        working_dir = self._settings.pdf_working_dir.resolve()
        if resolved == working_dir or working_dir in resolved.parents:
            return resolved

        relative = self._pdf_relative_path(resolved)
        return working_dir / relative

    def _final_output_path(self, source_path: Path, filename: str | None = None) -> Path:
        relative = self._pdf_relative_path(source_path.resolve())
        if filename:
            final_name = _safe_pdf_filename(filename, default_stem=f"{relative.stem}_edited")
        else:
            final_name = f"{relative.stem}_edited.pdf"
        return self._settings.pdf_final_dir.resolve() / relative.with_name(final_name)

    def _push_undo_snapshot(self, source_path: Path, output_path: Path) -> None:
        history_dir = self._undo_history_dir(output_path)
        history_dir.mkdir(parents=True, exist_ok=True)
        existing = self._undo_snapshots(output_path)
        next_index = (max((int(path.stem) for path in existing), default=0) + 1)
        snapshot_path = history_dir / f"{next_index:06d}.pdf"
        shutil.copyfile(source_path, snapshot_path)

        snapshots = self._undo_snapshots(output_path)
        for stale_path in snapshots[:-MAX_UNDO_STEPS]:
            stale_path.unlink()

    def _pop_undo_snapshot(self, output_path: Path) -> Path | None:
        snapshots = self._undo_snapshots(output_path)
        if not snapshots:
            return None
        return snapshots[-1]

    def _clear_working_state(self, source_path: Path) -> None:
        output_path = self._working_output_path(source_path)
        if output_path.exists():
            output_path.unlink()
        history_dir = self._undo_history_dir(output_path)
        if history_dir.exists():
            shutil.rmtree(history_dir)

    def _undo_snapshots(self, output_path: Path) -> list[Path]:
        history_dir = self._undo_history_dir(output_path)
        if not history_dir.exists():
            return []
        return sorted(
            path
            for path in history_dir.glob("*.pdf")
            if path.stem.isdigit()
        )

    def _undo_history_dir(self, output_path: Path) -> Path:
        digest = hashlib.sha1(str(output_path.resolve()).encode()).hexdigest()[:16]
        return self._settings.runtime_tmp_dir / "undo" / digest

    def _pdf_relative_path(self, pdf_path: Path) -> Path:
        for root in (
            self._settings.pdf_original_dir.resolve(),
            self._settings.pdf_working_dir.resolve(),
            self._settings.pdf_final_dir.resolve(),
        ):
            try:
                return Path(
                    *(_safe_filename_part(part) for part in pdf_path.relative_to(root).parts)
                )
            except ValueError:
                continue

        try:
            return Path(
                *(
                    _safe_filename_part(part)
                    for part in pdf_path.relative_to(self._settings.workspace_dir.resolve()).parts
                )
            )
        except ValueError:
            return Path(f"{_safe_filename_part(pdf_path.stem)}.pdf")

    def _source_ref(self, pdf_path: Path) -> str:
        workspace = self._settings.workspace_dir.resolve()
        try:
            return pdf_path.resolve().relative_to(workspace).as_posix()
        except ValueError:
            return str(pdf_path.resolve())

    @staticmethod
    def _font_file(font_name: str) -> Path | None:
        normalized = font_name.lower()
        for key, path in FONT_CANDIDATES.items():
            if key in normalized and path.exists():
                return path
        for path in FONT_CANDIDATES.values():
            if path.exists():
                return path
        return None


def _pdf_color(color: int) -> tuple[float, float, float]:
    red = ((color >> 16) & 255) / 255
    green = ((color >> 8) & 255) / 255
    blue = (color & 255) / 255
    return red, green, blue


def _open_pdf_file_dialog(initial_dir: Path) -> Path | None:
    powershell = shutil.which("powershell.exe") or shutil.which("powershell")
    if powershell is None:
        raise RuntimeError("Windows PowerShell is required to open the file picker")

    initial_dir.mkdir(parents=True, exist_ok=True)
    script = r"""
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
$owner = New-Object System.Windows.Forms.Form
$owner.StartPosition = [System.Windows.Forms.FormStartPosition]::CenterScreen
$owner.Size = New-Object System.Drawing.Size(1, 1)
$owner.ShowInTaskbar = $false
$owner.TopMost = $true
$owner.Opacity = 0
$owner.Show()
$owner.Activate()
$dialog = New-Object System.Windows.Forms.OpenFileDialog
$dialog.InitialDirectory = $env:PDF_TEXT_EDITOR_INITIAL_DIR
$dialog.Filter = "PDF files (*.pdf)|*.pdf"
$dialog.Title = "选择 PDF 文件"
$dialog.Multiselect = $false
$dialog.CheckFileExists = $true
$dialog.CheckPathExists = $true
try {
    if ($dialog.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) {
        [Console]::Out.Write($dialog.FileName)
    }
}
finally {
    $owner.Close()
    $owner.Dispose()
}
"""
    env = os.environ.copy()
    env["PDF_TEXT_EDITOR_INITIAL_DIR"] = str(initial_dir)
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        result = subprocess.run(
            [
                powershell,
                "-NoProfile",
                "-STA",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                script,
            ],
            capture_output=True,
            check=False,
            creationflags=creationflags,
            cwd=initial_dir,
            encoding="utf-8",
            env=env,
            text=True,
            timeout=FILE_PICKER_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("file picker timed out") from error
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise RuntimeError(f"failed to open file picker: {detail or result.returncode}")

    selected = result.stdout.strip()
    if not selected:
        return None
    return Path(selected)


def _target_origin(page: fitz.Page, span: PdfTextSpan, edit: PdfTextEdit) -> fitz.Point:
    target_x = span.origin[0] if edit.x is None else edit.x
    target_y = span.origin[1] if edit.y is None else edit.y
    delta_x = target_x - span.origin[0]
    delta_y = target_y - span.origin[1]
    target_bbox = fitz.Rect(span.bbox) + (delta_x, delta_y, delta_x, delta_y)
    page_rect = page.rect

    if (
        target_bbox.x0 < page_rect.x0
        or target_bbox.y0 < page_rect.y0
        or target_bbox.x1 > page_rect.x1
        or target_bbox.y1 > page_rect.y1
    ):
        raise ValueError("text position must stay inside page bounds")

    return fitz.Point(target_x, target_y)


def _safe_filename_part(value: str) -> str:
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", value).strip(" ._")
    return safe or "document"


def _safe_pdf_filename(value: str, default_stem: str) -> str:
    name = Path(value).name.strip()
    stem = _safe_filename_part(Path(name).stem or default_stem)
    return f"{stem}.pdf"
