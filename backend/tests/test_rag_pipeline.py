from __future__ import annotations

from app.models import Document
from app.rag.pipeline import run_rag_query
from app.rag.prompts import OUT_OF_SCOPE_MESSAGE
from app.services.ingestion_service import execute_ingestion_job, register_uploaded_pdf
from scripts.calibrate_threshold import CalibrationItem, run_calibration
from tests.conftest import build_synthetic_fixture_pdf


def _ingest_fixture_doc(temp_env, db_session):
    pdf_bytes = build_synthetic_fixture_pdf(
        [
            "BAB I\nSYARAT KERJA PRAKTIK SINTETIS\nPasal 1\nSyarat mendaftar kerja praktik sintetis adalah telah menempuh minimal 90 SKS dan lulus mata kuliah algoritma pemrograman.",
            "BAB II\nSEMINAR PROPOSAL SINTETIS\nPasal 2\nPendaftaran seminar proposal sintetis melampirkan draf proposal yang disetujui pembimbing serta kartu bimbingan minimal 4 kali.",
            "BAB III\nTUGAS AKHIR SINTETIS\nPasal 3\nBatas revisi naskah tugas akhir sintetis setelah sidang adalah 14 hari kalender.",
        ]
    )
    doc, job = register_uploaded_pdf(
        db=db_session,
        original_filename="FIXTURE_UJI_AKADEMIK.pdf",
        content=pdf_bytes,
        title="Fixture Uji Pedoman Akademik Sintetis",
    )
    execute_ingestion_job(
        job.id,
        session_factory=temp_env["session_factory"],
        embedding_provider=temp_env["embedder"],
    )
    db_session.expire_all()
    return db_session.get(Document, doc.id)


def test_in_scope_query_and_hallucinated_citation_filtering(temp_env, db_session):
    _ingest_fixture_doc(temp_env, db_session)
    llm = temp_env["llm"]
    llm.inject_hallucinated_citation = True

    res = run_rag_query(
        db=db_session,
        question="Apa syarat mendaftar kerja praktik sintetis minimal SKS?",
        similarity_threshold=0.25,
        embedding_provider=temp_env["embedder"],
        llm_client=llm,
    )
    assert res.is_out_of_scope is False
    assert res.answerable is True
    assert llm.generate_calls == 1
    assert len(res.citations) >= 1
    # Hallucinated chunk ID MUST be stripped by backend validator
    assert all(c.chunk_code != "DOC-FAKE9999-C9999" for c in res.citations)
    assert all(c.document_title == "Fixture Uji Pedoman Akademik Sintetis" for c in res.citations)
    assert all(1 <= c.page_start <= 3 for c in res.citations)


def test_out_of_scope_layer_1_skips_llm(temp_env, db_session):
    _ingest_fixture_doc(temp_env, db_session)
    llm = temp_env["llm"]

    res = run_rag_query(
        db=db_session,
        question="Bagaimana resep memasak rendang padang dengan santan kelapa?",
        similarity_threshold=0.50,
        embedding_provider=temp_env["embedder"],
        llm_client=llm,
    )
    assert res.is_out_of_scope is True
    assert res.out_of_scope_reason == "threshold"
    assert res.answer == OUT_OF_SCOPE_MESSAGE
    assert res.citations == []
    # Critical: LLM must NOT be called when Layer 1 rejects!
    assert llm.generate_calls == 0


def test_out_of_scope_layer_2_when_llm_sets_answerable_false(temp_env, db_session):
    _ingest_fixture_doc(temp_env, db_session)
    llm = temp_env["llm"]
    llm.force_unanswerable = True

    res = run_rag_query(
        db=db_session,
        question="Berapa syarat minimal SKS kerja praktik sintetis?",
        similarity_threshold=0.20,
        embedding_provider=temp_env["embedder"],
        llm_client=llm,
    )
    assert llm.generate_calls == 1
    assert res.is_out_of_scope is True
    assert res.out_of_scope_reason == "llm_unanswerable"
    assert res.answer == OUT_OF_SCOPE_MESSAGE
    assert res.citations == []


def test_follow_up_query_rewriting_and_inactive_document_filtering(temp_env, db_session):
    doc = _ingest_fixture_doc(temp_env, db_session)
    llm = temp_env["llm"]

    res = run_rag_query(
        db=db_session,
        question="Berapa harinya?",
        history=[{"role": "user", "content": "Batas revisi naskah tugas akhir sintetis setelah sidang"}],
        similarity_threshold=0.20,
        embedding_provider=temp_env["embedder"],
        llm_client=llm,
    )
    assert llm.rewrite_calls == 1
    assert res.rewritten_query is not None
    assert res.is_out_of_scope is False

    # Deactivate document -> retrieval must return no active docs
    doc.is_active = False
    db_session.commit()
    res_inactive = run_rag_query(
        db=db_session,
        question="Syarat kerja praktik sintetis minimal SKS",
        similarity_threshold=0.20,
        embedding_provider=temp_env["embedder"],
        llm_client=llm,
    )
    assert res_inactive.is_out_of_scope is True
    assert res_inactive.out_of_scope_reason == "no_documents"


