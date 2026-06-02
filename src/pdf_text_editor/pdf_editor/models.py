from pathlib import Path

from pydantic import BaseModel


class PdfTextSpan(BaseModel):
    id: str
    page_index: int
    text: str
    bbox: tuple[float, float, float, float]
    origin: tuple[float, float]
    font: str
    size: float
    color: int


class PdfPageInfo(BaseModel):
    page_index: int
    width: float
    height: float
    image_url: str
    spans: list[PdfTextSpan]


class PdfDocumentInfo(BaseModel):
    source: str
    download_path: Path
    page_count: int
    pages: list[PdfPageInfo]


class PdfTextEdit(BaseModel):
    page_index: int
    span_id: str
    new_text: str
    x: float | None = None
    y: float | None = None


class PdfEditRequest(BaseModel):
    source: str = "1.pdf"
    edits: list[PdfTextEdit]


class PdfEditResponse(BaseModel):
    status: str
    output_path: Path | None = None
    source: str | None = None
    edited_count: int = 0
    reason: str | None = None


class PdfUploadResponse(BaseModel):
    status: str
    output_path: Path | None = None
    source: str | None = None
    reason: str | None = None


class PdfUndoRequest(BaseModel):
    source: str = "1.pdf"


class PdfUndoResponse(BaseModel):
    status: str
    output_path: Path | None = None
    source: str | None = None
    reason: str | None = None


class PdfExportRequest(BaseModel):
    source: str = "1.pdf"
    filename: str | None = None


class PdfExportResponse(BaseModel):
    status: str
    output_path: Path | None = None
    reason: str | None = None
