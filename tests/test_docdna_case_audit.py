from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
import pymupdf
import pytest

import app.main as web
from app.domain.detectors.barcode_numeric_line_detector import BarcodeNumericLineDetector
from app.domain.services.docdna_case_audit import build_analysis_dossier, build_case_audit
from app.domain.services.forensic_evidence_graph import build_evidence_graph
from app.infrastructure.repositories.forensic_archive_repository import ForensicArchiveRepository
from app.infrastructure.repositories.forensic_review_repository import snapshot_digest
from scripts.benchmark_forensic import _fixture


def _package(tmp_path, *, variant="linked_caption", name="source.pdf", identifiers=()):
    source = tmp_path / name
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=400, height=400)
        page.insert_text((20, 40), name)
        pdf.save(source)
    context = _fixture(variant, 11)
    context.sha256 = sha256(source.read_bytes()).hexdigest()
    detector = BarcodeNumericLineDetector()
    comparisons = detector.compare(context)
    aid = str(uuid4())
    graph = build_evidence_graph({
        "id": aid, "sha256": context.sha256, "original_filename": name,
        "printed_numeric_lines": context.printed_numeric_lines,
        "numeric_line_validations": context.numeric_line_validations,
        "barcode_line_comparisons": comparisons, "barcodes": context.barcodes,
        "evidences": detector.analyze(context, comparisons=comparisons),
        "document_identifiers": list(identifiers),
        "financial_reconciliation": {
            "values": [{"source": source, "amount": amount, "page_number": 1, "provenance": source}
                       for source, amount in (("PRINTED", "13.90"), ("ITF", "20.00"), ("PIX", "1.00"))],
            "comparisons": [{"linkage": "SAME_PAGE_UNCONFIRMED", "message": "Vínculo não confirmado.",
                             "observation_indices": [1, 2, 3]}],
            "decision_comparison_indices": [1],
        },
    })
    return aid, {"graph": graph, "source": str(source)}


def test_archived_dossier_links_same_finding_in_three_formats(tmp_path, monkeypatch):
    monkeypatch.setattr(web.settings, "DATABASE_DIR", tmp_path)
    aid, package = _package(tmp_path)
    package["graph"]["nodes"][0]["data"]["filename"] = "<script>.pdf"
    archive = ForensicArchiveRepository()
    archive.save("analysis", aid, package)
    batch = uuid4()
    missing = str(uuid4())
    archive.save("batch", batch, [aid, aid, missing])
    client = TestClient(web.app)
    base = f"/analyses/{aid}/case-audit/DOCDNA_CASE_AUDIT."
    document = client.get(base + "json").json()["documents"][0]
    [finding] = [item for item in document["findings"] if item["reference"]]
    assert finding["association"] == "recorded"
    assert finding["finding_sha256"] == snapshot_digest(finding["finding"])
    assert [edge["type"] for edge in document["financial_relations"]].count("compares") == 3
    assert any(edge["type"] == "based_on" for edge in document["financial_relations"])
    target = finding["target"]["data"]
    details = target["evidence_details"]
    assert details["page"] == 1
    assert details["line_bounds_ocr"] and details["itf_bounds_pdf"]
    for extension in ("html", "md"):
        response = client.get(base + extension)
        assert response.status_code == 200
        assert finding["reference"] in response.text
        assert target["printed_numeric_line"] in response.text and target["detected_barcode"] in response.text
        assert "SAME_PAGE_UNCONFIRMED" in response.text
        assert "Regra aplicada" in response.text
        assert "/crops/1/line" in response.text and "/crops/1/itf" in response.text
        assert "&lt;script&gt;.pdf" in response.text
    for url in finding["crop_urls"].values():
        assert client.get(url).content.startswith(b"\x89PNG")
    original = client.get(document["original"]["url"])
    assert sha256(original.content).hexdigest() == details["pdf_sha256"]
    dashboard = client.get(f"/analyses/{aid}/investigations/evidence")
    assert "case-audit/DOCDNA_CASE_AUDIT.html" in dashboard.text
    for extension in ("html", "md", "json"):
        response = client.get(f"/batches/{batch}/case-audit/DOCDNA_CASE_AUDIT.{extension}")
        assert response.status_code == 200 and missing in response.text
    assert len(response.json()["documents"]) == 1
    archived_dashboard = client.get(f"/batches/{batch}")
    assert archived_dashboard.status_code == 200 and "Dossiê forense DocDNA" in archived_dashboard.text
    assert client.get(base + "csv").status_code == 404
    Path(package["source"]).write_bytes(original.content + b"changed")
    assert client.get(document["original"]["url"]).status_code == 409
    changed = client.get(base + "json").json()["documents"][0]
    assert changed["original"] == {"status": "mismatch", "url": None}
    assert all(not item["crop_urls"] for item in changed["findings"])


