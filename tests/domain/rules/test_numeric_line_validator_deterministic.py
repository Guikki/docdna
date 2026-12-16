"""Etapa 1: regra violada ⇒ INVÁLIDA com motivos; INCONCLUSIVE só sem estrutura reconhecível."""
from types import SimpleNamespace

import pytest

from app.domain.models.numeric_line_validation import NumericLineValidationStatus as S
from app.domain.rules import febraban
from app.domain.rules.numeric_line_validator import NumericLineValidator

ITF = "84680000006096900481000112943786092506903643"
DERIVED = febraban.derive_line(ITF)
ITF_BARCODE = SimpleNamespace(format="ITF", content=ITF)


def _blocks(digits):
    return " ".join(digits[i:i + 12] for i in range(0, 48, 12))


def _validate(digits, *, raw=None, barcodes=(ITF_BARCODE,), **kwargs):
    line = SimpleNamespace(line_index=1, normalized_content=digits,
                           raw_content=_blocks(digits) if raw is None else raw)
    return NumericLineValidator().validate(line, reference_barcodes=barcodes, **kwargs)


def test_linha_derivada_e_valida():
    result = _validate(DERIVED)
    assert result.status is S.VALID and result.violations == ()
    assert result.check_digits_by_module["modulo_10"] == 4
    assert (result.valid_check_digits, result.total_check_digits) == (5, 5)


def test_ines_maria_segmento_incompativel_e_identificador_inexistente():
    result = _validate("835271604927490638172754217954806473963407251884")
    assert result.status is S.INVALID
    assert result.violations[:2] == ("SEGMENT_MISMATCH_ITF", "VALUE_ID_INVALID")
    assert result.check_digits_by_module == {"modulo_10": 1, "modulo_11": 1}
    assert "energia" in result.message.lower() and "telecomunicações" in result.message.lower()
    assert '"5"' in result.message


@pytest.mark.parametrize("line", [
    "583914726405271638950427846205371694394781620538",
    "918374260745405792861437762049315874284731905647",
    "407392618547675140923824239874615307851307426914",
    "539184726058861405297314274936581420128469753015",
])
def test_primeiro_digito_diferente_de_8_e_invalido(line):
    result = _validate(line)
    assert result.status is S.INVALID
    assert result.violations[0] == "FIRST_DIGIT_NOT_8"
    assert set(result.check_digits_by_module) == {"modulo_10", "modulo_11"}
    assert 'começa com "8"' in result.message


def test_sem_itf_de_referencia_nao_acusa_incompatibilidade_de_segmento():
    result = _validate("835271604927490638172754217954806473963407251884", barcodes=())
    assert "SEGMENT_MISMATCH_ITF" not in result.violations
    assert "VALUE_ID_INVALID" in result.violations


def test_dv_de_bloco_errado_com_cabecalho_integro():
    line = DERIVED[:11] + str((int(DERIVED[11]) + 1) % 10) + DERIVED[12:]
    result = _validate(line)
    assert result.status is S.INVALID
    assert result.violations == ("BLOCK_CHECK_DIGITS",)
    assert result.check_digits_by_module["modulo_10"] == 3


def test_segmento_inexistente():
    line = "88" + DERIVED[2:]
    assert "SEGMENT_INVALID" in _validate(line).violations


def test_48_digitos_sem_8_e_sem_blocos_impressos_continua_nao_reconhecida():
    digits = "5" + DERIVED[1:]
    result = _validate(digits, raw=digits)
    assert result.status is S.INCONCLUSIVE and result.violations == ()


def test_contexto_de_pagamento_decide_a_regra():
    digits = "5" + DERIVED[1:]
    result = _validate(digits, raw=digits, payment_context=True)
    assert result.status is S.INVALID and result.violations[0] == "FIRST_DIGIT_NOT_8"


@pytest.mark.parametrize("length", [40, 44, 46, 49])
def test_comprimento_fora_do_padrao_e_inconclusivo(length):
    assert _validate("8" * length, raw="8" * length).status is S.INCONCLUSIVE


def test_referencia_exige_um_unico_itf_integro():
    # Cópias do mesmo ITF continuam sendo uma referência única.
    assert NumericLineValidator.reference_collection_barcode([ITF_BARCODE, ITF_BARCODE]).content == ITF
    # Um segundo ITF íntegro e distinto torna a referência ambígua.
    body = "8460" + "1" * 40
    other = SimpleNamespace(
        format="ITF", content=body[:3] + str(febraban.modulo_10(body[:3] + body[4:])) + body[4:],
    )
    assert NumericLineValidator.reference_collection_barcode([ITF_BARCODE, other]) is None
    # ITF com DV geral errado e códigos não ITF não servem de referência.
    broken = SimpleNamespace(format="ITF", content=ITF[:3] + "9" + ITF[4:])
    qr = SimpleNamespace(format="QRCode", content=ITF)
    assert NumericLineValidator.reference_collection_barcode([broken, qr]) is None
