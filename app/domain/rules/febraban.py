"""Regras determinísticas do padrão FEBRABAN de arrecadação (contas de consumo).

Fonte única para módulos de DV, decomposição do código de 44 dígitos,
derivação da linha digitável de 48 dígitos e distância posicional entre
uma linha impressa e o código de barras. Funções puras, sem I/O.

Leiaute do código de barras de arrecadação (44 dígitos):
  pos. 1      produto (8 = arrecadação)
  pos. 2      segmento (1-7, 9)
  pos. 3      identificador de valor (6/7 = módulo 10; 8/9 = módulo 11)
  pos. 4      DV geral
  pos. 5-15   valor (6/8) ou referência (7/9)
  pos. 16-19  empresa/órgão
  pos. 20-44  campo livre
Linha digitável (48): 4 blocos de 11 dígitos do código + 1 DV por bloco.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

PRODUCT_COLLECTION = "8"

SEGMENTS: dict[str, str] = {
    "1": "Prefeituras",
    "2": "Saneamento",
    "3": "Energia elétrica e gás",
    "4": "Telecomunicações",
    "5": "Órgãos governamentais",
    "6": "Carnês e assemelhados (CNPJ)",
    "7": "Multas de trânsito",
    "9": "Uso exclusivo do banco",
}
VALUE_IDS: dict[str, tuple[str, bool]] = {
    # identificador → (módulo, valor efetivo em reais?)
    "6": ("modulo_10", True),
    "7": ("modulo_10", False),
    "8": ("modulo_11", True),
    "9": ("modulo_11", False),
}
MODULES = ("modulo_10", "modulo_11")

# Posições removidas da linha para voltar aos 44 dígitos do código.
LINE_CHECK_DIGIT_POSITIONS = (11, 23, 35, 47)

_FOUR_BLOCKS = re.compile(r"[0-9]{11}[.\-]?[0-9](?:[ \t]+[0-9]{11}[.\-]?[0-9]){3}")


def modulo_10(content: str) -> int:
    total, multiplier = 0, 2
    for char in reversed(content):
        value = int(char) * multiplier
        total += value // 10 + value % 10
        multiplier = 1 if multiplier == 2 else 2
    return (10 - total % 10) % 10


def modulo_11_collection(content: str) -> int:
    total, multiplier = 0, 2
    for char in reversed(content):
        total += int(char) * multiplier
        multiplier = 2 if multiplier == 9 else multiplier + 1
    remainder = total % 11
    if remainder in (0, 1):
        return 0
    if remainder == 10:
        return 1
    return 11 - remainder


CALCULATORS = {"modulo_10": modulo_10, "modulo_11": modulo_11_collection}


def is_digits(content: str, length: int | None = None) -> bool:
    return (
        isinstance(content, str) and content.isascii() and content.isdecimal()
        and (length is None or len(content) == length)
    )


def module_for_value_id(value_id: str) -> str | None:
    entry = VALUE_IDS.get(value_id)
    return entry[0] if entry else None


def has_four_block_shape(raw: str) -> bool:
    """Inscrição impressa como 4 blocos de 12 dígitos separados por espaço."""
    return bool(_FOUR_BLOCKS.fullmatch(str(raw or "").strip()))


@dataclass(frozen=True)
class CollectionBarcode:
    content: str
    product: str
    segment: str
    segment_name: str | None
    value_id: str
    module: str | None
    general_dv: str
    general_dv_ok: bool
    value_field: str
    amount: Decimal | None
    company: str
    free_field: str
    derived_line: str | None


def decompose_barcode(content: str) -> CollectionBarcode | None:
    """Decompõe um código de arrecadação de 44 dígitos (produto 8)."""
    if not is_digits(content, 44) or content[0] != PRODUCT_COLLECTION:
        return None
    value_id = content[2]
    module = module_for_value_id(value_id)
    general_dv_ok = (
        module is not None
        and content[1] in SEGMENTS
        and CALCULATORS[module](content[:3] + content[4:]) == int(content[3])
    )
    effective = VALUE_IDS.get(value_id, (None, False))[1]
    return CollectionBarcode(
        content=content,
        product=content[0],
        segment=content[1],
        segment_name=SEGMENTS.get(content[1]),
        value_id=value_id,
        module=module,
        general_dv=content[3],
        general_dv_ok=general_dv_ok,
        value_field=content[4:15],
        amount=(Decimal(int(content[4:15])) / Decimal(100)) if effective and general_dv_ok else None,
        company=content[15:19],
        free_field=content[19:44],
        derived_line=derive_line(content) if general_dv_ok else None,
    )


def derive_line(content: str) -> str | None:
    """Linha de 48 dígitos correspondente a um código com DV geral íntegro."""
    if not is_digits(content, 44) or content[0] != PRODUCT_COLLECTION:
        return None
    module = module_for_value_id(content[2])
    if module is None or content[1] not in SEGMENTS:
        return None
    calculator = CALCULATORS[module]
    if calculator(content[:3] + content[4:]) != int(content[3]):
        return None
    blocks = [content[start:start + 11] for start in range(0, 44, 11)]
    return "".join(block + str(calculator(block)) for block in blocks)


def line_barcode_data(line: str) -> str:
    """Os 44 dígitos do código contidos numa linha de 48 (remove os 4 DVs de bloco)."""
    return "".join(line[start:start + 11] for start in range(0, 48, 12))


def block_check_digits(line: str, module: str) -> int:
    """Quantos dos 4 DVs de bloco conferem pelo módulo indicado."""
    calculator = CALCULATORS[module]
    return sum(
        calculator(line[start:start + 11]) == int(line[start + 11])
        for start in range(0, 48, 12)
    )


def general_check_digit_ok(line: str, module: str) -> bool:
    data = line_barcode_data(line)
    return CALCULATORS[module](data[:3] + data[4:]) == int(data[3])


def positional_distance(line: str, barcode: str) -> int | None:
    """Posições diferentes entre os 44 dígitos da linha e os 44 do código."""
    if not is_digits(line, 48) or not is_digits(barcode, 44):
        return None
    return sum(a != b for a, b in zip(line_barcode_data(line), barcode))
