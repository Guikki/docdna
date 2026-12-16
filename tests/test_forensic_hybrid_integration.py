from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
import sqlite3
import subprocess
import sys
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient
from jinja2 import Environment, FileSystemLoader, select_autoescape
import pymupdf
import pytest

import app.main as web
from app.domain.detectors.barcode_numeric_line_detector import BarcodeNumericLineDetector
from app.domain.models.batch import BatchStatus
from app.domain.services.forensic_evidence_graph import build_review_snapshot
from app.infrastructure.repositories.analysis_memory_repository import AnalysisMemoryRepository
from app.infrastructure.repositories.batch_memory_repository import BatchMemoryRepository
from app.infrastructure.repositories.forensic_archive_repository import ForensicArchiveError, ForensicArchiveRepository
from app.infrastructure.repositories.forensic_review_repository import ForensicReviewRepository, snapshot_digest
from scripts.benchmark_forensic import _fixture, run_benchmark
from scripts import docdna_runtime_gate
from scripts.evaluate_forensic_quality import evaluate
from scripts.verify_forensic_upload import verify


@pytest.fixture
def reviewer_token(monkeypatch):
    token = "fixture-review-credential"
    monkeypatch.setenv("DOCDNA_REVIEWER_TOKEN_HASHES", json.dumps({
        name: sha256(token.encode()).hexdigest() for name in ("Revisor de teste", "Teste local")
    }))
    return token


def test_runtime_reports_disk_drift_without_relabeling_the_running_backend(tmp_path, monkeypatch):
    client = TestClient(web.app)
    original = client.get("/runtime-version").json()
    assert original["disk_source_matches"] is True
    source = tmp_path / "app" / "example.py"
    source.parent.mkdir()
    source.write_text("VALUE = 2", encoding="utf-8")
    monkeypatch.setattr(web, "SOURCE_ROOT", tmp_path)
    drift = client.get("/runtime-version").json()
    assert drift == {**original, "disk_source_matches": False}


def test_runtime_gate_requires_the_local_manifest_and_clean_disk(monkeypatch):
    identity = web.analysis_runtime_identity()
    observed = {**identity, "process_id": 42, "disk_source_matches": True}
    monkeypatch.setattr(docdna_runtime_gate, "urlopen", lambda url, timeout: BytesIO(json.dumps(observed).encode()))
    assert docdna_runtime_gate.verify("http://127.0.0.1:8000")["verified"]
    observed["backend_source_sha256"] = "0" * 64
    assert not docdna_runtime_gate.verify("http://127.0.0.1:8000")["verified"]
    observed.update(identity, disk_source_matches=False)
    assert not docdna_runtime_gate.verify("http://127.0.0.1:8000")["verified"]


def _analysis(case="linked_caption"):
    context = _fixture(case, 11)
    context.sha256 = "7" * 64
    detector = BarcodeNumericLineDetector()
    comparisons = detector.compare(context)
    return {
        "id": uuid4(), "sha256": context.sha256, "original_filename": "documento-sintético.pdf",
        "printed_numeric_lines": context.printed_numeric_lines,
        "numeric_line_validations": context.numeric_line_validations,
        "barcode_line_comparisons": comparisons, "barcodes": context.barcodes,
        "numeric_line_locations": [replace(
            context.numeric_line_locations[0], annotated_image_path="storage/extracted/test/annotated.png",
        )],
        "evidences": detector.analyze(context, comparisons=comparisons),
    }


def test_duplicate_sources_at_same_position_do_not_hide_other_observations():
    context = _fixture("linked_caption", 11)
    detector = BarcodeNumericLineDetector()
    [comparison] = detector.compare(context)
    duplicated = replace(comparison, line_index=2)
    elsewhere = replace(comparison, line_index=3, evidence_details={**comparison.evidence_details, "page": 2})
    results = detector.analyze(context, comparisons=[comparison, duplicated, elsewhere])
    # A caixa vinculada é promovida a divergência confirmada (Etapa 1); a deduplicação vale igual.
    observed = [item for item in results if item.code == "BARCODE_LINE_MISMATCH"]
    assert [item.evidence_details["page"] for item in observed] == [1, 2]


@pytest.mark.skipif(not web.settings.TESSERACT_CMD.is_file(), reason="Tesseract local indisponível")
def test_real_upload_to_archived_review_without_injected_findings():
    result = verify()
    assert result["uploads"] == 4 and result["distant_caption_findings"] == 0
    assert result["archived_review_verified"]


