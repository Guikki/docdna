"""Etapa 2: decomposição dos instrumentos e achado de valor impresso divergente."""
from decimal import Decimal
from types import SimpleNamespace

from app.domain.services.financial_reconciliation_service import FinancialComparison, FinancialValue
from app.domain.services.payment_instrument_service import PaymentInstrumentService, brl

ITF = "84680000006096900481000112943786092506903643"
PIX = (
    "00020101021226850014br.gov.bcb.pix2563pix.santander.com.br/qr/v2/"
    "81c0cb88-ffc3-486c-a76a-a003bfaf18c052040000530398654041.005802BR5917"
    "TELEFONICA BRASIL6009SAO PAULO62070503***63043899"
)


def _barcode(fmt, content, index=1, page=1):
    return SimpleNamespace(
        format=fmt, content=content, page_number=page, barcode_index=index,
        location=SimpleNamespace(bounding_box=SimpleNamespace(x=10, y=20, width=300, height=40)),
    )


def _value(source, amount, index, confidence=None):
    return FinancialValue(
        source=source, amount=Decimal(amount), page_number=1, barcode_index=index,
        raw_content="x", provenance="TEST", left=1, top=2, width=3, height=4, confidence=confidence,
    )


def _result(printed="109.90", itf="609.69", pix="1.00"):
    values = [_value("ITF", itf, 1), _value("PIX", pix, 2), _value("PRINTED", printed, None, 96.0)]
    amounts = tuple(Decimal(v) for v in (itf, pix, printed))
    return SimpleNamespace(values=values, comparisons=[FinancialComparison(
        page_number=1, sources=("ITF", "PIX", "PRINTED"), amounts=amounts,
        relation="EQUAL_VALUES" if len(set(amounts)) == 1 else "DIFFERENT_VALUES",
        observation_indices=(1, 2, 3),
    )])


def test_decompoe_itf_e_pix_com_origem():
    result = PaymentInstrumentService().decompose([
        _barcode("ITF", ITF, 1), _barcode("ITF", ITF, 2, page=2), _barcode("QRCode", PIX, 3),
    ])
    itf, pix = result["itf"], result["pix"]
    assert itf["segment"] == "4" and itf["segment_name"] == "Telecomunicações"
    assert itf["amount"] == "609.69" and itf["company"] == "0048" and itf["general_dv_ok"]
    assert itf["value_kind"] == "valor efetivo em reais"
    assert [o["page_number"] for o in itf["occurrences"]] == [1, 2]
    assert itf["occurrences"][0]["bounds_pdf"] == (10, 20, 300, 40)
    assert pix["txid"] == "81c0cb88-ffc3-486c-a76a-a003bfaf18c0" and pix["crc_ok"]
    assert pix["occurrences"][0]["barcode_index"] == 3


def test_dois_itfs_distintos_nao_escolhem_um():
    other = "8" + ITF[1:-1] + "0"
    result = PaymentInstrumentService().decompose([_barcode("ITF", ITF), _barcode("ITF", other, 2)])
    # O segundo tem DV geral errado mas ainda é arrecadação decomponível: ambíguo.
    assert result["itf"] == {} and result["itf_distinct_contents"] == 2


def test_nao_arrecadacao_e_nao_pix_sao_ignorados():
    result = PaymentInstrumentService().decompose([
        _barcode("ITF", "23793381286000782713695000063305975520000370000"[:44]),
        _barcode("QRCode", "https://exemplo"),
    ])
    assert result["itf"] == {} and result["pix"] == {}


