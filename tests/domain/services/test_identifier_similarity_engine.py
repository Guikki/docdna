"""Etapa 4: quase igualdade entre identificadores, entre tipos e no mesmo documento."""
from app.domain.services.identifier_similarity_engine import (
    IdentifierSimilarityEngine, adjacent_transposition, common_prefix, hamming,
)


def ident(kind, value, *, source="OCR_BOX", confidence=92.0, left=100):
    return {"kind": kind, "value": value, "source": source, "confidence": confidence, "page_number": 1,
            "raw_excerpt": value, "value_region": {"left": left, "top": 40, "width": 120, "height": 12}}


def analysis(aid, *items):
    return {"id": aid, "original_filename": f"{aid}.pdf", "document_identifiers": list(items)}


LOTE = [
    analysis("ines", ident("account", "00006184673258"), ident("invoice", "00006184273586", left=400),
             ident("automatic_debit", "381750926478", left=700)),
    analysis("iara", ident("account", "00006184273589"), ident("invoice", "00006184273598", left=400),
             ident("automatic_debit", "381750942678", left=700)),
    analysis("diva", ident("account", "00006638154729"), ident("automatic_debit", "608374925614", left=700)),
]


def relations(results, relation):
    return {frozenset((r["value"], r["other_value"])): r for r in results if r["relation"] == relation}


def test_funcoes_basicas():
    assert hamming("123", "124") == 1 and hamming("12", "123") is None
    assert adjacent_transposition("1289", "1298") == 3
    assert adjacent_transposition("1289", "9281") is None
    assert common_prefix(["3817509264", "3817509426"]) == "3817509"


def test_transposicao_no_mesmo_documento_entre_tipos():
    found = relations(IdentifierSimilarityEngine().compare(LOTE), "TRANSPOSITION")
    record = found[frozenset(("00006184273589", "00006184273598"))]
    assert record["same_document"] is True and record["cross_kind"] is True
    assert record["kinds"] == ["account", "invoice"]
    assert {p["analysis_id"] for p in record["participants"]} == {"iara"}


def test_um_digito_entre_documentos_e_tipos():
    found = relations(IdentifierSimilarityEngine().compare(LOTE), "HAMMING")
    record = found[frozenset(("00006184273586", "00006184273589"))]
    assert record["detail"]["distance"] == 1 and record["detail"]["differing_positions"] == [14]
    assert {p["analysis_id"] for p in record["participants"]} == {"ines", "iara"}
    assert "Número da conta × Número da fatura" in record["description"]


def test_rearranjo_local_dos_mesmos_algarismos():
    found = relations(IdentifierSimilarityEngine().compare(LOTE), "SAME_MULTISET")
    record = found[frozenset(("381750926478", "381750942678"))]
    assert record["detail"]["differing_positions"] == [8, 9, 10]
    # A transposição já classificada não é repetida como rearranjo.
    assert frozenset(("00006184273589", "00006184273598")) not in found


def test_prefixo_longo_comum_registra_o_maior_prefixo():
    [record] = [r for r in IdentifierSimilarityEngine().compare(LOTE)
                if r["relation"] == "SHARED_PREFIX" and r["kind"] == "automatic_debit"]
    assert record["value"] == "3817509" and record["detail"]["prefix_length"] == 7
    assert record["document_count"] == 2


def test_numeros_sem_relacao_e_zeros_de_preenchimento_nao_aproximam():
    results = IdentifierSimilarityEngine().compare(LOTE)
    pairs = {frozenset((r["value"], r["other_value"])) for r in results}
    assert frozenset(("00006638154729", "00006184673258")) not in pairs
    # Diferenças demais para o número de algarismos significativos.
    engine = IdentifierSimilarityEngine()
    assert engine._relation("00000000001234", "00000000004321") is None


def test_leitura_nao_confirmada_fica_de_fora():
    lote = [analysis("a", ident("account", "00006184273589", confidence=60.0)),
            analysis("b", ident("account", "00006184273586"))]
    assert IdentifierSimilarityEngine().compare(lote) == []


# ---- Reforço dentro da família (critério frouxo só entre documentos já ligados)
from types import SimpleNamespace  # noqa: E402

from app.domain.services.convergence_engine import ConvergenceEngine  # noqa: E402

CREUZA = analysis("creuza", ident("account", "00006184275983"))
FAMILY_LOTE = [*LOTE, CREUZA]


def family(*ids):
    return SimpleNamespace(code="TEMPLATE_FAMILY", document_ids=list(ids))


def test_reforco_so_dentro_da_familia():
    engine = IdentifierSimilarityEngine()
    strict = engine.compare(FAMILY_LOTE)
    # Pelo critério estrito, 3 diferenças em 10 algarismos não formam relação.
    assert not any("00006184275983" in (r["value"], r["other_value"]) for r in strict)
    found = relations(engine.family_reinforcement(FAMILY_LOTE, [family("ines", "iara", "creuza")], strict),
                      "FAMILY_NEAR_MATCH")
    assert set(found) == {frozenset(("00006184273586", "00006184275983")),
                          frozenset(("00006184273589", "00006184275983"))}
    record = found[frozenset(("00006184273586", "00006184275983"))]
    assert record["reinforcement"] is True and record["severity"] == "Informativo"
    assert record["detail"]["prefix_length"] == 6 and record["detail"]["distance"] == 3


def test_sem_familia_ou_fora_dela_nao_ha_reforco():
    engine = IdentifierSimilarityEngine()
    assert engine.family_reinforcement(FAMILY_LOTE, []) == []
    assert engine.family_reinforcement(FAMILY_LOTE, [family("ines", "iara")]) == []


def test_reforco_nao_repete_relacao_estrita_nem_aceita_prefixo_curto():
    engine = IdentifierSimilarityEngine()
    docs = [analysis("a", ident("account", "00006184273586")), analysis("b", ident("account", "00006184273589")),
            analysis("c", ident("account", "00006183975983"))]
    strict = engine.compare(docs)
    found = engine.family_reinforcement(docs, [family("a", "b", "c")], strict)
    # a × b já é HAMMING estrito; c tem só 5 algarismos iniciais em comum.
    assert found == []


def test_reforco_nao_entra_na_relevancia():
    engine = IdentifierSimilarityEngine()
    reinforcement = engine.family_reinforcement(FAMILY_LOTE, [family("ines", "iara", "creuza")])
    creuza = {**CREUZA, "evidences": [], "payment_instruments": {"itf": {"content": "8"}}}
    result = ConvergenceEngine().evaluate(creuza, identifier_comparisons=reinforcement)
    assert result["findings"] == [] and result["relevance"] == "SEM INDÍCIOS"
