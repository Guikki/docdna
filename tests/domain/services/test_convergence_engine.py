"""Etapa 6: relevância por convergência de indícios independentes (D2 v1)."""
from types import SimpleNamespace

from app.domain.models.cross_validation_finding import CrossValidationFinding, CrossValidationSeverity
from app.domain.services import finding_catalog as C
from app.domain.services.convergence_engine import ConvergenceEngine


def evidence(code, reference="r1"):
    return SimpleNamespace(code=code, description=code, detector="t",
                           evidence_details={"reference": reference, "page": 1})


def cross(code, ids, **metadata):
    return CrossValidationFinding(code=code, title=code, description=code, severity=CrossValidationSeverity.INFO,
                                  confidence=1.0, comparator="t", document_ids=list(ids), metadata=metadata)


def doc(aid="a", *evidences, **extra):
    return {"id": aid, "evidences": list(evidences), "payment_instruments": {"itf": {"content": "8"}}, **extra}


HOLDERS = {"a": "ANA", "b": "BIA"}


def test_tres_altas_independentes_dao_alta():
    analysis = doc("a", evidence("BARCODE_LINE_MISMATCH"), evidence("PRINTED_AMOUNT_DIVERGES_FROM_ENCODED"))
    result = ConvergenceEngine().evaluate(analysis, cross_findings=[cross("DUPLICATE_ITF", "ab")], holders=HOLDERS)
    assert result["relevance"] == "ALTA" and result["independent_counts"]["alta"] == 3
    assert result["rule"] == C.BANDS_RULE


def test_mesma_fonte_de_dado_conta_uma_vez_reforcada():
    analysis = doc("a", evidence("BARCODE_LINE_MISMATCH", "r1"), evidence("PAYMENT_LINE_INVALID_STRUCTURE", "r2"),
                   fabrication_signals=[{"code": "PANDIGITAL_BLOCKS", "description": "x"}])
    result = ConvergenceEngine().evaluate(analysis)
    [indicator] = result["indicators"]
    assert indicator["data_source"] == "PRINTED_LINE" and indicator["severity"] == "Alta"
    assert indicator["reinforced"] is True and indicator["supporting_findings"] == 3
    assert result["relevance"] == "MÉDIA"


def test_quatro_identificadores_identicos_sao_um_indicio():
    comparisons = [{"code": "DOCUMENT_IDENTIFIER_EXACT_MATCH", "relation": "EXACT", "value": str(i),
                    "participants": [{"analysis_id": "a"}, {"analysis_id": "b"}]} for i in range(4)]
    result = ConvergenceEngine().evaluate(doc("a"), identifier_comparisons=comparisons, holders=HOLDERS)
    assert result["independent_counts"]["alta"] == 1


def test_titulares_nao_distintos_rebaixam_para_media():
    result = ConvergenceEngine().evaluate(doc("a"), cross_findings=[cross("PIX_DYNAMIC_REUSED", "ab")],
                                          holders={"a": "ANA", "b": "ANA"})
    assert result["indicators"][0]["severity"] == "Média"


def test_quase_igualdade_e_alta_no_mesmo_documento_e_media_entre_titulares():
    def relation(values_a, values_b):
        participants = [{"analysis_id": "a", "value": v} for v in values_a]
        participants += [{"analysis_id": "b", "value": v} for v in values_b]
        return {"code": "DOCUMENT_IDENTIFIER_TRANSPOSITION", "relation": "TRANSPOSITION",
                "value": "1289", "other_value": "1298", "participants": participants}
    engine = ConvergenceEngine()
    same = engine.evaluate(doc("a"), identifier_comparisons=[relation(["1289", "1298"], [])], holders=HOLDERS)
    other = engine.evaluate(doc("a"), identifier_comparisons=[relation(["1289"], ["1298"])], holders=HOLDERS)
    assert same["findings"][0]["severity"] == "Alta"
    assert other["findings"][0]["severity"] == "Média"


def test_faixas_media_baixa_sem_indicios_e_limitada():
    engine = ConvergenceEngine()
    three_medium = doc("a", context_findings=[
        {"code": "STORE_UF_DIFFERS_FROM_HOLDER"}, {"code": "MOBILE_PHONE_8_DIGITS"},
        {"code": "DATE_ORDER_INCONSISTENT"}])
    assert engine.evaluate(three_medium)["relevance"] == "MÉDIA"
    assert engine.evaluate(doc("a", context_findings=[{"code": "PHONE_AREA_CODE_OTHER_UF"}]))["relevance"] == "BAIXA"
    assert engine.evaluate(doc("a"))["relevance"] == "SEM INDÍCIOS"
    limited = {"id": "a", "evidences": [], "payment_instruments": {}, "printed_numeric_lines": []}
    assert engine.evaluate(limited)["relevance"] == "ANÁLISE LIMITADA"


def test_codigos_fora_do_catalogo_e_achados_de_outros_documentos_nao_contam():
    analysis = doc("a", evidence("BARCODE_PRESENCE"))
    result = ConvergenceEngine().evaluate(analysis, cross_findings=[cross("DUPLICATE_ITF", "bc")], holders=HOLDERS)
    assert result["findings"] == [] and result["relevance"] == "SEM INDÍCIOS"


def test_catalogo_cobre_rotulos_do_laudo_sem_codigo_interno():
    for entry in C.CATALOG.values():
        assert entry.label and "_" not in entry.label
        assert entry.severity in C.RANK and entry.data_source in C.SOURCE_LABELS