def test_triade_gera_achado_alto_rastreavel():
    [evidence] = PaymentInstrumentService().amount_divergence_evidences(_result(), sha256="a" * 64)
    assert evidence.code == "PRINTED_AMOUNT_DIVERGES_FROM_ENCODED"
    assert evidence.severity.value == "high" and evidence.confidence == 0.96
    details = evidence.evidence_details
    assert details["page"] == 1 and details["pdf_sha256"] == "a" * 64
    assert details["printed"]["bounds_ocr"] == (1, 2, 3, 4)
    assert [e["source"] for e in details["encoded"]] == ["ITF", "PIX"]
    assert "R$ 109,90" in evidence.description and "R$ 609,69" in evidence.description
    assert "DV geral confere" in evidence.description and "CRC16 confere" in evidence.description
    assert "reference" not in details  # não é observação linha × ITF


def test_impresso_igual_a_um_codificado_e_diferente_de_outro_gera_achado_medio():
    # Decisão do usuário (Etapa 5): bate com o ITF, diverge do Pix → Médio.
    [evidence] = PaymentInstrumentService().amount_divergence_evidences(_result(printed="609.69"), sha256="abc")
    assert evidence.code == "PRINTED_AMOUNT_DIVERGES_FROM_ONE_ENCODED"
    assert evidence.severity.value == "medium"
    details = evidence.evidence_details
    assert [m["source"] for m in details["matching"]] == ["ITF"]
    assert [e["source"] for e in details["encoded"]] == ["PIX"]
    assert details["printed"]["amount"] == "609.69"
    assert "coincide com o valor codificado no código de barras" in evidence.description
    assert "R$ 1,00" in evidence.description


def test_valores_iguais_nao_geram_achado():
    result = _result(printed="609.69", pix="609.69")
    assert PaymentInstrumentService().amount_divergence_evidences(result) == []


def test_sem_total_impresso_comparavel_nao_gera_achado():
    result = _result()
    result.comparisons = [FinancialComparison(
        page_number=1, sources=("ITF", "PIX"), amounts=(Decimal("609.69"), Decimal("1.00")),
        relation="DIFFERENT_VALUES", observation_indices=(1, 2),
    )]
    assert PaymentInstrumentService().amount_divergence_evidences(result) == []


def test_formato_brl():
    assert brl("1234567.5") == "R$ 1.234.567,50"
    assert brl(Decimal("1.00")) == "R$ 1,00"


# ----------------------------------------------------------- Etapa 3: leituras
def test_itf_registra_leitura_principal_e_releituras_concordantes():
    calls = []

    def region_reader(page, bounds):
        calls.append((page, bounds))
        return [{"scale": 2.0, "page_number": page, "format": "ITF", "content": ITF},
                {"scale": 4.0, "page_number": page, "format": "ITF", "content": ITF}]

    itf = PaymentInstrumentService().decompose([_barcode("ITF", ITF)], region_reader=region_reader)["itf"]
    assert calls == [(1, (10, 20, 300, 40))]
    assert [read["scale"] for read in itf["reads"]] == [3.0, 2.0, 4.0]
    assert all(read["content"] == ITF and read["page_number"] == 1 for read in itf["reads"])
    assert itf["reads_agree"] is True


def test_releitura_divergente_fica_registrada_e_nao_concorda():
    other = ITF[:-1] + ("0" if ITF[-1] != "0" else "1")
    itf = PaymentInstrumentService().decompose(
        [_barcode("ITF", ITF)],
        region_reader=lambda page, bounds: [{"scale": 2.0, "page_number": page, "format": "ITF", "content": other}],
    )["itf"]
    assert {read["content"] for read in itf["reads"]} == {ITF, other}
    assert itf["reads_agree"] is False


def test_releitura_ignora_outros_formatos_e_sem_leitor_nao_concorda():
    service = PaymentInstrumentService()
    itf = service.decompose(
        [_barcode("ITF", ITF)],
        region_reader=lambda page, bounds: [{"scale": 2.0, "page_number": page, "format": "QRCode", "content": PIX}],
    )["itf"]
    assert len(itf["reads"]) == 1 and itf["reads_agree"] is False
    alone = service.decompose([_barcode("ITF", ITF)])["itf"]
    assert len(alone["reads"]) == 1 and alone["reads_agree"] is False