@pytest.mark.parametrize("change", [
    "wrong_page", "wrong_content", "wrong_reference", "wrong_bounds", "missing_source",
    "wrong_line_page", "wrong_line_bounds", "wrong_target_reference",
])
def test_dossier_withholds_unverified_association_or_crops(tmp_path, change):
    aid, package = _package(tmp_path)
    nodes = package["graph"]["nodes"]
    if change in {"wrong_page", "wrong_content"}:
        barcode = next(node["data"] for node in nodes if node["type"] == "barcode")
        barcode.update({"page": 2} if change == "wrong_page" else {"content": "wrong"})
    elif change in {"wrong_reference", "wrong_bounds"}:
        for node in nodes:
            details = node["data"].get("evidence_details")
            if details:
                if change == "wrong_reference":
                    details["reference"] += ":wrong"
                else:
                    details["itf_bounds_pdf"] = [20, 20, 50, 50]
    elif change.startswith("wrong_line_"):
        comparison = next(node["data"] for node in nodes if node["type"] == "line_barcode_comparison")
        line = next(node["data"] for node in nodes if node["type"] == "printed_line"
                    and node["data"]["line_index"] == comparison["line_index"])
        if change == "wrong_line_page":
            line["contextual_metadata"]["page_number"] = 2
        else:
            line["contextual_metadata"]["bounds_ocr_pixels"] = [20, 20, 50, 50]
    elif change == "wrong_target_reference":
        comparison = next(node["data"] for node in nodes if node["type"] == "line_barcode_comparison")
        comparison["evidence_details"]["reference"] += ":wrong"
    else:
        package["source"] = None
    result = build_analysis_dossier(aid, package)
    [finding] = [item for item in result["findings"] if item["reference"]]
    assert not finding["crop_urls"]
    if change == "missing_source":
        assert finding["association"] == "recorded" and result["original"]["status"] == "unavailable"
    else:
        assert finding["association"] == "inconsistent" and "target" not in finding


def test_batch_keeps_uncertainty_and_requires_distinct_sources_for_relationships(tmp_path):
    account = {"kind": "account", "value": "123456789", "source": "NATIVE_SPAN", "page_number": 1}
    ambiguous = {**account, "reading_status": "AMBIGUOUS", "selected_value": None}
    a = _package(tmp_path, name="a.pdf", identifiers=[account])
    b = _package(tmp_path, name="b.pdf", identifiers=[account])
    c = _package(tmp_path, variant="weak_ocr", name="c.pdf", identifiers=[ambiguous])
    duplicate = deepcopy(a)
    result = build_case_audit("batch", "test", [a, b, c])
    [match] = result["relations"]["shared_identifiers"]
    assert {item["analysis_id"] for item in match["participants"]} == {a[0], b[0]}
    assert len(result["relations"]["shared_itf"]) == 1
    [comparison] = result["documents"][2]["line_comparisons"]
    assert comparison["data"]["status"] == "inconclusive"
    assert result["documents"][2]["findings"] == []
    assert result["documents"][2]["identifiers"][0]["data"]["reading_status"] == "AMBIGUOUS"
    repeated = build_case_audit("batch", "test", [a, duplicate])
    assert repeated["relations"] == {"shared_itf": [], "shared_identifiers": []}
