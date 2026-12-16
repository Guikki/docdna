"""Etapa 6: textos de conclusão por modelos fixos; ressalva única."""
from types import SimpleNamespace

from app.domain.models.cross_validation_finding import CrossValidationFinding, CrossValidationSeverity
from app.domain.services.conclusion_writer import CAVEAT, ConclusionWriter


def analysis(aid, holder, *, court="TJPR"):
    return {
        "id": aid, "original_filename": f"{aid}.pdf",
        "invoice_fields": {"holder": {"value": holder, "status": "CONFIRMED"},
                           "holder_city": {"value": "CASTRO"}, "holder_uf": {"value": "PR"}},
        "provenance": {"court": court},
        "payment_instruments": {"itf": {"content": "846", "amount": "609.69"}},
        "evidences": [
            SimpleNamespace(code="PRINTED_AMOUNT_DIVERGES_FROM_ENCODED",
                            evidence_details={"printed": {"amount": "109.90"}}),
            SimpleNamespace(code="BARCODE_LINE_MISMATCH", evidence_details={}),
        ],
    }


def cross(code, ids, **metadata):
    return CrossValidationFinding(code=code, title=code, description=code, severity=CrossValidationSeverity.HIGH,
                                  confidence=1.0, comparator="t", document_ids=list(ids), metadata=metadata)


CONVERGENCE = {"relevance": "ALTA", "indicators": [
    {"severity": "Alta", "label": "QR Code Pix reaproveitado"},
    {"severity": "Alta", "label": "Valor impresso diverge do valor codificado"},
    {"severity": "Alta", "label": "Linha digitável inválida e incompatível com as barras"},
    {"severity": "Média", "label": "Inscrição Estadual igual entre UFs"},
]}


def test_texto_do_documento_sem_ressalva_e_com_rotulos_do_laudo():
    text = ConclusionWriter().document(analysis("a", "ANA LIMA"), CONVERGENCE)
    assert text.startswith("Comprovante de ANA LIMA (CASTRO/PR), juntado no TJPR. Relevância ALTA:")
    assert "3 indícios independentes de gravidade alta (QR Code Pix reaproveitado, valor impresso" in text
    assert "1 indício de gravidade média (Inscrição Estadual igual entre UFs)" in text
    assert "perícia" not in text


def test_conclusao_do_lote_com_comuns_par_e_hipotese():
    docs = [analysis("a", "ANA"), analysis("b", "BIA")]
    findings = [cross("DUPLICATE_ITF", "ab", itf="846"), cross("PIX_DYNAMIC_REUSED", "ab", txid="t1")]
    comparisons = [{"relation": "EXACT", "label": "Número da conta",
                    "participants": [{"analysis_id": "a"}, {"analysis_id": "b"}]}]
    result = ConclusionWriter().batch(docs, {"a": CONVERGENCE, "b": CONVERGENCE}, findings, comparisons)
    assert "2 com relevância ALTA" in result["text"]
    assert "o mesmo código de barras (ITF 846, valor R$ 609,69)" in result["text"]
    assert "o mesmo total impresso (R$ 109,90)" in result["text"]
    assert "ANA × BIA têm o mesmo número da conta" in result["text"]
    assert result["hypothesis"].startswith("Hipótese técnica: documentos montados sobre um mesmo modelo")
    assert result["caveat"] == CAVEAT and "perícia" not in result["text"]


def test_sem_titulares_distintos_nao_ha_hipotese():
    docs = [analysis("a", "ANA"), analysis("b", "ANA")]
    findings = [cross("DUPLICATE_ITF", "ab", itf="846"), cross("PIX_DYNAMIC_REUSED", "ab", txid="t1")]
    result = ConclusionWriter().batch(docs, {"a": CONVERGENCE, "b": CONVERGENCE}, findings, [])
    assert result["hypothesis"] is None


def test_textos_sao_deterministicos():
    docs = [analysis("a", "ANA"), analysis("b", "BIA")]
    findings = [cross("DUPLICATE_ITF", "ab", itf="846")]
    first = ConclusionWriter().batch(docs, {"a": CONVERGENCE, "b": CONVERGENCE}, findings, [])
    second = ConclusionWriter().batch(docs, {"a": CONVERGENCE, "b": CONVERGENCE}, findings, [])
    assert first == second