def test_http_review_keeps_automatic_decision_and_snapshots(tmp_path, monkeypatch, reviewer_token):
    analysis = _analysis()
    aid = analysis["id"]
    analysis["financial_reconciliation"] = {
        "status": "CONSISTENT", "message": "Valores observados na mesma página.",
        "values": [
            {"amount": "12.34", "source": "ITF", "page_number": 1, "barcode_index": 1,
             "raw_content": analysis["barcodes"][0].content, "provenance": "TEST_ITF"},
            {"amount": "12.34", "source": "PIX", "page_number": 2, "barcode_index": 1,
             "raw_content": analysis["barcodes"][0].content, "provenance": "TEST_PIX"},
        ],
        "comparisons": [
            {"page_number": 1, "relation": "EQUAL_VALUES", "linkage": "SAME_PAGE_UNCONFIRMED",
             "observation_indices": [1, 2], "message": "Valores iguais."},
        ],
        "decision_comparison_indices": [1],
    }
    monkeypatch.setattr(web, "analysis_repository", SimpleNamespace(
        get_by_id={aid: analysis}.get,
    ))
    path = tmp_path / "review.sqlite3"
    monkeypatch.setattr(web, "forensic_reviews", ForensicReviewRepository(path))
    client = TestClient(web.app)
    prefix = f"/analyses/{aid}"
    graph = client.get(prefix + "/evidence-graph").json()
    nodes = {node["type"]: node for node in graph["nodes"]}
    comparison = nodes["line_barcode_comparison"]
    assert nodes["normative_validation"]["data"]["status"] == "invalid"
    assert comparison["data"]["status"] == "mismatch"
    [finding] = [node for node in graph["nodes"]
                 if node["type"] == "finding" and node["data"]["code"] == "BARCODE_LINE_MISMATCH"]
    assert {"from": finding["id"], "to": comparison["id"], "type": "derived_from"} in graph["edges"]
    page = client.get(prefix + "/forensic-review")
    assert page.status_code == 200 and comparison["data"]["evidence_details"]["reference"] in page.text
    assert '/extracted/test/annotated.png' in page.text
    assert "TEST_PIX" in page.text
    monetary = nodes["financial_comparison"]
    assert {"from": nodes["financial_decision"]["id"], "to": monetary["id"], "type": "based_on"} in graph["edges"]
    assert sum(e["from"] == monetary["id"] and e["type"] == "compares" for e in graph["edges"]) == 2
    [origin] = [edge for edge in graph["edges"] if edge["type"] == "read_from"]
    assert origin["from"].endswith(":financial_observation:1")

    url = prefix + "/forensic-review"
    original = build_review_snapshot(graph, comparison["id"])
    data = {"target_id": comparison["id"], "target_sha256": snapshot_digest(original),
            "reviewer": "Revisor de teste", "review_token": reviewer_token,
            "decision": "inconclusive", "reason": "Glifo ambíguo."}
    assert client.post(url, data={**data, "target_id": nodes["document"]["id"]}).status_code == 404
    assert client.post(url, data={**data, "review_token": ""}).status_code == 403
    assert client.post(url, data={**data, "review_token": "other-token"}).status_code == 403
    assert client.post(url, data={**data, "reviewer": "Outro revisor"}).status_code == 403
    assert client.post(url, data={**data, "reason": "   "}).status_code == 422
    assert client.post(url, data={**data, "decision": "fraud"}).status_code == 422
    assert client.post(url, data={**data, "target_sha256": "0" * 64}).status_code == 409
    assert client.post(url, data=data, follow_redirects=False).status_code == 303
    assert client.post(url, data={**data, "decision": "rejected"}, follow_redirects=False).status_code == 303
    reviews = ForensicReviewRepository(path).list(aid)
    assert [review["decision"] for review in reviews] == ["inconclusive", "rejected"]
    assert all(review["target_snapshot"] == original for review in reviews)
    assert all(review["target_sha256"] == data["target_sha256"] for review in reviews)
    assert client.get(prefix + "/evidence-graph").json() == graph
    response = client.get(prefix + "/forensic-report.pdf")
    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    with pymupdf.open(stream=response.content) as pdf:
        report_text = "".join(page.get_text() for page in pdf)
    assert "Normativa: invalid" in report_text
    assert "Confronto: mismatch" in report_text
    assert "Glifo ambíguo." in report_text
    assert "Observações registradas: 1, 2" in report_text
    assert "Reconciliação: CONSISTENT" in report_text
    assert "Origem revisada:" in report_text
    history = client.get(url + "/history").json()
    assert all(record["snapshot_verified"] and record["matches_current_evidence"] for record in history["reviews"])
    monetary_snapshot = build_review_snapshot(graph, monetary["id"])
    monetary_data = {**data, "target_id": monetary["id"], "target_sha256": snapshot_digest(monetary_snapshot)}
    analysis["financial_reconciliation"]["values"][0]["provenance"] = "changed"
    assert client.post(url, data=monetary_data).status_code == 409
    monkeypatch.setattr(web, "analysis_repository", SimpleNamespace(get_by_id=lambda _: None))
    monkeypatch.setattr(web, "forensic_reviews", ForensicReviewRepository(path))
    history = client.get(url + "/history").json()
    assert history["analysis_available"] is False
    assert all(record["snapshot_verified"] and record["matches_current_evidence"] is None
               for record in history["reviews"])


