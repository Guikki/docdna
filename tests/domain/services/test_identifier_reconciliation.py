from pathlib import Path
from itertools import permutations
import json
from types import SimpleNamespace

import pytest
from jinja2 import Environment, FileSystemLoader, select_autoescape
from openpyxl import Workbook

from app.domain.services.batch_excel_export_service import BatchExcelExportService
from app.domain.services.document_identifier_service import DocumentIdentifierService


def box(text, *, x=110, y=40, page=1, confidence=94, width=80):
    return SimpleNamespace(text=text, page_number=page, confidence=confidence,
                           left=x, top=y, width=width, height=12)


def inline(service, label, value, *, source="OCR_BOX", **geometry):
    value_box = box(value, **geometry)
    label_box = box(label, x=value_box.left-80, y=value_box.top, page=value_box.page_number,
                    confidence=value_box.confidence)
    [item] = service.extract(ocr_text_boxes=[label_box, value_box])
    item["source"] = source
    return item


def compare_with(service, observations, other):
    return service.compare([
        {"id": "a", "document_identifiers": observations},
        {"id": "b", "document_identifiers": [other]},
    ])


@pytest.mark.parametrize("same_name", [False, True])
def test_comparative_provenance_is_stable_after_reprocessing(same_name):
    service = DocumentIdentifierService()
    fields = [("Conta:", "0012345678"), ("Cliente:", "0101010101"),
              ("Fatura:", "1010101010"), ("Débito automático:", "1234567890")]

    def document(name, digest, analysis_id, entries, page):
        return {
            "original_filename": name,
            "sha256": digest,
            "id": analysis_id,
            "document_identifiers": [
                inline(service, label, value, source="NATIVE_SPAN", page=page)
                for label, value in entries
            ],
        }

    names = ("A.pdf", "A.pdf" if same_name else "B.pdf")
    original = service.compare([
        document(names[0], "a" * 64, "01", fields, 1),
        document(names[1], "b" * 64, "02", fields, 2),
    ])
    replay = service.compare([
        document(names[1], "b" * 64, "03", reversed(fields), 2),
        document(names[0], "a" * 64, "04", fields, 1),
    ])

    def signature(findings):
        return [(f["kind"], f["code"], [(p["filename"], p["source"], p["page_number"])
                                       for p in f["participants"]]) for f in findings]

    assert len(original) == 4
    assert signature(original) == signature(replay)
    assert all([p["page_number"] for p in finding["participants"]] == [1, 2] for finding in replay)


def test_reordering_does_not_make_ambiguous_identifier_eligible():
    service = DocumentIdentifierService()
    a = inline(service, "Conta:", "0012345678")
    b = inline(service, "Conta:", "0012345679", source="OCR_REGION")
    assert compare_with(service, [a, b], a) == []
    assert compare_with(service, [b, a], a) == []


def test_serialized_comparisons_are_stable_with_tied_provenance_and_three_documents():
    service = DocumentIdentifierService()
    account = "0012345678"
    original = [
        {"id": "1", "original_filename": "A.pdf", "document_identifiers": [
            inline(service, "Conta:", account, source="NATIVE_SPAN", page=2),
            inline(service, "Conta:", account, source="NATIVE_SPAN", page=1),
        ]},
        {"id": "2", "original_filename": "B.pdf", "document_identifiers": [
            inline(service, "Conta:", account, page=3),
            inline(service, "Fatura:", account),
        ]},
        {"id": "3", "original_filename": "C.pdf", "document_identifiers": [
            inline(service, "Conta:", account, source="OCR_REGION"),
        ]},
    ]
    [finding] = service.compare(original)
    assert finding["kind"] == "account"
    assert finding["value"] == account
    assert finding["document_count"] == 3
    assert [(p["analysis_id"], p["source"], p["confidence"]) for p in finding["participants"]] == [
        ("1", "NATIVE_SPAN", 94), ("2", "OCR_BOX", 94), ("3", "OCR_REGION", 94),
    ]
    expected = json.dumps([finding], ensure_ascii=False, sort_keys=True)
    for order in permutations(original):
        reordered = [
            dict(doc, document_identifiers=list(reversed(doc["document_identifiers"])))
            for doc in order
        ]
        assert json.dumps(service.compare(reordered), ensure_ascii=False, sort_keys=True) == expected
    assert finding["participants"][0]["page_number"] == 1


