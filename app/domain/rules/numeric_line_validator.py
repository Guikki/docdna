from __future__ import annotations

from typing import Iterable

from app.domain.models.numeric_line_validation import (
    NumericLineType,
    NumericLineValidation,
    NumericLineValidationStatus,
    NumericLineViolation as Violation,
)
from app.domain.models.printed_numeric_line import PrintedNumericLine
from app.domain.rules import febraban

_MODULE_LABEL = {"modulo_10": "módulo 10", "modulo_11": "módulo 11"}


class NumericLineValidator:
    """Validação determinística de linhas digitáveis.

    Regra violada ⇒ INVALID, com a lista de violações. INCONCLUSIVE fica
    restrito a sequências cuja estrutura não é reconhecível (comprimento fora
    do padrão, ou 48 dígitos sem prefixo 8 e sem a inscrição em 4 blocos).
    """

    @staticmethod
    def has_collection_header(content: str) -> bool:
        return (
            len(content) >= 3 and content.isascii() and content.isdecimal()
            and content[0] == "8" and content[1] in febraban.SEGMENTS
        )

    def validate(
        self,
        line: PrintedNumericLine,
        *,
        reference_barcodes: Iterable | None = None,
        payment_context: bool = False,
    ) -> NumericLineValidation:
        """Valida a linha.

        ``payment_context`` indica que o contexto visual (rótulo de pagamento ou
        ITF adjacente) já estabeleceu que a sequência é a linha de pagamento;
        nesse caso 48 dígitos são avaliados como arrecadação mesmo sem o
        prefixo 8 ou a inscrição em 4 blocos.
        """
        content = line.normalized_content
        digit_count = len(content)

        if getattr(line, "contextual_kind", None) == "concatenated_fields":
            return NumericLineValidation(
                line_index=line.line_index, normalized_content=content,
                line_type=NumericLineType.UNKNOWN,
                status=NumericLineValidationStatus.NOT_APPLICABLE,
                digit_count=digit_count, validation_method=None,
                valid_check_digits=0, total_check_digits=0,
                message="Campos identificadores concatenados por evidência posicional. "
                        "Observação preservada; validação de linha de pagamento não aplicável.",
            )

        if digit_count == 47:
            return self._validate_bank_slip(line)

        if digit_count == 48 and (
            payment_context or content.startswith("8")
            or febraban.has_four_block_shape(getattr(line, "raw_content", ""))
        ):
            return self._validate_collection_line(
                line, self.reference_collection_barcode(reference_barcodes),
            )

        return NumericLineValidation(
            line_index=line.line_index,
            normalized_content=content,
            line_type=NumericLineType.UNKNOWN,
            status=NumericLineValidationStatus.INCONCLUSIVE,
            digit_count=digit_count,
            validation_method=None,
            valid_check_digits=0,
            total_check_digits=0,
            message=(
                "A sequência de 48 dígitos não inicia com 8 e não foi impressa "
                "em quatro blocos de 12 dígitos; estrutura de linha não reconhecida."
                if digit_count == 48 else
                f"Comprimento de {digit_count} dígitos fora dos formatos "
                "reconhecidos de 47 ou 48 dígitos."
            ),
        )

    @staticmethod
    def reference_collection_barcode(barcodes: Iterable | None) -> febraban.CollectionBarcode | None:
        """Único ITF de arrecadação com DV geral íntegro no documento, se houver."""
        decoded = {}
        for barcode in barcodes or ():
            fmt = "".join(c for c in str(getattr(barcode, "format", "")).upper() if c.isalnum())
            if fmt not in {"ITF", "INTERLEAVED2OF5", "I2OF5"}:
                continue
            item = febraban.decompose_barcode(str(getattr(barcode, "content", "") or ""))
            if item is not None and item.general_dv_ok:
                decoded[item.content] = item
        return next(iter(decoded.values())) if len(decoded) == 1 else None

    def collection_line_from_barcode(self, content: str) -> str | None:
        """Reconstrói os quatro blocos de um código de arrecadação com DV geral íntegro."""
        return febraban.derive_line(content)

    def _validate_bank_slip(
        self,
        line: PrintedNumericLine,
    ) -> NumericLineValidation:
        content = line.normalized_content

        fields = [
            (content[0:9], int(content[9])),
            (content[10:20], int(content[20])),
            (content[21:31], int(content[31])),
        ]

        valid_check_digits = sum(
            self._modulo_10(field) == check_digit
            for field, check_digit in fields
        )

        status = (
            NumericLineValidationStatus.VALID
            if valid_check_digits == 3
            else NumericLineValidationStatus.INVALID
        )

        return NumericLineValidation(
            line_index=line.line_index,
            normalized_content=content,
            line_type=NumericLineType.BANK_SLIP,
            status=status,
            digit_count=47,
            validation_method="modulo_10",
            valid_check_digits=valid_check_digits,
            total_check_digits=3,
            message=(
                "Dígitos verificadores dos três campos da linha bancária conferem."
                if status == NumericLineValidationStatus.VALID
                else (
                    "A sequência possui 47 dígitos, mas um ou mais "
                    "dígitos verificadores dos campos são inválidos."
                )
            ),
            violations=(
                () if status == NumericLineValidationStatus.VALID
                else (Violation.BLOCK_CHECK_DIGITS.value,)
            ),
        )

    def _validate_collection_line(
        self,
        line: PrintedNumericLine,
        reference: febraban.CollectionBarcode | None,
    ) -> NumericLineValidation:
        content = line.normalized_content
        violations: list[Violation] = []
        reasons: list[str] = []

        if content[0] != "8":
            violations.append(Violation.FIRST_DIGIT_NOT_8)
            reasons.append(
                f'Começa com "{content[0]}", mas toda linha digitável de conta de '
                'consumo começa com "8".'
            )
        else:
            segment = content[1]
            if segment not in febraban.SEGMENTS:
                violations.append(Violation.SEGMENT_INVALID)
                reasons.append(
                    f'O segundo dígito ("{segment}") não corresponde a nenhum '
                    "segmento do padrão FEBRABAN."
                )
            elif reference is not None and segment != reference.segment:
                violations.append(Violation.SEGMENT_MISMATCH_ITF)
                reasons.append(
                    f'O segundo dígito ("{segment}") indica '
                    f"{febraban.SEGMENTS[segment].lower()}, incompatível com o código "
                    f'de barras (segmento "{reference.segment}", '
                    f"{(reference.segment_name or '').lower()})."
                )
            if content[2] not in febraban.VALUE_IDS:
                violations.append(Violation.VALUE_ID_INVALID)
                reasons.append(
                    f'O terceiro dígito ("{content[2]}") não existe no padrão '
                    "(valores válidos: 6, 7, 8 ou 9)."
                )

        by_module = {module: febraban.block_check_digits(content, module)
                     for module in febraban.MODULES}
        header_ok = not violations
        own_module = febraban.module_for_value_id(content[2]) if content[0] == "8" else None
        # D1: com cabeçalho íntegro vale o módulo da própria linha; senão o do ITF.
        module = own_module if header_ok else (reference.module if reference else own_module)

        if module is not None:
            valid_blocks = by_module[module]
            general_ok = febraban.general_check_digit_ok(content, module)
            valid_check_digits = valid_blocks + int(general_ok)
            total_check_digits = 5
            if valid_blocks < 4:
                violations.append(Violation.BLOCK_CHECK_DIGITS)
            if not general_ok:
                violations.append(Violation.GENERAL_CHECK_DIGIT)
            if header_ok and violations:
                reasons.append(
                    "A sequência possui formato de arrecadação, mas um ou mais "
                    "dígitos verificadores são inválidos."
                )
        else:
            valid_check_digits = 0
            total_check_digits = 0

        if not header_ok or (module is not None and by_module[module] < 4):
            principal = (
                f"{by_module[module]} de 4 conferem pelo {_MODULE_LABEL[module]}; "
                if module else ""
            )
            reasons.append(
                f"Dígitos verificadores de bloco: {principal}"
                f"módulo 10: {by_module['modulo_10']}/4, "
                f"módulo 11: {by_module['modulo_11']}/4."
            )

        status = (
            NumericLineValidationStatus.VALID if not violations
            else NumericLineValidationStatus.INVALID
        )
        return NumericLineValidation(
            line_index=line.line_index,
            normalized_content=content,
            line_type=NumericLineType.COLLECTION,
            status=status,
            digit_count=48,
            validation_method=module,
            valid_check_digits=valid_check_digits,
            total_check_digits=total_check_digits,
            message=(
                "Linha digitável de arrecadação estruturalmente válida."
                if status == NumericLineValidationStatus.VALID
                else " ".join(reasons)
            ),
            violations=tuple(v.value for v in violations),
            check_digits_by_module=by_module,
        )

    def _modulo_10(self, content: str) -> int:
        return febraban.modulo_10(content)

    def _modulo_11_collection(self, content: str) -> int:
        return febraban.modulo_11_collection(content)
