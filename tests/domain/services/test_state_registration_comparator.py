"""Etapa 5: mesma I.E. em lojas de UFs diferentes."""
from app.domain.comparators.state_registration_comparator import StateRegistrationAcrossUfsComparator


def analysis(aid, uf, *, status="CONFIRMED", value="77452443"):
    return {"id": aid, "original_filename": f"{aid}.pdf", "invoice_fields": {
        "state_registration": {"value": value, "status": status, "page_number": 1, "bounds_ocr": (1, 2, 3, 4)},
        "store_uf": {"value": uf, "status": "CONFIRMED"}}}


def test_mesma_ie_em_ufs_diferentes():
    [finding] = StateRegistrationAcrossUfsComparator().compare(
        [analysis("a", "PR"), analysis("b", "PR"), analysis("c", "SP"), analysis("d", "RJ", status="INCONCLUSIVE")])
    assert finding.metadata["value"] == "77452443" and finding.metadata["ufs"] == ["PR", "SP"]
    assert finding.metadata["ufs_including_low_confidence"] == ["PR", "RJ", "SP"]
    assert sorted(finding.document_ids) == ["a", "b", "c"]
    assert "baixa confiança" in finding.description


def test_mesma_uf_ou_so_leituras_fracas_nao_disparam():
    comparator = StateRegistrationAcrossUfsComparator()
    assert comparator.compare([analysis("a", "PR"), analysis("b", "PR")]) == []
    assert comparator.compare([analysis("a", "PR"), analysis("b", "SP", status="INCONCLUSIVE")]) == []
