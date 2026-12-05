"""Knowledge Base chunking, ingestion, and dual-mode Hybrid RAG (Vector + Lexical RRF)."""

import math
import re
from collections import Counter

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.knowledge import DocumentChunk, KnowledgeDocument
from app.schemas.ingestion import HybridSearchHit, HybridSearchResponse
from app.services.embeddings import get_embedding_provider

WORD_RE = re.compile(r"[a-z0-9]+")
HEADING_RE = re.compile(r"^(#{1,4})\s+(.*)$")


def chunk_markdown_document(content: str, max_chars: int = 650) -> list[tuple[str, str]]:
    """Split policy/FAQ text into section-aware chunks preserving headings for citations."""
    lines = content.replace("\r\n", "\n").split("\n")
    sections: list[tuple[str, list[str]]] = []
    current_heading = "Overview"
    current_lines: list[str] = []

    # Strip optional YAML frontmatter cleanly
    idx = 0
    if lines and lines[0].strip() == "---":
        idx = 1
        while idx < len(lines) and lines[idx].strip() != "---":
            idx += 1
        idx += 1

    while idx < len(lines):
        line = lines[idx]
        match = HEADING_RE.match(line.strip())
        if match:
            if current_lines and any(ln.strip() for ln in current_lines):
                sections.append((current_heading, current_lines))
            current_heading = match.group(2).strip()
            current_lines = []
        else:
            current_lines.append(line)
        idx += 1

    if current_lines and any(ln.strip() for ln in current_lines):
        sections.append((current_heading, current_lines))

    chunks: list[tuple[str, str]] = []
    for heading, sec_lines in sections:
        paragraphs = [p.strip() for p in "\n".join(sec_lines).split("\n\n") if p.strip()]
        buffer = ""
        for para in paragraphs:
            candidate = f"{buffer}\n\n{para}".strip() if buffer else para
            if len(candidate) <= max_chars:
                buffer = candidate
            else:
                if buffer:
                    chunks.append((heading, buffer))
                if len(para) <= max_chars:
                    buffer = para
                else:
                    # Hard-wrap extra-long paragraph cleanly by lines
                    words = para.split()
                    sub = []
                    for word in words:
                        if sum(len(w) + 1 for w in sub) + len(word) > max_chars and sub:
                            chunks.append((heading, " ".join(sub)))
                            sub = [word]
                        else:
                            sub.append(word)
                    buffer = " ".join(sub)
        if buffer:
            chunks.append((heading, buffer))

    return chunks or [("Document", content.strip()[:max_chars])]


async def ingest_knowledge_document(
    db: AsyncSession,
    *,
    organization_id: str,
    doc_code: str,
    title: str,
    category: str,
    version: str,
    content: str,
    source_filename: str = "",
    created_by: str | None = None,
) -> KnowledgeDocument:
    """Persist a KnowledgeDocument, chunk it, compute embeddings, and index lexical tokens."""
    doc = KnowledgeDocument(
        organization_id=organization_id,
        doc_code=doc_code.strip(),
        title=title.strip(),
        category=category,
        version=version,
        source_filename=source_filename,
        content=content,
        created_by=created_by,
    )
    db.add(doc)
    await db.flush()

    raw_chunks = chunk_markdown_document(content)
    provider = get_embedding_provider()
    texts_to_embed = [f"{title} | {heading}\n{body}" for heading, body in raw_chunks]
    embeddings = await provider.embed_texts(texts_to_embed)

    is_postgres = db.bind is not None and db.bind.dialect.name == "postgresql"
    for idx, ((heading, body), emb) in enumerate(zip(raw_chunks, embeddings)):
        chunk = DocumentChunk(
            organization_id=organization_id,
            document_id=doc.id,
            chunk_index=idx,
            section_heading=heading,
            chunk_text=body,
            token_count=len(WORD_RE.findall(body)),
            embedding=emb,
            tsv_content=None if is_postgres else f"{title} {doc_code} {heading} {body}".lower(),
        )
        db.add(chunk)

    await db.flush()

    if is_postgres:
        await db.execute(
            text(
                """
                UPDATE document_chunks
                SET tsv_content = to_tsvector('english', section_heading || ' ' || chunk_text)
                WHERE document_id = :doc_id
                """
            ),
            {"doc_id": doc.id},
        )

    await db.commit()
    await db.refresh(doc)
    return doc


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    return max(0.0, min(1.0, dot))


