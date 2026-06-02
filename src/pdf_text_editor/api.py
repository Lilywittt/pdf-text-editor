from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, Response

from pdf_text_editor.pdf_editor.models import (
    PdfDocumentInfo,
    PdfEditRequest,
    PdfEditResponse,
    PdfExportRequest,
    PdfExportResponse,
    PdfUndoRequest,
    PdfUndoResponse,
    PdfUploadResponse,
)
from pdf_text_editor.pdf_editor.service import PdfEditorService
from pdf_text_editor.settings import get_settings

app = FastAPI(title="PDF Text Editor", version="0.2.0")


@lru_cache
def get_pdf_editor() -> PdfEditorService:
    return PdfEditorService(get_settings())


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/pdf-editor")
def pdf_editor_page() -> FileResponse:
    page_path = Path(__file__).resolve().parent / "static" / "pdf_editor.html"
    return FileResponse(page_path)


@app.get("/api/pdf-editor/document", response_model=PdfDocumentInfo)
def pdf_document(source: str = "1.pdf", zoom: float = 2.0) -> PdfDocumentInfo:
    return get_pdf_editor().document_info(source=source, zoom=zoom)


@app.get("/api/pdf-editor/page-image/{page_index}")
def pdf_page_image(page_index: int, source: str = "1.pdf", zoom: float = 2.0) -> Response:
    png = get_pdf_editor().render_page_png(source=source, page_index=page_index, zoom=zoom)
    return Response(content=png, media_type="image/png")


@app.post("/api/pdf-editor/pick-file", response_model=PdfUploadResponse)
def pdf_pick_file() -> PdfUploadResponse:
    return get_pdf_editor().pick_pdf_file()


@app.post("/api/pdf-editor/upload", response_model=PdfUploadResponse)
async def pdf_upload(request: Request, filename: str = "document.pdf") -> PdfUploadResponse:
    return get_pdf_editor().import_original_pdf(filename, await request.body())


@app.post("/api/pdf-editor/save", response_model=PdfEditResponse)
def pdf_save(request: PdfEditRequest) -> PdfEditResponse:
    return get_pdf_editor().apply_edits(request)


@app.post("/api/pdf-editor/undo", response_model=PdfUndoResponse)
def pdf_undo(request: PdfUndoRequest) -> PdfUndoResponse:
    return get_pdf_editor().undo_last_edit(request)


@app.post("/api/pdf-editor/export", response_model=PdfExportResponse)
def pdf_export(request: PdfExportRequest) -> PdfExportResponse:
    return get_pdf_editor().export_final(request)


@app.get("/api/pdf-editor/download")
def pdf_download(path: str) -> FileResponse:
    pdf_path = Path(path).resolve()
    settings = get_settings()
    workspace = settings.workspace_dir.resolve()
    allowed_roots = (
        workspace,
        settings.pdf_original_dir.resolve(),
        settings.pdf_working_dir.resolve(),
        settings.pdf_final_dir.resolve(),
    )
    if not any(pdf_path == root or root in pdf_path.parents for root in allowed_roots):
        raise ValueError("download path must stay inside workspace")
    return FileResponse(pdf_path, filename=pdf_path.name, media_type="application/pdf")
