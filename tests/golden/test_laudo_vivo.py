"""Golden test: docDNA × Laudo Técnico "Faturas Vivo" (benchmark/).

Cada asserção ainda não atendida está marcada com a etapa da Fase 2 que a
resolve (xfail estrito). Quando a etapa entrar, o marcador DEVE ser removido:
um xfail que passa vira falha (XPASS strict), o que impede esquecer a régua.

Asserções são sobre os dados dos documentos, nunca sobre o número do processo.
"""
from __future__ import annotations

import re
from decimal import Decimal

import pytest

from tests.golden import expected as E
from tests.golden import facts as F

DOCS = E.DOCUMENTS
DOC_IDS = [d.key for d in DOCS]


def etapa(number: int, reason: str = ""):
    return pytest.mark.xfail(strict=True, reason=f"Fase 2, Etapa {number}. {reason}".strip())


# Casos negativos (ausência de falso positivo) não levam marcador: devem passar sempre.
def by_doc(marks_by_key: dict[str, object] | None = None, docs=DOCS):
    marks_by_key = marks_by_key or {}
    return [
        pytest.param(d, id=d.key, marks=marks_by_key.get(d.key, ()))
        for d in docs
    ]


def digits(text: str | None) -> str:
    return re.sub(r"\D", "", text or "")


# =========================================================================
# A. Código de barras (ITF)
# =========================================================================
@pytest.mark.parametrize("doc", by_doc())
def test_a_itf_decodificado(golden, doc):
    assert F.itf_contents(golden.analyses[doc.key]) == {E.ITF}


@pytest.mark.parametrize("doc", by_doc())
def test_a_itf_valor_codificado(golden, doc):
    assert F.financial_amounts(golden.analyses[doc.key], "ITF") == {E.ITF_AMOUNT}


@pytest.mark.parametrize("doc", by_doc())
def test_a_itf_decomposto(golden, doc):
    itf = F.itf_decomposition(golden.analyses[doc.key])
    assert itf.get("product") == "8"
    assert itf.get("segment") == E.ITF_SEGMENT
    assert "telecom" in F.fold(itf.get("segment_name")).lower()
    assert itf.get("value_id") == E.ITF_VALUE_ID
    assert itf.get("general_dv") == E.ITF_GENERAL_DV
    assert itf.get("general_dv_ok") is True
    assert Decimal(str(itf.get("amount"))) == E.ITF_AMOUNT
    assert itf.get("company") == E.ITF_COMPANY
    assert itf.get("derived_line") == E.DERIVED_LINE


@pytest.mark.parametrize("doc", by_doc())
def test_a_itf_leituras_concordam(golden, doc):
    itf = F.itf_decomposition(golden.analyses[doc.key])
    assert len(itf.get("reads", [])) >= 2
    assert itf.get("reads_agree") is True


# =========================================================================
# B. Linha digitável impressa
# =========================================================================
@pytest.mark.parametrize("doc", by_doc())
def test_b_linha_classificada_como_candidata(golden, doc):
    assert F.payment_line_kind(golden.analyses[doc.key], doc.printed_line) == "payment_line_candidate"


@pytest.mark.parametrize("doc", by_doc())
def test_b_linha_invalida(golden, doc):
    validation = F.payment_line_validation(golden.analyses[doc.key], doc.printed_line)
    assert validation is not None
    assert F.enum_value(F.get(validation, "status")) == "invalid"


@pytest.mark.parametrize("doc", by_doc())
def test_b_linha_motivos(golden, doc):
    validation = F.payment_line_validation(golden.analyses[doc.key], doc.printed_line)
    assert doc.line_violations <= set(F.get(validation, "violations", ()) or ())


@pytest.mark.parametrize("doc", by_doc())
def test_b_linha_dvs_por_modulo(golden, doc):
    validation = F.payment_line_validation(golden.analyses[doc.key], doc.printed_line)
    by_module = F.get(validation, "check_digits_by_module") or {}
    assert by_module == {"modulo_10": doc.dv_mod10, "modulo_11": doc.dv_mod11}


@pytest.mark.parametrize("doc", by_doc())
def test_b_distancia_linha_barras(golden, doc):
    distance = F.comparison_detail(golden.analyses[doc.key], doc.printed_line, "positional_distance")
    assert distance == doc.positional_distance