def _bm25_like_score(query_tokens: list[str], doc_text: str, idf: dict[str, float]) -> float:
    if not query_tokens:
        return 0.0
    doc_tokens = WORD_RE.findall(doc_text.lower())
    if not doc_tokens:
        return 0.0
    tf = Counter(doc_tokens)
    k1 = 1.5
    b = 0.75
    avg_len = 90.0
    dl = len(doc_tokens)
    score = 0.0
    for q in set(query_tokens):
        freq = tf.get(q, 0)
        if freq == 0:
            continue
        term_idf = idf.get(q, 1.0)
        denom = freq + k1 * (1.0 - b + b * (dl / avg_len))
        score += term_idf * ((freq * (k1 + 1.0)) / denom)
    return score


async def hybrid_search(
    db: AsyncSession,
    *,
    organization_id: str,
    query: str,
    top_k: int | None = None,
    category: str | None = None,
) -> HybridSearchResponse:
    """Run strictly tenant-isolated Hybrid Search (Dense Vector + Lexical RRF)."""
    settings = get_settings()
    limit = top_k or settings.RAG_TOP_K

    provider = get_embedding_provider()
    query_vec = (await provider.embed_texts([query]))[0]
    is_postgres = db.bind is not None and db.bind.dialect.name == "postgresql"

    if is_postgres:
        hits = await _postgres_hybrid_search(
            db,
            organization_id=organization_id,
            query=query,
            query_vec=query_vec,
            limit=limit,
            category=category,
        )
        mode = "postgres_pgvector_tsvector_rrf"
    else:
        hits = await _sqlite_hybrid_search(
            db,
            organization_id=organization_id,
            query=query,
            query_vec=query_vec,
            limit=limit,
            category=category,
        )
        mode = "sqlite_python_cosine_bm25_rrf"

    return HybridSearchResponse(
        query=query,
        organization_id=organization_id,
        mode=mode,
        hits=hits,
    )


async def _postgres_hybrid_search(
    db: AsyncSession,
    *,
    organization_id: str,
    query: str,
    query_vec: list[float],
    limit: int,
    category: str | None,
) -> list[HybridSearchHit]:
    """Use pgvector cosine distance + tsvector rank fused with Reciprocal Rank Fusion."""
    cat_clause = "AND kd.category = :category" if category else ""
    vec_literal = "[" + ",".join(f"{x:.6f}" for x in query_vec) + "]"
    sql = text(
        f"""
        WITH scoped AS (
            SELECT
                dc.id AS chunk_id,
                dc.document_id,
                kd.doc_code,
                kd.title AS doc_title,
                kd.category,
                dc.section_heading,
                dc.chunk_text,
                1.0 - (dc.embedding <=> CAST(:qvec AS vector)) AS vector_score,
                ts_rank_cd(dc.tsv_content, plainto_tsquery('english', :qtext)) AS lexical_score
            FROM document_chunks dc
            JOIN knowledge_documents kd ON kd.id = dc.document_id
            WHERE dc.organization_id = :org_id
              AND kd.is_active = TRUE
              {cat_clause}
        ),
        ranked AS (
            SELECT *,
                ROW_NUMBER() OVER (ORDER BY vector_score DESC) AS vec_rank,
                ROW_NUMBER() OVER (ORDER BY lexical_score DESC) AS lex_rank
            FROM scoped
        )
        SELECT
            chunk_id, document_id, doc_code, doc_title, category, section_heading, chunk_text,
            GREATEST(0.0, LEAST(1.0, vector_score)) AS vector_score,
            lexical_score,
            (1.0 / (60.0 + vec_rank)) + (1.0 / (60.0 + lex_rank)) AS rrf_score
        FROM ranked
        ORDER BY rrf_score DESC
        LIMIT :limit
        """
    )
    params = {"org_id": organization_id, "qvec": vec_literal, "qtext": query, "limit": limit}
    if category:
        params["category"] = category

    rows = (await db.execute(sql, params)).mappings().all()
    hits: list[HybridSearchHit] = []
    for row in rows:
        vec_s = float(row["vector_score"] or 0.0)
        lex_s = float(row["lexical_score"] or 0.0)
        confidence = round(min(1.0, 0.65 * vec_s + 0.35 * min(1.0, lex_s)), 4)
        hits.append(
            HybridSearchHit(
                chunk_id=row["chunk_id"],
                document_id=row["document_id"],
                doc_code=row["doc_code"],
                doc_title=row["doc_title"],
                category=row["category"],
                section_heading=row["section_heading"],
                chunk_text=row["chunk_text"],
                vector_score=round(vec_s, 4),
                lexical_score=round(lex_s, 4),
                rrf_score=round(float(row["rrf_score"]), 5),
                confidence=confidence,
            )
        )
    return hits


