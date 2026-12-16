"""CF-QA 003.6 — extração conservadora e comparação de identificadores.

Não usa regras por operadora. Captura somente campos acompanhados de rótulo;
não confunde qualquer sequência de dígitos com conta/fatura. Leituras OCR
continuam observações e NÃO são provas de fraude.
"""
from __future__ import annotations

from collections import defaultdict
from types import SimpleNamespace
import re
from statistics import median
from typing import Any, Iterable


class DocumentIdentifierService:
    # Nomes persistidos são parte do contrato de exportação.
    LABELS = {
        "account": "Número da conta",
        "customer": "Código do cliente",
        "invoice": "Número da fatura",
        "automatic_debit": "Débito automático",
        "holder": "Titular informado",
    }

    _PATTERNS = {
        "account": re.compile(
            r"(?<!\w)(?:n[º°o.]?\s*(?:da\s+)?conta|n[uú]mero\s+da\s+conta|"
            r"conta\s*(?:n[º°o.]?|n[uú]mero)?)\s*[:#\-.]?\s*"
            r"(?P<value>\d[\d.\-/ ]{4,29}\d)(?!\d)", re.I),
        "customer": re.compile(
            r"(?<!\w)(?:c[oó]d(?:igo)?\.?\s*(?:do\s+)?cliente|"
            r"cliente\s*(?:n[º°o.]?|c[oó]digo)?)\s*[:#\-.]?\s*"
            r"(?P<value>\d[\d.\-/ ]{4,29}\d)(?!\d)", re.I),
        "invoice": re.compile(
            r"(?<!\w)(?:n[º°o.]?\s*(?:da\s+)?fatura|"
            r"n[uú]mero\s+da\s+fatura|fatura\s*(?:n[º°o.]?|n[uú]mero)?)"
            r"\s*[:#\-.]?\s*(?P<value>\d[\d.\-/ ]{4,29}\d)(?!\d)", re.I),
        "automatic_debit": re.compile(
            r"(?<!\w)(?:(?:c[oó]d(?:igo)?\.?\s*(?:de\s+)?)?"
            r"d[eé]bito\s+autom[aá]tico)\s*[:#\-.]?\s*"
            r"(?P<value>\d[\d.\-/ ]{4,29}\d)(?!\d)", re.I),
        "holder": re.compile(
            r"(?<!\w)(?:titular|nome\s+do\s+cliente|nome\s+do\s+titular|cliente|nome\s+do\s+assinante)"
            r"\s*[:\-]\s*(?P<value>[A-ZÀ-Ü][A-Za-zÀ-ÿ' -]{5,75})", re.I),
    }
    _NON_DIGITS = re.compile(r"\D")
    _NUMERIC_FRAGMENT = re.compile(r"[\dA-Za-z?*□�.\-/]+")
    _READABLE_OR_MASKED = re.compile(r"[\d?*□�]")
    _LOCATION_KEYS = ("left", "top", "width", "height")
    _MAX_ITEMS = 200  # limite por documento; bloqueia OCRs patológicos
    _MAX_MATCHES = 3000  # evita explosão quadrática em lotes extensos

    def extract(
        self, *, ocr_text_boxes: Iterable[Any] = (),
        native_text: Any = None, ocr: Any = None,
        normalized_document: Any = None,
    ) -> list[dict[str, Any]]:
        """Retorna apenas rótulos encontrados, nunca valores inferidos.

        A geometria de OCR é mantida em pixels da renderização utilizada.
        Texto agregado permanece SEM página e SEM coordenadas.
        """
        observations: list[dict[str, Any]] = []
        # OcrReader emite uma caixa por palavra, não uma caixa por campo.
        ocr_boxes = list(ocr_text_boxes or ())
        for page, line_boxes in self._visual_lines(ocr_boxes):
            # Colunas afastadas na mesma altura não são um único campo.
            for segment in self._split_distant_boxes(line_boxes):
                text = " ".join(str(self._get(box, "text", "") or "") for box in segment)
                spans = []
                offset = 0
                for box in segment:
                    stop = offset + len(str(self._get(box, "text", "") or ""))
                    geometry = tuple(self._number(self._get(box, key)) for key in self._LOCATION_KEYS)
                    spans.append((offset, stop, geometry, self._number(self._get(box, "confidence"))))
                    offset = stop + 1
                for item in self._scan_text(text):
                    start, end = item.pop("_value_span")
                    field_start, field_end = item.pop("_field_span")
                    field_boxes = [(geometry, confidence) for begin, stop, geometry, confidence in spans
                                   if begin < field_end and field_start < stop]
                    confidences = [confidence for _, confidence in field_boxes]
                    bounds = self._bounds([geometry for geometry, _ in field_boxes if None not in geometry])
                    value_boxes = [geometry for begin, stop, geometry, _ in spans
                                   if begin < end and start < stop and None not in geometry]
                    observations.append({**item, "source": "OCR_BOX", "page_number": page,
                        "coordinate_system": "ocr_pixels",
                        "page_rotation": self._get(segment[0], "page_rotation", 0),
                        "value_region": self._bounds(value_boxes),
                        **(bounds or dict.fromkeys(self._LOCATION_KEYS)),
                        "confidence": min(confidences) if confidences and None not in confidences else None})
                    if len(observations) >= self._MAX_ITEMS:
                        return self._deduplicate(observations)

        # Layout de tabela/canhoto: rótulos na linha de cima, valores embaixo.
        remaining = max(0, self._MAX_ITEMS - len(observations))
        observations.extend(self._extract_stacked_fields(ocr_boxes)[:remaining])
        observations.extend(self._extract_native_fields(normalized_document)[
            :max(0, self._MAX_ITEMS - len(observations))
        ])

        # Fallback agregado: não atribuir página/posição inexistentes.
        for source, document in (("NATIVE_AGGREGATED", native_text), ("OCR_AGGREGATED", ocr)):
            content = str(self._get(document, "content", "") or "")
            for line in content.splitlines():
                for item in self._scan_text(line):
                    item.pop("_value_span")
                    item.pop("_field_span")
                    observations.append({**item, "source": source, "page_number": None,
                        "left": None, "top": None, "width": None, "height": None,
                        "confidence": None})
                    if len(observations) >= self._MAX_ITEMS:
                        return self._deduplicate(observations)
        return self._deduplicate(observations)

    @staticmethod
    def _bounds(boxes: list[tuple]) -> dict | None:
        if not boxes:
            return None
        left = min(x for x, y, w, h in boxes)
        top = min(y for x, y, w, h in boxes)
        return {"left": left, "top": top,
                "width": max(x+w for x, y, w, h in boxes)-left,
                "height": max(y+h for x, y, w, h in boxes)-top}

    @staticmethod
    def _native_boxes(document: Any) -> list[Any]:
        boxes = []
        for page in getattr(document, "pages", ()) or ():
            for span in getattr(page, "text_spans", ()) or ():
                box = getattr(span, "bounding_box", None)
                if box is None:
                    continue
                boxes.append(SimpleNamespace(
                    text=span.text, page_number=span.page_number,
                    left=box.left * 2, top=box.top * 2,
                    width=(box.right-box.left) * 2, height=(box.bottom-box.top) * 2,
                    confidence=100,
                ))
        return boxes

    def _extract_native_fields(self, document: Any) -> list[dict[str, Any]]:
        boxes = self._native_boxes(document)
        if not boxes:
            return []
        # Reutiliza a mesma associação/exclusividade em escala equivalente à
        # renderização OCR; devolve a geometria nativa em pontos de PDF.
        items = self.extract(ocr_text_boxes=boxes)
        for item in items:
            item.update(source="NATIVE_SPAN", confidence=None, coordinate_system="pdf_points")
            for key in ("left", "top", "width", "height"):
                if item.get(key) is not None:
                    item[key] /= 2
            if item.get("value_region"):
                item["value_region"] = {k: v / 2 for k, v in item["value_region"].items()}
        return items

    def propose_ocr_regions(self, boxes: Iterable[Any], observations: list[dict]) -> list[dict]:
        """Propõe recortes por cabeçalhos; não fornece nem infere seus valores.

        Orçamento local de quatro regiões por documento. A leitura original
        permanece disponível quando não há suporte para recuperação localizada.
        """
        groups = []
        for page, row in self._visual_lines(boxes):
            text = " ".join(str(self._get(b, "text", "")) for b in row)
            kinds = {k for k, p in self._HEADER_LABELS.items() if k != "holder" and p.search(text)}
            if not kinds:
                continue
            top = min(float(self._get(b, "top")) for b in row)
            bottom = max(float(self._get(b, "top"))+float(self._get(b, "height")) for b in row)
            if groups and groups[-1]["page"] == page and top < groups[-1]["bottom"]:
                groups[-1]["boxes"].extend(row)
                groups[-1]["kinds"].update(kinds)
                groups[-1]["bottom"] = max(bottom, groups[-1]["bottom"])
            else:
                groups.append({"page": page, "boxes": list(row), "kinds": kinds,
                               "top": top, "bottom": bottom})
        regions = []
        for group in groups:
            if len(group["kinds"]) < 2:
                continue
            row = group["boxes"]
            height = median(float(self._get(b, "height")) for b in row)
            if height <= 0:
                continue
            left = min(float(self._get(b, "left")) for b in row)
            right = max(float(self._get(b, "left"))+float(self._get(b, "width")) for b in row)
            x0, y0 = max(0, left-2*height), max(0, group["top"]-height)
            x1, y1 = right+2*height, group["bottom"]+3*height
            area = {"page_number": group["page"], "value_region": {
                "left": x0, "top": y0, "width": x1-x0, "height": y1-y0,
            }}
            known = {field["kind"] for field in observations
                     if field.get("page_number") == group["page"]
                     and not field.get("partial_reading")
                     and self._reliable_reading(field)
                     and self._same_location(area, field)}
            missing = group["kinds"] - known
            if not missing:
                continue
            regions.append({"page_number": group["page"], "missing_kinds": sorted(missing),
                            "bounds_ocr_pixels": (x0, y0, x1, y1)})
            if len(regions) == 4:
                break
        return regions

    # ------------------------------------------------------------------ Etapa 3
    # Releitura só da faixa de valores sob uma fileira de rótulos (D7, D10).
    _BAND_TOP = .35      # alturas de rótulo abaixo da base da fileira
    _BAND_BOTTOM = 2.6
    _INFLATED = 1.6      # caixa de rótulo mais alta que isso × mediana = inflada

    def propose_value_bands(self, boxes: Iterable[Any]) -> list[dict]:
        """Faixas logo abaixo de fileiras com ≥ 2 rótulos de identificador.

        A geometria usa a mediana das caixas da fileira: caixas infladas por
        ícones ou fios (comuns no canhoto) não deslocam a faixa.
        """
        groups = []
        for page, row in self._visual_lines(boxes):
            text = " ".join(str(self._get(b, "text", "")) for b in row)
            kinds = {k for k, p in self._HEADER_LABELS.items() if k != "holder" and p.search(text)}
            if not kinds or not self._is_label_row(text):
                continue
            top = min(float(self._get(b, "top")) for b in row)
            bottom = max(float(self._get(b, "top")) + float(self._get(b, "height")) for b in row)
            if groups and groups[-1]["page"] == page and top < groups[-1]["bottom"]:
                groups[-1]["boxes"].extend(row)
                groups[-1]["kinds"].update(kinds)
                groups[-1]["bottom"] = max(bottom, groups[-1]["bottom"])
            else:
                groups.append({"page": page, "boxes": list(row), "kinds": kinds, "bottom": bottom})
        bands = []
        for group in groups:
            if len(group["kinds"]) < 2:
                continue
            height = median(float(self._get(b, "height")) for b in group["boxes"])
            if height <= 0:
                continue
            clean = [b for b in group["boxes"] if float(self._get(b, "height")) <= self._INFLATED * height]
            row_top = median(float(self._get(b, "top")) for b in clean)
            base = row_top + height
            left = min(float(self._get(b, "left")) for b in clean) - 2 * height
            right = max(float(self._get(b, "left")) + float(self._get(b, "width")) for b in clean) + 5 * height
            bounds = (max(0.0, left), base + self._BAND_TOP * height, right, base + self._BAND_BOTTOM * height)
            bands.append({
                "page_number": group["page"], "kinds": sorted(group["kinds"]),
                "bounds_ocr_pixels": bounds, "label_row_top": row_top, "label_height": height,
                "label_boxes": group["boxes"],
            })
            if len(bands) == 4:
                break
        return bands

    _OTHER_STUB_LABELS = re.compile(
        r"(?<!\w)(?:m[eê]s\s+refer[eê]ncia|vencimento|total\s+a\s+pagar|valor(?:\s+a\s+pagar)?)(?!\w)", re.I)

    @classmethod
    def _is_label_row(cls, text: str) -> bool:
        """Fileira só de rótulos (canhoto): sem valores na própria linha e sem frase."""
        if re.search(r"\d{6}", text):
            return False
        rest = text
        for pattern in (*cls._HEADER_LABELS.values(), cls._OTHER_STUB_LABELS):
            rest = pattern.sub(" ", rest)
        return not re.search(r"[A-Za-zÀ-ÿ]{4,}", rest)

    ESCALATION_SCALE = 6

    def kinds_without_reliable_reading(self, observations: Iterable[dict]) -> set[str]:
        """Campos lidos só com confiança insuficiente (sem leitura confiável)."""
        seen, reliable = set(), set()
        for item in observations:
            if item.get("partial_reading") or item.get("kind") == "holder":
                continue
            seen.add(item["kind"])
            if self._reliable_reading(item) or item.get("source") == "NATIVE_SPAN":
                reliable.add(item["kind"])
        return seen - reliable

    def extract_value_bands(self, bands: list[dict], band_boxes: Iterable[Any], *, scale: int = 4) -> list[dict]:
        """Associa os valores relidos aos rótulos da fileira (por coluna)."""
        band_boxes = list(band_boxes)
        observations = []
        for band in bands:
            bounds = tuple(band["bounds_ocr_pixels"])
            values = [b for b in band_boxes if self._get(b, "page_number") == band["page_number"]
                      and tuple(self._get(b, "region_bounds") or ()) == bounds]
            if not values:
                continue
            height, row_top = band["label_height"], band["label_row_top"]
            labels = [
                b if float(self._get(b, "height")) <= self._INFLATED * height else SimpleNamespace(
                    page_number=self._get(b, "page_number"), text=self._get(b, "text"),
                    confidence=self._get(b, "confidence"), left=self._get(b, "left"),
                    width=self._get(b, "width"), top=row_top, height=height,
                )
                for b in band["label_boxes"]
            ]
            value_ids = {id(b) for b in values}
            for item in self._extract_stacked_fields([*labels, *values]):
                region = item.get("value_region") or {}
                inside = [b for b in values if self._same_location(
                    {"page_number": item["page_number"], "value_region": region},
                    {"page_number": item["page_number"], "value_region": {
                        k: self._number(self._get(b, k)) for k in self._LOCATION_KEYS}},
                )]
                if not inside or not all(id(b) in value_ids for b in inside):
                    continue
                confidences = [self._number(self._get(b, "confidence")) for b in inside]
                item.update(
                    source="OCR_CELL", label_confidence=item.get("confidence"),
                    confidence=min(confidences) if None not in confidences else None,
                    ocr_configuration={
                        "render_scale": scale, "psm": 6, "preprocessing": "cinza + autocontraste",
                        "whitelist": "0123456789-/", "band_bounds_ocr_pixels": bounds,
                    },
                )
                observations.append(item)
        return observations

    def supersede_region_readings(self, observations: list[dict], band_observations: list[dict]) -> list[dict]:
        """D10: a leitura da faixa substitui a releitura de região do mesmo campo.

        A leitura substituída fica registrada em ``superseded_readings`` (rastreável).
        """
        kept = []
        for item in observations:
            replacement = next((band for band in band_observations
                                if item.get("source") == "OCR_REGION" and band["kind"] == item["kind"]
                                and self._same_location(band, item)), None)
            if replacement is None:
                kept.append(item)
            else:
                replacement.setdefault("superseded_readings", []).append(self._reading_evidence(item))
        return [*kept, *band_observations]

    def annotate_region_conflicts(
        self, observations: list[dict], original_boxes: Iterable[Any],
        original_observations: Iterable[dict] = (),
    ) -> list[dict]:
        """Recupera evidência integral quando só o recorte identificou o rótulo."""
        rows = list(self._visual_lines(original_boxes))
        original_fields = [field for field in original_observations if field["source"] == "OCR_BOX"]
        for item in observations:
            if item["kind"] == "holder" or not item.get("value_region"):
                continue
            if any(field["kind"] == item["kind"] and self._same_location(item, field)
                   for field in original_fields):
                continue
            for page, row in rows:
                if page != item.get("page_number"):
                    continue
                fragments = []
                for box in row:
                    bounds = {key: self._number(self._get(box, key)) for key in self._LOCATION_KEYS}
                    if None not in bounds.values() and self._same_location(
                        item, {"page_number": page, "value_region": bounds,
                               "page_rotation": self._get(box, "page_rotation", 0)}
                    ):
                        fragments.append((box, bounds))
                if not fragments:
                    continue
                raw = " ".join(str(self._get(box, "text", "")) for box, _ in fragments).strip()
                token = raw.strip("\"'“”‘’ ")
                digits = self._NON_DIGITS.sub("", token)
                partial = self._is_partial(token)
                if not partial and not (self._STACKED_DIGITS.fullmatch(token) and 6 <= len(digits) <= 24):
                    continue
                bounds = self._bounds([tuple(bounds.values()) for _, bounds in fragments])
                confidence = [self._number(self._get(box, "confidence")) for box, _ in fragments]
                reading = {"value": raw if partial else digits, "raw_excerpt": raw,
                           "source": "OCR_BOX", "page_number": page, "coordinate_system": "ocr_pixels",
                           "confidence": min(confidence) if None not in confidence else None,
                           "value_region": bounds, "partial_reading": partial, **bounds}
                key = "supporting_readings" if reading["value"] == item["value"] else "alternative_readings"
                item.setdefault(key, []).append(reading)
                if key == "alternative_readings" and not partial and not item.get("partial_reading"):
                    item["reading_conflict"] = True
        return observations

    @classmethod
    def _same_location(cls, first: dict, second: dict) -> bool:
        if not first.get("page_number") or first["page_number"] != second.get("page_number"):
            return False
        if first.get("page_rotation", 0) != second.get("page_rotation", 0):
            return False
        regions = []
        for reading in (first, second):
            bounds = reading.get("value_region")
            if not isinstance(bounds, dict):
                return False
            coordinates = tuple(cls._number(bounds.get(key)) for key in cls._LOCATION_KEYS)
            if None in coordinates:
                return False
            scale = 2 if reading.get("coordinate_system") == "pdf_points" else 1
            regions.append(tuple(value * scale for value in coordinates))
        (ax, ay, aw, ah), (bx, by, bw, bh) = regions
        area = min(aw*ah, bw*bh)
        overlap = max(0, min(ax+aw, bx+bw)-max(ax, bx)) * max(0, min(ay+ah, by+bh)-max(ay, by))
        return area > 0 and overlap >= .5 * area

    def reconcile(self, observations: Iterable[dict]) -> list[dict]:
        """Classifica cada ocorrência e mantém a evidência de cada leitura."""
        items = self._deduplicate(list(observations))
        original = [dict(item) for item in items]
        distinct: dict[str, set[str]] = defaultdict(set)
        blocked = set()
        ambiguous = set()
        confirmed = {}
        for index, item in enumerate(items):
            peers = [other for i, other in enumerate(original) if i != index and other["kind"] == item["kind"]
                     and self._same_location(item, other)]
            alternatives = list(item.get("alternative_readings") or [])
            support = list(item.get("supporting_readings") or [])
            own_evidence = self._reading_evidence(item)
            for peer in peers:
                evidence = self._reading_evidence(peer)
                for reading in [evidence, *(peer.get("alternative_readings") or [])]:
                    target = support if reading["value"] == item["value"] else alternatives
                    if reading != own_evidence and reading not in target:
                        target.append(reading)
            complete_values = {reading["value"] for reading in [item, *alternatives]
                               if reading.get("value") and not reading.get("partial_reading")}
            if (item.get("reading_conflict") or item.get("reading_status") == "AMBIGUOUS"
                    or any(peer.get("reading_conflict") or peer.get("reading_status") == "AMBIGUOUS"
                           for peer in peers)
                    or len(complete_values) > 1):
                item.update(reading_status="AMBIGUOUS", reading_conflict=True,
                            review_reason="Leituras completas divergem no mesmo campo.")
                ambiguous.add(item["kind"])
            elif (item.get("reading_status") == "INCONCLUSIVE"
                  or any(reading.get("partial_reading") for reading in [item, *alternatives])
                  or not any(self._reliable_reading(reading) for reading in [item, *support])):
                item.update(reading_status="INCONCLUSIVE",
                            review_reason="Leitura parcial ou sem confiança suficiente.")
            else:
                item["reading_status"] = "CONFIRMED"
                confirmed[item["kind"]] = item["value"]
            item.update(alternative_readings=alternatives, supporting_readings=support)
            if not item.get("partial_reading"):
                distinct[item["kind"]].add(item["value"])
            if (item["reading_status"] == "AMBIGUOUS"
                    or (item["reading_status"] == "INCONCLUSIVE"
                        and (alternatives or not item.get("page_number")))):
                blocked.add(item["kind"])
        formatted = {kind: self._printed_format(value, [i for i in items if i["kind"] == kind])
                     for kind, value in confirmed.items()}
        for item in items:
            kind = item["kind"]
            item.pop("formatted_value", None)
            if len(distinct[kind]) > 1 or kind in ambiguous:
                item.update(selection_status="AMBIGUOUS", selected_value=None)
            elif kind in blocked or kind not in confirmed:
                item.update(selection_status="INCONCLUSIVE", selected_value=None)
            else:
                item.update(selection_status="CONFIRMED", selected_value=confirmed[kind])
                if formatted.get(kind):
                    item["formatted_value"] = formatted[kind]
            item.pop("comparison_reason", None)
            if len(distinct[kind]) > 1:
                item["comparison_reason"] = "Cruzamento suspenso: há valores distintos para o campo no documento."
            elif kind in blocked or item["reading_status"] != "CONFIRMED":
                item["comparison_reason"] = "Cruzamento suspenso: há incerteza na leitura do campo."
        return items

    _PRINTED_CHECK_DIGIT = re.compile(r"(?<![\d-])(\d{6,23})\s?-\s?(\d)(?![\d-])")

    @classmethod
    def _printed_format(cls, value: str, items: list[dict]) -> str | None:
        """Forma impressa com DV separado (ex.: 38175092647-8), se única entre as leituras.

        ``value`` continua só com dígitos (contrato de comparação); o formato
        impresso é preservado à parte, sem validar o DV (algoritmo não publicado).
        """
        if not value or items[0]["kind"] != "automatic_debit":
            return None
        forms = {
            f"{body}-{dv}"
            for item in items
            for match in cls._PRINTED_CHECK_DIGIT.finditer(str(item.get("raw_excerpt") or ""))
            for body, dv in [match.groups()]
            if body + dv == value
        }
        return next(iter(forms)) if len(forms) == 1 else None

    @staticmethod
    def _reading_evidence(observation: dict) -> dict:
        return {key: value for key, value in observation.items() if key not in {
            "alternative_readings", "supporting_readings", "reading_status", "reading_conflict",
            "review_reason", "comparison_reason", "selection_status", "selected_value",
            "formatted_value", "superseded_readings",
        }}

    @classmethod
    def _reliable_reading(cls, reading: dict) -> bool:
        return reading.get("source") == "NATIVE_AGGREGATED" or cls._quality(reading) >= 80

    def evidence_rows(self, observations: Iterable[dict]) -> list[dict]:
        rows = []
        for item in self.reconcile(x for x in observations if isinstance(x, dict)
                                   and x.get("kind") in self.LABELS and x.get("value")):
            for role, readings in (("Observada", [item]), ("Alternativa", item["alternative_readings"]),
                                   ("Concordante", item["supporting_readings"])):
                for reading in readings:
                    bounds = reading.get("value_region") or reading
                    coordinates = [bounds.get(key) for key in self._LOCATION_KEYS]
                    location = ""
                    if all(value is not None for value in coordinates):
                        unit = "pt PDF" if reading.get("coordinate_system") == "pdf_points" else "px OCR (2x)"
                        location = f"x={coordinates[0]}, y={coordinates[1]}, largura={coordinates[2]}, altura={coordinates[3]} ({unit})"
                    configuration = reading.get("ocr_configuration") or {}
                    provenance = ""
                    if configuration:
                        clips = [r["bounds_ocr_pixels"] for r in configuration.get("regions", [])
                                 if r.get("bounds_ocr_pixels")]
                        provenance = f"PSM {configuration.get('psm')}, escala {configuration.get('render_scale')}x"
                        if clips:
                            provenance += f", recorte em px OCR (2x): {clips}"
                    rows.append({**reading, "kind": item["kind"],
                                 "label": item.get("label") or self.LABELS[item["kind"]],
                                 "role": role, "reading_status": item["reading_status"],
                                 "selection_status": item["selection_status"],
                                 "selected_value": item["selected_value"],
                                 "selection_label": self.selection_label(item["selection_status"]),
                                 "status_label": {"CONFIRMED": "Confirmada", "AMBIGUOUS": "Ambígua",
                                                  "INCONCLUSIVE": "Inconclusiva"}[item["reading_status"]],
                                 "related_value": item["value"], "location": location,
                                 "provenance": provenance,
                                 "page_number": reading.get("page_number", item.get("page_number")),
                                 "comparison_reason": item.get("comparison_reason"),
                                 "review_reason": item.get("review_reason")})
        return rows

    @staticmethod
    def selection_label(status: str) -> str:
        return {"CONFIRMED": "Confirmado", "AMBIGUOUS": "Ambíguo",
                "INCONCLUSIVE": "Inconclusivo"}[status]

    # Fragmentos sem valor, exclusivamente para associar um cabeçalho a uma
    # célula imediatamente abaixo. Não inferir números sem rótulo.
    _HEADER_LABELS = {
        "account": re.compile(
            r"(?<!\w)(?:n[º°o.]?\s*(?:da\s+)?conta|n[uú]mero\s+da\s+conta|conta)(?!\w)", re.I),
        "customer": re.compile(
            r"(?<!\w)(?:c[oó]d(?:igo)?\.?\s*(?:do\s+)?cliente|cliente)(?!\w)", re.I),
        "invoice": re.compile(
            r"(?<!\w)(?:n[º°o.]?\s*(?:da\s+)?fatura|n[uú]mero\s+da\s+fatura|fatura)(?!\w)", re.I),
        "automatic_debit": re.compile(
            r"(?<!\w)(?:(?:c[oó]d(?:igo)?\.?\s*(?:de\s+)?)?d[eé]bito\s+autom[aá]tico)(?!\w)", re.I),
        "holder": re.compile(r"(?<!\w)(?:titular|nome\s+do\s+titular|nome\s+do\s+assinante)(?!\w)", re.I),
    }
    _STACKED_DIGITS = re.compile(r"^[0-9][0-9.\-/ ]{4,34}[0-9]$")
    _STACKED_NAME = re.compile(r"^[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ' -]{5,75}$")

    def _extract_stacked_fields(self, boxes: list[Any]) -> list[dict[str, Any]]:
        """Associa cabeçalhos a células na linha inferior por proximidade X/Y.

        Uma linha pode conter vários cabeçalhos, sem uma relação de colunas
        pré-conhecida. Uma associação ambígua é descartada; não assumimos
        que a primeira sequência numérica da página é uma conta.
        """
        by_page: dict[int, list[list[Any]]] = defaultdict(list)
        for page, line in self._visual_lines(boxes):
            by_page[page].append(line)

        results: list[dict[str, Any]] = []
        for page, rows in by_page.items():
            labels: list[dict[str, Any]] = []
            candidates: list[dict[str, Any]] = []
            for row_index, row in enumerate(rows):
                words = sorted(row, key=lambda b: self._number(self._get(b, "left")) or 0)
                text_parts = [str(self._get(b, "text", "") or "") for b in words]
                text = " ".join(text_parts)
                spans: list[tuple[int, int, Any]] = []
                pos = 0
                for word, box in zip(text_parts, words):
                    spans.append((pos, pos+len(word), box))
                    pos += len(word)+1
                for kind, regex in self._HEADER_LABELS.items():
                    for match in regex.finditer(text):
                        # Evita coincidências dentro de campos já preenchidos.
                        # A associação empilhada só procura a linha INFERIOR.
                        matched = [b for a,z,b in spans if a < match.end() and z > match.start()]
                        if not matched:
                            continue
                        x = min(float(self._get(b,"left")) for b in matched)
                        right = max(float(self._get(b,"left"))+float(self._get(b,"width")) for b in matched)
                        y = min(float(self._get(b,"top")) for b in matched)
                        bottom = max(float(self._get(b,"top"))+float(self._get(b,"height")) for b in matched)
                        labels.append({"kind":kind, "row":row_index, "boxes":matched,
                                       "left":x, "right":right, "top":y, "bottom":bottom})

                # Um token OCR já contém frequentemente a célula numérica
                # INTEIRA. Não juntar duas células adjacentes mesmo quando o
                # espaço entre elas é de 35 px ou menos (canhotos estreitos).
                # Fragmentos curtos continuam agrupáveis quando não constituem
                # uma célula individual inequívoca.
                segments: list[list[Any]] = []
                for word in words:
                    x = self._number(self._get(word, "left"))
                    width = self._number(self._get(word, "width"))
                    if x is None or width is None:
                        continue
                    token = str(self._get(word, "text", "") or "").strip(" .-/")
                    token_digits = self._NON_DIGITS.sub("", token)
                    is_full_cell = bool(
                        self._STACKED_DIGITS.fullmatch(token)
                        and 6 <= len(token_digits) <= 24
                    )
                    if not segments:
                        segments.append([word])
                        continue
                    last = segments[-1][-1]
                    end_x = float(self._get(last, "left")) + float(self._get(last, "width"))
                    previous_token = str(self._get(last, "text", "") or "").strip(" .-/")
                    previous_digits = self._NON_DIGITS.sub("", previous_token)
                    previous_full = bool(
                        self._STACKED_DIGITS.fullmatch(previous_token)
                        and 6 <= len(previous_digits) <= 24
                    )
                    if is_full_cell or previous_full or x-end_x > 35:
                        segments.append([word])
                    else:
                        segments[-1].append(word)
                for segment in segments:
                    candidate_text = " ".join(str(self._get(b,"text","") or "") for b in segment).strip()
                    raw = candidate_text.strip(" .-/")
                    digits = self._NON_DIGITS.sub("", raw)
                    numeric = bool(self._STACKED_DIGITS.fullmatch(raw) and 6<=len(digits)<=24)
                    name = bool(self._STACKED_NAME.fullmatch(raw) and len(raw.split())>=2
                                and not any(c.isdigit() for c in raw))
                    partial = self._is_partial(raw)
                    if not numeric and not name and not partial:
                        continue
                    left = min(float(self._get(b,"left")) for b in segment)
                    right = max(float(self._get(b,"left"))+float(self._get(b,"width")) for b in segment)
                    top = min(float(self._get(b,"top")) for b in segment)
                    bottom = max(float(self._get(b,"top"))+float(self._get(b,"height")) for b in segment)
                    candidates.append({"row":row_index,"boxes":segment,"text":raw,
                        "digits":digits,"numeric":numeric,"name":name,"partial":partial,
                        "left":left,"right":right,"top":top,"bottom":bottom})

            # Atribuição exclusiva: cada candidato só pode sustentar um campo.
            options: list[tuple[float, int, int]] = []
            for li, label in enumerate(labels):
                for ci, cand in enumerate(candidates):
                    if cand["row"] <= label["row"]:
                        continue
                    if label["kind"] == "holder" and not cand["name"]:
                        continue
                    if label["kind"] != "holder" and not (cand["numeric"] or cand["partial"]):
                        continue
                    vertical_gap = cand["top"]-label["bottom"]
                    if vertical_gap < 0 or vertical_gap > 54:
                        continue
                    overlap = min(label["right"],cand["right"])-max(label["left"],cand["left"])
                    if overlap < max(5., .2*min(label["right"]-label["left"],
                                               cand["right"]-cand["left"])):
                        continue
                    xcent = (label["left"]+label["right"])/2
                    ccent = (cand["left"]+cand["right"])/2
                    score = abs(xcent-ccent)+2*vertical_gap
                    options.append((score,li,ci))
            # Não escolher quando a atribuição tem duas alternativas próximas.
            by_label: dict[int, list[tuple[float,int]]] = defaultdict(list)
            by_candidate: dict[int, list[tuple[float,int]]] = defaultdict(list)
            for score,li,ci in options:
                by_label[li].append((score,ci))
                by_candidate[ci].append((score,li))
            for li, choices in by_label.items():
                choices.sort()
                score,ci = choices[0]
                if len(choices)>1 and choices[1][0]-score < 18:
                    continue
                reversed_choices=sorted(by_candidate[ci])
                if reversed_choices[0][1]!=li or (len(reversed_choices)>1
                    and reversed_choices[1][0]-reversed_choices[0][0] < 18):
                    continue
                label,cand=labels[li],candidates[ci]
                involved=[*label["boxes"],*cand["boxes"]]
                confidence_values=[self._number(self._get(b,"confidence")) for b in involved]
                confidence=min(confidence_values) if all(v is not None for v in confidence_values) else None
                kind=label["kind"]
                value=(re.sub(r"\s+"," ",cand["text"]).strip().upper()
                       if kind=="holder" else cand["text"] if cand["partial"] else cand["digits"])
                results.append({"kind":kind,"label":self.LABELS[kind],"value":value,
                    "partial_reading": cand["partial"],
                    "page_rotation": self._get(cand["boxes"][0], "page_rotation", 0),
                    "coordinate_system":"ocr_pixels",
                    "value_region":{"left":cand["left"], "top":cand["top"],
                                    "width":cand["right"]-cand["left"],
                                    "height":cand["bottom"]-cand["top"]},
                    "raw_excerpt":" ".join(str(self._get(b,"text","")) for b in involved)[:120],
                    "source":"OCR_BOX","page_number":page,
                    "left":min(float(self._get(b,"left")) for b in involved),
                    "top":min(float(self._get(b,"top")) for b in involved),
                    "width":max(float(self._get(b,"left"))+float(self._get(b,"width")) for b in involved)
                            -min(float(self._get(b,"left")) for b in involved),
                    "height":max(float(self._get(b,"top"))+float(self._get(b,"height")) for b in involved)
                             -min(float(self._get(b,"top")) for b in involved),
                    "confidence":confidence})
        return results

    def compare(self, analyses: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        """Coincidências EXATAS por tipo + possíveis mudanças de um dígito.

        Relações aproximadas exigem OCR >=80 ou texto nativo. A ausência de
        titular não autoriza classificar a coincidência como fraude.
        """
        documents: dict[str, dict] = {}
        by_kind: dict[str, dict[str, dict[str, dict]]] = defaultdict(lambda: defaultdict(dict))
        for analysis in analyses:
            if not isinstance(analysis, dict):
                continue
            analysis_id = str(analysis.get("id") or analysis.get("analysis_id") or "")
            if not analysis_id:
                continue
            name = str(analysis.get("original_filename") or analysis.get("filename") or analysis_id)
            raw = analysis.get("document_identifiers") or []
            if not isinstance(raw, list):
                continue
            raw = self.reconcile(x for x in raw if isinstance(x, dict) and x.get("kind") in self.LABELS
                                 and x.get("value"))
            holders = {str(x["selected_value"]) for x in raw if x["kind"] == "holder"
                       and x["selection_status"] == "CONFIRMED"}
            owner = next(iter(holders)) if len(holders) == 1 else None
            documents[analysis_id] = {
                "filename": name, "holder": owner, "sha256": str(analysis.get("sha256") or ""),
            }
            for obs in raw:
                if (obs["selection_status"] != "CONFIRMED" or obs["reading_status"] != "CONFIRMED"
                        or obs["kind"] == "holder"):
                    continue
                kind = obs["kind"]
                value = str(obs["value"])
                existing = by_kind[kind][value].get(analysis_id)
                if existing is None or self._comparison_observation_key(obs) < self._comparison_observation_key(existing):
                    by_kind[kind][value][analysis_id] = obs

        results: list[dict[str, Any]] = []
        for kind in sorted(by_kind):
            groups = dict(sorted(by_kind[kind].items()))
            for value, occurrence_by_doc in groups.items():
                if len(occurrence_by_doc) < 2:
                    continue
                records = self._participants(occurrence_by_doc, documents)
                results.append(self._finding(kind, "EXACT", value, None, records))
                if len(results) >= self._MAX_MATCHES:
                    return results

            # Índice de variantes com um dígito substituído, O(n * tamanho).
            # Não produz todos-contra-todos entre centenas de documentos.
            variants: dict[tuple[int, str], set[str]] = defaultdict(set)
            for value in groups:
                if not (6 <= len(value) <= 24 and value.isascii() and value.isdecimal()):
                    continue
                for position in range(len(value)):
                    variants[(len(value), value[:position] + "*" + value[position+1:])].add(value)
            checked: set[tuple[str, str]] = set()
            for members in variants.values():
                if len(members) != 2:
                    continue  # >2 é colidir padrão comum; não especular pares
                a, b = sorted(members)
                pair_key = (a,b)
                if pair_key in checked:
                    continue
                checked.add(pair_key)
                ao, bo = groups[a], groups[b]
                if not (set(ao).isdisjoint(bo)):
                    continue
                if not all(self._quality(obs) >= 80 for obs in [*ao.values(), *bo.values()]):
                    continue
                records = self._participants({**ao, **bo}, documents)
                results.append(self._finding(kind, "ONE_DIGIT", a, b, records))
                if len(results) >= self._MAX_MATCHES:
                    return results
            # Troca de dígitos adjacentes: exatamente uma transposição.
            for a, ao in groups.items():
                if not (6 <= len(a) <= 24 and a.isascii() and a.isdecimal()):
                    continue
                for i in range(len(a)-1):
                    if a[i] == a[i+1]:
                        continue
                    b = a[:i] + a[i+1] + a[i] + a[i+2:]
                    if b not in groups or a >= b or (a,b) in checked:
                        continue
                    checked.add((a,b))
                    bo = groups[b]
                    if not set(ao).isdisjoint(bo):
                        continue
                    if not all(self._quality(obs) >= 80 for obs in [*ao.values(), *bo.values()]):
                        continue
                    results.append(self._finding(kind, "TRANSPOSITION", a, b,
                        self._participants({**ao, **bo}, documents)))
                    if len(results) >= self._MAX_MATCHES:
                        return results
        return results

    @classmethod
    def _is_partial(cls, text: str) -> bool:
        return (len(text) <= 36
                and 3 <= len(cls._NON_DIGITS.sub("", text)) <= 24
                and bool(re.search(r"[A-Za-z?*□�]", text))
                and all(cls._NUMERIC_FRAGMENT.fullmatch(token) and cls._READABLE_OR_MASKED.search(token)
                        for token in text.split()))

    def _scan_text(self, text: str) -> list[dict]:
        extracted = []
        for kind, pattern in self._PATTERNS.items():
            partial_spans = []
            if kind != "holder":
                header = self._HEADER_LABELS[kind]
                for label in header.finditer(text):
                    suffix = re.match(r"\s*(?:(?:n[º°o.]?|n[uú]mero|c[oó]digo)\s*)?[:#\-.]?\s*", text[label.end():], re.I)
                    start = label.end() + suffix.end()
                    end = start
                    for token in re.finditer(r"\S+", text[start:start+37]):
                        fragment = token.group().rstrip(",;:")
                        if not (self._NUMERIC_FRAGMENT.fullmatch(fragment)
                                and self._READABLE_OR_MASKED.search(fragment)):
                            break
                        end = start + token.start() + len(fragment)
                        if fragment != token.group():
                            break
                    raw_partial = text[start:end]
                    if self._is_partial(raw_partial):
                        partial_spans.append((start, end))
                        extracted.append({"kind": kind, "label": self.LABELS[kind],
                            "value": raw_partial, "raw_excerpt": text[label.start():end][:120],
                            "partial_reading": True, "_value_span": (start, end),
                            "_field_span": (label.start(), end)})
            for match in pattern.finditer(text):
                start, end = match.span("value")
                if any(start < stop and begin < end for begin, stop in partial_spans):
                    continue
                raw = match.group("value").strip(" .-/")
                if kind == "holder":
                    value = re.sub(r"\s+", " ", raw).strip().upper()
                    if len(value.split()) < 2 or any(char.isdigit() for char in value):
                        continue
                    # Não absorver outro rótulo da mesma linha.
                    value = re.split(r"\s{2,}|\s+(?:CONTA|CLIENTE|FATURA|D[EÉ]BITO)\s*[:#]",value)[0].strip()
                else:
                    value = self._NON_DIGITS.sub("", raw)
                    if not (6 <= len(value) <= 24):
                        continue
                extracted.append({"kind": kind, "label": self.LABELS[kind],
                    "value": value, "raw_excerpt": match.group(0).strip()[:120],
                    "_value_span": (start, end), "_field_span": match.span()})
        return extracted

    def _visual_lines(self, boxes: Iterable[Any]):
        by_page: dict[int, list[Any]] = defaultdict(list)
        for box in boxes:
            page = self._get(box, "page_number")
            top = self._number(self._get(box, "top"))
            if type(page) is int and page > 0 and top is not None:
                by_page[page].append(box)
        for page in sorted(by_page):
            lines: list[list[Any]] = []
            for box in sorted(by_page[page], key=lambda b: (self._number(self._get(b,"top")) or 0,
                                                          self._number(self._get(b,"left")) or 0)):
                top = float(self._get(box, "top"))
                height = self._number(self._get(box, "height")) or 14
                # Ordem vertical já está classificada: basta comparar com
                # a última linha; não percorrer todas as linhas da página.
                # Próxima da caixa mais recente E a até 2× a tolerância da
                # primeira: um ruído no início não desloca a linha (Etapa 3),
                # sem encadear linhas vizinhas do texto nativo.
                tolerance = min(10, max(4, height*.4))
                if (lines and abs(top - float(self._get(lines[-1][-1], "top"))) <= tolerance
                        and abs(top - float(self._get(lines[-1][0], "top"))) <= 2 * tolerance):
                    lines[-1].append(box)
                else:
                    lines.append([box])
            for line in lines:
                yield page, sorted(line, key=lambda b: self._number(self._get(b,"left")) or 0)

    def _deduplicate(self, items: list[dict]) -> list[dict]:
        seen = []
        localized: dict[tuple[str, str], list[dict]] = defaultdict(list)
        for item in items:
            if not item.get("page_number") or item in seen:
                continue
            copy = dict(item)
            seen.append(copy)
            localized[item["kind"], item["value"]].append(copy)
        for item in items:
            if item.get("page_number"):
                continue
            matches = localized[item["kind"], item["value"]]
            if matches:
                for match in matches:
                    support = list(match.get("supporting_readings") or [])
                    if item not in support:
                        match["supporting_readings"] = [*support, dict(item)]
            elif item not in seen:
                seen.append(dict(item))
        return seen

    @classmethod
    def _split_distant_boxes(cls, boxes: list[Any]) -> list[list[Any]]:
        segments: list[list[Any]] = []
        for box in boxes:
            x = cls._number(cls._get(box, "left"))
            if not segments or x is None:
                segments.append([box])
                continue
            previous = segments[-1][-1]
            px = cls._number(cls._get(previous, "left"))
            pw = cls._number(cls._get(previous, "width"))
            if px is None or pw is None or x - (px + pw) > 140:
                segments.append([box])
            else:
                segments[-1].append(box)
        return segments

    @staticmethod
    def _get(obj: Any, key: str, default=None):
        if isinstance(obj, dict):
            return obj.get(key, default)
        return getattr(obj, key, default) if obj is not None else default

    @staticmethod
    def _number(value):
        try:
            result = float(value)
            return result if 0 <= result <= 1000000 else None
        except (TypeError, ValueError):
            return None

    @classmethod
    def _quality(cls, obs: dict) -> float:
        source = str(obs.get("source") or "")
        if source == "NATIVE_SPAN":
            return 100.0
        if source == "NATIVE_AGGREGATED":
            # Sem página/coords, não autoriza afirmação de quase-igualdade.
            return 65.0
        if source in {"OCR_BOX", "OCR_REGION", "OCR_CELL"}:
            conf = cls._number(obs.get("confidence"))
            return conf if conf is not None else 0
        return 0.0

    @staticmethod
    def _participants(occurrences: dict[str,dict], docs: dict) -> list[dict]:
        def document_order(aid: str) -> tuple[str, str, str, str]:
            document = docs[aid]
            filename = document["filename"]
            return filename.casefold(), filename, document["sha256"], aid

        participant_ids = sorted(occurrences.keys() & docs.keys(), key=document_order)
        return [{"analysis_id": aid, "filename": docs[aid]["filename"],
                 "holder": docs[aid]["holder"], "page_number": obs.get("page_number"),
                 "source": obs.get("source"), "confidence": obs.get("confidence"),
                 "raw_excerpt": obs.get("raw_excerpt"), "value": obs.get("value")}
                for aid, obs in ((aid, occurrences[aid]) for aid in participant_ids)]

    @classmethod
    def _comparison_observation_key(cls, obs: dict) -> tuple:
        # Uma observação por análise no comparativo. Em empate de qualidade,
        # use os campos de proveniência, que também são exibidos no resultado.
        page = cls._number(obs.get("page_number"))
        return (
            -cls._quality(obs),
            page is None,
            page if page is not None else 0,
            str(obs.get("source") or ""),
            repr(obs.get("raw_excerpt")),
            repr(obs.get("confidence")),
        )

    def _finding(self, kind: str, relation: str, value: str, other: str | None,
                 participants: list[dict]) -> dict:
        owners = {x["holder"] for x in participants if x["holder"]}
        different_owners = len(owners) >= 2
        code = {"EXACT":"DOCUMENT_IDENTIFIER_EXACT_MATCH",
                "ONE_DIGIT":"DOCUMENT_IDENTIFIER_ONE_DIGIT",
                "TRANSPOSITION":"DOCUMENT_IDENTIFIER_TRANSPOSITION"}[relation]
        label = self.LABELS[kind]
        description = (f"{label}: {'mesmo valor observado' if relation == 'EXACT' else 'valores semelhantes observados'} "
                       f"em {len(participants)} documento(s). "
                       + ("Titulares informados distintos; verificar vínculo contratual. " if different_owners else
                          "Vínculo entre titulares não demonstrado. ")
                       + "Coincidência não comprova adulteração.")
        return {"code":code, "kind":kind, "label":label, "relation":relation,
                "value":value, "other_value":other, "description": description,
                "participants":participants, "document_count":len(participants),
                "severity":"Revisão recomendada" if different_owners and relation == "EXACT" else "Informativo"}
