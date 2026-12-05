"""Knowledge Base document upload, listing, and Hybrid RAG search endpoints."""

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.deps import TenantContext, require_roles
from app.core.rbac import CONFIG_READ_ROLES, KB_WRITE_ROLES
from app.models.enums import KnowledgeCategory
from app.models.knowledge import DocumentChunk, KnowledgeDocument
from app.schemas.ingestion import (
    HybridSearchRequest,
    HybridSearchResponse,
    KnowledgeChunkOut,
    KnowledgeDocCreate,
    KnowledgeDocDetailOut,
    KnowledgeDocOut,
)
from app.services.knowledge import hybrid_search, ingest_knowledge_document

router = APIRouter(prefix="/knowledge", tags=["knowledge-base"])


@router.get("", response_model=list[KnowledgeDocOut])
async def list_knowledge_docs(
    category: KnowledgeCategory | None = Query(default=None),
    ctx: TenantContext = Depends(require_roles(*CONFIG_READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[KnowledgeDocOut]:
    """List active KB documents for the active organization."""
    org_id = ctx.require_org_id()
    stmt = (
        select(
            KnowledgeDocument,
            func.count(DocumentChunk.id).label("chunk_count"),
        )
        .outerjoin(DocumentChunk, DocumentChunk.document_id == KnowledgeDocument.id)
        .where(
            KnowledgeDocument.organization_id == org_id,
            KnowledgeDocument.is_active.is_(True),
        )
        .group_by(KnowledgeDocument.id)
        .order_by(KnowledgeDocument.doc_code)
    )
    if category:
        stmt = stmt.where(KnowledgeDocument.category == category.value)

    rows = (await db.execute(stmt)).all()
    results: list[KnowledgeDocOut] = []
    for doc, chunk_count in rows:
        out = KnowledgeDocOut.model_validate(doc)
        out.chunk_count = int(chunk_count or 0)
        results.append(out)
    return results


@router.get("/{doc_id}", response_model=KnowledgeDocDetailOut)
async def get_knowledge_doc(
    doc_id: str,
    ctx: TenantContext = Depends(require_roles(*CONFIG_READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> KnowledgeDocDetailOut:
    """Get full KB document and its indexed chunks."""
    org_id = ctx.require_org_id()
    res = await db.execute(
        select(KnowledgeDocument)
        .options(selectinload(KnowledgeDocument.chunks))
        .where(
            KnowledgeDocument.id == doc_id,
            KnowledgeDocument.organization_id == org_id,
        )
    )
    doc = res.scalar_one_or_none()
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Knowledge base document not found.",
        )
    chunks = sorted(doc.chunks, key=lambda c: c.chunk_index)
    return KnowledgeDocDetailOut(
        id=doc.id,
        organization_id=doc.organization_id,
        doc_code=doc.doc_code,
        title=doc.title,
        category=KnowledgeCategory(doc.category),
        version=doc.version,
        source_filename=doc.source_filename,
        is_active=doc.is_active,
        created_at=doc.created_at,
        chunk_count=len(chunks),
        content=doc.content,
        chunks=[KnowledgeChunkOut.model_validate(c) for c in chunks],
    )


@router.post("", response_model=KnowledgeDocOut, status_code=status.HTTP_201_CREATED)
async def create_knowledge_doc(
    payload: KnowledgeDocCreate,
    ctx: TenantContext = Depends(require_roles(*KB_WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> KnowledgeDocOut:
    """Create, chunk, and embed a new KB document."""
    org_id = ctx.require_org_id()
    doc = await ingest_knowledge_document(
        db,
        organization_id=org_id,
        doc_code=payload.doc_code,
        title=payload.title,
        category=payload.category.value,
        version=payload.version,
        content=payload.content,
        created_by=ctx.user.id,
    )
    out = KnowledgeDocOut.model_validate(doc)
    chunk_count_res = await db.execute(
        select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == doc.id)
    )
    out.chunk_count = int(chunk_count_res.scalar_one() or 0)
    return out


@router.post("/upload", response_model=KnowledgeDocOut, status_code=status.HTTP_201_CREATED)
async def upload_knowledge_doc_file(
    file: UploadFile = File(...),
    doc_code: str = Form(...),
    title: str = Form(...),
    category: KnowledgeCategory = Form(KnowledgeCategory.POLICY),
    version: str = Form("1.0"),
    ctx: TenantContext = Depends(require_roles(*KB_WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> KnowledgeDocOut:
    """Upload a .md or .txt policy/FAQ/refund document and index it for Hybrid RAG."""
    org_id = ctx.require_org_id()
    raw_bytes = await file.read()
    try:
        text_content = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Uploaded knowledge file must be UTF-8 encoded text or markdown.",
        ) from exc

    doc = await ingest_knowledge_document(
        db,
        organization_id=org_id,
        doc_code=doc_code,
        title=title,
        category=category.value,
        version=version,
        content=text_content,
        source_filename=file.filename or "",
        created_by=ctx.user.id,
    )
    out = KnowledgeDocOut.model_validate(doc)
    chunk_count_res = await db.execute(
        select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == doc.id)
    )
    out.chunk_count = int(chunk_count_res.scalar_one() or 0)
    return out


@router.delete("/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
async def deactivate_knowledge_doc(
    doc_id: str,
    ctx: TenantContext = Depends(require_roles(*KB_WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Soft-deactivate a KB document so it is excluded from retrieval."""
    org_id = ctx.require_org_id()
    res = await db.execute(
        select(KnowledgeDocument).where(
            KnowledgeDocument.id == doc_id,
            KnowledgeDocument.organization_id == org_id,
        )
    )
    doc = res.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    doc.is_active = False
    await db.commit()


@router.post("/search", response_model=HybridSearchResponse)
async def search_knowledge_base(
    payload: HybridSearchRequest,
    ctx: TenantContext = Depends(require_roles(*CONFIG_READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> HybridSearchResponse:
    """Execute tenant-isolated Hybrid Search (Dense Vector + Lexical RRF)."""
    org_id = ctx.require_org_id()
    return await hybrid_search(
        db,
        organization_id=org_id,
        query=payload.query,
        top_k=payload.top_k,
        category=payload.category.value if payload.category else None,
    )
