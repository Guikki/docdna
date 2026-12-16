"""Decomposição determinística do BR Code Pix (EMV-QRCPS, Manual do BR Code/BCB).

Funções puras, sem I/O. O comprimento TLV conta bytes (UTF-8). Só é
interpretado o QR cuja conta de recebimento (tags 26-51) traz o GUI
br.gov.bcb.pix.

Campos usados:
  00 formato do payload ("01")         01 ponto de iniciação (11 estático, 12 dinâmico)
  26.00 GUI   26.01 chave (estático)   26.25 URL do payload (dinâmico)
  52 MCC   53 moeda (986)   54 valor   58 país   59 recebedor   60 cidade
  62.05 txid (dinâmico costuma trazer "***"; o identificador fica na URL)
  63 CRC16-CCITT (0xFFFF, polinômio 0x1021) sobre o payload até "6304", inclusive.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

PIX_GUI = b"br.gov.bcb.pix"
_AMOUNT = re.compile(rb"[0-9]{1,10}(?:\.[0-9]{1,2})?")


def parse_tlv(payload: bytes) -> dict[str, bytes] | None:
    """TLV EMV: tag de 2 dígitos, comprimento de 2 dígitos. Tag repetida invalida."""
    fields: dict[str, bytes] = {}
    position = 0
    while position < len(payload):
        if position + 4 > len(payload):
            return None
        header = payload[position:position + 4]
        if not all(48 <= x <= 57 for x in header):
            return None
        tag = header[:2].decode("ascii")
        length = int(header[2:].decode("ascii"))
        position += 4
        if length > len(payload) - position or tag in fields:
            return None
        fields[tag] = payload[position:position + length]
        position += length
    return fields


def crc16_ccitt(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


@dataclass(frozen=True)
class PixBrCode:
    payload: str
    payload_format: str | None
    point_of_initiation: str | None
    dynamic: bool
    key: str | None
    url: str | None
    psp: str | None
    txid: str | None
    txid_field: str | None
    merchant_category: str | None
    currency: str | None
    amount: str | None
    country: str | None
    merchant_name: str | None
    merchant_city: str | None
    crc: str | None
    crc_calculated: str | None
    crc_ok: bool

    def to_dict(self) -> dict:
        return asdict(self)


def _text(value: bytes | None) -> str | None:
    if value is None:
        return None
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError:
        return None


def decompose(content: str) -> PixBrCode | None:
    """Decompõe um BR Code Pix; None se não for Pix estruturalmente legível."""
    try:
        payload = str(content or "").encode("utf-8")
    except UnicodeError:
        return None
    fields = parse_tlv(payload)
    if not fields or fields.get("00") != b"01":
        return None
    account = None
    for tag in (f"{i:02d}" for i in range(26, 52)):
        parsed = parse_tlv(fields.get(tag) or b"") if tag in fields else None
        if parsed and parsed.get("00", b"").lower() == PIX_GUI:
            account = parsed
            break
    if account is None:
        return None

    url = _text(account.get("25"))
    psp = txid_from_url = None
    if url:
        parts = urlsplit(url if "://" in url else f"https://{url}")
        psp = parts.hostname
        segments = [segment for segment in parts.path.split("/") if segment]
        txid_from_url = segments[-1] if segments else None
    additional = parse_tlv(fields.get("62") or b"") if "62" in fields else None
    txid_field = _text((additional or {}).get("05"))

    amount = None
    raw_amount = fields.get("54")
    if raw_amount is not None and _AMOUNT.fullmatch(raw_amount):
        try:
            amount = str(Decimal(raw_amount.decode("ascii")))
        except InvalidOperation:
            amount = None

    crc = crc_calculated = None
    crc_ok = False
    if len(payload) >= 8 and payload[-8:-4] == b"6304" and re.fullmatch(rb"[0-9A-Fa-f]{4}", payload[-4:]):
        crc = payload[-4:].decode("ascii").upper()
        crc_calculated = f"{crc16_ccitt(payload[:-4]):04X}"
        crc_ok = crc == crc_calculated

    point = _text(fields.get("01"))
    return PixBrCode(
        payload=payload.decode("utf-8"),
        payload_format=_text(fields.get("00")),
        point_of_initiation=point,
        dynamic=bool(url) or point == "12",
        key=_text(account.get("01")),
        url=url,
        psp=psp,
        txid=txid_from_url if url else (txid_field if txid_field not in (None, "***") else None),
        txid_field=txid_field,
        merchant_category=_text(fields.get("52")),
        currency=_text(fields.get("53")),
        amount=amount,
        country=_text(fields.get("58")),
        merchant_name=_text(fields.get("59")),
        merchant_city=_text(fields.get("60")),
        crc=crc,
        crc_calculated=crc_calculated,
        crc_ok=crc_ok,
    )
