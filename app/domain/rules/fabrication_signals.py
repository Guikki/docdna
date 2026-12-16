"""Etapa 4: sinais de numeração fabricada, com a probabilidade calculada aqui.

PANDIGITAL_BLOCKS (linha digitável impressa): cada bloco de 12 algarismos
(11 + DV) contém os 10 algarismos de 0 a 9. Para dígitos independentes e
uniformes, a probabilidade de um bloco ser pandigital sai por
inclusão-exclusão: P = Σₖ (−1)ᵏ C(10,k) (1 − k/10)¹² ≈ 0,0062; para n blocos,
Pⁿ. Linhas reais têm valor, empresa e campo livre (zeros repetidos), o que
torna o evento ainda menos provável que o modelo uniforme.

UNIQUE_DIGITS_CODE (identificador): os 10 primeiros algarismos significativos
são uma permutação de 0-9 (cada algarismo exatamente uma vez). P = 10!/10¹⁰.

São sinais estatísticos (indício técnico), nunca regra determinística: um
documento autêntico pode, raramente, produzi-los. O texto cita o valor
calculado; nenhum número é fixado no código.
"""
from __future__ import annotations

from math import comb, factorial
from typing import Any, Iterable

DIGITS = frozenset("0123456789")
BLOCK_SIZE = 12
MIN_PANDIGITAL_BLOCKS = 4  # todos os blocos da linha de arrecadação (critério do laudo)


def pandigital_block_probability(block_size: int = BLOCK_SIZE) -> float:
    """P(bloco de ``block_size`` dígitos uniformes contém 0-9), por inclusão-exclusão."""
    return sum((-1) ** k * comb(10, k) * (1 - k / 10) ** block_size for k in range(11))


def unique_digits_probability() -> float:
    return factorial(10) / 10 ** 10


def scientific(value: float) -> str:
    """1.5e-09 → "1,5 × 10⁻⁹" (texto de laudo)."""
    mantissa, exponent = f"{value:.1e}".split("e")
    superscript = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")
    return f"{mantissa.replace('.', ',')} × 10{str(int(exponent)).translate(superscript)}"


def pandigital_blocks_signal(line: str, *, page_number=None, bounds=None, source=None,
                             line_index=None) -> dict | None:
    digits = "".join(c for c in str(line or "") if c.isdigit())
    if len(digits) != 4 * BLOCK_SIZE:
        return None
    blocks = [digits[i:i + BLOCK_SIZE] for i in range(0, len(digits), BLOCK_SIZE)]
    pandigital = [set(block) >= DIGITS for block in blocks]
    count = sum(pandigital)
    if count < MIN_PANDIGITAL_BLOCKS:
        return None
    block_probability = pandigital_block_probability()
    probability = block_probability ** count
    double_zero = any("00" in block for block in blocks)
    return {
        "code": "PANDIGITAL_BLOCKS", "target": "payment_line", "value": digits,
        "title": "Linha digitável com blocos pandigitais",
        "description": (
            f"Os {count} blocos de 12 algarismos da linha impressa contêm, cada um, todos os "
            f"algarismos de 0 a 9{'' if double_zero else ', sem nenhum par 00'}. Para algarismos "
            f"aleatórios, a chance de um bloco ser pandigital é {scientific(block_probability)} e a "
            f"de {count} blocos, {scientific(probability)}. Linhas reais carregam valor, empresa e "
            "campo livre com zeros repetidos. Indício técnico de sequência composta, não de leitura."
        ),
        "detail": {
            "blocks": blocks, "pandigital_by_block": pandigital, "pandigital_blocks": count,
            "block_probability": block_probability, "random_probability": probability,
            "contains_double_zero": double_zero, "model": "algarismos independentes e uniformes",
        },
        "page_number": page_number, "bounds_ocr": bounds, "coordinate_system": "ocr_pixels",
        "source": source, "line_index": line_index,
        "nature": "estatística",
    }


def unique_digits_signal(kind: str, label: str, readings: Iterable[dict]) -> dict | None:
    """Primeiros 10 algarismos significativos = permutação de 0-9, em TODAS as leituras."""
    readings = [r for r in readings if r.get("value")]
    heads = {str(r["value"]).lstrip("0")[:10] for r in readings}
    if len(heads) != 1:
        return None
    head = heads.pop()
    if len(head) != 10 or set(head) != DIGITS:
        return None
    probability = unique_digits_probability()
    first = readings[0]
    values = sorted({str(r["value"]) for r in readings})
    return {
        "code": "UNIQUE_DIGITS_CODE", "target": kind, "value": head,
        "title": f"{label} com cada algarismo uma única vez",
        "description": (
            f"Os 10 primeiros algarismos significativos de {label.lower()} ({head}) usam cada algarismo "
            f"de 0 a 9 exatamente uma vez. Para algarismos aleatórios a chance é "
            f"{scientific(probability)}. Indício técnico de número composto à mão."
            + (" Vale para todas as leituras registradas do campo." if len(values) > 1 else "")
        ),
        "detail": {"head": head, "readings": values, "random_probability": probability},
        "page_number": first.get("page_number"), "bounds_ocr": _bounds(first),
        "coordinate_system": first.get("coordinate_system") or "ocr_pixels",
        "source": first.get("source"), "nature": "estatística",
    }


def _bounds(reading: dict) -> Any:
    region = reading.get("value_region")
    if isinstance(region, dict) and None not in (region.get(k) for k in ("left", "top", "width", "height")):
        return (region["left"], region["top"], region["width"], region["height"])
    return None
