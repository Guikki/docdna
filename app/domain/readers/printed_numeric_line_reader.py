import re
from dataclasses import replace
from collections import defaultdict
from math import isfinite

from app.domain.models.ocr_text_box import OcrTextBox

from app.domain.models.document_ocr import DocumentOcr
from app.domain.models.document_text import DocumentText
from app.domain.models.printed_numeric_line import PrintedNumericLine
from app.domain.services.document_identifier_service import DocumentIdentifierService
from app.domain.services.numeric_line_visual_evidence_builder import NumericLineVisualEvidenceBuilder


class PrintedNumericLineReader:

    MIN_DIGITS = 40
    MAX_DIGITS = 50

    def read(
        self,
        native_text: DocumentText,
        ocr: DocumentOcr,
        *,
        ocr_text_boxes: list[OcrTextBox] | None = None,
        identifier_observations: list[dict] | None = None,
        normalized_document=None,
    ) -> list[PrintedNumericLine]:
        """
        Extrai todas as ocorrências de possíveis linhas numéricas.

        Ocorrências repetidas são preservadas propositalmente.

        Duas sequências com o mesmo conteúdo normalizado podem representar
        observações diferentes, por exemplo:

        - duas aparições distintas no mesmo documento;
        - uma ocorrência em texto nativo e outra obtida por OCR;
        - repetições em regiões ou páginas diferentes.

        A deduplicação, quando necessária, deve ocorrer posteriormente por
        meio dos índices e regras analíticas, sem destruir a ocorrência
        original.
        """
        detected_lines: list[
            PrintedNumericLine
        ] = []

        sources = [
            (
                "native_text",
                native_text.content,
            ),
            (
                "ocr",
                ocr.content,
            ),
        ]

        for (
            source_name,
            content,
        ) in sources:
            candidates = (
                self._extract_candidates(
                    content
                )
            )

            for (
                raw_content,
                normalized_content,
            ) in candidates:
                detected_lines.append(
                    PrintedNumericLine(
                        line_index=(
                            len(
                                detected_lines
                            )
                            + 1
                        ),
                        source=source_name,
                        raw_content=(
                            raw_content
                        ),
                        normalized_content=(
                            normalized_content
                        ),
                        digit_count=len(
                            normalized_content
                        ),
                    )
                )

        # Complementa apenas sequências ausentes do OCR agregado. Não corrige
        # dígitos nem promove o candidato a linha válida. A localização será
        # confirmada pelo builder visual usando estas mesmas caixas.
        existing_ocr = {
            line.normalized_content for line in detected_lines if line.source == "ocr"
        }
        for raw, digits in self._collection_candidates_from_boxes(ocr_text_boxes or []):
            if digits not in existing_ocr:
                detected_lines.append(PrintedNumericLine(
                    line_index=len(detected_lines) + 1,
                    source="ocr", raw_content=raw,
                    normalized_content=digits, digit_count=len(digits),
                ))
        observations = identifier_observations
        if observations is None:
            observations = DocumentIdentifierService().extract(ocr_text_boxes=ocr_text_boxes or [])
        native_boxes = DocumentIdentifierService._native_boxes(normalized_document)
        # Rótulos podem vir do OCR ou do texto nativo (mesma escala, 2×); o
        # texto nativo traz os rótulos exatos quando o PDF tem camada de texto.
        label_boxes = [*(ocr_text_boxes or []), *native_boxes]
        return [self._classify_field_concatenation(
                    line, observations, native_boxes if line.source == "native_text" else ocr_text_boxes or [],
                    label_boxes=label_boxes, native_label_ids={id(b) for b in native_boxes},
                )
                for line in detected_lines]

    @staticmethod
    def _classify_field_concatenation(line: PrintedNumericLine, observations: list[dict], boxes,
                                      label_boxes=None, native_label_ids=frozenset()):
        # A quantidade de dígitos nunca decide a natureza da observação.
        tokens = [re.sub(r"\D", "", token) for token in line.raw_content.split()]
        tokens = [token for token in tokens if token]
        if len(tokens) < 2 or "".join(tokens) != line.normalized_content:
            return line
        if line.source not in {"ocr", "native_text"} or not boxes:
            return line
        locator = NumericLineVisualEvidenceBuilder()
        occurrences = []
        for page, page_boxes in locator._group_boxes_by_page(boxes).items():
            for row in locator._group_boxes_by_visual_line(page_boxes):
                for matched_boxes, _ in locator._find_all_matches_in_visual_line(
                    line.normalized_content, row,
                ):
                    occurrences.append((page, matched_boxes))
        if len(occurrences) != 1:
            return line
        origin_page, origin_boxes = occurrences[0]
        origin = (min(b.left for b in origin_boxes), min(b.top for b in origin_boxes),
                  max(b.left + b.width for b in origin_boxes),
                  max(b.top + b.height for b in origin_boxes))
        grouped = defaultdict(list)
        for item in observations:
            if item.get("reading_conflict") or item.get("reading_status", "CONFIRMED") != "CONFIRMED":
                continue
            if (item.get("kind") not in {"account", "customer", "invoice", "automatic_debit"}
                    or type(item.get("page_number")) is not int
                    or not item.get("value_region")):
                continue
            if item.get("source") != "NATIVE_SPAN":
                confidence = item.get("confidence")
                # Mesmo piso conservador de 80% usado no contexto financeiro;
                # OCR incerto não autoriza excluir uma candidata de pagamento.
                if not isinstance(confidence, (int, float)) or not isfinite(confidence) or confidence < 80:
                    continue
            grouped[(item["page_number"], item.get("source"), item.get("coordinate_system"))].append(item)
        supports = []
        for (page, source, units), fields in grouped.items():
            if page != origin_page or units not in {"ocr_pixels", "pdf_points"}:
                continue
            matched = []
            for token in tokens:
                choices = [f for f in fields if f.get("value") == token]
                if len(choices) == 1:
                    matched.append(choices[0])
            if len({f["kind"] for f in matched}) < 2:
                continue
            regions = [f["value_region"] for f in matched]
            if any(not all(isfinite(r[k]) for k in ("left", "top", "width", "height"))
                   or r["width"] <= 0 or r["height"] <= 0 for r in regions):
                continue
            scale = 2 if units == "pdf_points" else 1
            if any(not (origin[0] <= scale * (r["left"] + r["width"] / 2) <= origin[2]
                        and origin[1] <= scale * (r["top"] + r["height"] / 2) <= origin[3])
                   for r in regions):
                continue
            # Células distintas, na ordem textual e na mesma linha visual.
            if any(a["left"] + a["width"] > b["left"]
                   or abs(a["top"] - b["top"]) > min(a["height"], b["height"]) * .5
                   for a, b in zip(regions, regions[1:])):
                continue
            supports.append({"page_number": page, "source": source,
                             "coordinate_system": units, "fields": matched,
                             "reason": "Sequência formada por células rotuladas distintas; "
                                       "observação preservada, sem tipificação como linha de pagamento."})
        format_signals = PrintedNumericLineReader._identifier_format_signals(line.raw_content)
        if len(supports) == 1:
            return replace(line, contextual_kind="concatenated_fields", contextual_metadata={
                **supports[0], "signals": ["confirmed_identifiers"], "format_signals": format_signals})
        # Sinal independente da confiança dos dígitos: a linha visual logo
        # acima traz rótulos de identificadores (texto lido com segurança).
        label_row = PrintedNumericLineReader._identifier_label_row(
            locator, origin_page, origin, label_boxes if label_boxes is not None else boxes, native_label_ids)
        if label_row is None:
            return line
        return replace(line, contextual_kind="concatenated_fields", contextual_metadata={
            "page_number": origin_page, "source": label_row["source"], "coordinate_system": "ocr_pixels",
            "fields": [], "label_row": label_row, "signals": ["identifier_labels_above"],
            "format_signals": format_signals,
            "reason": "Sequência impressa logo abaixo dos rótulos " + ", ".join(
                f'"{label}"' for label in label_row["labels"]) + "; são campos cadastrais lidos em "
                "sequência, sem tipificação como linha de pagamento.",
        })

    # Rótulos de cabeçalho dos campos cadastrais (os mesmos do serviço de
    # identificadores, mais "Mês Referência", que fica na mesma faixa).
    _LABEL_PATTERNS = {
        **{kind: pattern for kind, pattern in DocumentIdentifierService._HEADER_LABELS.items()
           if kind in {"account", "customer", "invoice", "automatic_debit"}},
        "reference_month": re.compile(r"(?<!\w)m[eê]s\s+(?:de\s+)?refer[eê]ncia(?!\w)", re.I),
    }
    _LABEL_NAMES = {"automatic_debit": "Cód. Débito Automático", "account": "Nº da Conta",
                    "customer": "Código do Cliente", "invoice": "Nº da Fatura",
                    "reference_month": "Mês Referência"}

    @staticmethod
    def _identifier_label_row(locator, page: int, origin: tuple, boxes,
                              native_ids=frozenset()) -> dict | None:
        """Linha visual imediatamente acima da sequência com ≥ 2 rótulos de identificador."""
        left, top, right, _ = origin
        margin = max(20.0, (right - left) * .05)
        above = [b for b in boxes
                 if getattr(b, "page_number", None) == page and getattr(b, "text", None)
                 and b.top + b.height <= top + 1 and b.left < right + margin and b.left + b.width > left - margin]
        if not above:
            return None
        rows = locator._group_boxes_by_visual_line(above)
        nearest = max(rows, key=lambda row: max(b.top + b.height for b in row))
        bottom = max(b.top + b.height for b in nearest)
        height = max(b.height for b in nearest)
        # Rótulos ficam colados aos valores (6 a 12 px no lote real); a linha
        # digitável fica bem mais abaixo da faixa de rótulos (38 a 69 px).
        if top - bottom > 2 * max(height, 1):
            return None
        # A faixa acima precisa ser SÓ de rótulos. Se traz valores (blocos com
        # ≥ 4 dígitos), a sequência está abaixo da faixa de identificadores,
        # que é a posição da linha digitável verdadeira.
        if any(sum(c.isdigit() for c in str(b.text)) >= 4 for b in nearest):
            return None
        # Só rótulos lidos com segurança (mesmo piso de 80 dos identificadores);
        # rótulo de OCR incerto não autoriza tirar uma sequência da condição de candidata.
        reliable = [b for b in nearest
                    if isinstance(getattr(b, "confidence", None), (int, float)) and b.confidence >= 80]
        text = " ".join(str(b.text) for b in sorted(reliable, key=lambda b: b.left))
        kinds = [kind for kind, pattern in PrintedNumericLineReader._LABEL_PATTERNS.items() if pattern.search(text)]
        if len({k for k in kinds if k != "reference_month"}) < 1 or len(kinds) < 2:
            return None
        bounds = (min(b.left for b in nearest), min(b.top for b in nearest),
                  max(b.left + b.width for b in nearest), bottom)
        return {"page_number": page, "kinds": kinds,
                "labels": [PrintedNumericLineReader._LABEL_NAMES[k] for k in kinds],
                "text": text, "bounds_ocr_pixels": tuple(round(float(v), 1) for v in bounds),
                "source": "native_text" if reliable and all(id(b) in native_ids for b in reliable)
                else "ocr" if not any(id(b) in native_ids for b in reliable) else "ocr+native_text"}

    _DV_TOKEN = re.compile(r"^\d{6,}-\d$")
    _DATE_TOKEN = re.compile(r"^\d{2}/\d{2,4}$")

    @staticmethod
    def _identifier_format_signals(raw_content: str) -> list[str]:
        """Formatos de campo cadastral na sequência (corroboração; nunca decide sozinho).

        Uma linha de arrecadação também pode ser impressa como 4 blocos
        "11 dígitos-DV"; por isso o hífen só é registrado quando convive com
        blocos sem DV separado, e mesmo assim não basta para excluir uma linha.
        """
        tokens = str(raw_content or "").split()
        dv = [t for t in tokens if PrintedNumericLineReader._DV_TOKEN.match(t)]
        signals = []
        if dv and len(dv) < len(tokens):
            signals.append("dv_separated_token_mixed_with_plain_blocks")
        if any(PrintedNumericLineReader._DATE_TOKEN.match(t) for t in tokens):
            signals.append("date_token")
        return signals

    @staticmethod
    def _collection_candidates_from_boxes(boxes: list[OcrTextBox]):
        """Recupera quatro blocos de 12 dígitos na mesma região horizontal.

        Não une páginas, linhas, colunas afastadas ou tokens separados por
        palavras. A segmentação textual do Tesseract pode dividir uma linha
        visual em blocos diferentes. As caixas originais permanecem intactas.
        """
        rows: list[list[OcrTextBox]] = []
        eligible = [box for box in boxes if (
            type(box.page_number) is int and box.page_number > 0
            and all(isfinite(v) for v in (box.left, box.top, box.width, box.height))
            and box.width > 0 and box.height > 0
        )]
        for box in sorted(eligible, key=lambda b: (b.page_number, b.top, b.left)):
            if (rows and rows[-1][0].page_number == box.page_number
                    and abs(rows[-1][0].top - box.top)
                    <= min(rows[-1][0].height, box.height) * 0.5):
                rows[-1].append(box)
            else:
                rows.append([box])
        for row in rows:
            run: list[OcrTextBox] = []
            for box in sorted(row, key=lambda b: b.left):
                numeric = re.fullmatch(r"[0-9]{12}", box.text.strip()) is not None
                close = not run or (
                    0 <= box.left - (run[-1].left + run[-1].width)
                    <= 6 * min(box.height, run[-1].height)
                )
                if not numeric or not close:
                    if len(run) == 4:
                        raw = " ".join(b.text.strip() for b in run)
                        yield raw, raw.replace(" ", "")
                    run = []
                if numeric:
                    run.append(box)
            if len(run) == 4:
                raw = " ".join(b.text.strip() for b in run)
                yield raw, raw.replace(" ", "")

    def _extract_candidates(
        self,
        content: str,
    ) -> list[
        tuple[str, str]
    ]:
        if not content:
            return []

        # Limites obrigatórios impedem fatiar fluxos longos de dígitos
        # em pseudo-linhas de 40-50 posições.
        #
        # Separadores HORIZONTAIS são permitidos entre os dígitos;
        # quebras de linha não são consumidas. Dois pagamentos em
        # linhas consecutivas devem permanecer duas ocorrências.
        # Não une trechos de linhas visualmente distintas, o que
        # exigiria associação contextual e evidência de posição.
        pattern = re.compile(
            r"(?<!\d)(?:\d[ \t.\-]*){40,50}(?!\d)"
        )

        candidates: list[
            tuple[str, str]
        ] = []

        for match in pattern.finditer(
            content
        ):
            raw_content = (
                match.group()
                .strip()
            )

            normalized_content = (
                re.sub(
                    r"\D",
                    "",
                    raw_content,
                )
            )

            if not (
                self.MIN_DIGITS
                <= len(
                    normalized_content
                )
                <= self.MAX_DIGITS
            ):
                continue

            candidates.append(
                (
                    raw_content,
                    normalized_content,
                )
            )

        return candidates
