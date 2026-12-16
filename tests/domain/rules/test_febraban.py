"""Regras FEBRABAN de arrecadação: casos do laudo de referência (benchmark/)."""
from decimal import Decimal

import pytest

from app.domain.rules import febraban

ITF = "84680000006096900481000112943786092506903643"
DERIVED = "846800000065096900481001011294378606925069036430"


def test_decompoe_itf_vivo():
    item = febraban.decompose_barcode(ITF)
    assert (item.product, item.segment, item.value_id, item.general_dv) == ("8", "4", "6", "8")
    assert item.segment_name == "Telecomunicações"
    assert item.module == "modulo_10" and item.general_dv_ok
    assert item.amount == Decimal("609.69")
    assert item.company == "0048"
    assert item.derived_line == DERIVED


def test_dv_geral_errado_nao_deriva_linha_nem_valor():
    broken = ITF[:3] + "9" + ITF[4:]
    item = febraban.decompose_barcode(broken)
    assert item.general_dv_ok is False
    assert item.amount is None and item.derived_line is None
    assert febraban.derive_line(broken) is None


@pytest.mark.parametrize("content", ["", "123", "9" + ITF[1:], ITF[:-1], ITF[:-1] + "x"])
def test_nao_decompoe_o_que_nao_e_arrecadacao(content):
    assert febraban.decompose_barcode(content) is None


def test_valor_de_referencia_nao_e_reais():
    # Identificador 7: módulo 10, campo de valor é referência (não BRL).
    body = "8470" + ITF[4:]
    content = body[:3] + str(febraban.modulo_10(body[:3] + body[4:])) + body[4:]
    item = febraban.decompose_barcode(content)
    assert item.general_dv_ok and item.amount is None


def test_linha_derivada_volta_ao_codigo():
    assert febraban.line_barcode_data(DERIVED) == ITF
    assert febraban.block_check_digits(DERIVED, "modulo_10") == 4
    assert febraban.general_check_digit_ok(DERIVED, "modulo_10")
    assert febraban.positional_distance(DERIVED, ITF) == 0


@pytest.mark.parametrize("line, distance, mod10, mod11", [
    ("835271604927490638172754217954806473963407251884", 38, 1, 1),  # Ines / Maria
    ("583914726405271638950427846205371694394781620538", 39, 0, 0),  # Diva
    ("918374260745405792861437762049315874284731905647", 41, 0, 1),  # Creuza
    ("407392618547675140923824239874615307851307426914", 40, 0, 0),  # Iara
    ("539184726058861405297314274936581420128469753015", 39, 1, 1),  # RJ
])
def test_distancia_e_dvs_das_linhas_do_lote(line, distance, mod10, mod11):
    assert febraban.positional_distance(line, ITF) == distance
    assert febraban.block_check_digits(line, "modulo_10") == mod10
    assert febraban.block_check_digits(line, "modulo_11") == mod11


def test_distancia_exige_comprimentos_exatos():
    assert febraban.positional_distance(DERIVED[:-1], ITF) is None
    assert febraban.positional_distance(DERIVED, ITF[:-1]) is None


@pytest.mark.parametrize("raw, expected", [
    ("835271604927 490638172754 217954806473 963407251884", True),
    ("83527160492-7 49063817275-4 21795480647-3 96340725188-4", True),
    ("835271604927490638172754217954806473963407251884", False),
    ("835271604927 490638172754 217954806473", False),
])
def test_forma_em_quatro_blocos(raw, expected):
    assert febraban.has_four_block_shape(raw) is expected


def test_modulo_11_regras_de_resto():
    # Restos 0 e 1 → 0; resto 10 → 1 (padrão de arrecadação).
    for content in ("0", "00000000000"):
        assert febraban.modulo_11_collection(content) == 0
    assert all(0 <= febraban.modulo_11_collection(str(n).zfill(11)) <= 9 for n in range(0, 10**6, 7919))
