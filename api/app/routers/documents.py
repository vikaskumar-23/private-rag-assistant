import logging
import threading
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse

from app import repo
from app.deps import ConnDep, StateDep
from app.rag.ingest import PdfError, extract_page
from app.rag.pdf import ParseLimitError
from app.schemas import Document, PageText
from app.services.ingest import document_file, process_documents, read_pages, start_processing
from app.uploads import IMAGE_TYPES, image_extension

router = APIRouter(prefix="/api/documents")
log = logging.getLogger(__name__)
# One upload at a time, so two of them cannot both take the last room of an account.
_UPLOAD = threading.Lock()


def _file_type(upload: UploadFile, max_bytes: int) -> str:
    """'pdf' or an image extension, from the file's bytes rather than its name."""
    name = upload.filename or "upload"
    head = upload.file.read(1024)
    upload.file.seek(0)
    kind = "pdf" if name.lower().endswith(".pdf") and b"%PDF-" in head else image_extension(head)
    if kind is None:
        raise HTTPException(400, f"{name} is not a PDF or an image (PNG, JPEG, WebP)")
    if upload.size is not None and upload.size > max_bytes:
        raise HTTPException(413, f"{name} is larger than {max_bytes // 2**20} MB")
    return kind


def _account_room(state: StateDep, conn: ConnDep, adding: int) -> int:
    """Accounts on the hosted copy: at most N documents and M MB in all; returns the bytes left."""
    cfg = state.settings.accounts
    if len(repo.list_documents(conn)) + adding > cfg.max_documents:
        raise HTTPException(413, f"An account can hold {cfg.max_documents} documents")
    used = sum(f.stat().st_size for f in state.uploads_dir.glob("*") if f.is_file())
    left = cfg.max_account_mb * 2**20 - used
    if left <= 0:
        raise HTTPException(413, f"This account has used its {cfg.max_account_mb} MB")
    return left


@router.get("", response_model=list[Document])
def list_documents(conn: ConnDep) -> list[dict]:
    return repo.list_documents(conn)


@router.post("", response_model=list[Document], status_code=201)
def upload_documents(
    state: StateDep,
    conn: ConnDep,
    files: Annotated[list[UploadFile], File()],
) -> list[dict]:
    with _UPLOAD:
        return _store_uploads(state, conn, files)


def _store_uploads(state: StateDep, conn: ConnDep, files: list[UploadFile]) -> list[dict]:
    max_bytes = state.settings.limits.max_upload_mb * 2**20
    room = None  # the local app has no cap on the total
    if state.settings.accounts.enabled:
        max_bytes = min(max_bytes, state.settings.accounts.max_file_mb * 2**20)
        room = _account_room(state, conn, len(files))
    types = [_file_type(upload, max_bytes) for upload in files]
    if room is not None and sum(upload.size or 0 for upload in files) > room:
        raise HTTPException(413, f"This account has {room / 2**20:.1f} MB left")
    created = []
    for upload, ext in zip(files, types, strict=True):
        document_id = uuid.uuid4().hex
        destination = state.uploads_dir / f"{document_id}.{ext}"
        limit = max_bytes if room is None else min(max_bytes, room)
        with destination.open("wb") as out:
            copied = 0
            while chunk := upload.file.read(2**20):
                copied += len(chunk)
                if copied > limit:  # the declared size can be missing or wrong
                    out.close()
                    destination.unlink(missing_ok=True)
                    raise HTTPException(413, f"{upload.filename} is larger than allowed")
                out.write(chunk)
        if room is not None:
            room -= copied
        name = Path(upload.filename or f"upload.{ext}").name[:200]
        repo.create_document(conn, document_id, name, kind="pdf" if ext == "pdf" else "image")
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
        if (path := document_file(state, document_id)) is not None:
            path.unlink(missing_ok=True)
    except OSError:  # e.g. still open on Windows; the document itself is already gone
        log.warning("Could not remove the file of deleted document %s", document_id)
    state.reload_index()
    return Response(status_code=204)


@router.get("/{document_id}/pages/{page}", response_model=PageText)
def page_text(document_id: str, page: int, state: StateDep, conn: ConnDep) -> PageText:
    document = repo.get_document(conn, document_id)
    if document is None:
        raise HTTPException(404, "Document not found")
    if document["kind"] == "image":
        if page != 1:
            raise HTTPException(404, f"Page {page} not found")
        text = " ".join(c.text for c in repo.document_chunks(conn, document_id))
        return PageText(
            document_id=document_id,
            filename=document["filename"],
            page=1,
            pages=1,
            text=text,
            kind="image",
        )
    path = state.uploads_dir / f"{document_id}.pdf"
    try:
        if document["status"] == "ready" or not state.settings.accounts.enabled:
            text, pages = extract_page(path, page)
        else:  # a stranger's file that has not passed the limits yet
            texts = read_pages(state, path)
            if not 1 <= page <= len(texts):
                raise IndexError(page)
            text, pages = texts[page - 1], len(texts)
    except ParseLimitError as exc:
        raise HTTPException(413, f"This PDF cannot be shown: {exc}") from exc
    except (IndexError, PdfError, FileNotFoundError) as exc:
        raise HTTPException(404, f"Page {page} not found") from exc
    return PageText(
        document_id=document_id, filename=document["filename"], page=page, pages=pages, text=text
    )


@router.get("/{document_id}/file")
def document_file_response(document_id: str, state: StateDep, conn: ConnDep) -> FileResponse:
    """The original file, so a cited image can be shown next to the answer."""
    path = document_file(state, document_id) if repo.get_document(conn, document_id) else None
    if path is None:
        raise HTTPException(404, "Document not found")
    ext = path.suffix.lstrip(".")
    return FileResponse(path, media_type=IMAGE_TYPES.get(ext, "application/pdf"))