@pytest.mark.parametrize("label", ["Conta:", "Cliente:", "Fatura:", "Débito automático:"])
def test_conflicting_complete_readings_block_both_values(label):
    service = DocumentIdentifierService()
    original = inline(service, label, "0012345678")
    crop = inline(service, label, "0012345679", source="OCR_REGION", confidence=99)
    readings = service.reconcile([original, crop])
    assert service.reconcile(readings) == readings
    assert {(row["source"], row["value"], row["reading_status"]) for row in readings} == {
        ("OCR_BOX", "0012345678", "AMBIGUOUS"), ("OCR_REGION", "0012345679", "AMBIGUOUS"),
    }
    alternative = readings[0]["alternative_readings"][0]
    assert alternative["confidence"] == 99
    assert alternative["page_number"] == 1
    assert alternative["value_region"] == {"left": 110, "top": 40, "width": 80, "height": 12}
    assert compare_with(service, readings, original) == []
    assert compare_with(service, readings, crop) == []


def test_agreement_preserves_native_aggregate_and_both_ocr_sources():
    service = DocumentIdentifierService()
    boxes = [box("Conta:", x=30), box("0012345678")]
    [original] = service.extract(ocr_text_boxes=boxes,
                                ocr=SimpleNamespace(content="Conta: 0012345678"))
    crop = inline(service, "Conta:", "0012345678", source="OCR_REGION")
    native_span = SimpleNamespace(text="Conta: 0012345678", page_number=1,
                                  bounding_box=SimpleNamespace(left=15, top=20, right=95, bottom=26))
    [native] = service.extract(normalized_document=SimpleNamespace(
        pages=[SimpleNamespace(text_spans=[native_span])],
    ))
    readings = service.reconcile([original, crop, native])
    assert {row["source"] for row in readings} == {"OCR_BOX", "OCR_REGION", "NATIVE_SPAN"}
    assert {row["reading_status"] for row in readings} == {"CONFIRMED"}
    assert {row["source"] for row in readings[0]["supporting_readings"]} == {
        "OCR_AGGREGATED", "OCR_REGION", "NATIVE_SPAN",
    }
    assert readings[2]["coordinate_system"] == "pdf_points"
    assert compare_with(service, readings, original)[0]["relation"] == "EXACT"


def test_unrelated_low_confidence_box_does_not_invalidate_label_and_value():
    service = DocumentIdentifierService()
    [reading] = service.reconcile(service.extract(ocr_text_boxes=[
        box("Conta:", x=30), box("0012345678"), box("Rodapé", x=200, confidence=24),
    ]))
    assert reading["confidence"] == 94
    assert reading["reading_status"] == "CONFIRMED"


@pytest.mark.parametrize("partial, suffix", [
    ("00123456?8", ""), ("00123456O8", ""), ("0012345678?", ""),
    ("001234 56?8", ""), ("0012345678?", ","),
])
def test_partial_is_kept_without_promoting_its_numeric_prefix(partial, suffix):
    service = DocumentIdentifierService()
    original = inline(service, "Fatura:", partial + suffix)
    crop = inline(service, "Fatura:", "0012345678", source="OCR_REGION")
    readings = service.reconcile([original, crop])
    assert original["value"] == partial
    assert {row["reading_status"] for row in readings} == {"INCONCLUSIVE"}
    assert not any(row.get("reading_conflict") for row in readings)
    assert compare_with(service, readings, crop) == []


def test_recovers_unlabelled_full_ocr_value_split_in_original_boxes():
    service = DocumentIdentifierService()
    crop = inline(service, "Conta:", "0012345679", source="OCR_REGION")
    enriched = service.annotate_region_conflicts([crop], [
        box("0012", width=30, confidence=57), box("345678", x=145, width=45, confidence=84),
        box("99999999", x=250), box("88888888", page=2),
    ])
    [reading] = service.reconcile(enriched)
    [alternative] = reading["alternative_readings"]
    assert reading["reading_status"] == "AMBIGUOUS"
    assert (alternative["value"], alternative["raw_excerpt"], alternative["confidence"]) == (
        "0012345678", "0012 345678", 57,
    )


