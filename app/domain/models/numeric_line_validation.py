from dataclasses import dataclass, field
from enum import Enum


class NumericLineType(str, Enum):
    BANK_SLIP = "bank_slip"
    COLLECTION = "collection"
    UNKNOWN = "unknown"


class NumericLineValidationStatus(str, Enum):
    VALID = "valid"
    # Regra determinística violada (cabeçalho, segmento, DVs). Nunca "inconclusiva".
    INVALID = "invalid"
    # Reservado à leitura incompleta/ilegível ou estrutura não reconhecida.
    INCONCLUSIVE = "inconclusive"
    NOT_APPLICABLE = "not_applicable"


class NumericLineViolation(str, Enum):
    FIRST_DIGIT_NOT_8 = "FIRST_DIGIT_NOT_8"
    SEGMENT_INVALID = "SEGMENT_INVALID"
    SEGMENT_MISMATCH_ITF = "SEGMENT_MISMATCH_ITF"
    VALUE_ID_INVALID = "VALUE_ID_INVALID"
    BLOCK_CHECK_DIGITS = "BLOCK_CHECK_DIGITS"
    GENERAL_CHECK_DIGIT = "GENERAL_CHECK_DIGIT"


@dataclass(frozen=True)
class NumericLineValidation:
    line_index: int
    normalized_content: str
    line_type: NumericLineType
    status: NumericLineValidationStatus
    digit_count: int
    validation_method: str | None
    valid_check_digits: int
    total_check_digits: int
    message: str
    # Códigos de NumericLineViolation, na ordem em que foram verificados.
    violations: tuple[str, ...] = ()
    # DVs de bloco que conferem em cada módulo: {"modulo_10": n, "modulo_11": n}.
    check_digits_by_module: dict[str, int] = field(default_factory=dict)
