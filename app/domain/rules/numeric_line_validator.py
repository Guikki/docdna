from app.domain.models.numeric_line_validation import (
    NumericLineType,
    NumericLineValidation,
    NumericLineValidationStatus,
)
from app.domain.models.printed_numeric_line import PrintedNumericLine
from app.domain.rules.numeric_line_converter import NumericLineConverter


class NumericLineValidator:

    @staticmethod
    def has_collection_header(content: str) -> bool:
        return (
            len(content) >= 3 and content.isascii() and content.isdecimal()
            and content[0] == "8" and content[1] in "12345679"
        )

    def validate(
        self,
        line: PrintedNumericLine,
    ) -> NumericLineValidation:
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

        if digit_count == 48 and content.startswith("8"):
            return self._validate_collection_line(line)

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
                "A sequência de 48 dígitos não inicia com 8, "
                "prefixo do formato de arrecadação reconhecido."
                if digit_count == 48 else
                f"Comprimento de {digit_count} dígitos fora dos formatos "
                "reconhecidos de 47 ou 48 dígitos."
            ),
        )

    def collection_line_from_barcode(self, content: str) -> str | None:
        """Reconstrói os quatro blocos de um código de arrecadação com DV geral íntegro."""
        if (
            len(content) != 44 or not self.has_collection_header(content)
            or content[2] not in "6789"
        ):
            return None
        calculator = self._modulo_10 if content[2] in "67" else self._modulo_11_collection
        if calculator(content[:3] + content[4:]) != int(content[3]):
            return None
        blocks = [content[start:start + 11] for start in range(0, 44, 11)]
        return "".join(block + str(calculator(block)) for block in blocks)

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
        )

    def _validate_collection_line(
        self,
        line: PrintedNumericLine,
    ) -> NumericLineValidation:
        content = line.normalized_content
        reference_digit = content[2]

        if not self.has_collection_header(content):
            return NumericLineValidation(
                line_index=line.line_index,
                normalized_content=content,
                line_type=NumericLineType.COLLECTION,
                status=NumericLineValidationStatus.INCONCLUSIVE,
                digit_count=48,
                validation_method=None,
                valid_check_digits=0,
                total_check_digits=0,
                message="O cabeçalho de arrecadação contém um segmento ou caracteres não reconhecidos.",
            )

        if reference_digit in {"6", "7"}:
            validation_method = "modulo_10"
            calculator = self._modulo_10
        elif reference_digit in {"8", "9"}:
            validation_method = "modulo_11_collection"
            calculator = self._modulo_11_collection
        else:
            return NumericLineValidation(
                line_index=line.line_index,
                normalized_content=content,
                line_type=NumericLineType.COLLECTION,
                status=NumericLineValidationStatus.INCONCLUSIVE,
                digit_count=48,
                validation_method=None,
                valid_check_digits=0,
                total_check_digits=0,
                message=(
                    "A sequência possui 48 dígitos e começa com 8, "
                    "mas o identificador de referência é desconhecido."
                ),
            )

        blocks = [
            content[0:12],
            content[12:24],
            content[24:36],
            content[36:48],
        ]

        valid_check_digits = 0

        for block in blocks:
            data = block[:11]
            check_digit = int(block[11])

            if calculator(data) == check_digit:
                valid_check_digits += 1

        barcode_data = NumericLineConverter.collection_barcode_data(content)
        has_general_check_digit = self.collection_line_from_barcode(barcode_data) is not None
        valid_check_digits += has_general_check_digit

        status = (
            NumericLineValidationStatus.VALID
            if valid_check_digits == 5
            else NumericLineValidationStatus.INVALID
        )

        return NumericLineValidation(
            line_index=line.line_index,
            normalized_content=content,
            line_type=NumericLineType.COLLECTION,
            status=status,
            digit_count=48,
            validation_method=validation_method,
            valid_check_digits=valid_check_digits,
            total_check_digits=5,
            message=(
                "Linha digitável de arrecadação estruturalmente válida."
                if status == NumericLineValidationStatus.VALID
                else (
                    "A sequência possui formato de arrecadação, mas um "
                    "ou mais dígitos verificadores são inválidos."
                )
            ),
        )

    def _modulo_10(self, content: str) -> int:
        total = 0
        multiplier = 2

        for digit_character in reversed(content):
            result = int(digit_character) * multiplier

            if result > 9:
                result = (result // 10) + (result % 10)

            total += result
            multiplier = 1 if multiplier == 2 else 2

        remainder = total % 10

        return 0 if remainder == 0 else 10 - remainder

    def _modulo_11_collection(self, content: str) -> int:
        total = 0
        multiplier = 2

        for digit_character in reversed(content):
            total += int(digit_character) * multiplier
            multiplier += 1

            if multiplier > 9:
                multiplier = 2

        remainder = total % 11

        if remainder in {0, 1}:
            return 0

        if remainder == 10:
            return 1

        return 11 - remainder
