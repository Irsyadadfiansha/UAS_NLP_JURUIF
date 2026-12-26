from __future__ import annotations

import math
import re
from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import Chunk, Document

# Common Indonesian question/function stopwords excluded from lexical keyword scoring
_ID_STOPWORDS = {
    "apa",
    "apakah",
    "saja",
    "bagaimana",
    "berapa",
    "siapa",
    "kapan",
    "dimana",
    "di",
    "ke",
    "dari",
    "yang",
    "untuk",
    "pada",
    "dalam",
    "adalah",
    "ialah",
    "dengan",
    "dan",
    "atau",
    "serta",
    "tentang",
    "mengenai",
    "terkait",
    "jelaskan",
    "sebutkan",
    "tolong",
    "mohon",
    "bisa",
    "dapat",
    "boleh",
    "harus",
    "wajib",
    "cara",
    "ini",
    "itu",
    "tersebut",
    "oleh",
    "sebagai",
    "jika",
    "bila",
    "apabila",
    "agar",
    "supaya",
    "ada",
    "tidak",
    "nya",
    "saya",
    "aku",
    "kami",
    "kita",
}

_TOC_DOT_LEADER_RE = re.compile(r"\.{5,}\s*\d+")


@dataclass
class RetrievedChunk:
    chunk_id: str
    chunk_code: str
    document_id: str
    document_title: str
    section_title: str | None
    page_start: int
    page_end: int
    content: str
    token_count: int
    similarity_score: float
    is_table: bool = False
    is_ocr: bool = False
    lexical_score: float = 0.0


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=True))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


def extract_query_terms(query_text: str) -> list[str]:
    """Extracts meaningful lowercased content terms from a user query, preserving short domain acronyms."""
    raw_tokens = re.findall(r"[a-z0-9]+", query_text.lower())
    terms: list[str] = []
    seen: set[str] = set()
    for tok in raw_tokens:
        if len(tok) < 2 or tok in _ID_STOPWORDS:
            continue
        if tok not in seen:
            seen.add(tok)
            terms.append(tok)
    return terms


def _is_toc_chunk(content: str, section_title: str | None = None) -> bool:
    """Detects Table of Contents chunks dominated by dot leaders (e.g. '2.4 Dosen Penguji ..... 13')."""
    if section_title and _TOC_DOT_LEADER_RE.search(section_title):
        return True
    if not content:
        return False
    return len(_TOC_DOT_LEADER_RE.findall(content)) >= 2


def compute_lexical_score(
    query_text: str,
    terms: list[str],
    document_title: str,
    section_title: str | None,
    content: str,
) -> float:
    """
    Computes a bounded [0.0, 1.0] lexical relevance score emphasizing exact phrase matches,
    document title / section heading matches, and content keyword coverage.
    """
    if not terms:
        return 0.0

    doc_lower = (document_title or "").lower()
    sec_lower = (section_title or "").lower()
    body_lower = (content or "").lower()
    combined = f"{doc_lower} {sec_lower} {body_lower}"

    # Tokenize once for exact word-boundary checks plus substring checks for Indonesian morphology
    body_hits = 0.0
    heading_hits = 0.0
    for term in terms:
        if term in doc_lower or term in sec_lower:
            heading_hits += 1.0
        if re.search(rf"\b{re.escape(term)}\b", combined):
            body_hits += 1.0
        elif len(term) >= 4 and term in combined:
            body_hits += 0.7

    coverage = body_hits / len(terms)
    heading_cov = heading_hits / len(terms)

    # Exact consecutive bigram phrase bonus (e.g. "dosen penguji", "seminar proposal", "kerja praktik")
    phrase_bonus = 0.0
    if len(terms) >= 2:
        bigrams = [f"{terms[i]} {terms[i + 1]}" for i in range(len(terms) - 1)]
        matched_bigrams = sum(1 for bg in bigrams if bg in combined)
        phrase_bonus = 0.20 * (matched_bigrams / len(bigrams))

    # Exact cleaned query phrase match in heading or body
    compact_q = " ".join(terms)
    if len(terms) >= 2 and compact_q in f"{sec_lower} {body_lower}":
        phrase_bonus = max(phrase_bonus, 0.25)

    raw_score = 0.55 * coverage + 0.25 * heading_cov + phrase_bonus
    return round(min(1.0, raw_score), 6)