@pytest.mark.parametrize("doc", by_doc())
def test_b_linha_derivada_ausente_do_documento(golden, doc):
    analysis = golden.analyses[doc.key]
    assert F.comparison_detail(analysis, doc.printed_line, "derived_line") == E.DERIVED_LINE
    assert F.comparison_detail(analysis, doc.printed_line, "derived_line_found_in_document") is False


@pytest.mark.parametrize("doc", by_doc())
def test_b_divergencia_confirmada(golden, doc):
    statuses = {
        F.enum_value(F.get(c, "status"))
        for c in F.payment_line_comparisons(golden.analyses[doc.key], doc.printed_line)
    }
    assert "mismatch" in statuses


# =========================================================================
# C. Valores
# =========================================================================
@pytest.mark.parametrize("doc", by_doc())
def test_c_tres_valores_observados(golden, doc):
    analysis = golden.analyses[doc.key]
    assert F.financial_amounts(analysis, "ITF") == {E.ITF_AMOUNT}
    assert F.financial_amounts(analysis, "PIX") == {E.PIX_AMOUNT}
    assert E.PRINTED_AMOUNT in F.financial_amounts(analysis, "PRINTED")


@pytest.mark.parametrize("doc", by_doc())
def test_c_achado_alta_valor_impresso_diverge(golden, doc):
    [evidence] = F.evidences(golden.analyses[doc.key], "PRINTED_AMOUNT_DIVERGES_FROM_ENCODED")
    assert F.enum_value(F.get(evidence, "severity")) == "high"


# =========================================================================
# D. QR Code Pix
# =========================================================================
@pytest.mark.parametrize("doc", by_doc())
def test_d_pix_valor(golden, doc):
    assert F.financial_amounts(golden.analyses[doc.key], "PIX") == {E.PIX_AMOUNT}


@pytest.mark.parametrize("doc", by_doc())
def test_d_pix_decomposto(golden, doc):
    pix = F.pix(golden.analyses[doc.key])
    assert pix.get("dynamic") is True
    assert E.PIX_PSP_HINT in str(pix.get("psp", "")).lower()
    assert pix.get("merchant_name") == E.PIX_MERCHANT
    assert pix.get("txid") == E.PIX_TXID
    assert Decimal(str(pix.get("amount"))) == E.PIX_AMOUNT
    assert pix.get("crc") == E.PIX_CRC
    assert pix.get("crc_ok") is True


# =========================================================================
# E. Campos cadastrais
# =========================================================================
@pytest.mark.parametrize("doc,kind", [
    pytest.param(d, kind, id=f"{d.key}-{kind}")
    for d in DOCS for kind in ("account", "customer", "invoice")
])
def test_e_identificadores_numericos(golden, doc, kind):
    assert F.field(golden.analyses[doc.key], kind) == getattr(doc, kind)


# D10: na Creuza o OCR lê "1" como "7" no débito de forma consistente
# (38175096247-7 × imagem 38175096241-7); a regra é registrar AMBÍGUO com
# as leituras, nunca escolher uma delas.
_DEBIT_AMBIGUOUS = {"creuza"}


@pytest.mark.parametrize("doc", by_doc(docs=[d for d in DOCS if d.key not in _DEBIT_AMBIGUOUS]))
def test_e_debito_automatico_com_dv(golden, doc):
    assert F.field(golden.analyses[doc.key], "automatic_debit") == doc.automatic_debit


@pytest.mark.parametrize("doc", by_doc(docs=[E.BY_KEY[key] for key in sorted(_DEBIT_AMBIGUOUS)]))
def test_e_debito_ambiguo_com_leitura_do_laudo_entre_as_alternativas(golden, doc):
    analysis = golden.analyses[doc.key]
    assert F.field(analysis, "automatic_debit") is None
    assert "AMBIGUOUS" in F.field_statuses(analysis, "automatic_debit")
    readings = F.field_readings(analysis, "automatic_debit")
    assert doc.automatic_debit.replace("-", "") in readings
    assert len(readings) >= 2


@pytest.mark.parametrize("doc", by_doc(docs=[E.BY_KEY["creuza"], E.BY_KEY["iara"]]))
def test_e_sem_ambiguidade_nos_documentos_ocr(golden, doc):
    analysis = golden.analyses[doc.key]
    for kind in ("account", "customer", "invoice", "automatic_debit"):
        if kind == "automatic_debit" and doc.key in _DEBIT_AMBIGUOUS:
            continue
        assert F.field_statuses(analysis, kind) <= {"CONFIRMED"}, kind


