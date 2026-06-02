from pathlib import Path

import fitz

from pdf_text_editor.pdf_editor.models import (
    PdfEditRequest,
    PdfExportRequest,
    PdfTextEdit,
    PdfUndoRequest,
)
from pdf_text_editor.pdf_editor.service import PdfEditorService
from pdf_text_editor.settings import Settings


def _create_sample_pdf(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "D", fontsize=12)
    page.insert_text((72, 96), "F", fontsize=12)
    page.insert_text((72, 120), "F", fontsize=12)
    page.insert_text((72, 144), "B", fontsize=12)
    doc.save(path)


def _standalone_count(page: fitz.Page, value: str) -> int:
    tokens = [line.strip() for line in page.get_text().splitlines()]
    return sum(token == value for token in tokens)


def _create_settings(workspace: Path) -> Settings:
    settings = Settings(
        WORKSPACE_DIR=workspace,
        PDF_ORIGINAL_DIR=workspace / "documents" / "original",
        PDF_WORKING_DIR=workspace / "outputs" / "working",
        PDF_FINAL_DIR=workspace / "outputs" / "final",
        TMP_DIR=workspace / "tmp",
    )
    settings.ensure_dirs()
    return settings


def test_pdf_editor_imports_selected_pdf_and_resets_working_copy(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    settings = _create_settings(workspace)
    external_path = tmp_path / "external.pdf"
    _create_sample_pdf(external_path)
    stale_working_path = settings.pdf_working_dir / "external.pdf"
    _create_sample_pdf(stale_working_path)
    service = PdfEditorService(settings)

    response = service.import_original_pdf("external.pdf", external_path.read_bytes())

    assert response.status == "success"
    assert response.output_path == settings.pdf_original_dir / "external.pdf"
    assert response.source == "documents/original/external.pdf"
    assert response.output_path.exists()
    assert not stale_working_path.exists()

    info = service.document_info(response.source, zoom=1)
    assert info.page_count == 1
    assert info.source == "documents/original/external.pdf"

    invalid_response = service.import_original_pdf("broken.pdf", b"not a pdf")
    assert invalid_response.status == "error"
    assert invalid_response.reason == "selected file is not a valid PDF"
    assert not (settings.pdf_original_dir / "broken.pdf").exists()


def test_pdf_editor_uses_file_picker_selection(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    settings = _create_settings(workspace)
    original_path = settings.pdf_original_dir / "project.pdf"
    external_path = tmp_path / "external.pdf"
    _create_sample_pdf(original_path)
    _create_sample_pdf(external_path)
    service = PdfEditorService(settings)

    project_response = service.select_pdf_file(original_path)

    assert project_response.status == "success"
    assert project_response.output_path == original_path
    assert project_response.source == "documents/original/project.pdf"

    external_response = service.select_pdf_file(external_path)

    assert external_response.status == "success"
    assert external_response.output_path == settings.pdf_original_dir / "external.pdf"
    assert external_response.source == "documents/original/external.pdf"
    assert external_response.output_path.exists()

    invalid_response = service.select_pdf_file(tmp_path / "notes.txt")

    assert invalid_response.status == "error"
    assert invalid_response.reason == "selected file is not a PDF"


def test_pdf_editor_moves_text_span_position(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    settings = _create_settings(workspace)
    original_path = settings.pdf_original_dir / "sample.pdf"
    _create_sample_pdf(original_path)
    service = PdfEditorService(settings)

    info = service.document_info("sample.pdf", zoom=1)
    target = next(
        span
        for page in info.pages
        for span in page.spans
        if span.text.strip() == "D"
    )
    target_x = target.origin[0] + 24
    target_y = target.origin[1] + 18

    response = service.apply_edits(
        PdfEditRequest(
            source="sample.pdf",
            edits=[
                PdfTextEdit(
                    page_index=target.page_index,
                    span_id=target.id,
                    new_text=target.text,
                    x=target_x,
                    y=target_y,
                )
            ],
        )
    )

    assert response.status == "success"
    assert response.output_path == settings.pdf_working_dir / "sample.pdf"

    updated_info = service.document_info(response.source, zoom=1)
    moved = next(
        span
        for page in updated_info.pages
        for span in page.spans
        if span.text.strip() == "D"
    )
    assert abs(moved.origin[0] - target_x) < 1
    assert abs(moved.origin[1] - target_y) < 1

    invalid_response = service.apply_edits(
        PdfEditRequest(
            source=response.source,
            edits=[
                PdfTextEdit(
                    page_index=moved.page_index,
                    span_id=moved.id,
                    new_text=moved.text,
                    x=-100,
                    y=moved.origin[1],
                )
            ],
        )
    )

    assert invalid_response.status == "error"
    assert invalid_response.reason == "text position must stay inside page bounds"


def test_pdf_editor_replaces_single_text_span(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    settings = _create_settings(workspace)
    original_path = settings.pdf_original_dir / "sample.pdf"
    _create_sample_pdf(original_path)
    service = PdfEditorService(settings)

    info = service.document_info("sample.pdf", zoom=1)
    assert info.page_count == 1
    assert info.source == "documents/original/sample.pdf"

    target = next(
        span
        for page in info.pages
        for span in page.spans
        if span.text.strip() == "F"
    )

    response = service.apply_edits(
        PdfEditRequest(
            source="sample.pdf",
            edits=[
                PdfTextEdit(
                    page_index=target.page_index,
                    span_id=target.id,
                    new_text="B",
                )
            ],
        )
    )

    assert response.status == "success"
    assert response.edited_count == 1
    assert response.output_path is not None
    assert response.output_path == settings.pdf_working_dir / "sample.pdf"
    assert response.source == "outputs/working/sample.pdf"

    with fitz.open(original_path) as original, fitz.open(response.output_path) as edited:
        assert edited.page_count == original.page_count
        assert _standalone_count(edited[0], "F") == _standalone_count(original[0], "F") - 1
        assert _standalone_count(edited[0], "B") == _standalone_count(original[0], "B") + 1
        assert len(edited[0].get_images(full=True)) == len(original[0].get_images(full=True))

    updated_info = service.document_info(response.source, zoom=1)
    second_target = next(
        span
        for page in updated_info.pages
        for span in page.spans
        if span.text.strip() == "F"
    )

    second_response = service.apply_edits(
        PdfEditRequest(
            source=updated_info.source,
            edits=[
                PdfTextEdit(
                    page_index=second_target.page_index,
                    span_id=second_target.id,
                    new_text="B",
                )
            ],
        )
    )

    assert second_response.status == "success"
    assert second_response.output_path == response.output_path
    assert sorted(path.name for path in settings.pdf_working_dir.glob("*.pdf")) == ["sample.pdf"]

    with fitz.open(original_path) as original, fitz.open(second_response.output_path) as edited:
        assert _standalone_count(edited[0], "F") == _standalone_count(original[0], "F") - 2
        assert _standalone_count(edited[0], "B") == _standalone_count(original[0], "B") + 2

    blank_info = service.document_info(second_response.source, zoom=1)
    blank_target = next(
        span
        for page in blank_info.pages
        for span in page.spans
        if span.text.strip() == "D"
    )

    blank_response = service.apply_edits(
        PdfEditRequest(
            source=blank_info.source,
            edits=[
                PdfTextEdit(
                    page_index=blank_target.page_index,
                    span_id=blank_target.id,
                    new_text="",
                )
            ],
        )
    )

    assert blank_response.status == "success"
    assert blank_response.output_path == response.output_path

    with fitz.open(original_path) as original, fitz.open(blank_response.output_path) as edited:
        assert _standalone_count(edited[0], "D") == _standalone_count(original[0], "D") - 1

    undo_blank_response = service.undo_last_edit(PdfUndoRequest(source=blank_response.source))

    assert undo_blank_response.status == "success"
    assert undo_blank_response.output_path == response.output_path

    with fitz.open(original_path) as original, fitz.open(undo_blank_response.output_path) as edited:
        assert _standalone_count(edited[0], "D") == _standalone_count(original[0], "D")
        assert _standalone_count(edited[0], "F") == _standalone_count(original[0], "F") - 2
        assert _standalone_count(edited[0], "B") == _standalone_count(original[0], "B") + 2

    undo_second_response = service.undo_last_edit(PdfUndoRequest(source=undo_blank_response.source))

    assert undo_second_response.status == "success"
    assert undo_second_response.output_path == response.output_path

    with (
        fitz.open(original_path) as original,
        fitz.open(undo_second_response.output_path) as edited,
    ):
        assert _standalone_count(edited[0], "F") == _standalone_count(original[0], "F") - 1
        assert _standalone_count(edited[0], "B") == _standalone_count(original[0], "B") + 1

    export_response = service.export_final(
        PdfExportRequest(source=undo_second_response.source, filename="成绩单最终版.pdf")
    )

    assert export_response.status == "success"
    assert export_response.output_path == settings.pdf_final_dir / "成绩单最终版.pdf"
    assert sorted(path.name for path in settings.pdf_final_dir.glob("*.pdf")) == [
        "成绩单最终版.pdf"
    ]
