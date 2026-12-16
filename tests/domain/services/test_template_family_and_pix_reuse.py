"""Etapa 4: Pix dinâmico reaproveitado (achado único) e famílias de modelo."""
from app.domain.comparators.pix_dynamic_reuse_comparator import PixDynamicReuseComparator
from app.domain.models.cross_validation_finding import CrossValidationSeverity
from app.domain.services.template_family_service import TemplateFamilyService

ITF = "84680000006096900481000112943786092506903643"


def analysis(aid, *, holder, itf=ITF, txid="abc", dynamic=True, crc_ok=True):
    return {
        "id": aid, "original_filename": f"{aid}.pdf",
        "invoice_fields": {"holder": {"value": holder, "status": "CONFIRMED"}},
        "payment_instruments": {
            "itf": {"content": itf} if itf else {},
            "pix": {"dynamic": dynamic, "crc_ok": crc_ok, "txid": txid, "psp": "pix.psp.com.br",
                    "amount": "1.00", "occurrences": [{"page_number": 1}]},
        },
    }


def test_pix_dinamico_em_titulares_distintos_vira_um_achado_alto():
    [finding] = PixDynamicReuseComparator().compare(
        [analysis("a", holder="ANA"), analysis("b", holder="BIA"), analysis("c", holder="CAU")])
    assert finding.code == "PIX_DYNAMIC_REUSED" and len(finding.document_ids) == 3
    assert finding.severity is CrossValidationSeverity.HIGH
    assert finding.metadata["txid"] == "abc" and "R$ 1,00" in finding.description
    assert "3 titulares distintos" in finding.description


def test_mesmo_titular_ou_titular_desconhecido_fica_medio():
    [finding] = PixDynamicReuseComparator().compare([analysis("a", holder="ANA"), analysis("b", holder="ANA")])
    assert finding.severity is CrossValidationSeverity.MEDIUM


def test_pix_estatico_ou_crc_invalido_nao_conta():
    comparator = PixDynamicReuseComparator()
    assert comparator.compare([analysis("a", holder="A", dynamic=False), analysis("b", holder="B", dynamic=False)]) == []
    assert comparator.compare([analysis("a", holder="A", crc_ok=False), analysis("b", holder="B", crc_ok=False)]) == []


def test_familia_e_o_componente_conexo_dos_artefatos_fortes():
    lote = [analysis("a", holder="A"), analysis("b", holder="B", txid="x"),
            analysis("c", holder="C", itf=None, txid="y"), analysis("d", holder="D", itf=None, txid="z")]
    exact = {"relation": "EXACT", "label": "Número da conta", "value": "1",
             "participants": [{"analysis_id": "c"}, {"analysis_id": "d"}]}
    near = {"relation": "HAMMING", "value": "2", "other_value": "3",
            "participants": [{"analysis_id": "a"}, {"analysis_id": "c"}]}
    families = TemplateFamilyService().build(lote, [exact, near])
    groups = sorted(sorted(f.document_ids) for f in families)
    # a-b pelo ITF; c-d pela conta; a-c só por relação aproximada (não liga).
    assert groups == [["a", "b"], ["c", "d"]]
    ab = next(f for f in families if set(f.document_ids) == {"a", "b"})
    assert ab.metadata["artifact_kinds"] == ["ITF"]
    assert ab.metadata["links"][0]["value"] == ITF


def test_relacoes_aproximadas_dentro_da_familia_sao_listadas():
    lote = [analysis("a", holder="A"), analysis("b", holder="B")]
    near = {"relation": "SHARED_PREFIX", "value": "3817509", "other_value": None,
            "participants": [{"analysis_id": "a"}, {"analysis_id": "b"}]}
    [family] = TemplateFamilyService().build(lote, [near])
    assert family.metadata["artifact_kinds"] == ["ITF", "PIX"]
    assert len(family.metadata["near_relations"]) == 1
    assert "1 relação de quase igualdade" in family.description
