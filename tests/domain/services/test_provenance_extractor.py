"""Etapa 5: proveniência processual (carimbo, CNJ com DV, metadados)."""
from types import SimpleNamespace

from app.domain.services.provenance_extractor import ProvenanceExtractor, cnj_check_digit, court_name, mask_cpf

PROJUDI = (
    "... corpo da fatura ...\n"
    "Documento assinado digitalmente, conforme MP nº 2.200-2/2001, Lei nº 11.419/2006, resolução do Projudi, do TJPR/OE\n"
    "Validação deste em https://projudi.tjpr.jus.br/projudi/ - Identificador: PJL9P M23BE PWMXD 4FRPA\n"
    "PROJUDI - Processo: 0006078-36.2026.8.16.0112 - Ref. mov. 1.2 - Assinado digitalmente por Fulano de Tal:12345678901\n"
    "24/08/2026: JUNTADA DE PETIÇÃO DE INICIAL. Arq: CR\n"
)


def test_dv_do_numero_cnj_por_modulo_97():
    assert cnj_check_digit("0006078", "2026", "8", "16", "0112") == "36"
    assert court_name("8", "16") == "TJPR" and court_name("8", "05") == "TJBA" and court_name("8", "07") == "TJDFT"


def test_carimbo_projudi_completo_com_cpf_mascarado():
    result = ProvenanceExtractor().extract(filename="0006078-36.2026.8.16.0112.pdf",
                                           native_text=SimpleNamespace(content=PROJUDI))
    assert result["court"] == "TJPR" and result["cnj_check_digit_ok"] is True
    assert result["system"] == "Projudi" and result["has_filing_stamp"] is True
    assert result["signer"] == "Fulano de Tal" and result["movement"] == "1.2"
    assert result["filed_at"] == "24/08/2026" and result["file_label"] == "CR"
    assert result["filing_event"] == "JUNTADA DE PETIÇÃO DE INICIAL"
    assert result["validation_identifier"] == "PJL9P M23BE PWMXD 4FRPA"
    assert result["process_number_matches_cnj"] is True
    assert result["signer_document_masked"] == "123.***.***-01"
    assert "12345678901" not in result["stamp_raw"] and result["stamp_line"] == 4


def test_processo_do_carimbo_diferente_do_arquivo_e_registrado():
    result = ProvenanceExtractor().extract(filename="0005510-67.2026.8.16.0064.pdf",
                                           native_text=SimpleNamespace(content=PROJUDI))
    assert result["process_number_matches_cnj"] is False


def test_impressao_de_navegador_sem_carimbo_usa_o_titulo():
    info = SimpleNamespace(title="0878681-35.2026.8.19.0001 - Processo Judicial Eletrônico",
                           creator="Mozilla/5.0 ... Chrome/154", producer="Skia/PDF m154")
    result = ProvenanceExtractor().extract(filename="qualquer.pdf", pdf_info=info,
                                           native_text=SimpleNamespace(content=""))
    assert result["court"] == "TJRJ" and result["cnj_source"] == "título do PDF"
    assert result["has_filing_stamp"] is False and result["browser_print"] is True
    assert result["system"] == "PJe (pelo título do PDF)"
    assert "sem carimbo de juntada" in result["filing_stamp_note"]


def test_dv_cnj_errado_nao_atribui_tribunal():
    result = ProvenanceExtractor().extract(filename="0006078-35.2026.8.16.0112.pdf")
    assert result["cnj_check_digit_ok"] is False and result["court"] is None
    assert result["cnj_expected_check_digit"] == "36"


def test_mascara_de_cpf():
    assert mask_cpf("03386098576") == "033.***.***-76" and mask_cpf(None) is None