async def _sqlite_hybrid_search(
    db: AsyncSession,
    *,
    organization_id: str,
    query: str,
    query_vec: list[float],
    limit: int,
    category: str | None,
) -> list[HybridSearchHit]:
    """Zero-install SQLite fallback computing Cosine + BM25 fused via RRF in Python."""
    stmt = (
        select(DocumentChunk, KnowledgeDocument)
        .join(KnowledgeDocument, KnowledgeDocument.id == DocumentChunk.document_id)
        .where(
            DocumentChunk.organization_id == organization_id,
            KnowledgeDocument.is_active.is_(True),
        )
    )
    if category:
        stmt = stmt.where(KnowledgeDocument.category == category)

    rows = (await db.execute(stmt)).all()
    if not rows:
        return []

    query_tokens = WORD_RE.findall(query.lower())
    n_docs = len(rows)
    df: Counter[str] = Counter()
    corpus_texts: list[str] = []
    for chunk, doc in rows:
        full = f"{doc.doc_code} {doc.title} {chunk.section_heading} {chunk.chunk_text}"
        corpus_texts.append(full)
        doc_terms = set(WORD_RE.findall(full.lower()))
        for qt in set(query_tokens):
            if qt in doc_terms:
                df[qt] += 1

    idf = {qt: math.log((n_docs + 1.0) / (df[qt] + 0.5)) + 1.0 for qt in set(query_tokens)}

    scored = []
    for (chunk, doc), full in zip(rows, corpus_texts):
        vec_s = _cosine_similarity(query_vec, chunk.embedding or [])
        lex_raw = _bm25_like_score(query_tokens, full, idf)
        scored.append(
            {
                "chunk": chunk,
                "doc": doc,
                "vector_score": vec_s,
                "lexical_raw": lex_raw,
            }
        )

    max_lex = max((item["lexical_raw"] for item in scored), default=0.0) or 1.0
    for item in scored:
        item["lexical_norm"] = item["lexical_raw"] / max_lex if item["lexical_raw"] > 0 else 0.0

    by_vec = sorted(scored, key=lambda x: x["vector_score"], reverse=True)
    by_lex = sorted(scored, key=lambda x: x["lexical_raw"], reverse=True)
    vec_ranks = {item["chunk"].id: rank + 1 for rank, item in enumerate(by_vec)}
    lex_ranks = {item["chunk"].id: rank + 1 for rank, item in enumerate(by_lex)}

    for item in scored:
        cid = item["chunk"].id
        item["rrf_score"] = (1.0 / (60.0 + vec_ranks[cid])) + (1.0 / (60.0 + lex_ranks[cid]))

    top_items = sorted(scored, key=lambda x: x["rrf_score"], reverse=True)[:limit]
    hits: list[HybridSearchHit] = []
    for item in top_items:
        chunk: DocumentChunk = item["chunk"]
        doc: KnowledgeDocument = item["doc"]
        vec_s = float(item["vector_score"])
        lex_n = float(item["lexical_norm"])
        # Confidence combines semantic similarity with normalized keyword match
        confidence = round(min(1.0, 0.55 * vec_s + 0.45 * lex_n), 4)
        hits.append(
            HybridSearchHit(
                chunk_id=chunk.id,
                document_id=doc.id,
                doc_code=doc.doc_code,
                doc_title=doc.title,
                category=doc.category,
                section_heading=chunk.section_heading,
                chunk_text=chunk.chunk_text,
                vector_score=round(vec_s, 4),
                lexical_score=round(float(item["lexical_raw"]), 4),
                rrf_score=round(float(item["rrf_score"]), 5),
                confidence=confidence,
            )
        )
    return hits


async def get_chunk_count_for_doc(db: AsyncSession, doc_id: str) -> int:
    res = await db.execute(
        select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == doc_id)
    )
    return int(res.scalar_one() or 0)
