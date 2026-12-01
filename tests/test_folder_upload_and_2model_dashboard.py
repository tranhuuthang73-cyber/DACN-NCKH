import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.web.app import app


client = TestClient(app)


def test_multidomain_2model_benchmark_artifact_integrity():
    bench_path = ROOT / "results" / "multidomain_2model_benchmark.json"
    assert bench_path.exists(), "Precomputed multidomain_2model_benchmark.json must exist"
    data = json.loads(bench_path.read_text(encoding="utf-8"))

    assert data["success"] is True
    assert data["dataset_info"]["test_queries"] >= 900
    proof = data.get("training_proof") or {}
    assert proof.get("trained") is True
    assert proof.get("zero_test_overlap_verified") is True
    assert proof.get("leakage_overlap_count") == 0
    assert proof["final_loss"] < proof["initial_loss"]

    m1 = data["model_1_baseline"]
    m2 = data["model_2_upgraded"]
    assert m2["overall_accuracy_pct"] >= 62.0
    assert m2["overall_accuracy_pct"] > m1["overall_accuracy_pct"]
    assert data["statistical_tests"]["p_value"] < 0.001

    by_ds = data["by_dataset"]
    for src in ("squad_v2", "qasper", "sciq", "pubmedqa", "arxiv", "wikipedia_vi"):
        assert src in by_ds
        assert by_ds[src]["model_2_upgraded"]["overall_accuracy_pct"] > by_ds[src]["model_1_baseline"]["overall_accuracy_pct"]


