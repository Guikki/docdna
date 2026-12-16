"""Etapa 7: abas 01–06 no padrão do laudo."""
import re
from types import SimpleNamespace
from unittest.mock import Mock

from openpyxl import Workbook

from app.domain.models.cross_validation_finding import CrossValidationFinding, CrossValidationSeverity
from app.domain.services.conclusion_writer import CAVEAT
from app.domain.services.laudo_sheets_builder import SHEETS, LaudoSheetsBuilder, _without_caveat


def identifier(kind, value):
    return {"kind": kind, "value": value, "selected_value": value, "selection_status": "CONFIRMED",
            "source": "OCR_BOX", "page_number": 1, "value_region": {"left": 10, "top": 20, "width": 30, "height": 5}}


def analysis(aid, holder, account="00006184673258"):
    return {
        "id": aid, "original_filename": f"{aid}.pdf", "sha256": "ab" * 32, "relevance": "ALTA",
        "conclusion": f"Comprovante de {holder}.",
        "invoice_fields": {"holder": {"value": holder, "status": "CONFIRMED", "page_number": 1,
                                      "bounds_ocr": (1, 2, 3, 4), "source": "OCR_BOX", "confidence": 90}},
        "provenance": {"cnj_number": "0005510-67.2026.8.16.0064", "court": "TJPR", "court_source": "número CNJ",
                       "cnj_check_digit_ok": True, "has_filing_stamp": False,
                       "filing_stamp_note": "Arquivo sem carimbo de juntada."},
        "payment_instruments": {"itf": {"content": "846", "amount": "609.69", "general_dv_ok": True},
                                "pix": {"txid": "t1", "dynamic": True, "crc_ok": True, "amount": "1.00"}},
        "document_identifiers": [identifier("account", account)],
        "convergence": {"indicators": [{"severity": "Alta", "label": "QR Code Pix reaproveitado"}],
                        "findings": [{"label": "QR Code Pix reaproveitado", "severity": "Alta",
                                      "description": "Mesmo Pix. Indício técnico; não substitui perícia oficial."}]},
        "evidences": [],
    }


def build(analyses, findings=(), comparisons=(), conclusion=None):
    workbook = Workbook()
    LaudoSheetsBuilder().build(workbook, analyses=analyses, cross_findings=list(findings),
                               identifier_comparisons=list(comparisons),
                               batch_conclusion=conclusion or {"sentences": ["Conclusão."], "common_elements": []})
    return workbook


def text(worksheet):
    return "\n".join(" | ".join(str(c) for c in row if c is not None) for row in worksheet.iter_rows(values_only=True))


EXACT = {"relation": "EXACT", "label": "Número da conta", "code": "DOCUMENT_IDENTIFIER_EXACT_MATCH",
         "participants": [{"analysis_id": "a", "filename": "a.pdf"}, {"analysis_id": "b", "filename": "b.pdf"}]}


def test_abas_do_laudo_na_frente_e_na_ordem():
    workbook = build([analysis("a", "ANA")])
    assert workbook.sheetnames[:6] == list(SHEETS)
    assert workbook.active.title == "01 - Conclusão"


def test_ressalva_aparece_uma_vez_em_01_e_em_06():
    workbook = build([analysis("a", "ANA"), analysis("b", "BIA")], comparisons=[EXACT])
    counts = {name: text(workbook[name]).count("perícia oficial") for name in SHEETS}
    assert counts == {**{name: 0 for name in SHEETS}, SHEETS[0]: 1, SHEETS[5]: 1}
    assert CAVEAT in text(workbook[SHEETS[0]])


def test_sem_codigos_internos_na_face_da_planilha():
    finding = CrossValidationFinding(code="PIX_DYNAMIC_REUSED", title="x", description="Pix repetido.",
                                     severity=CrossValidationSeverity.HIGH, confidence=1.0, comparator="t",
                                     document_ids=["a", "b"], metadata={"txid": "t1", "psp": "psp"})
    workbook = build([analysis("a", "ANA"), analysis("b", "BIA")], findings=[finding], comparisons=[EXACT])
    internal = re.compile(r"\b[A-Z]{3,}(?:_[A-Z0-9]+)+\b")
    for name in SHEETS:
        assert not internal.search(text(workbook[name])), name
    assert "QR Code Pix reaproveitado" in text(workbook[SHEETS[4]])


def test_quadro_lado_a_lado_marca_identicos():
    workbook = build([analysis("a", "ANA"), analysis("b", "BIA")], comparisons=[EXACT])
    content = text(workbook[SHEETS[4]])
    assert "Número da conta | 00006184673258 | 00006184673258 | Idêntico" in content
    assert "Titular | ANA | BIA | Diferente" in content


def test_identificadores_com_origem_rastreavel():
    content = text(build([analysis("a", "ANA")])[SHEETS[3]])
    assert "Número da conta | 00006184673258 | confirmado | pág. 1, (10, 20, 30, 5), OCR da página" in content


def test_recomendacao_agrupa_titulares_com_mesmos_identificadores():
    content = text(build([analysis("a", "ANA"), analysis("b", "BIA")])[SHEETS[5]])
    assert "ANA e BIA (mesmos identificadores: número da conta 00006184673258)" in content
    assert "sem carimbo" in content


def test_entradas_invalidas_nao_quebram_a_exportacao():
    workbook = Workbook()
    LaudoSheetsBuilder().build(workbook, analyses=[analysis("a", "ANA")], cross_findings=Mock(),
                               identifier_comparisons=Mock(), batch_conclusion=Mock())
    assert workbook.sheetnames[:6] == list(SHEETS)


def test_remove_so_a_frase_da_ressalva():
    assert _without_caveat("Achado. Indício técnico; não substitui perícia oficial. Resto.") == "Achado. Resto."
