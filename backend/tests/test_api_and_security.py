from __future__ import annotations

import json

from app.evaluation.runner import execute_eval_run
from app.services.ingestion_service import execute_ingestion_job
from tests.conftest import build_synthetic_fixture_pdf


def _login(client, identifier: str, password: str) -> str:
    resp = client.post("/api/v1/auth/login", json={"identifier": identifier, "password": password})
    assert resp.status_code == 200, resp.text
    csrf = resp.json()["csrf_token"]
    assert csrf
    return csrf


def _parse_sse(raw_text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    cur_event = None
    for line in raw_text.splitlines():
        if line.startswith("event: "):
            cur_event = line[len("event: ") :].strip()
        elif line.startswith("data: ") and cur_event:
            events.append((cur_event, json.loads(line[len("data: ") :].strip())))
            cur_event = None
    return events


def test_health_and_empty_starter_prompts(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["active_documents"] == 0

    sp = client.get("/api/v1/starter-prompts")
    assert sp.status_code == 200
    assert sp.json()["items"] == []


def test_auth_csrf_rbac_and_conversation_isolation(client, temp_env):
    # Guest cannot access protected endpoints
    assert client.get("/api/v1/conversations").status_code == 401
    assert client.get("/api/v1/admin/dashboard").status_code == 401

    # Login student A using NIM
    csrf_a = _login(client, "99000001", "StudentPass123!")

    # Student cannot access admin endpoints
    assert client.get("/api/v1/admin/dashboard").status_code == 403
    assert (
        client.post(
            "/api/v1/admin/starter-prompts",
            json={"label": "Test", "prompt_text": "Test prompt"},
            headers={"X-CSRF-Token": csrf_a},
        ).status_code
        == 403
    )

    # Mutating request without CSRF token must be rejected with 403
    r_no_csrf = client.post("/api/v1/chat/stream", json={"question": "Halo"})
    assert r_no_csrf.status_code == 403
    assert r_no_csrf.json()["error"]["code"] == "CSRF_ERROR"

    # Student A sends chat with valid CSRF -> conversation created
    r_chat = client.post(
        "/api/v1/chat/stream",
        json={"question": "Apakah ada pedoman?"},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert r_chat.status_code == 200
    events = _parse_sse(r_chat.text)
    meta = next(data for ev, data in events if ev == "meta")
    conv_id = meta["conversation_id"]
    assert conv_id is not None

    # Rename conversation
    r_rename = client.patch(
        f"/api/v1/conversations/{conv_id}",
        json={"title": "Judul Baru A"},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert r_rename.status_code == 200
    assert r_rename.json()["title"] == "Judul Baru A"

    # Logout A and login Student B
    r_out = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_a})
    assert r_out.status_code == 200

    csrf_b = _login(client, "mhs2@test.local", "StudentPass123!")
    # Student B must NOT see, rename, or delete Student A's conversation
    assert client.get(f"/api/v1/conversations/{conv_id}").status_code == 403
    assert (
        client.patch(
            f"/api/v1/conversations/{conv_id}",
            json={"title": "Retas"},
            headers={"X-CSRF-Token": csrf_b},
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/api/v1/conversations/{conv_id}",
            headers={"X-CSRF-Token": csrf_b},
        ).status_code
        == 403
    )


def test_guest_chat_not_persisted_and_rate_limited(client):
    # Limit is set to 3/min in conftest
    for _ in range(3):
        r = client.post("/api/v1/chat/stream", json={"question": "Pertanyaan tamu sintetis"})
        assert r.status_code == 200
        events = _parse_sse(r.text)
        meta = next(data for ev, data in events if ev == "meta")
        assert meta["conversation_id"] is None

    # 4th request hits rate limit
    r4 = client.post("/api/v1/chat/stream", json={"question": "Pertanyaan keempat"})
    assert r4.status_code == 429
    assert r4.json()["error"]["code"] == "RATE_LIMITED"


def test_full_admin_document_chat_citation_snapshot_and_eval_flow(client, temp_env):
    csrf_admin = _login(client, "admin@test.local", "AdminPass123!")

    # 1. Upload synthetic fixture PDF
    pdf_bytes = build_synthetic_fixture_pdf(
        [
            "BAB I\nKERJA PRAKTIK SINTETIS\nPasal 1\nSyarat kerja praktik sintetis adalah minimal 90 SKS dan durasi 40 hari kerja.",
            "BAB II\nSEMINAR PROPOSAL SINTETIS\nPasal 2\nSeminar proposal sintetis dihadiri minimal 2 dosen penguji.",
        ]
    )
    r_up = client.post(
        "/api/v1/admin/documents/upload",
        files={"file": ("FIXTURE_UJI_FULL.pdf", pdf_bytes, "application/pdf")},
        data={"title": "Fixture Uji Lengkap"},
        headers={"X-CSRF-Token": csrf_admin},
    )
    assert r_up.status_code == 201, r_up.text
    doc_data = r_up.json()
    doc_id = doc_data["id"]
    job_id = doc_data["latest_job"]["id"]

    # Run ingestion synchronously in test with test session factory
    execute_ingestion_job(
        job_id,
        session_factory=temp_env["session_factory"],
        embedding_provider=temp_env["embedder"],
    )

    # Verify chunks endpoint
    r_chunks = client.get(f"/api/v1/admin/documents/{doc_id}/chunks")
    assert r_chunks.status_code == 200
    assert r_chunks.json()["total"] >= 1

    # 2. Admin chatbot testing endpoint
    r_test = client.post(
        "/api/v1/admin/testing/query",
        json={
            "question": "Berapa syarat minimal SKS kerja praktik sintetis?",
            "top_k": 5,
            "similarity_threshold": 0.25,
        },
        headers={"X-CSRF-Token": csrf_admin},
    )
    assert r_test.status_code == 200, r_test.text
    test_body = r_test.json()
    assert test_body["is_out_of_scope"] is False
    assert len(test_body["citations"]) >= 1
    assert test_body["model_version"] == "synthetic-gemini-2.5-flash"

    # 3. Student asks in-scope question -> citations stored as snapshot
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_admin})
    csrf_stu = _login(client, "mhs1@test.local", "StudentPass123!")
    r_chat = client.post(
        "/api/v1/chat/stream",
        json={"question": "Syarat kerja praktik sintetis minimal 90 SKS"},
        headers={"X-CSRF-Token": csrf_stu},
    )
    assert r_chat.status_code == 200
    events = _parse_sse(r_chat.text)
    conv_id = next(d for ev, d in events if ev == "meta")["conversation_id"]
    cits = next(d for ev, d in events if ev == "citations")["citations"]
    assert len(cits) >= 1

    # 4. Admin imports CSV eval cases, runs eval, and submits manual review
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_stu})
    csrf_admin = _login(client, "admin@test.local", "AdminPass123!")

    csv_content = (
        "question,expected_answer,expected_document,expected_page,is_in_scope\n"
        "Syarat kerja praktik sintetis minimal SKS,Minimal 90 SKS,Fixture Uji Lengkap,1,true\n"
        "Resep memasak nasi goreng kampung,, , ,false\n"
    ).encode("utf-8")
    r_csv = client.post(
        "/api/v1/admin/eval/cases/import-csv",
        files={"file": ("fixture_eval.csv", csv_content, "text/csv")},
        headers={"X-CSRF-Token": csrf_admin},
    )
    assert r_csv.status_code == 200, r_csv.text
    assert r_csv.json()["imported_count"] == 2

    r_run = client.post(
        "/api/v1/admin/eval/runs",
        json={"name": "Run Uji 1", "top_k": 5, "similarity_threshold": 0.25, "use_llm_judge": True},
        headers={"X-CSRF-Token": csrf_admin},
    )
    assert r_run.status_code == 201, r_run.text
    run_id = r_run.json()["id"]

    execute_eval_run(
        run_id,
        session_factory=temp_env["session_factory"],
        embedding_provider=temp_env["embedder"],
        llm_client=temp_env["llm"],
    )

    r_run_done = client.get(f"/api/v1/admin/eval/runs/{run_id}")
    assert r_run_done.status_code == 200
    metrics = r_run_done.json()["metrics_json"]
    assert r_run_done.json()["status"] == "completed"
    assert metrics["total_cases"] == 2
    assert metrics["hit_at_k"] == 1.0
    assert metrics["oos_recall"] == 1.0

    r_results = client.get(f"/api/v1/admin/eval/runs/{run_id}/results")
    assert r_results.status_code == 200
    first_result_id = r_results.json()["items"][0]["id"]

    r_rev = client.patch(
        f"/api/v1/admin/eval/results/{first_result_id}/review",
        json={"manual_faithfulness": 1.0, "manual_relevance": 0.95, "manual_review_notes": "Sudah tepat"},
        headers={"X-CSRF-Token": csrf_admin},
    )
    assert r_rev.status_code == 200
    assert r_rev.json()["manual_faithfulness"] == 1.0

    # 5. Admin deletes the document -> Student's old citation snapshot MUST STILL BE READABLE!
    r_del = client.delete(
        f"/api/v1/admin/documents/{doc_id}",
        headers={"X-CSRF-Token": csrf_admin},
    )
    assert r_del.status_code == 200

    # Verify dashboard reflects real DB state
    r_dash = client.get("/api/v1/admin/dashboard")
    assert r_dash.status_code == 200
    assert r_dash.json()["total_documents"] == 0
    assert r_dash.json()["total_questions"] >= 1

    # Switch back to student and verify conversation citation snapshot survived doc deletion
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_admin})
    _login(client, "mhs1@test.local", "StudentPass123!")
    r_conv = client.get(f"/api/v1/conversations/{conv_id}")
    assert r_conv.status_code == 200
    assistant_msgs = [m for m in r_conv.json()["messages"] if m["role"] == "assistant"]
    assert len(assistant_msgs) == 1
    assert len(assistant_msgs[0]["citations"]) >= 1
    assert assistant_msgs[0]["citations"][0]["document_title"] == "Fixture Uji Lengkap"
