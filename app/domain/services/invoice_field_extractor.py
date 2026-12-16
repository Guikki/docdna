"""Campos cadastrais da fatura (Etapa 3): titular, endereço, loja, telefone, I.E., ciclo.

Cada campo é localizado por rótulo ou pela forma do bloco de endereço e
registrado com a origem da leitura: página, caixa (pixels OCR 2×), fonte,
confiança mínima das caixas do valor e confirmação pelo texto nativo.

Status por campo:
  CONFIRMED     confiança OCR ≥ 80 nas caixas do valor, ou o valor aparece no
                texto nativo, ou (titular) o nome se repete no documento.
  AMBIGUOUS     a releitura da linha diverge da primeira leitura (ambas registradas).
  INCONCLUSIVE  valor lido apenas com confiança insuficiente.
Nada é inferido sem leitura: campo ausente simplesmente não é registrado.
"""
from __future__ import annotations

import re
import unicodedata
from statistics import median
from typing import Any, Callable, Iterable

from app.domain.services.document_identifier_service import DocumentIdentifierService

RELIABLE_CONFIDENCE = 80  # mesmo piso das demais leituras OCR do docDNA

_STATE_REGISTRATION = re.compile(r"(?<![A-Za-z])(?:I\.?\s?E|L\.?\s?E)\.?\s*:\s*(\d{6,12})(?!\d)")
_REFERENCE = re.compile(r"M[EÊ]S\s+REFER[EÊ]NCIA\s*:?\s*(\d{2}/\d{4})", re.I)
_ISSUE = re.compile(r"DATA\s+DE\s+EMISS[AÃ]O\s*:?\s*(\d{2}/\d{2}/\d{4})", re.I)
_DUE_LABEL = re.compile(r"^\s*VENCIMENTO\b", re.I)
_DATE = re.compile(r"(?<![\d/])(\d{2}/\d{2}/\d{4})(?![\d/])")
_PHONE = re.compile(r"Tel\.?\s*Celular\s*:?\s*(\d{2}-\d{4,5}-\d{4})", re.I)
_HOLDER_CEP = re.compile(r"(?<!\d)(\d{5}-\d{3})\s+([A-ZÀ-Ü][A-ZÀ-Ü .'-]*?[A-ZÀ-Ü])\s*-\s*([A-Z][A-Za-z])\b")  # UF: OCR troca caixa ("Rj")
_STORE = re.compile(
    r",\s*([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ .'-]*?)\s*-?\s*([A-Z]{2})\)?\s*,\s*(\d{5}-\d{3})(?!\d)"
)
_NAME = re.compile(r"^[A-ZÀ-Ü][A-ZÀ-Ü'-]*(?:\s+[A-ZÀ-Ü][A-ZÀ-Ü'-]*)+$")


def fold(text: str | None) -> str:
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip().upper()