@pytest.mark.parametrize("integral, expected", [
    ('"38175096241-7', "AMBIGUOUS"), ('"38175096247-7', "CONFIRMED"),
])
def test_integral_with_leading_quote_is_preserved(integral, expected):
    service = DocumentIdentifierService()
    crop = inline(service, "Débito automático:", "38175096247-7", source="OCR_REGION")
    [reading] = service.reconcile(service.annotate_region_conflicts([crop], [
        box(integral, confidence=31),
    ]))
    assert reading["reading_status"] == expected
    key = "alternative_readings" if expected == "AMBIGUOUS" else "supporting_readings"
    assert reading[key][0]["raw_excerpt"] == integral
    assert reading["selected_value"] == (crop["value"] if expected == "CONFIRMED" else None)
    assert bool(compare_with(service, [reading], crop)) == (expected == "CONFIRMED")


def test_nested_conflict_propagates_to_agreeing_peer_in_same_region():
    service = DocumentIdentifierService()
    crop = inline(service, "Débito automático:", "381750962477", source="OCR_REGION")
    original = inline(service, "Débito automático:", "381750962477")
    service.annotate_region_conflicts([crop], [box("381750962417", confidence=31)])
    readings = service.reconcile([crop, original])
    assert {r["reading_status"] for r in readings} == {"AMBIGUOUS"}
    assert [r["alternative_readings"][0]["value"] for r in readings] == ["381750962417"] * 2
    assert all(r["selected_value"] is None for r in readings)


@pytest.mark.parametrize("geometry", [{"x": 380}, {"y": 120}, {"page": 2}])
def test_distinct_regions_are_preserved_without_same_field_conflict(geometry):
    service = DocumentIdentifierService()
    original = inline(service, "Conta:", "0012345678")
    elsewhere = inline(service, "Conta:", "0012345679", source="OCR_REGION", **geometry)
    readings = service.reconcile([original, elsewhere])
    assert len(readings) == 2
    assert all(row["reading_status"] == "CONFIRMED" and not row["alternative_readings"] for row in readings)
    assert all(row["comparison_reason"] for row in readings)
    assert compare_with(service, readings, original) == []
    repeated = service.reconcile([original, {**elsewhere, "value": original["value"]}])
    assert len(repeated) == 2 and not any(row["supporting_readings"] for row in repeated)


def test_cross_source_conflict_blocks_same_value_duplicate_but_keeps_other_kind():
    service = DocumentIdentifierService()
    original = inline(service, "Conta:", "0012345678")
    crop = inline(service, "Conta:", "0012345678", source="OCR_REGION")
    native = {**original, "source": "NATIVE_SPAN", "value": "0012345679",
              "coordinate_system": "pdf_points",
              "value_region": {key: value / 2 for key, value in original["value_region"].items()}}
    duplicate = inline(service, "Conta:", "0012345678", y=200)
    invoice = inline(service, "Fatura:", "9876543210", y=240)
    readings = service.reconcile([original, crop, native, duplicate, invoice])
    assert compare_with(service, readings, duplicate) == []
    assert compare_with(service, readings, invoice)[0]["kind"] == "invoice"


def test_excel_and_financial_dashboard_render_alternative_evidence():
    service = DocumentIdentifierService()
    original = inline(service, "Conta:", "0012345678", confidence=56, page=2)
    crop = inline(service, "Conta:", "0012345679", source="OCR_REGION", page=2)
    rows = service.evidence_rows([original, crop])
    workbook = Workbook()
    exporter = BatchExcelExportService()
    exporter._current_identifier_observations = rows
    exporter._build_evidences_sheet(workbook.active, SimpleNamespace(documents=[]))
    alternative_row = next(row for row in workbook.active.iter_rows(values_only=True)
                           if row[10] == "0012345678" and "Alternativa" in row[4])
    assert "Ambígua" in alternative_row[4]
    assert "OCR_BOX" in alternative_row[4] and "x=110.0" in alternative_row[4]
    assert alternative_row[7] == 56 and alternative_row[12] == 2

    templates = Path(__file__).resolve().parents[3] / "app/frontend/templates"
    env = Environment(loader=FileSystemLoader(templates), autoescape=select_autoescape())
    html = env.get_template("pages/investigation_detail.html").render(
        slug="financial", investigation={}, detail={}, url_for=lambda *args, **kwargs: "",
        analysis={"identifier_evidence": rows, "barcodes": [], "printed_numeric_lines": [],
                  "numeric_line_validations": [], "barcode_line_comparisons": [],
                  "numeric_line_locations": []},
    )
    assert "Alternativa de 0012345679" in " ".join(html.split())
    assert "Ambígua" in html and "OCR_BOX" in html and "2 x=110.0" in html
    assert "Seleção no documento" in html and "<td>Ambíguo</td>" in html
    assert "Seleção no documento: Ambíguo" in alternative_row[4]