def test_threshold_calibration_script(temp_env, db_session):
    _ingest_fixture_doc(temp_env, db_session)
    items = [
        CalibrationItem(question="Syarat mendaftar kerja praktik sintetis minimal 90 SKS", is_in_scope=True),
        CalibrationItem(question="Batas revisi naskah tugas akhir sintetis 14 hari", is_in_scope=True),
        CalibrationItem(question="Harga tiket pesawat Jakarta Bali minggu depan", is_in_scope=False),
        CalibrationItem(question="Resep masakan soto ayam lamongan gurih", is_in_scope=False),
    ]
    report, best, scored = run_calibration(
        db=db_session,
        items=items,
        thresholds=[0.10, 0.25, 0.40, 0.65],
        top_k=5,
        embedding_provider=temp_env["embedder"],
    )
    assert len(report) == 4
    assert len(scored) == 4
    assert best is not None
    assert best.accuracy >= 0.75


def test_hybrid_retrieval_boosts_short_query_and_penalizes_toc(temp_env, db_session):
    pdf_bytes = build_synthetic_fixture_pdf(
        [
            "DAFTAR ISI\n2.1 Pendahuluan .................................................. 1\n2.2 Pembimbing ................................................... 2\n2.3 Syarat Dosen Penguji ......................................... 3\n2.4 Sidang ....................................................... 4",
            "BAB II\n2.3 Dosen Penguji\nSyarat dosen penguji sintetis antara lain memiliki kompetensi informatika dan jabatan fungsional minimal asisten ahli.",
        ]
    )
    doc, job = register_uploaded_pdf(
        db=db_session,
        original_filename="FIXTURE_UJI_PENGUJI.pdf",
        content=pdf_bytes,
        title="Fixture Uji Skripsi Sintetis",
    )
    execute_ingestion_job(
        job.id,
        session_factory=temp_env["session_factory"],
        embedding_provider=temp_env["embedder"],
    )
    db_session.expire_all()

    res = run_rag_query(
        db=db_session,
        question="apa saja syarat dosen penguji",
        similarity_threshold=0.20,
        embedding_provider=temp_env["embedder"],
        llm_client=temp_env["llm"],
    )
    assert res.is_out_of_scope is False
    assert len(res.retrieved_chunks) >= 1
    # Actual regulation body chunk (page 2) must outrank Table of Contents (page 1)
    assert res.retrieved_chunks[0].page_start == 2
    assert "kompetensi informatika" in res.retrieved_chunks[0].content.lower()


def test_greeting_and_closing_responses_without_hijacking_academic_queries(temp_env, db_session):
    _ingest_fixture_doc(temp_env, db_session)
    llm = temp_env["llm"]

    # Pure greetings
    for greet, expected_word in [
        ("hai", "Hai!"),
        ("hallo juruif", "Halo!"),
        ("selamat pagi", "Selamat pagi!"),
        ("selamat siang", "Selamat siang!"),
        ("assalamualaikum", "Waalaikumsalam"),
    ]:
        res = run_rag_query(
            db=db_session,
            question=greet,
            embedding_provider=temp_env["embedder"],
            llm_client=llm,
        )
        assert res.is_out_of_scope is False
        assert res.answerable is True
        assert res.citations == []
        assert expected_word in res.answer
        assert "Tujuan JuruIF" in res.answer
        assert "Cara memulai percakapan" in res.answer
    assert llm.generate_calls == 0

    # Pure closings
    for closing in ["bye", "selamat tinggal", "selesai", "dadah", "terima kasih banyak"]:
        res = run_rag_query(
            db=db_session,
            question=closing,
            embedding_provider=temp_env["embedder"],
            llm_client=llm,
        )
        assert res.is_out_of_scope is False
        assert res.answerable is True
        assert res.citations == []
        assert "Percakapan Baru" in res.answer
    assert llm.generate_calls == 0

    # Greeting + actual academic question MUST still go through RAG pipeline!
    mixed = run_rag_query(
        db=db_session,
        question="Halo, apa syarat mendaftar kerja praktik sintetis?",
        similarity_threshold=0.20,
        embedding_provider=temp_env["embedder"],
        llm_client=llm,
    )
    assert llm.generate_calls == 1
    assert mixed.is_out_of_scope is False
    assert len(mixed.citations) >= 1