def test_review_shows_two_crops_from_verified_original(tmp_path, monkeypatch):
    analysis = _analysis()
    aid = analysis["id"]
    original = tmp_path / "source.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=400, height=400)
        page.draw_rect(pymupdf.Rect(47.5, 110, 242.5, 117.5), color=None, fill=(1, 0, 0))
        page.draw_rect(pymupdf.Rect(56, 125, 266, 150), color=None, fill=(0, 0, 1))
        pdf.save(original)
    contents = original.read_bytes()
    digest = sha256(contents).hexdigest()
    analysis.update(saved_path=str(original), sha256=digest)
    [comparison] = analysis["barcode_line_comparisons"]
    comparison.evidence_details["pdf_sha256"] = digest
    monkeypatch.setattr(web, "analysis_repository", SimpleNamespace(get_by_id={aid: analysis}.get))
    monkeypatch.setattr(web, "forensic_reviews", ForensicReviewRepository(tmp_path / "empty.sqlite3"))
    client = TestClient(web.app)
    url = f"/analyses/{aid}/forensic-review"
    page = client.get(url)
    assert page.status_code == 200
    assert f"{url}/crops/1/line" in page.text and f"{url}/crops/1/itf" in page.text
    response = client.get(f"{url}/crops/1/overview")
    assert response.status_code == 200 and f"{url}/crops/1/overview" in page.text
    overview = pymupdf.Pixmap(response.content)
    assert overview.pixel(200, 165) == (0, 63, 255)
    assert overview.pixel(200, 188) == (255, 102, 0)
    assert original.read_bytes() == contents
    for kind, expected in [("line", (255, 0, 0)), ("itf", (0, 0, 255))]:
        response = client.get(f"{url}/crops/1/{kind}")
        assert response.status_code == 200 and response.headers["content-type"] == "image/png"
        crop = pymupdf.Pixmap(response.content)
        assert crop.pixel(crop.width // 2, crop.height // 2) == expected
    assert client.get(url + "/crops/99/line").status_code == 404
    comparison.evidence_details["line_bounds_ocr"] = (-10, 0, 20, 20)
    assert client.get(url + "/crops/1/line").status_code == 409
    assert client.get(url + "/crops/1/overview").status_code == 409
    original.write_bytes(contents + b"changed")
    assert client.get(url + "/crops/1/itf").status_code == 409


def test_archive_restores_batch_graph_review_crops_and_report_after_memory_is_lost(
    tmp_path, monkeypatch, reviewer_token,
):
    monkeypatch.setattr(web.settings, "DATABASE_DIR", tmp_path)
    monkeypatch.setattr(AnalysisMemoryRepository, "_analyses", {})
    monkeypatch.setattr(BatchMemoryRepository, "_batches", {})
    analyses = AnalysisMemoryRepository()
    batches = BatchMemoryRepository()
    monkeypatch.setattr(web, "analysis_repository", analyses)
    monkeypatch.setattr(web, "batch_repository", batches)
    review_path = tmp_path / "reviews.sqlite3"
    monkeypatch.setattr(web, "forensic_reviews", ForensicReviewRepository(review_path))
    ids = []
    for i in range(2):
        analysis = _analysis()
        source = tmp_path / f"synthetic-{i}.pdf"
        with pymupdf.open() as pdf:
            page = pdf.new_page(width=400, height=400)
            page.insert_text((20, 70), f"Synthetic source {i}")
            pdf.save(source)
        digest = sha256(source.read_bytes()).hexdigest()
        analysis.update(saved_path=str(source), sha256=digest)
        [comparison] = analysis["barcode_line_comparisons"]
        comparison.evidence_details["pdf_sha256"] = digest
        analyses.save(analysis["id"], analysis)
        ids.append(analysis["id"])
    batch_id = uuid4()
    missing_id = uuid4()
    batches.save(SimpleNamespace(id=batch_id, status=BatchStatus.COMPLETED,
                                 documents=[SimpleNamespace(analysis_id=aid) for aid in [*ids, missing_id]]))
    client = TestClient(web.app)
    endpoint = f"/analyses/{ids[0]}"
    batch_url = f"/batches/{batch_id}/evidence-graph"
    graph = client.get(endpoint + "/evidence-graph").json()
    before = client.get(batch_url).json()
    target = next(node for node in graph["nodes"] if node["type"] == "line_barcode_comparison")
    [finding] = [node for node in graph["nodes"]
                 if node["type"] == "finding" and node["data"].get("evidence_details")]
    reference = finding["data"]["evidence_details"]["reference"]
    url = endpoint + "/forensic-review"
    focus = client.get(url, params={"finding": reference})
    assert focus.status_code == 200 and finding["data"]["title"] in focus.text
    assert focus.text.count('name="target_id"') == 1
    assert client.get(url, params={"finding": "bad-reference"}).status_code == 404
    env = Environment(loader=FileSystemLoader(web.settings.TEMPLATES_DIR), autoescape=select_autoescape())
    rendered = env.get_template("pages/investigation_detail.html").render(
        slug="evidence", investigation={}, detail={}, url_for=lambda *args, **kwargs: "",
        analysis={"id": ids[0], "evidences": [finding["data"]]},
    )
    assert f'{url}?finding=' in rendered and "Examinar achado e destaques" in rendered
    data = {"target_id": target["id"], "target_sha256": snapshot_digest(build_review_snapshot(graph, target["id"])),
            "reviewer": "Teste local", "review_token": reviewer_token,
            "decision": "inconclusive", "reason": "Revisão preservada.",
            "finding_reference": reference, "finding_sha256": snapshot_digest(finding)}
    assert client.post(url, data={**data, "finding_reference": "bad-reference"}).status_code == 404
    assert client.post(url, data={**data, "finding_sha256": "0" * 64}).status_code == 409
    assert client.post(url, data=data, follow_redirects=True).status_code == 200
    assert before["missing_analysis_ids"] == [str(missing_id)]
    assert sum(node["type"] == "shared_itf" for node in before["nodes"]) == 1

    analyses.get_by_id(ids[0])["evidences"].clear()
    batches.get_by_id(batch_id).documents.clear()
    assert client.get(endpoint + "/evidence-graph").json() == graph
    assert client.get(batch_url).json() == before
    assert client.get(url, params={"finding": reference}).status_code == 200
    [live_record] = client.get(endpoint + "/forensic-review/history").json()["reviews"]
    assert live_record["matches_current_evidence"]

    monkeypatch.setattr(AnalysisMemoryRepository, "_analyses", {})
    monkeypatch.setattr(BatchMemoryRepository, "_batches", {})
    monkeypatch.setattr(web, "analysis_repository", AnalysisMemoryRepository())
    monkeypatch.setattr(web, "batch_repository", BatchMemoryRepository())
    monkeypatch.setattr(web, "forensic_reviews", ForensicReviewRepository(review_path))
    assert client.get(endpoint + "/evidence-graph").json() == graph
    assert client.get(batch_url).json() == before
    assert client.get(url, params={"finding": reference}).status_code == 200
    for region in ("line", "itf", "overview"):
        assert client.get(endpoint + f"/forensic-review/crops/1/{region}").status_code == 200
    [record] = client.get(endpoint + "/forensic-review/history").json()["reviews"]
    assert record["snapshot_verified"] and record["matches_current_evidence"]
    assert record["record_verified"] and record["finding_snapshot_verified"] and record["finding_snapshot"] == finding
    response = client.get(endpoint + "/forensic-report.pdf")
    with pymupdf.open(stream=response.content) as pdf:
        report = "".join(page.get_text() for page in pdf)
    assert "Revisão preservada." in report and snapshot_digest(graph) in report
    assert "Achado revisado:" in report and snapshot_digest(finding) in report
    source = tmp_path / "synthetic-0.pdf"
    original = source.read_bytes()
    source.write_bytes(original + b"changed")
    with pymupdf.open(stream=client.get(endpoint + "/forensic-report.pdf").content) as pdf:
        assert not pdf[-1].get_images()
        assert "fonte não verificável" in pdf[-1].get_text()
    source.write_bytes(original)
    subprocess.run([
        sys.executable, "-c", """
from pathlib import Path
import sys
from fastapi.testclient import TestClient
import app.main as web
from app.infrastructure.repositories.forensic_review_repository import ForensicReviewRepository
web.settings.DATABASE_DIR = Path(sys.argv[1])
web.forensic_reviews = ForensicReviewRepository(web.settings.DATABASE_DIR / 'reviews.sqlite3')
client = TestClient(web.app)
assert client.get(sys.argv[2] + '/forensic-report.pdf').status_code == 200
[review] = client.get(sys.argv[2] + '/forensic-review/history').json()['reviews']
assert review['snapshot_verified'] and review['matches_current_evidence']
assert review['finding_snapshot_verified'] and review['record_verified']
assert review['authorization'] == 'reviewer_token'
assert client.get(sys.argv[3]).status_code == 200
""", str(tmp_path), endpoint, batch_url,
    ], check=True, timeout=20)
    with sqlite3.connect(review_path) as db:
        [serialized] = db.execute("SELECT payload FROM reviews").fetchone()
        changed = json.loads(serialized)
        changed["reason"] = "Justificativa adulterada."
        for statement in (
            "UPDATE reviews SET payload = '{}'",
            "DELETE FROM reviews",
            "INSERT OR REPLACE INTO reviews SELECT * FROM reviews",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                db.execute(statement)
        db.execute("DROP TRIGGER reviews_no_update")
        db.execute("UPDATE reviews SET payload = ?", (json.dumps(changed),))
    [record] = client.get(endpoint + "/forensic-review/history").json()["reviews"]
    assert record["snapshot_verified"] and record["record_verified"] is False
    response = client.get(endpoint + "/forensic-report.pdf")
    with pymupdf.open(stream=response.content) as pdf:
        report = "".join(page.get_text() for page in pdf)
    assert "integridade divergente" in report and "Justificativa adulterada." not in report
    archive = ForensicArchiveRepository()
    original_snapshot = archive.load("analysis", ids[0])
    with sqlite3.connect(archive.path) as db:
        db.execute("UPDATE forensic_archive SET payload = ? WHERE id = ?", ("{}", str(ids[0])))
    with pytest.raises(ForensicArchiveError):
        archive.save("analysis", ids[0], original_snapshot)
    analyses._analyses[ids[0]] = {**_analysis(), "id": ids[0]}
    assert client.get(endpoint + "/evidence-graph").status_code == 409


def test_batch_graph_correlates_exact_itf_across_documents_only(monkeypatch):
    first, second, qr_doc = (_analysis() for _ in range(3))
    qr_doc["barcodes"] = [replace(qr_doc["barcodes"][0], format="QRCode")]
    analyses = {item["id"]: item for item in (first, second, qr_doc)}
    monkeypatch.setattr(web, "analysis_repository", SimpleNamespace(get_by_id=analyses.get))
    monkeypatch.setattr(web, "batch_repository", SimpleNamespace(
        get_by_id=lambda _: SimpleNamespace(documents=[SimpleNamespace(analysis_id=aid) for aid in analyses]),
    ))
    client = TestClient(web.app)
    path = f"/batches/{uuid4()}/evidence-graph"
    repeated = client.get(path).json()
    assert not any(node["type"] == "shared_itf" for node in repeated["nodes"])
    [pdf_identity] = [node for node in repeated["nodes"] if node["type"] == "pdf_content"]
    assert pdf_identity["id"] == "pdf_sha256:" + "7" * 64
    assert sum(edge["type"] == "represents_pdf" and edge["to"] == pdf_identity["id"]
               for edge in repeated["edges"]) == 3
    second["sha256"] = "8" * 64
    graph = client.get(path).json()
    [shared] = [node for node in graph["nodes"] if node["type"] == "shared_itf"]
    relations = [edge for edge in graph["edges"] if edge["type"] == "same_decoded_content"]
    assert {edge["from"] for edge in relations} == {
        f"analysis:{first['id']}:barcode:1", f"analysis:{second['id']}:barcode:1",
    }
    assert all(edge["to"] == shared["id"] for edge in relations)
    assert graph == client.get(path).json()


def test_synthetic_benchmark_labels_positive_and_negative_cases():
    report = run_benchmark(variants=2)
    assert report["cases"] == 16
    assert report["true_positives"] == 2
    assert report["false_positives"] == 0
    assert report["incorrect_statuses"] == []


def test_external_quality_labels_count_abstention_and_missing_predictions():
    labels = {"correct": "observed_mismatch", "abstained": "observed_mismatch",
              "false_alarm": "inconclusive", "missing": "observed_mismatch",
              "excluded": "not_applicable"}
    predictions = {"correct": "observed_mismatch", "abstained": "inconclusive",
                   "false_alarm": "observed_mismatch", "excluded": "not_applicable",
                   "unlabeled": "match"}
    result = evaluate(labels, predictions)
    assert result["precision"] == 0.5 and result["recall"] == 1 / 3
    assert result["decision_coverage"] == 0.4
    assert result["missing_predictions"] == 1
    assert result["unlabeled_predictions"] == ["unlabeled"]
