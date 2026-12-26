from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select

from app.models import Chunk, Document, DocumentPage, IngestionJob
from app.rag.chunker import chunk_pages
from app.rag.pdf_extractor import ExtractedPage, extract_pdf_pages, validate_pdf_bytes
from app.rag.text_cleaner import clean_document_pages
from app.services.ingestion_service import (
    execute_ingestion_job,
    queue_reindex_job,
    register_uploaded_pdf,
)
from tests.conftest import build_synthetic_fixture_pdf


def test_pdf_validation_rules():
    valid_pdf = build_synthetic_fixture_pdf(["BAB I\nIsi pengujian sintetis."])
    # Accepts uppercase .PDF extension
    validate_pdf_bytes("FIXTURE_UJI.PDF", valid_pdf)

    with pytest.raises(ValueError, match="format PDF"):
        validate_pdf_bytes("dokumen.txt", valid_pdf)

    with pytest.raises(ValueError, match="tidak valid"):
        validate_pdf_bytes("palsu.pdf", b"Bukan file pdf sama sekali")

    with pytest.raises(ValueError, match="batas maksimum"):
        validate_pdf_bytes("besar.pdf", valid_pdf, max_bytes=10)


def test_text_cleaning_preserves_pasal_and_removes_repeated_headers():
    pages = [
        ExtractedPage(
            page_number=1,
            raw_text="FIXTURE UJI - BUKAN DOKUMEN ASLI\nHeader Berulang Sintetis\n\nBAB I\nPasal 1\nKetentuan pem-\nbelajaran nomor 123.\n\nHalaman 1",
        ),
        ExtractedPage(
            page_number=2,
            raw_text="FIXTURE UJI - BUKAN DOKUMEN ASLI\nHeader Berulang Sintetis\n\nPasal 2\nSyarat minimal 24 SKS.\n\nHalaman 2",
        ),
        ExtractedPage(
            page_number=3,
            raw_text="FIXTURE UJI - BUKAN DOKUMEN ASLI\nHeader Berulang Sintetis\n\nPasal 3\nBatas waktu 14 hari.\n\nHalaman 3",
        ),
    ]
    cleaned = clean_document_pages(pages)
    for _page, text in cleaned:
        assert "Header Berulang Sintetis" not in text
        assert "Halaman 1" not in text
        assert "Halaman 2" not in text
    assert "pembelajaran nomor 123." in cleaned[0][1]
    assert "Pasal 1" in cleaned[0][1]
    assert "24 SKS" in cleaned[1][1]


def test_chunking_structure_and_table_header_preservation():
    table_rows = "\n".join(
        [f"| Tahap {i} | Berkas pengujian sintetis nomor {i} untuk validasi tabel panjang | Wajib |" for i in range(1, 25)]
    )
    large_table = (
        "| Tahap | Deskripsi Berkas | Status |\n"
        "| --- | --- | --- |\n"
        f"{table_rows}"
    )
    pages = [
        (1, "BAB I\nKETENTUAN UMUM\n\nPasal 1\nIni adalah isi pasal pertama dari FIXTURE UJI - BUKAN DOKUMEN ASLI.", False),
        (2, f"BAB II\nJADWAL TABEL\n\n{large_table}", False),
    ]
    chunks = chunk_pages(pages, chunk_size_tokens=160, chunk_overlap_tokens=30)
    assert len(chunks) >= 3

    table_chunks = [c for c in chunks if c.is_table]
    assert len(table_chunks) >= 2
    for tc in table_chunks:
        # Every split table chunk MUST start with the preserved header row!
        assert "| Tahap | Deskripsi Berkas | Status |" in tc.content
        assert "| --- | --- | --- |" in tc.content
        assert tc.page_start == 2
        assert tc.page_end == 2

    assert chunks[0].page_start == 1
    assert chunks[0].section_title is not None


