from __future__ import annotations

import re
import unicodedata
from dataclasses import replace
from math import isfinite
from statistics import median

from app.domain.detectors.base_detector import BaseDetector
from app.domain.evidence.evidence import Evidence, EvidenceSeverity
from app.domain.models.analysis_context import AnalysisContext
from app.domain.models.barcode_line_comparison import (
    BarcodeLineComparison,
    BarcodeLineComparisonStatus,
    visual_observation_key,
)
from app.domain.models.numeric_line_validation import (
    NumericLineType,
    NumericLineValidationStatus,
    NumericLineViolation,
)
from app.domain.readers.ocr_reader import OcrReader
from app.domain.rules import febraban
from app.domain.rules.numeric_line_converter import NumericLineConverter
from app.domain.rules.numeric_line_validator import NumericLineValidator
from app.domain.services.native_numeric_line_corrobator import (
    NativeNumericLineCorroborator,
)


class BarcodeNumericLineDetector(BaseDetector):
    """Compara leituras localizadas e mantém o resultado normativo da linha."""

    # A classificação contextual é independente da comparação com ITF.
    # Limiares usam coordenadas da renderização OCR (Matrix(2, 2)).
    _MIN_LOCATION_CONFIDENCE = 0.80
    _MIN_LABEL_CONFIDENCE = 0.80
    _MAX_LABEL_HORIZONTAL_GAP = 100
    _MAX_LABEL_VERTICAL_GAP = 75
    _MAX_LABEL_TOKEN_GAP = 55
    _MAX_LABEL_TOKEN_CENTER_DELTA = 24

    # Rótulos intencionalmente específicos: "conta", "fatura" e "valor"
    # não identificam por si só uma linha digitável para pagamento.
    _PAYMENT_LABEL = re.compile(
        r"\blinha\s+(?:digitavel|para\s+(?:o\s+)?pagamento|"
        r"de\s+pagamento)\b|\bcodigo\s+digitavel\b"
    )

    # Violações de cabeçalho: a linha não se declara arrecadação, então o
    # vínculo com o ITF exige a segmentação impressa em quatro blocos.
    _HEADER_VIOLATIONS = frozenset({
        NumericLineViolation.FIRST_DIGIT_NOT_8.value,
        NumericLineViolation.SEGMENT_INVALID.value,
        NumericLineViolation.VALUE_ID_INVALID.value,
    })

    _ITF_FORMATS = frozenset({
        "ITF",
        "INTERLEAVED2OF5",
        "I2OF5",
    })

    def classify_candidates(self, context: AnalysisContext) -> list:
        """Descreve suporte contextual; não modifica VALID/INVALID/MISMATCH."""
        validations = {v.line_index: v for v in context.numeric_line_validations}
        result = []
        for line in context.printed_numeric_lines:
            if getattr(line, "contextual_kind", None) == "concatenated_fields":
                result.append(line)
                continue
            validation = validations.get(line.line_index)
            observed_location = next((loc for loc in context.numeric_line_locations
                                      if loc.line_index == line.line_index), None)
            trusted = self._unique_trusted_location(context, validation) if validation else None
            ambiguous = trusted is not None and self._has_conflicting_reading(context, validation, trusted)
            supported = False
            four_block_itf = (
                not ambiguous and self._four_blocks_with_single_itf(context, line, observed_location)
            )
            if trusted is not None and not ambiguous:
                supported = (
                    validation.status == NumericLineValidationStatus.VALID
                    or self._nearby_payment_label_confidence(context=context, location=trusted) is not None
                    or self._nearby_itf_geometry_confidence(
                        context=context, location=trusted, validation=validation,
                    ) is not None
                )
            supported = supported or four_block_itf
            result.append(replace(
                line,
                contextual_kind=("ambiguous_numeric_sequence" if ambiguous else
                                 "payment_line_candidate" if supported else "unresolved_numeric_sequence"),
                contextual_metadata={
                    "reason": ("Há leituras divergentes sobrepostas na região."
                               if ambiguous else
                               "Formato/contexto de pagamento e localização confiável; vínculo não confirmado."
                               if supported and trusted is not None else
                               "Quatro blocos de 12 dígitos impressos na página de um único ITF de 44 dígitos."
                               if supported else "Suporte contextual ou confiança insuficientes; observação inconclusiva."),
                    "page_number": getattr(observed_location, "page_number", None),
                    "confidence_ocr_percent": getattr(observed_location, "confidence", None),
                    "bounds_ocr_pixels": self._valid_rectangle(observed_location)
                    if observed_location is not None else None,
                    "source": line.source,
                    "association_status": ("AMBIGUOUS" if ambiguous else
                                           "CONTEXTUAL_NOT_PROVEN" if supported else "UNRESOLVED"),
                },
            ))
        return result

    def _four_blocks_with_single_itf(self, context, line, location) -> bool:
        """48 dígitos impressos em 4 blocos de 12 e um único ITF de 44 dígitos na página."""
        if location is None or getattr(location, "located", None) is not True:
            return False
        raw = getattr(line, "raw_content", "")
        if not febraban.has_four_block_shape(raw) or self._normalize_digits(raw) != line.normalized_content:
            return False
        page = getattr(location, "page_number", None)
        return len({b.content for b in self._payment_barcodes_on_page(context=context, page_number=page)}) == 1

    def analyze(
        self, context: AnalysisContext, *, comparisons: list[BarcodeLineComparison] | None = None,
    ) -> list[Evidence]:
        if comparisons is None:
            comparisons = self.compare(context, include_observations=False)
        evidences: list[Evidence] = []
        seen_observations = set()

        for comparison in comparisons:
            if comparison.status == BarcodeLineComparisonStatus.MATCH:
                evidences.append(
                    Evidence(
                        code="BARCODE_LINE_MATCH",
                        title=(
                            "Código de barras e linha digitável "
                            "correspondentes"
                        ),
                        description=comparison.message,
                        severity=EvidenceSeverity.INFO,
                        detector=self.__class__.__name__,
                        confidence=1.0,
                    )
                )

            elif comparison.status == BarcodeLineComparisonStatus.MISMATCH:
                key = visual_observation_key(comparison)
                if key is not None:
                    if key in seen_observations:
                        continue
                    seen_observations.add(key)
                evidences.append(
                    Evidence(
                        code="BARCODE_LINE_MISMATCH",
                        title=(
                            "Divergência entre código de barras "
                            "e linha digitável"
                        ),
                        description=self._traceable_description(comparison),
                        severity=EvidenceSeverity.HIGH,
                        detector=self.__class__.__name__,
                        confidence=1.0,
                        evidence_details=comparison.evidence_details,
                    )
                )

            elif comparison.status == BarcodeLineComparisonStatus.OBSERVED_MISMATCH:
                key = visual_observation_key(comparison)
                if key is not None:
                    if key in seen_observations:
                        continue
                    seen_observations.add(key)
                evidences.append(Evidence(
                    code="BARCODE_LINE_OBSERVED_MISMATCH",
                    title="Incompatibilidade observada entre linha impressa e ITF",
                    description=self._traceable_description(comparison),
                    severity=EvidenceSeverity.INFO,
                    detector=self.__class__.__name__,
                    confidence=None,
                    evidence_details=comparison.evidence_details,
                ))

        # Linhas com estrutura inválida possuem um achado próprio.
        evidences.extend(self._contextual_invalid_line_evidences(context))
        return evidences

    @staticmethod
    def _traceable_description(comparison) -> str:
        if not comparison.evidence_details:
            return comparison.message
        return (
            f"{comparison.message} Linha impressa: {comparison.printed_numeric_line}. "
            f"ITF: {comparison.detected_barcode}. {comparison.provenance or ''} "
            f"{comparison.evidence_details.get('reference', '')}"
        ).strip()

    def compare(
        self,
        context: AnalysisContext,
        *,
        include_observations: bool = True,
    ) -> list[BarcodeLineComparison]:
        converter = NumericLineConverter()
        comparisons: list[BarcodeLineComparison] = []

        for validation in context.numeric_line_validations:
            if not include_observations and validation.status != NumericLineValidationStatus.VALID:
                continue
            if validation.status == NumericLineValidationStatus.NOT_APPLICABLE:
                comparisons.append(replace(
                    self._inconclusive(
                        validation=validation, converted_barcode=None, message=validation.message,
                    ),
                    status=BarcodeLineComparisonStatus.NOT_APPLICABLE,
                ))
                continue

            literal_caption = self._is_literal_caption(validation)
            location = (
                self._unique_matching_location(context, validation)
                if literal_caption else
                self._unique_trusted_location(context, validation, require_all_tokens=True)
            )
            if location is not None and self._has_conflicting_reading(context, validation, location):
                comparisons.append(self._inconclusive(
                    validation=validation,
                    converted_barcode=None,
                    message=f"Leitura ambígua na mesma região. {validation.message}",
                ))
                continue
            if validation.status != NumericLineValidationStatus.VALID:
                observation = self._compare_linked_collection(context, validation, location)
                if observation is not None:
                    comparisons.append(observation)
                    continue
                limitation = (
                    " O confronto literal exige leitura integral dos quatro blocos "
                    "e associação visual inequívoca a um ITF com DV geral válido."
                    if literal_caption else ""
                )
                comparisons.append(
                    self._inconclusive(
                        validation=validation,
                        converted_barcode=None,
                        message=(
                            "A comparação exige padrão comparável e vínculo suficiente. "
                            + (getattr(validation, "message", "") or "")
                            + limitation
                        ).rstrip(),
                    )
                )
                continue

            converted_barcode = converter.convert_to_barcode(validation)
            if not converted_barcode:
                comparisons.append(
                    self._inconclusive(
                        validation=validation,
                        converted_barcode=None,
                        message=(
                            "A linha digitável foi validada, mas não "
                            "pôde ser convertida em código de pagamento."
                        ),
                    )
                )
                continue

            if location is None:
                comparisons.append(
                    self._inconclusive(
                        validation=validation,
                        converted_barcode=converted_barcode,
                        message=(
                            "Não foi possível localizar uma leitura inequívoca da linha "
                            "digitável com segurança. A comparação com "
                            "códigos de outras páginas não é conclusiva."
                        ),
                    )
                )
                continue
            page_number = location.page_number

            candidates = self._payment_barcodes_on_page(
                context=context,
                page_number=page_number,
            )
            if not candidates:
                comparisons.append(
                    self._inconclusive(
                        validation=validation,
                        converted_barcode=converted_barcode,
                        message=(
                            f"Nenhum código de barras de pagamento ITF foi "
                            f"identificado na página {page_number} da linha "
                            "digitável."
                        ),
                    )
                )
                continue

            multiple_contents = len({barcode.content for barcode in candidates}) > 1
            selected_barcode = next(
                (barcode for barcode in candidates if self._barcode_rectangle(barcode, page_number)),
                None,
            )
            if multiple_contents:
                selected_barcode = self._unique_nearby_itf(
                    location, candidates, require_all_positions=True,
                )
            if selected_barcode is None or (
                multiple_contents and selected_barcode.content != converted_barcode
            ):
                comparisons.append(
                    self._inconclusive(
                        validation=validation,
                        converted_barcode=converted_barcode,
                        message=(
                            f"A página {page_number} tem ITFs sem posição verificável ou sem "
                            "pareamento visual inequívoco com a linha."
                        ),
                    )
                )
                continue

            detected_content = selected_barcode.content

            if detected_content == converted_barcode:
                if (
                    validation.line_type == NumericLineType.COLLECTION
                    and NumericLineValidator().collection_line_from_barcode(detected_content) is None
                ):
                    comparisons.append(self._inconclusive(
                        validation=validation,
                        converted_barcode=converted_barcode,
                        message="O ITF coincidente não satisfaz o cabeçalho e o DV geral de arrecadação.",
                    ))
                    continue
                status = BarcodeLineComparisonStatus.MATCH
                message = (
                    f"Na página {page_number}, o conteúdo da linha "
                    "digitável corresponde ao código ITF detectado."
                )
                if multiple_contents:
                    message += " O vínculo visual apontou apenas para esse conteúdo na página."
            else:
                linked = self._compare_linked_collection(context, validation, location)
                comparisons.append(linked or self._inconclusive(
                    validation=validation,
                    converted_barcode=converted_barcode,
                    message="Os conteúdos diferem. Vínculo visual ou padrão comparável insuficiente.",
                ))
                continue

            comparisons.append(
                BarcodeLineComparison(
                    line_index=validation.line_index,
                    barcode_index=selected_barcode.barcode_index,
                    line_type=validation.line_type.value,
                    printed_numeric_line=validation.normalized_content,
                    converted_barcode=converted_barcode,
                    detected_barcode=selected_barcode.content,
                    status=status,
                    message=message,
                    **self._comparison_evidence(
                        context, validation, location, selected_barcode,
                        rule=(
                            "Arrecadação 48 × 44: DVs dos blocos e DV geral, com igualdade de conteúdo"
                            if validation.line_type == NumericLineType.COLLECTION else
                            "Boleto 47 × 44: DVs dos campos, reordenação e igualdade de conteúdo"
                        ),
                    ),
                )
            )

        return comparisons

    @staticmethod
    def _is_literal_caption(validation) -> bool:
        content = validation.normalized_content
        return (
            validation.status != NumericLineValidationStatus.VALID
            and validation.line_type in (NumericLineType.UNKNOWN, NumericLineType.COLLECTION)
            and len(content) == 48 and not content.startswith("8")
        )

    def _header_unrecognized(self, validation) -> bool:
        return (
            validation.status == NumericLineValidationStatus.INCONCLUSIVE
            or bool(self._HEADER_VIOLATIONS & set(getattr(validation, "violations", ()) or ()))
        )

    def _compare_linked_collection(self, context, validation, location):
        content = validation.normalized_content
        if location is None or len(content) != 48:
            return None
        literal_caption = self._is_literal_caption(validation)
        if not literal_caption and not (
            validation.line_type == NumericLineType.COLLECTION
            and NumericLineValidator.has_collection_header(content)
        ):
            return None
        has_label = self._nearby_payment_label_confidence(context=context, location=location) is not None
        if not has_label or self._header_unrecognized(validation):
            # Sem rótulo ou regra de DV, a segmentação impressa fornece a
            # evidência do arranjo em quatro blocos de arrecadação.
            line = self._printed_line(context, validation.line_index)
            raw = getattr(line, "raw_content", "").strip()
            if (
                not re.fullmatch(r"[0-9]{11}[.-]?[0-9](?:[ \t]+[0-9]{11}[.-]?[0-9]){3}", raw)
                or self._normalize_digits(raw) != validation.normalized_content
            ):
                return None

        # Exige um único ITF de 44 dígitos e a configuração visual de linha acima das barras.
        candidates = self._payment_barcodes_on_page(
            context=context, page_number=location.page_number,
        )
        if len(candidates) != 1:
            return None
        barcode = self._unique_nearby_itf(location, candidates, require_all_positions=True)
        if barcode is None:
            return None
        box = barcode.location.bounding_box
        if not self._aligned_above_barcode(location, box):
            return None
        if not literal_caption and not has_label and not self._is_direct_barcode_caption(location, box):
            return None
        if any(
            other.line_index != validation.line_index
            and other.page_number == location.page_number
            and other.located
            and len(self._normalize_digits(other.matched_content or "")) in (47, 48)
            and self._normalize_digits(other.matched_content or "") != validation.normalized_content
            and self._aligned_above_barcode(other, box)
            for other in context.numeric_line_locations
        ):
            return None

        reconstructed = NumericLineValidator().collection_line_from_barcode(barcode.content)
        if reconstructed is None or reconstructed == validation.normalized_content:
            return None
        caption_support = None
        if literal_caption:
            caption_support = self._verified_caption_support(context, location, barcode, content)
            if caption_support is None:
                return None
        normative = validation.status == NumericLineValidationStatus.VALID
        distance = febraban.positional_distance(content, barcode.content)
        # Critério aprovado (DIAGNOSTICO S3): ITF com DV geral íntegro, linha lida
        # integralmente com suporte confiável, associação única e distância ≥ 1.
        # A validade da linha impressa não entra: inválida e diferente é o caso mais forte.
        confirmed = normative or (distance is not None and distance >= 1)
        rule = "Arrecadação 48 × 44: DV geral do ITF e reconstrução dos quatro blocos com DVs"
        if self._header_unrecognized(validation):
            rule += ". Confronto observacional por segmentação impressa em quatro blocos"
        association = (
            "Vínculo visual por rótulo de pagamento e alinhamento com o único ITF de 44 dígitos"
            if has_label else
            "Vínculo visual por quatro blocos centralizados imediatamente acima do único ITF de 44 dígitos"
        )
        if literal_caption:
            rule = (
                "Comparação literal da inscrição impressa com os quatro blocos derivados do ITF "
                "de arrecadação após verificar seu DV geral"
            )
            association = (
                f"Quatro blocos {caption_support}, ancorados à esquerda imediatamente acima "
                "do único ITF de 44 dígitos, com faixa livre entre os elementos"
            )
        return BarcodeLineComparison(
            line_index=validation.line_index,
            barcode_index=barcode.barcode_index,
            line_type=validation.line_type.value,
            printed_numeric_line=validation.normalized_content,
            converted_barcode=NumericLineConverter().convert_to_barcode(validation),
            detected_barcode=barcode.content,
            status=(BarcodeLineComparisonStatus.MISMATCH if confirmed
                    else BarcodeLineComparisonStatus.OBSERVED_MISMATCH),
            message=(
                f"Linha localizada no conjunto visual de pagamento difere dos blocos derivados "
                f"do ITF (página {location.page_number})"
                + (f" em {distance} de 44 posições" if distance else "")
                + f". Linha derivada: {reconstructed}. {validation.message}"
            ),
            **self._comparison_evidence(
                context, validation, location, barcode,
                rule=f"{rule}. {association}",
                reading_support=caption_support,
            ),
        )

    def _verified_caption_support(self, context, location, barcode, content: str) -> str | None:
        """Vincula uma inscrição sem cabeçalho reconhecido pelas caixas da própria linha."""
        left, top, right, bottom = self._valid_rectangle(location)
        bar_left, bar_top, bar_right, _ = self._barcode_rectangle(barcode, location.page_number)
        if right > bar_right or right - left < 0.85 * (bar_right - bar_left):
            return None

        candidates = []
        adjacent_numeric_tokens = []
        for token in getattr(context, "ocr_text_boxes", []) or []:
            if token.page_number != location.page_number:
                continue
            rect = self._valid_rectangle(token)
            if rect is None or not token.text.strip():
                continue
            x0, y0, x1, y1 = rect
            if x0 < bar_right and x1 > bar_left and bottom < (y0 + y1) / 2 < bar_top:
                return None
            if left <= x0 and x1 <= right and top <= y0 and y1 <= bottom:
                candidates.append((rect, token))
            elif (x1 <= left or x0 >= right) and re.fullmatch(r"[0-9][0-9.-]*", token.text.strip()):
                adjacent_numeric_tokens.append(rect)
        candidates.sort(key=lambda entry: entry[0][0])
        expected = [content[start:start + 12] for start in range(0, 48, 12)]
        if len(candidates) != len(expected):
            return None
        for (rect, token), block in zip(candidates, expected):
            text = token.text.strip()
            if not (
                re.fullmatch(r"[0-9]{11}[.-]?[0-9]", text)
                and self._normalize_digits(text) == block
            ):
                return None
        if not all(
            0 < b[0] - a[2] <= min(a[2] - a[0], b[2] - b[0])
            for (a, _), (b, _) in zip(candidates, candidates[1:])
        ):
            return None
        rectangles = tuple(rect for rect, _ in candidates)
        # Uma caixa pode incluir ruído acima ou abaixo dos glifos da linha.
        # A faixa comum impede aceitar caixas de linhas distintas.
        row_top = max(rect[1] for rect in rectangles)
        row_bottom = min(rect[3] for rect in rectangles)
        height = median(rect[3] - rect[1] for rect in rectangles)
        if not (
            row_bottom - row_top >= 0.75 * height
            and 0 <= left - bar_left <= 1.5 * height
            and 0 <= bar_top - row_bottom <= 1.5 * height
        ):
            return None
        # Um recorte por bloco pode omitir um token da própria inscrição.
        if any(
            max(left - x1, x0 - right) <= height
            and min(y1, row_bottom) - max(y0, row_top) >= 0.5 * min(y1 - y0, row_bottom - row_top)
            for x0, y0, x1, y1 in adjacent_numeric_tokens
        ):
            return None
        confidence_values = [
            location.confidence, getattr(location, "minimum_token_confidence", None),
            *(token.confidence for _, token in candidates),
        ]
        if all(isinstance(value, (int, float)) and 80 <= value <= 100
               for value in confidence_values):
            return "OCR de alta confiança"
        if NativeNumericLineCorroborator().confirms(
            pdf_path=str(getattr(context, "saved_path", "") or ""),
            page_number=location.page_number,
            expected_digits=content,
            ocr_left=location.left,
            ocr_top=location.top,
            ocr_width=location.width,
            ocr_height=location.height,
            ocr_block_rectangles=rectangles,
        ):
            return "corroborados individualmente pelo texto nativo na mesma posição"
        return self._localized_ocr_caption_support(
            context, location, rectangles, expected, bar_top, (row_top, row_bottom),
        )

    def _localized_ocr_caption_support(
        self, context, location, rectangles, expected, bar_top, row_band,
    ) -> str | None:
        source = getattr(context, "saved_path", None)
        if not source:
            return None
        try:
            passes = OcrReader().read_caption_passes(
                source, location.page_number, rectangles, bar_top,
            )
        except (OSError, RuntimeError, ValueError):
            return None
        if len(passes) != 2:
            return None
        minima = []
        for boxes in passes:
            if len(boxes) != len(expected):
                return None
            for box, original, block in zip(boxes, rectangles, expected):
                rect = self._valid_rectangle(box)
                if (
                    rect is None or box.page_number != location.page_number
                    or not re.fullmatch(r"[0-9]{11}[.-]?[0-9]", box.text.strip())
                    or self._normalize_digits(box.text) != block
                    or not isfinite(box.confidence) or not 80 <= box.confidence <= 100
                ):
                    return None
                x0, y0, x1, y1 = rect
                a, _, c, _ = original
                b, d = row_band
                if (
                    min(x1, c) - max(x0, a) < 0.8 * max(x1 - x0, c - a)
                    or min(y1, d) - max(y0, b) < 0.5 * max(y1 - y0, d - b)
                ):
                    return None
            minima.append(min(box.confidence for box in boxes))
        return (
            "relidos com OCR por bloco 4× (PSM 8) e 5× (PSM 13), "
            f"com mínimos por token de {minima[0]:g}/100 e {minima[1]:g}/100 "
            "(mesmo motor, sujeito a repetir o mesmo erro de leitura)"
        )

    def _is_direct_barcode_caption(self, location, box) -> bool:
        left, top, right, bottom = self._valid_rectangle(location)
        itf_left, itf_top = float(box.x) * 2, float(box.y) * 2
        itf_width = float(box.width) * 2
        left_margin = left - itf_left
        right_margin = itf_left + itf_width - right
        line_height = bottom - top
        return (
            min(left_margin, right_margin) >= 0
            and abs(left_margin - right_margin) <= line_height
            and right - left >= 0.85 * itf_width
            and 0 <= itf_top - bottom <= 1.5 * line_height
        )

    def _aligned_above_barcode(self, location, box) -> bool:
        rect = self._valid_rectangle(location)
        if rect is None:
            return False
        x, y, width = float(box.x) * 2, float(box.y) * 2, float(box.width) * 2
        left, _, right, bottom = rect
        overlap = min(right, x + width) - max(left, x)
        return 0 <= y - bottom <= 60 and overlap >= 0.8 * min(right - left, width)

    def _has_conflicting_reading(self, context, validation, location) -> bool:
        left, top, right, bottom = self._valid_rectangle(location)
        for other in context.numeric_line_locations:
            if other.line_index == validation.line_index or other.page_number != location.page_number:
                continue
            rect = self._valid_rectangle(other)
            if rect is None:
                continue
            x1, y1, x2, y2 = rect
            overlap_x = min(right, x2) - max(left, x1)
            overlap_y = min(bottom, y2) - max(top, y1)
            if (
                overlap_x >= 0.5 * min(right - left, x2 - x1)
                and overlap_y >= 0.5 * min(bottom - top, y2 - y1)
                and self._normalize_digits(other.matched_content or "") != validation.normalized_content
            ):
                return True
        return False

    def _comparison_evidence(self, context, validation, location, barcode, *, rule: str, reading_support=None):
        line = self._printed_line(context, validation.line_index)
        box = getattr(getattr(barcode, "location", None), "bounding_box", None)
        confidence = getattr(location, "confidence", None)
        weakest_token = getattr(location, "minimum_token_confidence", None)
        support = reading_support or (
            "corroboração posicional em texto nativo"
            if self._normalize_confidence(confidence) < self._MIN_LOCATION_CONFIDENCE
            or (weakest_token is not None and self._normalize_confidence(weakest_token) < self._MIN_LOCATION_CONFIDENCE)
            else "leitura OCR localizada"
        )
        digest = getattr(context, "sha256", None)
        line_bounds = self._valid_rectangle(location)
        itf_bounds = (box.x, box.y, box.width, box.height) if box else None
        reference = f"{digest or 'sem-sha256'}:linha:{validation.line_index}:itf:{barcode.barcode_index}"
        provenance = (
            f"PDF SHA-256: {digest or ''}. Página {barcode.page_number}. "
            f"Linha bruta ({getattr(line, 'source', 'origem não registrada')}): "
            f"{getattr(line, 'raw_content', validation.normalized_content)}. "
            f"Recorte OCR (x1, y1, x2, y2 em pixels 2×): {line_bounds}. "
            f"Confiança OCR: {confidence}. Menor confiança por token: {weakest_token}. "
            f"Suporte à leitura: {support}. "
            f"{barcode.format} (x, y, largura, altura em pontos PDF): "
            f"{itf_bounds}. "
            f"Regra aplicada: {rule}."
        )
        return {
            "provenance": provenance,
            "evidence_details": {
                "reference": reference,
                "pdf_sha256": digest,
                "page": barcode.page_number,
                "barcode_format": barcode.format,
                "line_source": getattr(line, "source", None),
                "line_bounds_ocr": line_bounds,
                "itf_bounds_pdf": itf_bounds,
                "ocr_confidence": confidence,
                "ocr_minimum_confidence": weakest_token,
                "reading_support": support,
                "technical_rule": rule,
                "normative_status": validation.status.value,
                **self._derivation_details(context, validation, barcode),
            },
        }

    def _derivation_details(self, context, validation, barcode) -> dict:
        """Distância posicional e linha derivada do ITF (arrecadação 48 × 44)."""
        content = validation.normalized_content
        derived = febraban.derive_line(str(getattr(barcode, "content", "") or ""))
        if derived is None or len(content) != 48:
            return {}
        line_data = febraban.line_barcode_data(content)
        return {
            "positional_distance": febraban.positional_distance(content, barcode.content),
            "differing_positions": [
                index + 1 for index, (a, b) in enumerate(zip(line_data, barcode.content)) if a != b
            ],
            "derived_line": derived,
            "derived_line_found_in_document": self._digits_in_document(context, derived),
            "line_violations": list(getattr(validation, "violations", ()) or ()),
            "check_digits_by_module": dict(getattr(validation, "check_digits_by_module", {}) or {}),
        }

    def _digits_in_document(self, context, digits: str) -> bool:
        """A sequência aparece em alguma leitura (linhas, texto nativo ou OCR)?"""
        if any(getattr(line, "normalized_content", None) == digits
               for line in getattr(context, "printed_numeric_lines", None) or ()):
            return True
        for source in (getattr(context, "native_text", None), getattr(context, "ocr", None)):
            text = getattr(source, "content", "") or ""
            if digits in self._normalize_digits(text):
                return True
        return False

    def _printed_line(self, context, line_index):
        return next((item for item in getattr(context, "printed_numeric_lines", [])
                     if item.line_index == line_index), None)

    def _inconclusive(
        self,
        *,
        validation,
        converted_barcode: str | None,
        message: str,
    ) -> BarcodeLineComparison:
        return BarcodeLineComparison(
            line_index=validation.line_index,
            barcode_index=None,
            line_type=validation.line_type.value,
            printed_numeric_line=validation.normalized_content,
            converted_barcode=converted_barcode,
            detected_barcode=None,
            status=BarcodeLineComparisonStatus.INCONCLUSIVE,
            message=message,
        )

    def _payment_barcodes_on_page(
        self,
        *,
        context: AnalysisContext,
        page_number: int,
    ) -> list:
        return [
            barcode
            for barcode in context.barcodes
            if getattr(barcode, "page_number", None) == page_number
            and self._is_payment_barcode(
                content=getattr(barcode, "content", ""),
                barcode_format=getattr(barcode, "format", None),
            )
        ]

    def _find_compatible_barcode(
        self,
        converted_barcode: str | None,
        context: AnalysisContext,
        page_number: int | None = None,
    ):
        """Busca apenas ITF na página conhecida (compatibilidade interna)."""
        if not converted_barcode or page_number is None:
            return None
        for barcode in self._payment_barcodes_on_page(
            context=context,
            page_number=page_number,
        ):
            if self._normalize_digits(barcode.content) == converted_barcode:
                return barcode
        return None

    def _is_payment_barcode(
        self,
        content: str,
        barcode_format: str | None = None,
    ) -> bool:
        """Reconhece apenas códigos ITF com 44 dígitos decodificados."""
        format_name = str(barcode_format or "").strip().upper()
        format_name = format_name.rsplit(".", 1)[-1]
        format_name = "".join(
            char for char in format_name if char.isalnum()
        )
        if format_name not in self._ITF_FORMATS:
            return False

        return len(content) == 44 and content.isascii() and content.isdecimal()

    def _normalize_digits(self, content: str) -> str:
        return "".join(
            character
            for character in content
            if character.isdigit()
        )

    def _contextual_invalid_line_evidences(
        self,
        context: AnalysisContext,
    ) -> list[Evidence]:
        """Não converte números isolados em evidências de pagamento.

        Só emite uma evidência quando há simultaneamente anomalia
        estrutural objetiva, localização inequívoca (OCR confiável ou
        texto nativo corroborado espacialmente) e contexto financeiro
        por rótulo ou ITF próximo.
        """
        evidences: list[Evidence] = []
        for validation in getattr(context, "numeric_line_validations", []) or []:
            if any(getattr(line, "line_index", None) == validation.line_index
                   and getattr(line, "contextual_kind", None) == "concatenated_fields"
                   for line in getattr(context, "printed_numeric_lines", []) or []):
                continue
            if not self._may_be_invalid_payment_line(validation):
                continue

            location = self._unique_trusted_location(context, validation)
            if location is None:
                continue

            label_confidence = self._nearby_payment_label_confidence(
                context=context,
                location=location,
            )
            context_method = "rotulo financeiro proximo"
            # Uma fatura pode trazer a linha logo acima do codigo ITF,
            # sem qualquer rotulo OCR. A geometria e uma via de prova
            # ALTERNATIVA, nunca uma suposicao pela mera pagina comum.
            if label_confidence is None:
                label_confidence = self._nearby_itf_geometry_confidence(
                    context=context,
                    location=location,
                    validation=validation,
                )
                context_method = "proximidade espacial com codigo ITF"
            if label_confidence is None:
                continue
            # O contexto estabeleceu linha de pagamento: a regra FEBRABAN decide.
            validation = self._validation_in_payment_context(context, validation)
            reason = self._invalidity_reason(validation)
            if reason is None:
                continue

            page = location.page_number
            line_index = validation.line_index
            ocr_confidence = self._normalize_confidence(location.confidence)
            # Uma corroboração nativa é uma fonte adicional de proveniência,
            # nunca uma alteração retroativa da confiança OCR registrada.
            native_corroborated = (
                ocr_confidence < self._MIN_LOCATION_CONFIDENCE
                and self._native_line_corroborated(context, validation, location)
            )
            location_support = 0.85 if native_corroborated else ocr_confidence
            confidence = min(location_support, label_confidence)
            source_note = (
                " A camada de texto nativo do PDF confirmou integralmente "
                "a sequência na mesma região; a confiança OCR original "
                f"permaneceu em {location.confidence}/100."
                if native_corroborated else ""
            )
            evidences.append(
                Evidence(
                    code="PAYMENT_LINE_INVALID_STRUCTURE",
                    title="Linha digitável de pagamento com estrutura inválida",
                    description=(
                        f"Na página {page}, a sequência numérica "
                        f"(índice da linha {line_index}) foi localizada "
                        f"no contexto de {context_method}. "
                        f"{reason}{source_note} "
                        "A identificação contextual recomenda conferência "
                        "do documento original; não comprova fraude nem "
                        "estabelece divergência com um ITF específico."
                    ),
                    severity=EvidenceSeverity.MEDIUM,
                    detector=self.__class__.__name__,
                    confidence=round(confidence, 4),
                )
            )
        return evidences

    @staticmethod
    def _may_be_invalid_payment_line(validation) -> bool:
        content = str(getattr(validation, "normalized_content", "") or "")
        return (
            content.isascii() and content.isdigit() and len(content) in (47, 48)
            and getattr(validation, "status", None) in (
                NumericLineValidationStatus.INVALID, NumericLineValidationStatus.INCONCLUSIVE,
            )
        )

    def _validation_in_payment_context(self, context, validation):
        if validation.status != NumericLineValidationStatus.INCONCLUSIVE:
            return validation
        line = self._printed_line(context, validation.line_index) or validation
        return NumericLineValidator().validate(
            line, reference_barcodes=getattr(context, "barcodes", None), payment_context=True,
        )

    @staticmethod
    def _invalidity_reason(validation) -> str | None:
        """Fonte única: o validador. Só INVALID com dígitos exatos de 47/48."""
        content = str(getattr(validation, "normalized_content", "") or "")
        if not content.isascii() or not content.isdigit() or len(content) not in (47, 48):
            return None
        if getattr(validation, "status", None) != NumericLineValidationStatus.INVALID:
            return None
        message = str(getattr(validation, "message", "") or "").strip()
        return message or "Falha na verificação estrutural da linha de pagamento."

    def _unique_trusted_location(self, context: AnalysisContext, validation, *, require_all_tokens=False):
        location = self._unique_matching_location(context, validation)
        if location is None:
            return None
        ocr_confidence = self._normalize_confidence(location.confidence)
        weakest_token = getattr(location, "minimum_token_confidence", None)
        effective_confidence = (
            min(ocr_confidence, self._normalize_confidence(weakest_token))
            if require_all_tokens and weakest_token is not None else ocr_confidence
        )
        if effective_confidence < self._MIN_LOCATION_CONFIDENCE and not self._native_line_corroborated(
            context, validation, location,
        ):
            return None
        return location

    def _unique_matching_location(self, context, validation):
        locations = [
            loc for loc in (getattr(context, "numeric_line_locations", []) or [])
            if getattr(loc, "line_index", None) == validation.line_index
        ]
        # Não transformar múltiplas ocorrências em uma localização arbitrária.
        if len(locations) != 1:
            return None

        location = locations[0]
        if getattr(location, "located", None) is not True:
            return None
        page = getattr(location, "page_number", None)
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            return None
        ocr_confidence = self._normalize_confidence(
            getattr(location, "confidence", None)
        )
        if ocr_confidence <= 0:
            return None

        content = str(getattr(validation, "normalized_content", "") or "")
        matched = str(getattr(location, "matched_content", "") or "")
        if self._normalize_digits(matched) != content:
            return None

        if self._valid_rectangle(location) is None:
            return None
        return location

    def _native_line_corroborated(self, context, validation, location) -> bool:
        """Não usa texto nativo genérico: exige confirmação espacial única."""
        return NativeNumericLineCorroborator().confirms(
            pdf_path=str(getattr(context, "saved_path", "") or ""),
            page_number=getattr(location, "page_number", None),
            expected_digits=str(getattr(validation, "normalized_content", "") or ""),
            ocr_left=getattr(location, "left", None),
            ocr_top=getattr(location, "top", None),
            ocr_width=getattr(location, "width", None),
            ocr_height=getattr(location, "height", None),
        )

    def _nearby_payment_label_confidence(
        self,
        *,
        context: AnalysisContext,
        location,
    ) -> float | None:
        rect = self._valid_rectangle(location)
        if rect is None:
            return None
        left, top, right, bottom = rect

        # Filtro espacial antes da combinação das palavras.
        nearby = []
        for box in getattr(context, "ocr_text_boxes", []) or []:
            if getattr(box, "page_number", None) != location.page_number:
                continue
            confidence = self._normalize_confidence(
                getattr(box, "confidence", None)
            )
            if confidence < self._MIN_LABEL_CONFIDENCE:
                continue
            box_rect = self._valid_rectangle(box)
            if box_rect is None:
                continue
            bx1, by1, bx2, by2 = box_rect
            if (
                bx2 < left - 500
                or bx1 > right + self._MAX_LABEL_HORIZONTAL_GAP
                or by2 < top - 125
                or by1 > bottom + self._MAX_LABEL_VERTICAL_GAP
            ):
                continue
            nearby.append((box, box_rect, confidence))

        # O Tesseract fornece tipicamente uma caixa por palavra; por isso
        # reconstruímos rótulos curtos na mesma linha física, sem unir
        # palavras distantes ou de linhas diferentes.
        nearby.sort(key=lambda item: (item[1][0], item[1][1]))
        best_confidence: float | None = None
        for index, (first_box, first_rect, first_conf) in enumerate(nearby):
            fragments: list[str] = []
            current_rect = first_rect
            min_confidence = first_conf
            previous_rect = None
            first_center_y = (first_rect[1] + first_rect[3]) / 2

            for box, box_rect, confidence in nearby[index:index + 5]:
                if previous_rect is not None:
                    center_y = (box_rect[1] + box_rect[3]) / 2
                    horizontal_gap = box_rect[0] - previous_rect[2]
                    if (
                        abs(center_y - first_center_y)
                        > self._MAX_LABEL_TOKEN_CENTER_DELTA
                        or horizontal_gap > self._MAX_LABEL_TOKEN_GAP
                        or horizontal_gap < -10
                    ):
                        break
                    current_rect = (
                        min(current_rect[0], box_rect[0]),
                        min(current_rect[1], box_rect[1]),
                        max(current_rect[2], box_rect[2]),
                        max(current_rect[3], box_rect[3]),
                    )
                fragments.append(str(getattr(box, "text", "") or ""))
                min_confidence = min(min_confidence, confidence)
                previous_rect = box_rect
                label = self._fold_label(" ".join(fragments))
                if not self._PAYMENT_LABEL.search(label):
                    continue
                if not self._rectangles_near(current_rect, rect):
                    continue
                best_confidence = max(best_confidence or 0.0, min_confidence)
        return best_confidence

    def _nearby_itf_geometry_confidence(
        self, *, context: AnalysisContext, location, validation
    ) -> float | None:
        """Via alternativa de evidência para linhas de arrecadação.

        Exige ITF real, com retângulo próprio, espacialmente próximo
        da sequência OCR. A mesma página SEM geometria NÃO basta.
        Não infere que os dois meios sejam necessariamente da mesma cobrança.
        """
        content = str(getattr(validation, "normalized_content", "") or "")
        if len(content) != 48:
            return None
        candidates = self._payment_barcodes_on_page(
            context=context, page_number=location.page_number
        )
        # A confiança contextual não confirma a vinculação à cobrança.
        return 0.85 if self._unique_nearby_itf(location, candidates) is not None else None

    def _unique_nearby_itf(self, location, candidates, *, require_all_positions=False):
        line_rect = self._valid_rectangle(location)
        if line_rect is None:
            return None

        nearby = {}
        for barcode in candidates:
            itf_rect = self._barcode_rectangle(barcode, location.page_number)
            if itf_rect is None:
                if require_all_positions:
                    return None
                continue
            a1, b1, a2, b2 = line_rect
            c1, d1, c2, d2 = itf_rect
            horizontal_overlap = max(0.0, min(a2, c2) - max(a1, c1))
            min_width = min(a2 - a1, c2 - c1)
            vertical_gap = max(0.0, d1 - b2, b1 - d2)
            if min_width <= 0 or horizontal_overlap / min_width < 0.35:
                continue
            if vertical_gap > 160:
                continue
            nearby.setdefault(self._normalize_digits(barcode.content), barcode)

        # Se houver múltiplos códigos próximos, só há contexto suficiente
        # se for exatamente o MESMO ITF (repetição visual idêntica).
        return next(iter(nearby.values())) if len(nearby) == 1 else None

    def _barcode_rectangle(self, barcode, page_number) -> tuple[float, float, float, float] | None:
        location = getattr(barcode, "location", None)
        if getattr(location, "page_number", None) != page_number:
            return None
        try:
            box = location.bounding_box
            # BoundingBox usa pontos da página renderizada; OCR usa Matrix(2, 2).
            x, y, width, height = (float(value) * 2 for value in (box.x, box.y, box.width, box.height))
        except (AttributeError, TypeError, ValueError):
            return None
        if not all(isfinite(value) for value in (x, y, width, height)) or min(x, y) < 0 or min(width, height) <= 0:
            return None
        return x, y, x + width, y + height

    def _fold_label(self, value: str) -> str:
        value = unicodedata.normalize("NFKD", value)
        value = "".join(char for char in value if not unicodedata.combining(char))
        return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()

    def _normalize_confidence(self, value) -> float:
        """Aceita confiança normalizada (0-1) ou do Tesseract (0-100)."""
        if isinstance(value, bool):
            return -1.0
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return -1.0
        if not isfinite(parsed) or parsed < 0 or parsed > 100:
            return -1.0
        return parsed / 100 if parsed > 1 else parsed

    def _valid_rectangle(self, obj) -> tuple[float, float, float, float] | None:
        try:
            x = float(getattr(obj, "left"))
            y = float(getattr(obj, "top"))
            w = float(getattr(obj, "width"))
            h = float(getattr(obj, "height"))
        except (TypeError, ValueError, AttributeError):
            return None
        if (
            not all(isfinite(v) for v in (x, y, w, h))
            or x < 0 or y < 0 or w <= 0 or h <= 0
        ):
            return None
        return x, y, x + w, y + h

    def _rectangles_near(
        self,
        first: tuple[float, float, float, float],
        second: tuple[float, float, float, float],
    ) -> bool:
        ax1, ay1, ax2, ay2 = first
        bx1, by1, bx2, by2 = second
        horizontal_gap = max(0.0, bx1 - ax2, ax1 - bx2)
        vertical_gap = max(0.0, by1 - ay2, ay1 - by2)
        return (
            horizontal_gap <= self._MAX_LABEL_HORIZONTAL_GAP
            and vertical_gap <= self._MAX_LABEL_VERTICAL_GAP
        )
