"""Etapa 4: sinais estatísticos com probabilidade calculada (sem número fixo)."""
from math import isclose

from app.domain.rules import fabrication_signals as F

PANDIGITAL_LINE = "835271604927490638172754217954806473963407251884"


def test_probabilidade_de_bloco_pandigital_por_inclusao_exclusao():
    p = F.pandigital_block_probability(12)
    assert isclose(p, 0.006, abs_tol=0.0005)
    # Casos-limite: 10 dígitos = 10!/10¹⁰; menos de 10 dígitos é impossível.
    assert isclose(F.pandigital_block_probability(10), F.unique_digits_probability(), rel_tol=1e-9)
    assert abs(F.pandigital_block_probability(9)) < 1e-12


def test_linha_com_quatro_blocos_pandigitais():
    signal = F.pandigital_blocks_signal(PANDIGITAL_LINE, page_number=1, bounds=(1, 2, 3, 4))
    assert signal["code"] == "PANDIGITAL_BLOCKS" and signal["target"] == "payment_line"
    assert signal["detail"]["pandigital_blocks"] == 4
    assert isclose(signal["detail"]["random_probability"], F.pandigital_block_probability() ** 4)
    assert signal["detail"]["contains_double_zero"] is False
    assert "1,5 × 10⁻⁹" in signal["description"]
    assert signal["page_number"] == 1 and signal["bounds_ocr"] == (1, 2, 3, 4)


def test_linha_real_de_arrecadacao_nao_dispara():
    # Linha derivada do ITF: valor e empresa com zeros repetidos.
    assert F.pandigital_blocks_signal("846800000065096900481001011294378606925069036430") is None


def test_tres_blocos_nao_bastam_e_comprimento_errado_nao_avalia():
    line = PANDIGITAL_LINE[:36] + "000000000000"
    assert F.pandigital_blocks_signal(line) is None
    assert F.pandigital_blocks_signal(PANDIGITAL_LINE[:44]) is None


def test_codigo_com_cada_algarismo_uma_vez():
    signal = F.unique_digits_signal("automatic_debit", "Débito automático",
                                    [{"value": "381750926478", "page_number": 1}])
    assert signal["value"] == "3817509264"
    assert isclose(signal["detail"]["random_probability"], 3628800 / 1e10)
    assert F.unique_digits_signal("automatic_debit", "Débito automático",
                                  [{"value": "608374925614"}]) is None  # Diva: 6 repete


def test_zeros_a_esquerda_nao_contam():
    assert F.unique_digits_signal("account", "Número da conta", [{"value": "00009415872603"}])["value"] == "9415872603"


def test_leituras_divergentes_no_inicio_nao_sustentam_o_sinal():
    readings = [{"value": "381750962477"}, {"value": "381750962417"}]
    assert F.unique_digits_signal("automatic_debit", "Débito automático", readings) is not None
    readings = [{"value": "381750962477"}, {"value": "391750962417"}]
    assert F.unique_digits_signal("automatic_debit", "Débito automático", readings) is None


def test_notacao_cientifica_de_laudo():
    assert F.scientific(1.4653e-09) == "1,5 × 10⁻⁹"
    assert F.scientific(3.6288e-04) == "3,6 × 10⁻⁴"