_INVOICE_KINDS = ("holder", "holder_city", "holder_uf", "store_city", "store_uf",
                  "state_registration", "reference_month", "issue_date", "due_date")


@pytest.mark.parametrize("doc", by_doc())
def test_e_campos_da_fatura_rastreaveis(golden, doc):
    """Cada campo traz página, caixa, fonte e status (sem valor sem origem)."""
    analysis = golden.analyses[doc.key]
    for kind in _INVOICE_KINDS:
        record = F.invoice_field(analysis, kind)
        assert record.get("page_number") == 1, kind
        assert record.get("bounds_ocr") and len(record["bounds_ocr"]) == 4, kind
        assert record.get("source") in {"OCR_BOX", "OCR_LINE"}, kind
        assert record.get("status") in {"CONFIRMED", "INCONCLUSIVE", "AMBIGUOUS"}, kind


@pytest.mark.parametrize("doc", by_doc())
def test_e_campos_da_fatura(golden, doc):
    analysis = golden.analyses[doc.key]
    assert F.fold(F.field(analysis, "holder")) == doc.holder
    assert F.fold(F.field(analysis, "holder_city")) == doc.holder_city
    assert F.field(analysis, "holder_uf") == doc.holder_uf
    assert F.fold(F.field(analysis, "store_city")) == doc.store_city
    assert F.field(analysis, "store_uf") == doc.store_uf
    assert F.field(analysis, "state_registration") == E.STATE_REGISTRATION
    assert F.field(analysis, "reference_month") == doc.reference
    assert F.field(analysis, "issue_date") == doc.issue_date
    assert F.field(analysis, "due_date") == doc.due_date
    if doc.phone:
        assert digits(F.field(analysis, "phone")) == digits(doc.phone)


# =========================================================================
# F. Heurísticas de número fabricado
# =========================================================================
@pytest.mark.parametrize("doc", by_doc())
def test_f_linha_pandigital(golden, doc):
    [signal] = F.fabrication_signals(golden.analyses[doc.key], "PANDIGITAL_BLOCKS", "payment_line")
    assert signal["detail"]["pandigital_blocks"] == 4
    assert 0 < signal["detail"]["random_probability"] < 1e-8


_UNIQUE_DIGIT_DEBITS = {"ines", "maria", "creuza", "iara", "rj"}


@pytest.mark.parametrize("doc", by_doc())
def test_f_debito_com_algarismos_unicos(golden, doc):
    signals = F.fabrication_signals(golden.analyses[doc.key], "UNIQUE_DIGITS_CODE", "automatic_debit")
    assert bool(signals) is (doc.key in _UNIQUE_DIGIT_DEBITS)


# =========================================================================
# G. Cruzamento no lote
# =========================================================================
def test_g_mesmo_itf_em_todos(golden):
    [finding] = F.cross_findings(golden.cross_findings, "DUPLICATE_ITF")
    assert set(finding.document_ids) == {str(a["id"]) for a in golden.analyses.values()}


@pytest.mark.parametrize("kind", ["account", "customer", "invoice", "automatic_debit"])
def test_g_identificadores_identicos_ines_maria(golden, kind):
    pair = {str(golden.analyses["ines"]["id"]), str(golden.analyses["maria"]["id"])}
    matches = [
        c for c in F.identifier_relations(golden.identifier_comparisons, "EXACT")
        if c.get("kind") == kind and F.participant_ids(c) == pair
    ]
    assert len(matches) == 1


def test_g_fatura_ines_x_conta_iara_um_digito(golden):
    pairs = {
        frozenset((c.get("value"), c.get("other_value")))
        for c in F.identifier_relations(golden.identifier_comparisons, "HAMMING")
    }
    assert frozenset(("00006184273586", "00006184273589")) in pairs


def test_g_conta_x_fatura_iara_transposicao(golden):
    iara = str(golden.analyses["iara"]["id"])
    assert any(
        {c.get("value"), c.get("other_value")} == {"00006184273589", "00006184273598"}
        and F.participant_ids(c) == {iara}
        for c in F.identifier_relations(golden.identifier_comparisons, "TRANSPOSITION")
    )