def test_folder_upload_attaches_all_docs_and_cross_folder_qa():
    sess_res = client.post("/api/chat/sessions", json={"title": "Folder QA Test Session"})
    assert sess_res.status_code == 200
    session_id = sess_res.json()["session_id"]
    uploaded_ids = []

    try:
        files_payload = [
            (
                "files",
                (
                    "thu_muc_test/mang_may_tinh.txt",
                    (
                        "# Giao thức Mạng Máy tính\n\n"
                        "## Giao thức TCP\n"
                        "Giao thức TCP (Transmission Control Protocol) hoạt động ở tầng Giao vận (Transport Layer) trong mô hình TCP/IP. "
                        "TCP cung cấp truyền dữ liệu tin cậy thông qua cơ chế bắt tay 3 bước và kiểm soát tắc nghẽn."
                    ).encode("utf-8"),
                    "text/plain",
                ),
            ),
            (
                "files",
                (
                    "thu_muc_test/sub/sinh_hoc_te_bao.md",
                    (
                        "# Sinh học Tế bào\n\n"
                        "## Ty thể và Hô hấp tế bào\n"
                        "Ty thể là bào quan tạo ra phần lớn năng lượng ATP cho tế bào nhân thực thông qua quá trình phosphoryl hóa oxy hóa."
                    ).encode("utf-8"),
                    "text/markdown",
                ),
            ),
            (
                "files",
                (
                    "thu_muc_test/sub/mat_ma_rsa.txt",
                    (
                        "# Hệ mật khóa công khai RSA\n\n"
                        "## Cơ sở toán học RSA\n"
                        "Hệ mật RSA do Rivest, Shamir và Adleman đề xuất dựa trên độ khó của bài toán phân tích số nguyên lớn ra thừa số nguyên tố."
                    ).encode("utf-8"),
                    "text/plain",
                ),
            ),
            (
                "files",
                (
                    "thu_muc_test/~$tam_thoi.docx",
                    b"temporary-word-lock-file",
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            ),
        ]

        up_res = client.post(
            "/api/documents/upload-folder",
            files=files_payload,
            data={"folder_name": "thu_muc_test", "session_id": session_id},
        )
        assert up_res.status_code == 200, up_res.text
        up_json = up_res.json()
        assert up_json["success"] is True
        assert up_json["folder_name"] == "thu_muc_test"
        assert up_json["ingested_count"] == 3
        assert up_json["skipped_count"] == 1
        uploaded_ids = list(up_json["document_ids"])
        assert len(uploaded_ids) == 3

        sess_get = client.get(f"/api/chat/sessions/{session_id}")
        assert sess_get.status_code == 200
        attached = sess_get.json()["document_ids"]
        for did in uploaded_ids:
            assert did in attached

        # Cross-folder summary must synthesize and cite multiple docs from the uploaded folder
        q_sum = client.post(
            f"/api/chat/sessions/{session_id}/messages",
            json={"query": "Tóm tắt các tài liệu trong thư mục này", "thinking_mode": "fast", "top_k": 5},
        )
        assert q_sum.status_code == 200, q_sum.text
        sum_data = q_sum.json()
        ans_sum = sum_data.get("answer") or sum_data.get("message", {}).get("content", "")
        cits_sum = sum_data.get("citations") or []
        cited_doc_ids = {c["document_id"] for c in cits_sum if c.get("document_id")}
        assert len(cited_doc_ids) >= 2
        assert "TCP" in ans_sum or "Ty thể" in ans_sum or "RSA" in ans_sum

        # Specific single-doc factual retrieval across attached folder
        q_rsa = client.post(
            f"/api/chat/sessions/{session_id}/messages",
            json={"query": "Hệ mật RSA dựa trên độ khó của bài toán nào?", "thinking_mode": "fast", "top_k": 5},
        )
        assert q_rsa.status_code == 200, q_rsa.text
        rsa_ans = q_rsa.json().get("answer") or ""
        assert "phân tích số nguyên" in rsa_ans.lower() or "thừa số nguyên tố" in rsa_ans.lower()
    finally:
        for did in uploaded_ids:
            client.delete(f"/api/documents/{did}")
        client.delete(f"/api/chat/sessions/{session_id}")


def test_comparison_dashboard_and_live_run_benchmark():
    dash = client.get("/api/comparison/dashboard")
    assert dash.status_code == 200
    d_json = dash.json()
    for legacy_key in ("models", "corpus_scale", "statistical_tests", "api_training", "training_20m"):
        assert legacy_key in d_json
    assert isinstance(d_json.get("head_to_head_benchmark"), dict)

    live_sciq = client.post(
        "/api/comparison/run-benchmark",
        json={"dataset": "sciq", "max_per_source": 24},
    )
    assert live_sciq.status_code == 200, live_sciq.text
    sciq_json = live_sciq.json()
    assert sciq_json["success"] is True
    assert sciq_json["dataset"] == "sciq"
    assert sciq_json["model_2_upgraded"]["overall_accuracy_pct"] > sciq_json["model_1_baseline"]["overall_accuracy_pct"]

    # Live active_folder benchmark against real uploaded folder documents
    sess_res = client.post("/api/chat/sessions", json={"title": "Live Folder Bench Session"})
    assert sess_res.status_code == 200
    sid = sess_res.json()["session_id"]
    doc_ids = []
    try:
        up = client.post(
            "/api/documents/upload-folder",
            files=[
                (
                    "files",
                    (
                        "lab/wavelet_notes.txt",
                        (
                            "# Biến đổi Wavelet Haar\n\n"
                            "## Nguyên lý phân rã đa phân giải\n"
                            "Biến đổi Wavelet Haar phân tách tín hiệu thành thành phần tần số thấp (approximation) và tần số cao (detail) theo hệ trực chuẩn.\n"
                            "Hệ số chi tiết giúp nén dữ liệu hiệu quả mà vẫn bảo toàn biên độ tín hiệu gốc."
                        ).encode("utf-8"),
                        "text/plain",
                    ),
                ),
                (
                    "files",
                    (
                        "lab/conformal_notes.txt",
                        (
                            "# Conformal Prediction Phân tầng\n\n"
                            "## Hiệu chuẩn ngưỡng rủi ro\n"
                            "Conformal Prediction hiệu chuẩn ngưỡng bác bỏ dựa trên tập calibration tách biệt để đảm bảo tỷ lệ ảo giác dưới mức epsilon.\n"
                            "Phương pháp phân tầng Mondrian cân bằng hiệu năng giữa các miền dữ liệu khác nhau."
                        ).encode("utf-8"),
                        "text/plain",
                    ),
                ),
            ],
            data={"folder_name": "lab", "session_id": sid},
        )
        assert up.status_code == 200
        doc_ids = up.json()["document_ids"]

        live_folder = client.post(
            "/api/comparison/run-benchmark",
            json={"dataset": "active_folder", "session_id": sid},
        )
        assert live_folder.status_code == 200, live_folder.text
        lf_json = live_folder.json()
        assert lf_json["success"] is True
        assert lf_json["dataset"] == "active_folder"
        assert lf_json["model_2_upgraded"]["overall_accuracy_pct"] >= lf_json["model_1_baseline"]["overall_accuracy_pct"]
    finally:
        for did in doc_ids:
            client.delete(f"/api/documents/{did}")
        client.delete(f"/api/chat/sessions/{sid}")


def test_frontend_folder_controls_and_2model_dashboard_markup():
    html = (ROOT / "src" / "web" / "static" / "index.html").read_text(encoding="utf-8")
    for req_id in (
        'id="btn-sidebar-add-folder"',
        'id="btn-attach-folder"',
        'id="btn-modal-upload-folder"',
        'id="hidden-folder-input"',
        'webkitdirectory',
        'data-rlab-tab="baseline-compare"',
        'id="rlab-panel-baseline-compare"',
    ):
        assert req_id in html, f"Missing expected DOM marker: {req_id}"

    js = (ROOT / "src" / "web" / "static" / "js" / "app.js").read_text(encoding="utf-8")
    for req_js in (
        "/api/documents/upload-folder",
        "/api/comparison/run-benchmark",
        "btn-run-live-2model-bench",
        "h2h-benchmark-host",
        "extractFilesFromDataTransfer",
    ):
        assert req_js in js, f"Missing expected JS symbol: {req_js}"

    for forbidden in ("19.07 → 2.34", "?? 84.5", "?? 62.52"):
        assert forbidden not in js
