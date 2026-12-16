"""Etapa 5: coerência entre campos confirmados da fatura."""
from app.domain.services.context_coherence_service import ContextCoherenceService


def field(value, status="CONFIRMED"):
    return {"value": value, "status": status, "page_number": 1, "bounds_ocr": (1, 2, 3, 4),
            "source": "OCR_BOX", "confidence": 92.0}


def fields(**overrides):
    base = {"holder_city": field("CANDEIAS"), "holder_uf": field("BA"), "store_city": field("Candeias"),
            "store_uf": field("BA"), "phone": field("71-99108-1099"), "reference_month": field("06/2026"),
            "issue_date": field("13/07/2026"), "due_date": field("26/07/2026")}
    base.update(overrides)
    return base


def codes(**overrides):
    return [f["code"] for f in ContextCoherenceService().check(fields(**overrides))]


def test_fatura_coerente_nao_gera_achado():
    assert codes() == []


def test_loja_em_outra_uf_cita_cidade_homonima_e_campos():
    [finding] = ContextCoherenceService().check(fields(store_uf=field("MG")))
    assert finding["code"] == "STORE_UF_DIFFERS_FROM_HOLDER" and finding["nature"] == "contextual"
    assert "cidade homônima" in finding["description"]
    assert finding["fields"]["store_uf"]["bounds_ocr"] == (1, 2, 3, 4)


def test_celular_com_8_digitos_e_deterministico():
    [finding] = ContextCoherenceService().check(fields(phone=field("71-9991-7879")))
    assert finding["code"] == "MOBILE_PHONE_8_DIGITS" and finding["nature"] == "determinística"


def test_ddd_inexistente_e_ddd_de_outra_uf():
    assert codes(phone=field("20-99108-1099")) == ["PHONE_AREA_CODE_INVALID"]
    assert codes(phone=field("11-99108-1099")) == ["PHONE_AREA_CODE_OTHER_UF"]


def test_datas_fora_de_ordem():
    assert codes(issue_date=field("27/07/2026")) == ["DATE_ORDER_INCONSISTENT"]
    assert codes(reference_month=field("08/2026")) == ["DATE_ORDER_INCONSISTENT"]


def test_campo_nao_confirmado_nao_sustenta_achado():
    assert codes(store_uf=field("MG", status="INCONCLUSIVE"), phone=field("71-9991-7879", status="AMBIGUOUS")) == []