def test_g_prefixo_3817509_em_tres_debitos(golden):
    matches = [
        c for c in F.identifier_relations(golden.identifier_comparisons, "SHARED_PREFIX")
        if c.get("value") == "3817509"
    ]
    assert matches and len(F.participant_ids(matches[0])) >= 3


def test_g_debito_iara_mesmos_algarismos_de_ines(golden):
    pairs = [
        {c.get("value"), c.get("other_value")}
        for c in F.identifier_relations(golden.identifier_comparisons, "SAME_MULTISET")
    ]
    assert any({digits(v) for v in pair} == {"381750942678", "381750926478"} for pair in pairs)


def test_g_mesmo_pix_dinamico_em_todos(golden):
    [finding] = F.cross_findings(golden.cross_findings, "PIX_DYNAMIC_REUSED")
    assert len(set(finding.document_ids)) == 6
    assert finding.metadata.get("txid") == E.PIX_TXID


def test_g_familia_de_modelo(golden):
    families = F.cross_findings(golden.cross_findings, "TEMPLATE_FAMILY")
    assert any(len(set(f.document_ids)) == 6 for f in families)


# =========================================================================
# H. Coerência de contexto
# =========================================================================
@pytest.mark.parametrize("doc", by_doc())
def test_h_loja_em_outra_uf(golden, doc):
    findings = F.context_findings(golden.analyses[doc.key], "STORE_UF_DIFFERS_FROM_HOLDER")
    assert bool(findings) is (doc.key == "creuza")


@pytest.mark.parametrize("doc", by_doc())
def test_h_telefone_8_digitos(golden, doc):
    findings = F.context_findings(golden.analyses[doc.key], "MOBILE_PHONE_8_DIGITS")
    assert bool(findings) is (doc.key == "ines")


def test_h_inscricao_estadual_entre_ufs(golden):
    [finding] = F.cross_findings(golden.cross_findings, "STATE_REGISTRATION_ACROSS_UFS")
    assert finding.metadata.get("value") == E.STATE_REGISTRATION
    assert len(set(finding.metadata.get("ufs", []))) >= 2


# =========================================================================
# I. Proveniência processual
# =========================================================================
@pytest.mark.parametrize("doc", by_doc())
def test_i_proveniencia(golden, doc):
    origin = F.provenance(golden.analyses[doc.key])
    assert origin.get("court") == doc.court
    if doc.projudi:
        assert origin.get("system") == "Projudi"
        assert origin.get("has_filing_stamp") is True
        for key, value in doc.projudi.items():
            assert origin.get(key) == value, key
    else:
        assert origin.get("has_filing_stamp") is False


# =========================================================================
# J. Motor de conclusão
# =========================================================================
@pytest.mark.parametrize("doc", by_doc())
def test_j_relevancia_alta(golden, doc):
    assert F.relevance(golden.analyses[doc.key]) == "ALTA"


def test_j_reforco_na_familia_cobre_numeracao_de_creuza(golden):
    """Laudo 5.2: conta de Creuza a 3 dígitos da fatura de Ines/Maria e da conta de Iara.

    Só como reforço dentro da família (decisão do usuário após a Etapa 8):
    não entra na relevância, que continua ALTA pelos indícios independentes.
    """
    pairs = {frozenset((c["value"], c["other_value"])) for c in golden.identifier_comparisons
             if c.get("relation") == "FAMILY_NEAR_MATCH"}
    assert frozenset(("00006184273586", "00006184275983")) in pairs
    assert frozenset(("00006184273589", "00006184275983")) in pairs
    creuza = golden.analyses["creuza"]["convergence"]
    assert all(f.get("relation") != "FAMILY_NEAR_MATCH" for f in creuza["findings"])
    assert creuza["independent_counts"] == {"alta": 4, "media": 2, "baixa": 0}


# =========================================================================
# Planilha exportada
# =========================================================================
@pytest.fixture(scope="module")
def workbook(golden):
    book = golden.workbook()
    yield book
    book.close()


def test_x_resumo_linhas_invalidas_e_divergencias(workbook):
    assert F.summary_value(workbook, "Linhas inválidas") >= 6
    assert F.summary_value(workbook, "Divergências confirmadas") >= 6
    assert F.summary_value(workbook, "Documentos com divergência linha × código") == 6


