"""BR Code Pix: payload real do lote de referência e casos de borda."""
from app.domain.rules import pix_br_code

REAL = (
    "00020101021226850014br.gov.bcb.pix2563pix.santander.com.br/qr/v2/"
    "81c0cb88-ffc3-486c-a76a-a003bfaf18c052040000530398654041.005802BR5917"
    "TELEFONICA BRASIL6009SAO PAULO62070503***63043899"
)


def _with_crc(body: str) -> str:
    body += "6304"
    return body + f"{pix_br_code.crc16_ccitt(body.encode()):04X}"


def test_payload_real_dinamico():
    pix = pix_br_code.decompose(REAL)
    assert pix.dynamic is True and pix.point_of_initiation == "12"
    assert pix.psp == "pix.santander.com.br"
    assert pix.txid == "81c0cb88-ffc3-486c-a76a-a003bfaf18c0"
    assert pix.txid_field == "***"
    assert pix.amount == "1.00"
    assert pix.merchant_name == "TELEFONICA BRASIL" and pix.merchant_city == "SAO PAULO"
    assert (pix.currency, pix.country, pix.merchant_category) == ("986", "BR", "0000")
    assert pix.crc == pix.crc_calculated == "3899" and pix.crc_ok


def test_crc_alterado_e_detectado():
    pix = pix_br_code.decompose(REAL[:-4] + "0000")
    assert pix is not None and pix.crc_ok is False and pix.crc_calculated == "3899"


def test_valor_adulterado_quebra_o_crc():
    tampered = REAL.replace("54041.00", "54041.99")
    assert pix_br_code.decompose(tampered).crc_ok is False


def test_estatico_com_chave_e_txid_proprio():
    account = "0014br.gov.bcb.pix0110chave@x.br"  # 01 com 10 bytes
    additional = "0503ABC"
    body = (
        "000201" "010211" f"26{len(account):02d}{account}" "52040000" "5303986"
        "5802BR" "5903LOJ" "6006CIDADE" f"62{len(additional):02d}{additional}"
    )
    pix = pix_br_code.decompose(_with_crc(body))
    assert pix.dynamic is False and pix.key == "chave@x.br" and pix.url is None
    assert pix.txid == "ABC" and pix.amount is None and pix.crc_ok


def test_nao_pix_ou_estrutura_invalida():
    assert pix_br_code.decompose("") is None
    assert pix_br_code.decompose("https://example.com") is None
    assert pix_br_code.decompose(REAL.replace("br.gov.bcb.pix", "br.gov.bcb.xyz")) is None
    assert pix_br_code.decompose(REAL[:30]) is None


def test_tlv_conta_bytes_e_rejeita_tag_repetida():
    # "çã" ocupa 4 bytes em UTF-8: o comprimento é em bytes, não em caracteres.
    assert pix_br_code.parse_tlv("0004çã".encode()) == {"00": "çã".encode()}
    assert pix_br_code.parse_tlv("0002çã".encode()) is None
    assert pix_br_code.parse_tlv(b"00020100020") is None
    assert pix_br_code.parse_tlv(b"0002010002") is None