def test_ocr_fallback_triggered_on_scanned_page(tmp_path: Path):
    pdf_bytes = build_synthetic_fixture_pdf(
        [
            "BAB I\nHalaman teks normal pada FIXTURE UJI - BUKAN DOKUMEN ASLI.",
            "",  # scanned page without text
        ],
        blank_page_indices={1},
    )
    pdf_path = tmp_path / "fixture_scan.pdf"
    pdf_path.write_bytes(pdf_bytes)

    def fake_ocr(_page, lang: str):
        assert lang == "ind"
        return "Hasil OCR sintetis halaman kedua FIXTURE UJI - BUKAN DOKUMEN ASLI.", None

    extracted = extract_pdf_pages(pdf_path, ocr_min_chars=25, tesseract_lang="ind", ocr_fn=fake_ocr)
    assert len(extracted) == 2
    assert extracted[0].is_ocr is False
    assert extracted[1].is_ocr is True
    assert "Hasil OCR sintetis" in extracted[1].raw_text


def test_ingestion_duplicate_prevention_and_atomic_reindex(temp_env, db_session):
    pdf_bytes = build_synthetic_fixture_pdf(
        [
            "BAB I\nPERSYARATAN UJI\nPasal 1\nMahasiswa uji wajib menyelesaikan proyek sintetis minimal 80 jam.",
            "BAB II\nPROSEDUR PENDAFTARAN\nPasal 2\nPendaftaran dilakukan melalui formulir uji sintetis pada minggu pertama.",
            "BAB III\nPENILAIAN\nPasal 3\nKomponen penilaian terdiri atas laporan 60 persen dan presentasi 40 persen.",
        ]
    )

    doc, job = register_uploaded_pdf(
        db=db_session,
        original_filename="FIXTURE_UJI_KP.pdf",
        content=pdf_bytes,
        title="Fixture Uji Pedoman Sintetis",
    )
    # Storage path must NOT contain original filename
    assert "FIXTURE_UJI_KP" not in Path(doc.storage_path).name

    # Duplicate upload with identical bytes must fail
    with pytest.raises(FileExistsError, match="duplikat"):
        register_uploaded_pdf(
            db=db_session,
            original_filename="SALINAN_LAIN.pdf",
            content=pdf_bytes,
        )

    # Execute first ingestion
    execute_ingestion_job(
        job.id,
        session_factory=temp_env["session_factory"],
        embedding_provider=temp_env["embedder"],
    )

    db_session.expire_all()
    doc_refreshed = db_session.get(Document, doc.id)
    job_refreshed = db_session.get(IngestionJob, job.id)
    assert doc_refreshed is not None
    assert doc_refreshed.status == "completed"
    assert doc_refreshed.active_version == 1
    assert doc_refreshed.page_count == 3
    assert job_refreshed.status == "completed"

    v1_chunks = db_session.scalars(
        select(Chunk).where(Chunk.document_id == doc.id, Chunk.version == 1)
    ).all()
    assert len(v1_chunks) >= 1
    assert all(1 <= c.page_start <= 3 for c in v1_chunks)

    # Atomic re-index failure test: if embedder fails, v1 chunks MUST remain active & untouched!
    class FailingEmbedder:
        model_name = "failing-embedder"
        dimension = 1024

        def embed_documents(self, texts: list[str]):
            raise RuntimeError("Simulasi gagal embedding saat re-index")

        def embed_query(self, text: str):
            raise RuntimeError("Simulasi gagal")

    fail_job = queue_reindex_job(db_session, doc_refreshed)
    execute_ingestion_job(
        fail_job.id,
        session_factory=temp_env["session_factory"],
        embedding_provider=FailingEmbedder(),
    )

    db_session.expire_all()
    doc_after_fail = db_session.get(Document, doc.id)
    fail_job_refreshed = db_session.get(IngestionJob, fail_job.id)
    assert fail_job_refreshed.status == "failed"
    assert "Simulasi gagal" in (fail_job_refreshed.error_message or "")
    # Old version remains active and chunks still intact
    assert doc_after_fail.status == "completed"
    assert doc_after_fail.active_version == 1
    still_v1_chunks = db_session.scalars(
        select(Chunk).where(Chunk.document_id == doc.id, Chunk.version == 1)
    ).all()
    assert len(still_v1_chunks) == len(v1_chunks)
    # No leaked v2 rows
    leaked_pages = db_session.scalars(
        select(DocumentPage).where(DocumentPage.document_id == doc.id, DocumentPage.version == 2)
    ).all()
    assert len(leaked_pages) == 0