def test_x_resumo_sem_validacoes_inconclusivas(workbook):
    assert F.summary_value(workbook, "Validações inconclusivas") == 0


def test_x_comparacoes_com_documentos_envolvidos(workbook):
    worksheet = F.sheet(workbook, "Comparações")
    rows = list(worksheet.iter_rows(values_only=True))
    column = rows[0].index("Documentos envolvidos")
    assert all(row[column] for row in rows[1:] if row and row[0])


_NEW_SHEETS = (
    "Conclusão", "Documentos e origem", "Leitura das barras",
    "Análise por documento", "Cruzamentos", "Recomendações e limitações",
)


def test_x_abas_do_laudo(workbook):
    titles = [worksheet.title for worksheet in workbook.worksheets]
    assert titles[:6] == [f"{i:02d} - {name}" for i, name in enumerate(_NEW_SHEETS, 1)]


def test_x_sem_codigos_internos_nas_abas_do_laudo(workbook):
    internal = re.compile(r"\b[A-Z]{3,}(?:_[A-Z0-9]+)+\b|\bobserved_mismatch\b")
    for name in _NEW_SHEETS:
        worksheet = F.sheet(workbook, name)
        assert worksheet is not None, name
        for row in worksheet.iter_rows(values_only=True):
            for cell in row:
                assert not internal.search(str(cell or "")), (name, cell)


def test_x_quadro_lado_a_lado(workbook):
    worksheet = F.sheet(workbook, "Cruzamentos")
    assert worksheet is not None, "aba Cruzamentos ausente"
    text = "\n".join(
        " | ".join(str(c) for c in row if c is not None)
        for row in worksheet.iter_rows(values_only=True)
    )
    assert "INES MILDA KUNTZ" in text and "MARIA CLAUDIA KUGLER" in text
    assert text.count("Idêntico") >= 4


# =========================================================================
# Campos cadastrais lidos em sequência (débito, conta, fatura) ≠ linha digitável
# =========================================================================
_IDS_SEQUENCE_DOCS = ("maria", "ines", "creuza")


def _identifier_sequences(analysis):
    return [line for line in analysis.get("printed_numeric_lines") or []
            if getattr(line, "contextual_kind", None) == "concatenated_fields"]


@pytest.mark.parametrize("key", _IDS_SEQUENCE_DOCS)
def test_k_sequencia_de_identificadores_nao_e_linha_digitavel(golden, key):
    from PIL import Image

    analysis = golden.analyses[key]
    [sequence] = _identifier_sequences(analysis)
    expected = E.BY_KEY[key]
    assert expected.account in sequence.normalized_content
    locations = {loc.line_index: loc for loc in analysis["numeric_line_locations"]}
    location = locations[sequence.line_index]
    assert location.contextual_kind == "concatenated_fields"
    assert "Não é linha digitável" in location.message
    colors = set(Image.open(location.annotated_image_path).convert("RGB").get_flattened_data())
    assert (0x1F, 0x5F, 0xBF) in colors and (255, 0, 0) not in colors
    # A linha digitável impressa continua candidata, com retângulo vermelho.
    payment = [line for line in analysis["printed_numeric_lines"]
               if line.normalized_content == expected.printed_line]
    assert payment and payment[0].contextual_kind == "payment_line_candidate"
    payment_colors = set(Image.open(locations[payment[0].line_index].annotated_image_path)
                         .convert("RGB").get_flattened_data())
    assert (255, 0, 0) in payment_colors


def test_k_pagina_de_investigacao_separa_campos_da_linha_digitavel(golden):
    from fastapi.testclient import TestClient

    import app.main as web

    analysis = golden.analyses["maria"]
    html = TestClient(web.app).get(f"/analyses/{analysis['id']}/investigations/financial").text
    assert "Linha digitável e sequências candidatas" in html
    assert "Campos cadastrais lidos em sequência (não são linha digitável)" in html
    assert "investigation-location--identifier-fields" in html
    # A sequência de identificadores não aparece na seção do código de barras.
    [sequence] = _identifier_sequences(analysis)
    section = html.split("Código de barras e linha digitável", 1)[1].split("Localização das sequências", 1)[0]
    assert f"Sequência\n                                {sequence.line_index}" not in section
    assert "Campos identificadores concatenados" not in section
