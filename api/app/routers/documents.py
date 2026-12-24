import logging
import shutil
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, Response, UploadFile

from app import repo
from app.deps import ConnDep, StateDep
from app.rag.ingest import PdfError, extract_page
from app.schemas import Document, PageText
from app.services.ingest import process_documents, start_processing

router = APIRouter(prefix="/api/documents")
log = logging.getLogger(__name__)


def _check_pdf(upload: UploadFile, max_bytes: int) -> None:
    name = upload.filename or "upload"
    head = upload.file.read(1024)
    upload.file.seek(0)
    if not name.lower().endswith(".pdf") or b"%PDF-" not in head:
        raise HTTPException(400, f"{name} is not a PDF file")
    if upload.size is not None and upload.size > max_bytes:
        raise HTTPException(413, f"{name} is larger than {max_bytes // 2**20} MB")


@router.get("", response_model=list[Document])
def list_documents(conn: ConnDep) -> list[dict]:
    return repo.list_documents(conn)


@router.post("", response_model=list[Document], status_code=201)
def upload_documents(
    state: StateDep,
    conn: ConnDep,
    files: Annotated[list[UploadFile], File()],
) -> list[dict]:
    max_bytes = state.settings.limits.max_upload_mb * 2**20
    for upload in files:
        _check_pdf(upload, max_bytes)
    created = []
    for upload in files:
        document_id = uuid.uuid4().hex
        destination = state.uploads_dir / f"{document_id}.pdf"
        with destination.open("wb") as out:
            shutil.copyfileobj(upload.file, out)
        repo.create_document(conn, document_id, Path(upload.filename or "upload.pdf").name[:200])
        created.append(repo.get_document(conn, document_id))
    return created


@router.post("/process", status_code=202)
def process(state: StateDep, background: BackgroundTasks) -> dict:
    """Index every added or failed document. Calling it again while it runs changes nothing."""
    todo = start_processing(state)
    if todo:
        background.add_task(process_documents, state, todo)
    return asdict(state.progress)


@router.get("/process")
def process_progress(state: StateDep) -> dict:
    return asdict(state.progress)


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: str, state: StateDep, conn: ConnDep) -> Response:
    if not repo.delete_document(conn, document_id):
        raise HTTPException(404, "Document not found")
    state.store.delete_document(document_id)
    try:
        (state.uploads_dir / f"{document_id}.pdf").unlink(missing_ok=True)
    except OSError:  # e.g. still open on Windows; the document itself is already gone
        log.warning("Could not remove the file of deleted document %s", document_id)
    state.reload_index()
    return Response(status_code=204)


@router.get("/{document_id}/pages/{page}", response_model=PageText)
def page_text(document_id: str, page: int, state: StateDep, conn: ConnDep) -> PageText:
    document = repo.get_document(conn, document_id)
    if document is None:
        raise HTTPException(404, "Document not found")
    try:
        text, pages = extract_page(state.uploads_dir / f"{document_id}.pdf", page)
    except (IndexError, PdfError, FileNotFoundError) as exc:
        raise HTTPException(404, f"Page {page} not found") from exc
    return PageText(
        document_id=document_id, filename=document["filename"], page=page, pages=pages, text=text
    )
