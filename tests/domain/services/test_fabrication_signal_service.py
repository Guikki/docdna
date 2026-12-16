"""Etapa 4: sinais de fabricação por documento, com origem da leitura."""
from types import SimpleNamespace

from app.domain.services.fabrication_signal_service import FabricationSignalService

LINE = "835271604927490638172754217954806473963407251884"


def test_linha_confrontada_com_itf_e_identificadores():
    comparison = SimpleNamespace(line_index=2, line_type="collection", printed_numeric_line=LINE,
                                 detected_barcode="8468", status=SimpleNamespace(value="mismatch"))
    location = SimpleNamespace(line_index=2, page_number=1, left=180, top=1523, width=504, height=11)
    debit = {"kind": "automatic_debit", "value": "381750926478", "source": "NATIVE_SPAN",
             "confidence": None, "page_number": 1, "raw_excerpt": "38175092647-8",
             "coordinate_system": "pdf_points",
             "value_region": {"left": 82.5, "top": 731.5, "width": 57.6, "height": 11.3}}
    signals = FabricationSignalService().build(
        barcode_line_comparisons=[comparison], numeric_line_locations=[location], document_identifiers=[debit])
    by_code = {s["code"]: s for s in signals}
    line = by_code["PANDIGITAL_BLOCKS"]
    assert line["page_number"] == 1 and line["bounds_ocr"] == (180, 1523, 504, 11)
    assert line["detail"]["comparison_status"] == "mismatch"
    unique = by_code["UNIQUE_DIGITS_CODE"]
    assert unique["target"] == "automatic_debit" and unique["coordinate_system"] == "pdf_points"


def test_linha_sem_itf_associado_nao_e_avaliada():
    comparison = SimpleNamespace(line_index=1, line_type="collection", printed_numeric_line=LINE,
                                 detected_barcode=None, status="inconclusive")
    assert FabricationSignalService().build(barcode_line_comparisons=[comparison]) == []


def test_debito_ambiguo_com_inicio_comum_mantem_o_sinal():
    def debit(value, left, confidence):
        return {"kind": "automatic_debit", "value": value, "source": "OCR_BOX", "confidence": confidence,
                "page_number": 1, "raw_excerpt": value,
                "value_region": {"left": left, "top": 1484, "width": 120, "height": 16}}
    signals = FabricationSignalService().build(document_identifiers=[
        debit("381750962477", 150, 85.0), debit("381750962417", 600, 82.0)])
    [signal] = signals
    assert signal["detail"]["selection_status"] == "AMBIGUOUS"
    assert set(signal["detail"]["readings"]) == {"381750962477", "381750962417"}