def count_active_documents_and_chunks(db: Session) -> tuple[int, int]:
    active_docs = db.scalars(
        select(Document).where(
            Document.is_active.is_(True),
            Document.status == "completed",
            Document.active_version > 0,
        )
    ).all()
    if not active_docs:
        return 0, 0
    rows = db.execute(
        select(Chunk.id)
        .join(Document, Chunk.document_id == Document.id)
        .where(
            Document.is_active.is_(True),
            Document.status == "completed",
            Document.active_version > 0,
            Chunk.version == Document.active_version,
        )
    ).all()
    return len(active_docs), len(rows)


def _fetch_lexical_candidates_postgres(
    db: Session,
    query_embedding: list[float],
    terms: list[str],
    limit: int,
) -> list[RetrievedChunk]:
    if not terms:
        return []

    distance_expr = Chunk.embedding.cosine_distance(query_embedding).label("distance")
    ts_query_str = " | ".join(terms[:10])
    searchable = func.concat(
        func.coalesce(Document.title, ""),
        " ",
        func.coalesce(Chunk.section_title, ""),
        " ",
        Chunk.content,
    )
    ts_vec = func.to_tsvector("simple", searchable)
    ts_q = func.to_tsquery("simple", ts_query_str)
    ts_rank = func.ts_rank_cd(ts_vec, ts_q).label("lex_rank")

    # Also match substring/phrase via ILIKE for compound terms (e.g. "penguji", "munaqosah")
    ilike_clauses = [
        Chunk.content.ilike(f"%{t}%")
        | func.coalesce(Chunk.section_title, "").ilike(f"%{t}%")
        | Document.title.ilike(f"%{t}%")
        for t in terms[:6]
    ]

    stmt = (
        select(Chunk, Document.title, distance_expr, ts_rank)
        .join(Document, Chunk.document_id == Document.id)
        .where(
            Document.is_active.is_(True),
            Document.status == "completed",
            Document.active_version > 0,
            Chunk.version == Document.active_version,
            or_(ts_vec.op("@@")(ts_q), *ilike_clauses),
        )
        .order_by(ts_rank.desc(), distance_expr.asc())
        .limit(limit)
    )
    rows = db.execute(stmt).all()
    out: list[RetrievedChunk] = []
    for chunk, doc_title, distance, _rank in rows:
        sim = max(0.0, min(1.0, 1.0 - float(distance)))
        out.append(
            RetrievedChunk(
                chunk_id=chunk.id,
                chunk_code=chunk.chunk_code,
                document_id=chunk.document_id,
                document_title=doc_title,
                section_title=chunk.section_title,
                page_start=chunk.page_start,
                page_end=chunk.page_end,
                content=chunk.content,
                token_count=chunk.token_count,
                similarity_score=round(sim, 6),
                is_table=chunk.is_table,
                is_ocr=chunk.is_ocr,
            )
        )
    return out


def _fuse_hybrid_candidates(
    candidates: list[RetrievedChunk],
    query_text: str | None,
    top_k: int,
) -> list[RetrievedChunk]:
    """
    Combines dense cosine similarity with lexical keyword/phrase relevance using
    Reciprocal Rank Fusion (RRF) and down-ranks Table-of-Contents chunks.
    Preserves honest raw dense `similarity_score`.
    """
    if not candidates:
        return []

    terms = extract_query_terms(query_text or "")
    if not terms:
        ranked = sorted(
            candidates,
            key=lambda c: (not _is_toc_chunk(c.content, c.section_title), c.similarity_score),
            reverse=True,
        )
        return ranked[:top_k]

    for c in candidates:
        c.lexical_score = compute_lexical_score(
            query_text or "", terms, c.document_title, c.section_title, c.content
        )

    dense_ordered = sorted(candidates, key=lambda c: c.similarity_score, reverse=True)
    dense_rank = {c.chunk_id: idx for idx, c in enumerate(dense_ordered, start=1)}

    lexical_ordered = sorted(
        candidates,
        key=lambda c: (c.lexical_score, c.similarity_score),
        reverse=True,
    )
    lexical_rank = {c.chunk_id: idx for idx, c in enumerate(lexical_ordered, start=1)}

    k_rrf = 30.0
    scored: list[tuple[float, RetrievedChunk]] = []
    for c in candidates:
        d_rrf = 0.60 / (k_rrf + dense_rank[c.chunk_id])
        l_rrf = (0.40 / (k_rrf + lexical_rank[c.chunk_id])) if c.lexical_score > 0.0 else 0.0
        # Small direct tie-break boost for strong semantic + lexical agreement
        combined_score = d_rrf + l_rrf + (0.008 * c.similarity_score) + (0.006 * c.lexical_score)
        if _is_toc_chunk(c.content, c.section_title):
            combined_score *= 0.45
        scored.append((combined_score, c))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [c for _s, c in scored[:top_k]]