class InvoiceFieldExtractor:
    """``line_reader(page, bounds_ocr_pixels, charset, scale) -> caixas`` relê uma linha."""

    SCALES = (6, 5, 4)  # escala principal e alternativas da releitura local

    def __init__(self, line_reader: Callable[[int, tuple], list] | None = None) -> None:
        self.line_reader = line_reader
        self._ids = DocumentIdentifierService()

    # ------------------------------------------------------------------ API
    def extract(self, *, ocr_text_boxes: Iterable[Any] = (), native_text: Any = None) -> dict[str, dict]:
        lines = self._lines(ocr_text_boxes)
        native = fold(getattr(native_text, "content", "") or "")
        fields: dict[str, dict] = {}
        rereads: dict[str, tuple] = {}

        def put(kind, value, line, span=None, *, source="OCR_BOX", method, raw=None, rule=None):
            if value is None or kind in fields:
                return
            boxes = self._boxes_for(line, span) if span else line["boxes"]
            fields[kind] = self._record(value, line["page"], boxes, source, method, raw or line["text"], native)
            if span and source == "OCR_BOX" and kind in self._VALUE_FORMS:
                pattern, group, whole = rule or (None, None, span)
                rereads[kind] = (pattern, group, self._boxes_for(line, whole), boxes)
            fields[kind]["_line"] = line

        for line in lines:
            text = line["text"]
            if (m := _STATE_REGISTRATION.search(text)):
                put("state_registration", m.group(1), line, m.span(1), method="rótulo I.E.", rule=(_STATE_REGISTRATION, 1, m.span(0)))
            if (m := _REFERENCE.search(text)):
                put("reference_month", m.group(1), line, m.span(1), method="rótulo MÊS REFERÊNCIA", rule=(_REFERENCE, 1, m.span(0)))
            if (m := _ISSUE.search(text)):
                put("issue_date", m.group(1), line, m.span(1), method="rótulo DATA DE EMISSÃO", rule=(_ISSUE, 1, m.span(0)))
            if (m := _PHONE.search(text)):
                put("phone", m.group(1), line, m.span(1), method="rótulo Tel. Celular", rule=(_PHONE, 1, m.span(0)))
            if (m := _STORE.search(text)):
                put("store_city", m.group(1).strip(), line, m.span(1), method="endereço da loja (cidade - UF, CEP)", rule=(_STORE, 1, m.span(0)))
                put("store_uf", m.group(2), line, m.span(2), method="endereço da loja (cidade - UF, CEP)", rule=(_STORE, 2, m.span(0)))
                put("store_address", text[:m.end()].strip(), line, (0, m.end()), method="endereço da loja")
        self._due_date(lines, put)
        self._holder_block(lines, native, fields, put)
        self._confirm_by_line_reread(fields, rereads)
        self._confirm_by_repetition(fields, lines)
        for field in fields.values():
            field.pop("_line", None)
        return fields

    _REPEATABLE = {"state_registration", "reference_month", "issue_date", "due_date", "phone"}

    def _confirm_by_repetition(self, fields, lines):
        """Mesmo valor lido com confiança ≥ 80 em OUTRA linha do documento (ex.: canhoto)."""
        for kind in self._REPEATABLE & set(fields):
            field = fields[kind]
            if field["status"] != "INCONCLUSIVE":
                continue
            pattern = re.compile(rf"(?<![\d/-]){re.escape(field['value'])}(?![\d/-])")
            for line in lines:
                if line is field["_line"] or not (m := pattern.search(line["text"])):
                    continue
                boxes = self._boxes_for(line, m.span())
                confidence = min(float(b.confidence) for b in boxes)
                if confidence >= RELIABLE_CONFIDENCE:
                    field.update(status="CONFIRMED", corroboration={
                        "page_number": line["page"], "bounds_ocr": self._bounds_of(boxes),
                        "confidence": confidence, "raw": line["text"][:160]},
                        confirmation="mesmo valor lido em outra posição do documento")
                    break

    # Forma do valor e alfabeto da releitura por campo (só o recorte do valor).
    _DIGITS = "0123456789/-"
    _VALUE_FORMS = {
        "state_registration": (re.compile(r"\d{6,12}"), _DIGITS),
        "reference_month": (re.compile(r"\d{2}/\d{4}"), _DIGITS),
        "issue_date": (re.compile(r"\d{2}/\d{2}/\d{4}"), _DIGITS),
        "due_date": (re.compile(r"\d{2}/\d{2}/\d{4}"), _DIGITS),
        "phone": (re.compile(r"\d{2}-\d{4,5}-\d{4}"), _DIGITS),
        "store_uf": (re.compile(r"[A-Z]{2}"), "ABCDEFGHIJKLMNOPQRSTUVWXYZ"),
        "store_city": (re.compile(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ .'-]*[A-Za-zÀ-ÿ]"), None),
    }

    def _confirm_by_line_reread(self, fields, rereads):
        """Campo com confiança < 80: duas releituras locais.

        1) a linha do rótulo+valor (psm 7, sem restrição) com a mesma regra;
        2) só o recorte do valor, com alfabeto restrito e conferência da forma.
        Mesma leitura com confiança ≥ 80 → CONFIRMED (fonte OCR_LINE). Uma
        leitura diferente, também ≥ 80 → AMBIGUOUS. Divergência de baixa
        confiança é registrada em ``readings`` mas não muda o status.
        """
        if self.line_reader is None:
            return
        for kind, (pattern, group, match_boxes, value_boxes) in rereads.items():
            field = fields[kind]
            if field["status"] == "CONFIRMED":
                continue
            form, charset = self._VALUE_FORMS[kind]
            attempts = []
            if pattern is not None:
                attempts += [(self._crop(match_boxes), None, pattern, group, scale) for scale in self.SCALES]
            attempts += [(self._crop(value_boxes), charset, form, 0, scale) for scale in self.SCALES]
            readings = [{k: field[k] for k in ("value", "source", "confidence", "bounds_ocr", "raw")}]
            for bounds, alphabet, rule, index, scale in attempts:
                reread = self.line_reader(field["page_number"], bounds, alphabet, scale) or []
                text = " ".join(str(b.text) for b in reread)
                match = rule.search(text if alphabet is None else text.replace(" ", ""))
                if not match:
                    continue
                value = match.group(index).strip()
                hits = self._boxes_for({"boxes": reread}, match.span(index)) if alphabet is None else reread
                confidence = min(float(b.confidence) for b in hits)
                readings.append({"value": value, "source": "OCR_LINE", "confidence": confidence, "scale": scale,
                                 "bounds_ocr": self._bounds_of(hits), "raw": text[:160]})
                if confidence < RELIABLE_CONFIDENCE:
                    continue
                if fold(value) == fold(field["value"]):
                    field.update(status="CONFIRMED", source="OCR_LINE", confidence=confidence,
                                 bounds_ocr=readings[-1]["bounds_ocr"],
                                 confirmation=f"releitura local ({scale}×, psm 7) com a mesma leitura")
                    break
                field["status"] = "AMBIGUOUS"
            if len(readings) > 1:
                field["readings"] = readings

    @staticmethod
    def _crop(boxes):
        """Recorte do valor com margem proporcional à altura típica das caixas."""
        typical = [b for b in boxes if float(b.height) >= 5] or list(boxes)
        height = sorted(float(b.height) for b in typical)[len(typical) // 2]
        left = min(float(b.left) for b in typical)
        top = min(float(b.top) for b in typical)
        right = max(float(b.left) + float(b.width) for b in typical)
        return (max(0.0, left - height), max(0.0, top - .5 * height), right + height, top + 1.5 * height)

    @staticmethod
    def _bounds_of(boxes):
        left = min(float(b.left) for b in boxes)
        top = min(float(b.top) for b in boxes)
        right = max(float(b.left) + float(b.width) for b in boxes)
        bottom = max(float(b.top) + float(b.height) for b in boxes)
        return (round(left), round(top), round(right - left), round(bottom - top))

    # -------------------------------------------------------------- campos
    @staticmethod
    def _due_date(lines, put):
        for index, line in enumerate(lines):
            if not _DUE_LABEL.search(line["text"]):
                continue
            # A data fica na própria linha ou até três linhas abaixo, mesma página.
            for follow in lines[index:index + 4]:
                if follow["page"] != line["page"]:
                    break
                if (m := _DATE.search(follow["text"])):
                    put("due_date", m.group(1), follow, m.span(1), method="rótulo VENCIMENTO")
                    return

    def _holder_block(self, lines, native, fields, put):
        cep_index = next((i for i, line in enumerate(lines)
                          if _HOLDER_CEP.search(line["text"]) and not _STORE.search(line["text"])), None)
        name_index = self._holder_name_index(lines, cep_index)
        if name_index is None:
            return
        name_line = lines[name_index]
        repeated = self._repetitions(name_line["text"], lines, native) >= 2
        put("holder", name_line["text"].strip(), name_line, method="bloco de endereço do titular")
        if repeated:
            fields["holder"]["status"] = "CONFIRMED"
            fields["holder"]["confirmation"] = "nome repetido no documento (bloco de endereço e canhoto)"

        cep_line, match, source = None, None, "OCR_BOX"
        if cep_index is not None and cep_index > name_index:
            cep_line, match = lines[cep_index], _HOLDER_CEP.search(lines[cep_index]["text"])
        if match is None or cep_line["confidence"] is None or cep_line["confidence"] < RELIABLE_CONFIDENCE:
            reread = self._reread_holder_cep(lines, name_index)
            if reread is not None:
                cep_line, match, source = (*reread, "OCR_LINE")
        if match is None:
            return
        method = "bloco de endereço do titular (CEP CIDADE - UF)"
        put("holder_cep", match.group(1), cep_line, match.span(1), source=source, method=method)
        put("holder_city", match.group(2).strip(), cep_line, match.span(2), source=source, method=method)
        put("holder_uf", match.group(3).upper(), cep_line, match.span(3), source=source, method=method)

    def _holder_name_index(self, lines, cep_index):
        """Linha de nome (maiúsculas, ≥ 2 palavras) acima do CEP que se repete no documento."""
        if cep_index is None:
            # Sem CEP legível: primeiro nome em maiúsculas repetido no documento.
            candidates = range(len(lines))
        else:
            candidates = range(cep_index - 1, max(-1, cep_index - 6), -1)
        named = [i for i in candidates if _NAME.fullmatch(lines[i]["text"].strip())]
        repeated = [i for i in named if self._repetitions(lines[i]["text"], lines, "") >= 2]
        if repeated:
            return repeated[-1] if cep_index is not None else repeated[0]
        return None

    @staticmethod
    def _repetitions(name: str, lines, native: str) -> int:
        target = fold(name)
        pattern = re.compile(rf"(?<![A-Z]){re.escape(target)}(?![A-Z])")
        return sum(bool(pattern.search(fold(line["text"]))) for line in lines) + len(pattern.findall(native))

    def _reread_holder_cep(self, lines, name_index):
        """Relê, a partir da margem do bloco, as linhas abaixo do nome do titular."""
        if self.line_reader is None:
            return None
        name = lines[name_index]
        height = median(float(b.height) for b in name["boxes"])
        left = min(float(b.left) for b in name["boxes"]) - 10
        # Caixas do bloco: mesma página, abaixo do nome (até 7 linhas) e
        # começando na coluna do bloco (não depende da ordem das linhas).
        block = [b for line in lines if line["page"] == name["page"] for b in line["boxes"]
                 if name["bottom"] < float(b.top) < name["bottom"] + 7 * height
                 and left - 2 * height <= float(b.left) < left + 25 * height and float(b.height) >= 5]
        tops = sorted({float(b.top) for b in block})
        right = max([float(b.left) + float(b.width) for b in block] +
                    [float(b.left) + float(b.width) for b in name["boxes"]])
        for top in reversed(tops):  # o CEP fecha o bloco: começa de baixo
            bounds = (max(0.0, left), top - .6 * height, right + 10, top + 1.6 * height)
            best = None
            for scale in self.SCALES:
                boxes = self.line_reader(name["page"], bounds, None, scale)
                line = {"page": name["page"], "boxes": boxes or [], "bounds": bounds, "scale": scale,
                        "text": " ".join(str(b.text) for b in boxes or [])}
                if not boxes or not (match := _HOLDER_CEP.search(line["text"])):
                    continue
                line["confidence"] = min(float(b.confidence)
                                         for b in self._boxes_for(line, (match.start(1), match.end(3))))
                if best is None or line["confidence"] > best[0]["confidence"]:
                    best = (line, match)
                if line["confidence"] >= RELIABLE_CONFIDENCE:
                    break
            if best is not None:
                return best
        return None

    # ------------------------------------------------------------- suporte
    @staticmethod
    def _rows(boxes):
        """Linhas pelo CENTRO vertical das caixas.

        Hífens (altura 1) e caixas infladas pelo OCR caem na linha cuja faixa
        contém o seu centro; a faixa é definida pela primeira caixa de altura
        típica, então linhas vizinhas não se encadeiam.
        """
        by_page: dict[int, list] = {}
        for box in boxes:
            if type(getattr(box, "page_number", None)) is int:
                by_page.setdefault(box.page_number, []).append(box)
        for page in sorted(by_page):
            items = by_page[page]
            heights = sorted(float(b.height) for b in items if float(b.height) >= 5)
            typical = heights[len(heights) // 2] if heights else 10.0
            normal = lambda b: 5 <= float(b.height) <= 1.6 * typical
            rows: list[dict] = []
            ordered = sorted(items, key=lambda b: (not normal(b), float(b.top) + float(b.height) / 2))
            for box in ordered:
                center = float(box.top) + float(box.height) / 2
                matching = [row for row in rows
                            if row["top"] - .1 * row["h"] <= center <= row["top"] + 1.1 * row["h"]]
                target = min(matching, key=lambda row: abs(center - row["top"] - row["h"] / 2), default=None)
                if target is None:
                    if float(box.height) < 5 or float(box.height) > 3 * typical:
                        continue  # ruído isolado (hífen solto, caixa inflada sem linha)
                    # Fonte maior (ex.: vencimento em destaque) forma a própria linha.
                    target = {"top": float(box.top), "h": float(box.height), "boxes": []}
                    rows.append(target)
                target["boxes"].append(box)
            for row in sorted(rows, key=lambda r: r["top"]):
                yield page, sorted(row["boxes"], key=lambda b: float(b.left))

    def _lines(self, boxes) -> list[dict]:
        lines = []
        for page, row in self._rows(list(boxes or ())):
            for segment in self._ids._split_distant_boxes(row):
                text, spans, offset = [], [], 0
                for box in segment:
                    word = str(box.text)
                    spans.append((offset, offset + len(word), box))
                    text.append(word)
                    offset += len(word) + 1
                lines.append({
                    "page": page, "boxes": segment, "spans": spans, "text": " ".join(text),
                    "bottom": max(float(b.top) + float(b.height) for b in segment),
                    "confidence": min(float(b.confidence) for b in segment),
                })
        return lines

    @staticmethod
    def _boxes_for(line, span):
        start, end = span
        spans = line.get("spans")
        if not spans:
            # Linha relida: posições de texto recompostas na mesma ordem.
            spans, offset = [], 0
            for box in line["boxes"]:
                word = str(box.text)
                spans.append((offset, offset + len(word), box))
                offset += len(word) + 1
        return [box for begin, stop, box in spans if begin < end and start < stop] or line["boxes"]

    @staticmethod
    def _record(value, page, boxes, source, method, raw, native) -> dict:
        confidences = [float(b.confidence) for b in boxes]
        confidence = min(confidences) if confidences else None
        native_confirmed = bool(native) and bool(
            re.search(rf"(?<![\w]){re.escape(fold(value))}(?![\w])", native)
        )
        reliable = native_confirmed or (confidence is not None and confidence >= RELIABLE_CONFIDENCE)
        return {
            "value": value,
            "status": "CONFIRMED" if reliable else "INCONCLUSIVE",
            "source": source,
            "method": method,
            "page_number": page,
            "bounds_ocr": InvoiceFieldExtractor._bounds_of(boxes),
            "confidence": confidence,
            "native_confirmed": native_confirmed,
            "raw": raw[:160],
        }
