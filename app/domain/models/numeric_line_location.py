from dataclasses import dataclass


@dataclass(frozen=True)
class NumericLineLocation:
    line_index: int
    page_number: int | None
    matched_content: str | None

    left: int | None
    top: int | None
    width: int | None
    height: int | None

    confidence: float | None

    source_image_path: str | None
    annotated_image_path: str | None

    located: bool
    message: str
    minimum_token_confidence: float | None = None
    # Natureza da sequência (ex.: "concatenated_fields" = campos cadastrais
    # lidos em sequência, não linha digitável). Só descreve; não altera validação.
    contextual_kind: str | None = None