def retrieve_top_k_chunks(
    db: Session,
    query_embedding: list[float],
    top_k: int = 5,
    query_text: str | None = None,
) -> list[RetrievedChunk]:
    """
    Hybrid retriever (Dense pgvector cosine similarity + Lexical keyword/phrase RRF)
    exclusively over active, completed documents at their current active_version.
    Uses exact Python cosine similarity + lexical RRF when running on SQLite in tests.
    """
    dialect = db.bind.dialect.name if db.bind is not None else "postgresql"
    candidate_limit = max(top_k * 4, 20)

    if dialect == "postgresql":
        distance_expr = Chunk.embedding.cosine_distance(query_embedding).label("distance")
        stmt = (
            select(Chunk, Document.title, distance_expr)
            .join(Document, Chunk.document_id == Document.id)
            .where(
                Document.is_active.is_(True),
                Document.status == "completed",
                Document.active_version > 0,
                Chunk.version == Document.active_version,
            )
            .order_by(distance_expr.asc())
            .limit(candidate_limit)
        )
        rows = db.execute(stmt).all()
        by_id: dict[str, RetrievedChunk] = {}
        for chunk, doc_title, distance in rows:
            sim = max(0.0, min(1.0, 1.0 - float(distance)))
            by_id[chunk.id] = RetrievedChunk(
                chunk_id=chunk.id,
                chunk_code=chunk.chunk_code,
                document_id=chunk.document_id,
                document_title=doc_title,
                section_title=chunk.section_title,
                page_start=chunk.page_start,
                page_end=chunk.page_end,
                content=chunk.content,
                token_count=chunk.token_count,
                similarity_score=round(sim, 6),
                is_table=chunk.is_table,
                is_ocr=chunk.is_ocr,
            )

        if query_text:
            terms = extract_query_terms(query_text)
            for lex_cand in _fetch_lexical_candidates_postgres(
                db, query_embedding, terms, candidate_limit
            ):
                if lex_cand.chunk_id not in by_id:
                    by_id[lex_cand.chunk_id] = lex_cand

        return _fuse_hybrid_candidates(list(by_id.values()), query_text, top_k)

    # SQLite fallback for deterministic automated tests
    stmt = (
        select(Chunk, Document.title)
        .join(Document, Chunk.document_id == Document.id)
        .where(
            Document.is_active.is_(True),
            Document.status == "completed",
            Document.active_version > 0,
            Chunk.version == Document.active_version,
        )
    )
    rows = db.execute(stmt).all()
    candidates: list[RetrievedChunk] = []
    for chunk, doc_title in rows:
        vec = list(chunk.embedding) if chunk.embedding is not None else []
        sim = max(0.0, min(1.0, cosine_similarity(query_embedding, vec)))
        candidates.append(
            RetrievedChunk(
                chunk_id=chunk.id,
                chunk_code=chunk.chunk_code,
                document_id=chunk.document_id,
                document_title=doc_title,
                section_title=chunk.section_title,
                page_start=chunk.page_start,
                page_end=chunk.page_end,
                content=chunk.content,
                token_count=chunk.token_count,
                similarity_score=round(sim, 6),
                is_table=chunk.is_table,
                is_ocr=chunk.is_ocr,
            )
        )
    return _fuse_hybrid_candidates(candidates, query_text, top_k)
