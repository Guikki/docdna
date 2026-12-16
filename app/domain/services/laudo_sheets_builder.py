"""Etapa 7: abas 01–06 no padrão do laudo, na frente da planilha (D3).

Só leem resultados já produzidos (Etapas 2–6): não executam detectores nem
reabrem PDFs. Na face da planilha entram apenas rótulos do laudo, em
português; os códigos internos ficam nas abas técnicas (07+). A ressalva
aparece uma vez em "01 - Conclusão" e uma vez em "06 - Recomendações e
limitações".
"""
from __future__ import annotations

import re
from typing import Any, Iterable

from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.domain.services import finding_catalog as C
from app.domain.services.conclusion_writer import CAVEAT
from app.domain.services.convergence_engine import holder_of
from app.domain.services.payment_instrument_service import brl

CONCLUSION, ORIGIN, BARS = "01 - Conclusão", "02 - Documentos e origem", "03 - Leitura das barras"
PER_DOCUMENT, CROSSINGS, RECOMMENDATIONS = "04 - Análise por documento", "05 - Cruzamentos", "06 - Recomendações e limitações"
SHEETS = (CONCLUSION, ORIGIN, BARS, PER_DOCUMENT, CROSSINGS, RECOMMENDATIONS)

_TITLE_FILL = PatternFill(fill_type="solid", fgColor="24184F")  # mesma identidade das abas técnicas
_SECTION_FILL = PatternFill(fill_type="solid", fgColor="29366B")
_HEADER_FILL = PatternFill(fill_type="solid", fgColor="E8E6F2")
_WHITE_BOLD = Font(color="FFFFFF", bold=True)
_BOLD = Font(bold=True)
_WRAP = Alignment(vertical="top", wrap_text=True)
_SEVERITY_FILL = {
    "ALTA": "F8D7DA", "Alta": "F8D7DA", "MÉDIA": "FFF3CD", "Média": "FFF3CD",
    "BAIXA": "E2E3E5", "Baixa": "E2E3E5", "SEM INDÍCIOS": "D1E7DD",
}

SOURCE_LABELS = {
    "OCR_BOX": "OCR da página", "OCR_CELL": "OCR da faixa de valores", "OCR_REGION": "OCR por região",
    "OCR_LINE": "OCR de releitura local", "NATIVE_SPAN": "texto nativo", "NATIVE_AGGREGATED": "texto nativo",
    "OCR_AGGREGATED": "OCR (texto agregado)",
}
STATUS_LABELS = {"CONFIRMED": "confirmado", "AMBIGUOUS": "ambíguo", "INCONCLUSIVE": "inconclusivo"}
IDENTIFIER_LABELS = {"account": "Número da conta", "customer": "Código do cliente",
                     "invoice": "Número da fatura", "automatic_debit": "Débito automático"}
RELATION_LABELS = {
    "TRANSPOSITION": "Dígitos vizinhos invertidos", "HAMMING": "Numeração quase idêntica",
    "SAME_MULTISET": "Mesmos algarismos rearranjados", "SHARED_PREFIX": "Prefixo longo comum",
}
MODULE_LABELS = {"modulo_10": "módulo 10", "modulo_11": "módulo 11"}
FIELD_LABELS = {
    "holder": "Titular", "holder_cep": "CEP da titular", "holder_city": "Cidade da titular",
    "holder_uf": "UF da titular", "store_city": "Cidade da loja emissora", "store_uf": "UF da loja emissora",
    "store_address": "Endereço da loja emissora", "state_registration": "Inscrição Estadual",
    "phone": "Telefone", "reference_month": "Mês de referência", "issue_date": "Data de emissão",
    "due_date": "Vencimento",
}


def _get(item: Any, name: str, default=None):
    if isinstance(item, dict):
        return item.get(name, default)
    return getattr(item, name, default)


def _as_list(value: Any) -> list:
    """Entradas opcionais: qualquer coisa que não seja coleção vira lista vazia."""
    return list(value) if isinstance(value, (list, tuple, set)) else []


def _code(item: Any) -> str:
    value = _get(item, "code")
    return str(getattr(value, "value", value) or "")


def _bounds(bounds) -> str:
    if not bounds:
        return ""
    if isinstance(bounds, dict):
        bounds = [bounds.get(k) for k in ("left", "top", "width", "height")]
    return "(" + ", ".join(str(round(float(v))) for v in bounds if v is not None) + ")"


_CAVEAT_SENTENCE = re.compile(r"\s*[^.;]*(?:;\s*)?[^.;]*não substitui perícia oficial[^.]*\.", re.I)


def _without_caveat(text: Any) -> str:
    """A ressalva fica só em 01 e 06: tira a frase repetida das descrições."""
    return _CAVEAT_SENTENCE.sub("", str(text or "")).strip()


class LaudoSheetsBuilder:

    def build(self, workbook, *, analyses: list[dict], cross_findings: Iterable[Any],
              identifier_comparisons: Iterable[dict], batch_conclusion: dict | None) -> dict[str, int]:
        analyses = [a for a in _as_list(analyses) if isinstance(a, dict) and a.get("id")]
        cross_findings = _as_list(cross_findings)
        identifier_comparisons = [c for c in _as_list(identifier_comparisons) if isinstance(c, dict)]
        conclusion = batch_conclusion if isinstance(batch_conclusion, dict) else {}
        sheets = {name: workbook.create_sheet(name, index) for index, name in enumerate(SHEETS)}
        rows = {
            CONCLUSION: self._conclusion(sheets[CONCLUSION], analyses, conclusion),
            ORIGIN: self._origin(sheets[ORIGIN], analyses),
            BARS: self._bars(sheets[BARS], analyses),
            PER_DOCUMENT: self._per_document(sheets[PER_DOCUMENT], analyses),
            CROSSINGS: self._crossings(sheets[CROSSINGS], analyses, cross_findings, identifier_comparisons,
                                       conclusion),
            RECOMMENDATIONS: self._recommendations(sheets[RECOMMENDATIONS], analyses, cross_findings,
                                                   identifier_comparisons),
        }
        workbook.active = 0
        return rows

    # ================================================================ util
    @staticmethod
    def _title(ws, text: str, width: int) -> None:
        ws.append([text])
        cell = ws.cell(row=ws.max_row, column=1)
        cell.fill, cell.font = _TITLE_FILL, Font(color="FFFFFF", bold=True, size=13)
        if width > 1:
            ws.merge_cells(start_row=ws.max_row, start_column=1, end_row=ws.max_row, end_column=width)

    @staticmethod
    def _section(ws, text: str, width: int) -> None:
        ws.append([])
        ws.append([text])
        cell = ws.cell(row=ws.max_row, column=1)
        cell.fill, cell.font = _SECTION_FILL, _WHITE_BOLD
        if width > 1:
            ws.merge_cells(start_row=ws.max_row, start_column=1, end_row=ws.max_row, end_column=width)

    @staticmethod
    def _header(ws, values: list[str]) -> None:
        ws.append(values)
        for cell in ws[ws.max_row]:
            cell.fill, cell.font = _HEADER_FILL, _BOLD
            cell.alignment = Alignment(vertical="center", wrap_text=True)

    @staticmethod
    def _paragraph(ws, text: str, width: int) -> None:
        ws.append([text])
        row = ws.max_row
        ws.cell(row=row, column=1).alignment = _WRAP
        if width > 1:
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=width)
        ws.row_dimensions[row].height = max(18, 15 * (len(text) // 130 + 1))

    @staticmethod
    def _finish(ws, widths: list[int]) -> None:
        for index, width in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(index)].width = width
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                if cell.alignment is None or not cell.alignment.wrap_text:
                    cell.alignment = _WRAP
        ws.sheet_view.showGridLines = False

    @staticmethod
    def _color(ws, column: int, value: str) -> None:
        color = _SEVERITY_FILL.get(value)
        if color:
            ws.cell(row=ws.max_row, column=column).fill = PatternFill(fill_type="solid", fgColor=color)

    @staticmethod
    def _name(analysis: dict) -> str:
        return str(analysis.get("original_filename") or analysis.get("id"))

    @staticmethod
    def _field(analysis: dict, kind: str) -> dict:
        return (analysis.get("invoice_fields") or {}).get(kind) or {}

    def _value(self, analysis: dict, kind: str) -> str:
        record = self._field(analysis, kind)
        return str(record.get("value") or "")

    @staticmethod
    def _identifier(analysis: dict, kind: str) -> tuple[str, str, list[str]]:
        """(valor exibido, status, leituras) de um identificador, sem escolher entre leituras."""
        items = [i for i in analysis.get("document_identifiers") or [] if i.get("kind") == kind]
        if not items:
            return "", "", []
        statuses = {i.get("selection_status") for i in items}
        confirmed = [i for i in items if i.get("selection_status") == "CONFIRMED"]
        if confirmed:
            item = confirmed[0]
            return str(item.get("formatted_value") or item.get("selected_value") or item.get("value")), \
                "CONFIRMED", []
        readings = sorted({str(i.get("value")) for i in items} |
                          {str(r.get("value")) for i in items for r in i.get("alternative_readings") or []
                           if r.get("value")})
        status = "AMBIGUOUS" if "AMBIGUOUS" in statuses else "INCONCLUSIVE"
        return " / ".join(readings), status, readings

    @staticmethod
    def _top_indicators(analysis: dict, severity: str = C.ALTA) -> list[str]:
        return [i["label"] for i in (analysis.get("convergence") or {}).get("indicators") or []
                if i.get("severity") == severity]

    # ======================================================== 01 Conclusão
    def _conclusion(self, ws, analyses, conclusion) -> int:
        width = 6
        self._title(ws, "Conclusão do lote", width)
        for sentence in conclusion.get("sentences") or ["Conclusão do lote não disponível (menos de dois documentos)."]:
            self._paragraph(ws, sentence, width)
        self._section(ws, "Quadro-resumo", width)
        self._header(ws, ["Processo", "Titular", "Tribunal", "Principais inconsistências", "Relevância", "Arquivo"])
        for analysis in analyses:
            provenance = analysis.get("provenance") or {}
            highs = self._top_indicators(analysis)
            mediums = self._top_indicators(analysis, C.MEDIA)
            main = "; ".join(highs) + (f" (e {len(mediums)} de gravidade média)" if mediums else "")
            relevance = str(analysis.get("relevance") or "não avaliada")
            ws.append([provenance.get("cnj_number") or "", holder_of(analysis) or "titular não confirmado",
                       provenance.get("court") or "", main or "nenhuma acima de informativa", relevance,
                       self._name(analysis)])
            self._color(ws, 5, relevance)
        self._section(ws, "Conclusão por documento", width)
        for analysis in analyses:
            if analysis.get("conclusion"):
                self._paragraph(ws, str(analysis["conclusion"]), width)
        self._section(ws, "Ressalva", width)
        self._paragraph(ws, CAVEAT, width)
        self._finish(ws, [28, 30, 12, 80, 16, 34])
        return len(analyses)

    # ================================================ 02 Documentos e origem
    def _origin(self, ws, analyses) -> int:
        self._header(ws, [
            "Processo", "DV do número CNJ", "Tribunal", "Sistema", "Titular", "Origem da juntada",
            "Registro de juntada no arquivo", "Arquivo", "SHA-256", "Gerador do PDF",
        ])
        for analysis in analyses:
            p = analysis.get("provenance") or {}
            if p.get("has_filing_stamp"):
                origin = "; ".join(x for x in (
                    f"assinado por {p['signer']}" if p.get("signer") else "",
                    f"CPF {p['signer_document_masked']}" if p.get("signer_document_masked") else "",
                    f"juntada em {p['filed_at']}" if p.get("filed_at") else "",
                    f"mov. {p['movement']}" if p.get("movement") else "",
                    f"Num. {p['document_number']}" if p.get("document_number") else "",
                    p.get("filing_event") or "", f"Arq.: {p['file_label']}" if p.get("file_label") else "",
                ) if x)
                stamp = f"{p.get('stamp_raw') or ''} ({p.get('stamp_source')}, linha {p.get('stamp_line')})"
                if p.get("process_number_matches_cnj") is False:
                    stamp += "; processo do carimbo diferente do número do arquivo"
            else:
                origin, stamp = "", p.get("filing_stamp_note") or "Arquivo sem carimbo de juntada."
            dv = "" if p.get("cnj_check_digit_ok") is None else ("confere" if p["cnj_check_digit_ok"]
                                                                 else f"não confere (esperado {p.get('cnj_expected_check_digit')})")
            ws.append([p.get("cnj_number") or "", dv,
                       (f"{p['court']}, pelo {p['court_source']}" if p.get("court_source") else p["court"])
                       if p.get("court") else "", p.get("system") or "não identificado",
                       holder_of(analysis) or "titular não confirmado", origin, stamp, self._name(analysis),
                       analysis.get("sha256") or "", p.get("pdf_creator") or ""])
        self._finish(ws, [27, 16, 30, 22, 28, 48, 60, 32, 66, 30])
        ws.freeze_panes = "A2"
        return len(analyses)

    # ================================================== 03 Leitura das barras
    def _bars(self, ws, analyses) -> int:
        width = 5
        itfs: dict[str, tuple[dict, list[str]]] = {}
        pixes: dict[str, tuple[dict, list[str]]] = {}
        for analysis in analyses:
            instruments = analysis.get("payment_instruments") or {}
            if instruments.get("itf"):
                itfs.setdefault(instruments["itf"]["content"], (instruments["itf"], []))[1].append(self._name(analysis))
            if instruments.get("pix"):
                key = instruments["pix"].get("payload") or instruments["pix"].get("txid") or ""
                pixes.setdefault(key, (instruments["pix"], []))[1].append(self._name(analysis))
        rows = 0
        for content, (itf, names) in itfs.items():
            self._title(ws, f"Código de barras (ITF) {content}", width)
            self._paragraph(ws, f"Lido em {len(names)} documento(s): {', '.join(names)}.", width)
            self._header(ws, ["Posição", "Dígitos", "Significado", "Valor interpretado", "Conferência"])
            module = MODULE_LABELS.get(itf.get("module"), itf.get("module") or "")
            for row in (
                ("1", itf.get("product"), "Identificação do produto", "8 = arrecadação", ""),
                ("2", itf.get("segment"), "Segmento", itf.get("segment_name") or "", ""),
                ("3", itf.get("value_id"), "Identificador de valor", itf.get("value_kind") or "",
                 f"DV calculado pelo {module}" if module else ""),
                ("4", itf.get("general_dv"), "Dígito verificador geral", "",
                 "confere" if itf.get("general_dv_ok") else "não confere"),
                ("5–15", itf.get("value_field"), "Valor", brl(itf["amount"]) if itf.get("amount") else "", ""),
                ("16–19", itf.get("company"), "Identificação da empresa ou órgão", "", ""),
                ("20–44", itf.get("free_field"), "Campo livre da empresa", "", ""),
            ):
                ws.append(list(row))
                rows += 1
            ws.append(["Linha derivada", itf.get("derived_line"), "Linha digitável que corresponde a este código",
                       "4 blocos de 11 dígitos + DV", ""])
            reads = itf.get("reads") or []
            if reads:
                scales = ", ".join(f"{read.get('scale'):g}×" for read in reads if read.get("scale"))
                ws.append(["Leituras", f"{len(reads)} leituras ({scales})", "Releitura do símbolo em outras escalas",
                           "concordam" if itf.get("reads_agree") else "divergem", ""])
            rows += 2
            ws.append([])
        for _, (pix, names) in pixes.items():
            self._title(ws, "QR Code Pix (BR Code)", width)
            self._paragraph(ws, f"Lido em {len(names)} documento(s): {', '.join(names)}.", width)
            self._header(ws, ["Campo (ID)", "Conteúdo", "Significado", "Valor interpretado", "Conferência"])
            for row in (
                ("00", pix.get("payload_format"), "Versão do payload", "", ""),
                ("01", pix.get("point_of_initiation"), "Ponto de iniciação",
                 "dinâmico (uso único)" if pix.get("dynamic") else "estático", ""),
                ("26.25", pix.get("url"), "URL da cobrança no PSP", pix.get("psp") or "", ""),
                ("txid", pix.get("txid"), "Identificador da cobrança", "", ""),
                ("26.01", pix.get("key"), "Chave Pix", "", ""),
                ("52", pix.get("merchant_category"), "Categoria do recebedor", "", ""),
                ("53", pix.get("currency"), "Moeda", "real (986)" if pix.get("currency") == "986" else "", ""),
                ("54", pix.get("amount"), "Valor", brl(pix["amount"]) if pix.get("amount") else "", ""),
                ("58", pix.get("country"), "País", "", ""),
                ("59", pix.get("merchant_name"), "Recebedor", "", ""),
                ("60", pix.get("merchant_city"), "Cidade do recebedor", "", ""),
                ("62.05", pix.get("txid_field"), "Referência", "", ""),
                ("63", pix.get("crc"), "CRC16 recebido", f"calculado {pix.get('crc_calculated')}",
                 "confere" if pix.get("crc_ok") else "não confere"),
            ):
                if row[1] not in (None, ""):
                    ws.append(list(row))
                    rows += 1
            ws.append([])
        if not itfs and not pixes:
            self._paragraph(ws, "Nenhum código de barras de arrecadação ou QR Code Pix decodificado no lote.", width)
        self._finish(ws, [16, 52, 40, 34, 26])
        return rows

    # ============================================== 04 Análise por documento
    def _per_document(self, ws, analyses) -> int:
        width = 4
        for number, analysis in enumerate(analyses, 1):
            holder = holder_of(analysis) or "titular não confirmado"
            self._title(ws, f"Documento {number}: {holder} ({self._name(analysis)})", width)
            relevance = str(analysis.get("relevance") or "não avaliada")
            ws.append(["Relevância", relevance])
            self._color(ws, 2, relevance)
            if analysis.get("conclusion"):
                self._paragraph(ws, str(analysis["conclusion"]), width)

            self._section(ws, "Dados do comprovante", width)
            self._header(ws, ["Campo", "Valor", "Leitura", "Origem (página, caixa em pixels OCR 2×)"])
            for label, kind in (("Titular", "holder"), ("CEP", "holder_cep"), ("Cidade/UF da titular", "holder_city"),
                                ("Loja emissora", "store_city"), ("Telefone", "phone"),
                                ("Inscrição Estadual", "state_registration"), ("Mês de referência", "reference_month"),
                                ("Emissão", "issue_date"), ("Vencimento", "due_date")):
                record = self._field(analysis, kind)
                if not record:
                    continue
                value = str(record.get("value") or "")
                if kind == "holder_city":
                    value += f"/{self._value(analysis, 'holder_uf')}"
                if kind == "store_city":
                    value += f"/{self._value(analysis, 'store_uf')}"
                reading = STATUS_LABELS.get(record.get("status"), "")
                if record.get("confidence") is not None:
                    reading += f" (confiança {record['confidence']:g})"
                if record.get("native_confirmed"):
                    reading += "; confere com o texto nativo"
                ws.append([label, value, reading,
                           f"pág. {record.get('page_number')}, {_bounds(record.get('bounds_ocr'))}, "
                           f"{SOURCE_LABELS.get(record.get('source'), 'OCR')}"])

            self._section(ws, "Elementos de pagamento e identificadores", width)
            self._header(ws, ["Elemento", "Conteúdo no documento", "Resultado da leitura técnica", "Origem"])
            for row in self._element_rows(analysis):
                ws.append(row)

            self._section(ws, "Inconsistências", width)
            self._header(ws, ["Nº", "Inconsistência", "Gravidade", "Descrição"])
            findings = (analysis.get("convergence") or {}).get("findings") or []
            listed = self._numbered(findings)
            for index, (label, severity, description) in enumerate(listed, 1):
                ws.append([f"[{index}]", label, severity, description])
                self._color(ws, 3, severity)
            if not listed:
                ws.append(["", "Nenhuma inconsistência acima de informativa", "", ""])
            ws.append([])
        self._finish(ws, [26, 50, 46, 70])
        return len(analyses)

    def _element_rows(self, analysis) -> list[list[str]]:
        rows = []
        instruments = analysis.get("payment_instruments") or {}
        itf, pix = instruments.get("itf") or {}, instruments.get("pix") or {}
        if itf:
            rows.append(["Código de barras (ITF)", itf.get("content"),
                         f"DV geral {'confere' if itf.get('general_dv_ok') else 'não confere'}; "
                         f"{itf.get('segment_name') or ''}; valor {brl(itf['amount']) if itf.get('amount') else '—'}; "
                         f"empresa {itf.get('company')}",
                         ", ".join(f"pág. {o.get('page_number')}" for o in itf.get("occurrences") or [])])
        for comparison in analysis.get("barcode_line_comparisons") or []:
            line = _get(comparison, "printed_numeric_line")
            if not line or not _get(comparison, "detected_barcode"):
                continue
            details = {**self._mismatch_details(analysis, line), **(_get(comparison, "evidence_details") or {})}
            validation = next((v for v in analysis.get("numeric_line_validations") or []
                               if _get(v, "normalized_content") == line), None)
            status = str(getattr(_get(validation, "status"), "value", _get(validation, "status")) or "")
            result = {"invalid": "Inválida", "valid": "Válida", "inconclusive": "Inconclusiva"}.get(status, "")
            text = f"{result}: {_get(validation, 'message')}" if validation is not None else ""
            if details.get("positional_distance") is not None:
                text += f" Difere da linha derivada do ITF em {details['positional_distance']} de 44 posições."
            where = [f"pág. {details.get('page') or '?'}", _bounds(details.get("line_bounds_ocr")),
                     SOURCE_LABELS.get(str(details.get("line_source") or "").upper(), "")]
            rows.append(["Linha digitável impressa", line, text.strip(), ", ".join(x for x in where if x)])
        for evidence in analysis.get("evidences") or []:
            if _code(evidence) in {"PRINTED_AMOUNT_DIVERGES_FROM_ENCODED", "PRINTED_AMOUNT_DIVERGES_FROM_ONE_ENCODED"}:
                details = _get(evidence, "evidence_details") or {}
                printed = details.get("printed") or {}
                encoded = "; ".join(f"{'código de barras' if e.get('source') == 'ITF' else 'QR Code Pix'} "
                                    f"{brl(e['amount'])}" for e in details.get("encoded") or [])
                rows.append(["Valor impresso", brl(printed["amount"]) if printed.get("amount") else "",
                             f"Diverge do valor codificado ({encoded})",
                             f"pág. {details.get('page')}, {_bounds(printed.get('bounds_ocr'))}"])
        if pix:
            rows.append(["QR Code Pix", f"txid {pix.get('txid')}" if pix.get("txid") else pix.get("payload", "")[:60],
                         f"{'dinâmico' if pix.get('dynamic') else 'estático'}; CRC16 "
                         f"{'confere' if pix.get('crc_ok') else 'não confere'}; recebedor {pix.get('merchant_name')}; "
                         f"valor {brl(pix['amount']) if pix.get('amount') else '—'}",
                         ", ".join(f"pág. {o.get('page_number')}" for o in pix.get("occurrences") or [])])
        for kind, label in IDENTIFIER_LABELS.items():
            value, status, readings = self._identifier(analysis, kind)
            if not value:
                continue
            result = STATUS_LABELS.get(status, "")
            if status == "AMBIGUOUS":
                result = f"ambíguo: {len(readings)} leituras divergentes registradas, sem escolha entre elas"
            candidates = [i for i in analysis.get("document_identifiers") or [] if i.get("kind") == kind]
            item = next((i for i in candidates if i.get("selection_status") == "CONFIRMED"),
                        candidates[0] if candidates else {})
            where = [f"pág. {item.get('page_number') or '?'}", _bounds(item.get("value_region")),
                     SOURCE_LABELS.get(item.get("source"), "leitura")]
            rows.append([label, value, result, ", ".join(x for x in where if x)])
        return rows

    @staticmethod
    def _mismatch_details(analysis, line) -> dict:
        for evidence in analysis.get("evidences") or []:
            details = _get(evidence, "evidence_details") or {}
            if _code(evidence) == "BARCODE_LINE_MISMATCH" and line in str(details):
                return details
        return {}

    @staticmethod
    def _numbered(findings: list[dict]) -> list[tuple[str, str, str]]:
        """Uma linha por rótulo do laudo (achados repetidos do mesmo tipo se somam)."""
        grouped: dict[str, list[dict]] = {}
        for finding in findings:
            if C.RANK.get(finding.get("severity"), 0) > 0:
                grouped.setdefault(finding["label"], []).append(finding)
        listed = []
        for label, items in grouped.items():
            items = sorted(items, key=lambda f: -C.RANK[f["severity"]])
            description = _without_caveat(items[0].get("description"))
            if len(items) > 1:
                description += f" ({len(items)} ocorrências deste tipo.)"
            listed.append((label, items[0]["severity"], description))
        return sorted(listed, key=lambda x: -C.RANK[x[1]])

    # ======================================================= 05 Cruzamentos
    def _crossings(self, ws, analyses, cross_findings, comparisons, conclusion) -> int:
        width = 5
        by_id = {str(a["id"]): a for a in analyses}
        rows = 0
        self._title(ws, "Repetição integral (lado a lado)", width)
        groups: dict[tuple, list[dict]] = {}
        for comparison in comparisons:
            if comparison.get("relation") == "EXACT":
                ids = tuple(sorted({str(p.get("analysis_id")) for p in comparison.get("participants") or []}))
                groups.setdefault(ids, []).append(comparison)
        if not groups:
            self._paragraph(ws, "Nenhum identificador cadastral repetido entre documentos.", width)
        for ids, _ in groups.items():
            docs = [by_id[i] for i in ids if i in by_id]
            if len(docs) < 2:
                continue
            self._header(ws, ["Campo", *[holder_of(d) or self._name(d) for d in docs], "Resultado"][:width + 3])
            fields = [("Titular", lambda d: holder_of(d) or ""),
                      ("Cidade/UF", lambda d: f"{self._value(d, 'holder_city')}/{self._value(d, 'holder_uf')}"),
                      ("Telefone", lambda d: self._value(d, "phone"))]
            fields += [(label, lambda d, k=kind: self._identifier(d, k)[0]) for kind, label in IDENTIFIER_LABELS.items()]
            fields += [("Arquivo", self._name)]
            for label, getter in fields:
                values = [getter(d) for d in docs]
                same = len(set(values)) == 1 and values[0] not in ("", "/")
                ws.append([label, *values, "Idêntico" if same else "Diferente"])
                if same and label != "Arquivo":
                    ws.cell(row=ws.max_row, column=len(docs) + 2).fill = PatternFill(fill_type="solid",
                                                                                      fgColor="F8D7DA")
                rows += 1
            ws.append([])

        self._section(ws, "Numeração quase idêntica", width)
        self._header(ws, ["Comparação", "Valores", "Diferença", "Documentos", "Mesmo documento"])
        near = [c for c in comparisons if c.get("relation") in RELATION_LABELS]
        for comparison in near:
            documents = sorted({p.get("filename") for p in comparison.get("participants") or []})
            values = comparison.get("value") if comparison.get("relation") == "SHARED_PREFIX" else \
                f"{comparison.get('value')} × {comparison.get('other_value')}"
            ws.append([f"{RELATION_LABELS[comparison['relation']]}: {comparison.get('label')}", values,
                       self._difference(comparison), "; ".join(documents),
                       "sim" if comparison.get("same_document") else "não"])
            rows += 1
        if not near:
            ws.append(["Nenhuma relação de quase igualdade entre identificadores."])

        reinforcement = [c for c in comparisons if c.get("relation") == "FAMILY_NEAR_MATCH"]
        if reinforcement:
            self._section(ws, "Reforço dentro da família de modelo (não conta como indício)", width)
            self._paragraph(ws, "Critério mais amplo, aplicado só entre documentos já ligados por código de barras, "
                                "Pix ou identificadores idênticos: prefixo comum de pelo menos 6 algarismos e até 3 "
                                "algarismos diferentes. Isoladamente, semelhança desse grau pode ocorrer entre "
                                "clientes legítimos, porque a numeração é emitida em faixas.", width)
            self._header(ws, ["Comparação", "Valores", "Diferença", "Documentos", "Prefixo comum"])
            for comparison in reinforcement:
                documents = sorted({p.get("filename") for p in comparison.get("participants") or []})
                detail = comparison.get("detail") or {}
                ws.append([f"Numeração próxima: {comparison.get('label')}",
                           f"{comparison.get('value')} × {comparison.get('other_value')}",
                           self._difference(comparison), "; ".join(documents),
                           f"{detail.get('prefix_length')} algarismos"])
                rows += 1

        self._section(ws, "Elementos comuns e achados do lote", width)
        for element in conclusion.get("common_elements") or []:
            self._paragraph(ws, f"Comum a todos: {element}.", width)
        self._header(ws, ["Achado", "Gravidade", "Documentos", "Descrição", "Quantidade"])
        for finding in cross_findings:
            entry = C.entry(_code(finding))
            if entry is None and _code(finding) != "TEMPLATE_FAMILY":
                continue
            label = entry.label if entry else "Família de modelo"
            severity = entry.severity if entry else C.INFO
            ids = [str(x) for x in _get(finding, "document_ids") or []]
            names = [self._name(by_id[i]) for i in ids if i in by_id]
            ws.append([label, severity, "; ".join(names), _without_caveat(_get(finding, "description")), len(ids)])
            self._color(ws, 2, severity)
            rows += 1
        self._finish(ws, [40, 46, 40, 70, 14])
        return rows

    @staticmethod
    def _difference(comparison: dict) -> str:
        detail = comparison.get("detail") or {}
        relation = comparison.get("relation")
        if relation == "SHARED_PREFIX":
            return f"{len(detail.get('distinct_values') or [])} valores distintos com {detail.get('prefix_length')} algarismos iniciais comuns"
        positions = detail.get("differing_positions") or ([detail.get("position"), (detail.get("position") or 0) + 1]
                                                          if detail.get("position") else [])
        if not positions:
            return ""
        return f"{'posição' if len(positions) == 1 else 'posições'} {', '.join(map(str, positions))}"

    # ============================================ 06 Recomendações e limitações
    def _recommendations(self, ws, analyses, cross_findings, comparisons) -> int:
        width = 3
        self._title(ws, "Recomendações", width)
        recommendations = self._recommendation_texts(analyses, cross_findings, comparisons)
        for index, text in enumerate(recommendations, 1):
            ws.append([f"{index}.", text])
            ws.merge_cells(start_row=ws.max_row, start_column=2, end_row=ws.max_row, end_column=width)
        if not recommendations:
            ws.append(["", "Nenhuma diligência específica sugerida pelos achados."])

        self._section(ws, "Limitações", width)
        limitations = [CAVEAT, "Regra de relevância (versão " + C.CATALOG_VERSION + " do catálogo): " + C.BANDS_RULE,
                       "Sinais estatísticos (blocos pandigitais, algarismos únicos) usam o modelo de algarismos "
                       "independentes e uniformes; indicam composição improvável, não impossível."]
        provisional = sorted({e.label for e in C.CATALOG.values() if e.provisional})
        if provisional:
            limitations.append("Gravidades fixadas provisoriamente, fora da tabela de referência: "
                               + "; ".join(provisional) + ".")
        pending = []
        for analysis in analyses:
            for kind, label in IDENTIFIER_LABELS.items():
                value, status, readings = self._identifier(analysis, kind)
                if status in {"AMBIGUOUS", "INCONCLUSIVE"}:
                    pending.append(f"{label} de {holder_of(analysis) or self._name(analysis)}: "
                                   f"{STATUS_LABELS[status]} ({value})")
            for kind, record in (analysis.get("invoice_fields") or {}).items():
                if record.get("status") in {"AMBIGUOUS", "INCONCLUSIVE"}:
                    pending.append(f"{FIELD_LABELS.get(kind, 'Campo da fatura')} de "
                                   f"{holder_of(analysis) or self._name(analysis)}: "
                                   f"{STATUS_LABELS[record['status']]} ({record.get('value')})")
        if pending:
            limitations.append("Leituras sem confirmação (não usadas como indício): " + "; ".join(pending) + ".")
        unstamped = [self._name(a) for a in analyses if not (a.get("provenance") or {}).get("has_filing_stamp")]
        if unstamped:
            limitations.append("Arquivos sem carimbo de juntada (signatário e data não constam do arquivo): "
                               + ", ".join(unstamped) + ".")
        for text in limitations:
            ws.append(["•", text])
            ws.merge_cells(start_row=ws.max_row, start_column=2, end_row=ws.max_row, end_column=width)
        self._finish(ws, [6, 90, 40])
        for row in ws.iter_rows(min_row=2):
            text = str(row[1].value or "") if len(row) > 1 else ""
            ws.row_dimensions[row[0].row].height = max(18, 15 * (len(text) // 120 + 1))
        return len(recommendations) + len(limitations)

    def _recommendation_texts(self, analyses, cross_findings, comparisons) -> list[str]:
        texts = []
        groups: dict[tuple, list[str]] = {}
        for analysis in analyses:
            values = tuple(f"{label.lower()} {self._identifier(analysis, kind)[0]}"
                           for kind, label in IDENTIFIER_LABELS.items()
                           if self._identifier(analysis, kind)[1] == "CONFIRMED")
            if values:
                groups.setdefault(values, []).append(holder_of(analysis) or self._name(analysis))
        identifiers = [f"{' e '.join(holders)} ({'mesmos identificadores' if len(holders) > 1 else 'identificadores'}"
                       f": {', '.join(values)})" for values, holders in groups.items()]
        if identifiers:
            texts.append("Oficiar a operadora (Telefônica Brasil / Vivo) para confirmar a existência e a titularidade "
                         "dos identificadores: " + "; ".join(identifiers) + ".")
        codes = {_code(f): f for f in cross_findings}
        if "DUPLICATE_ITF" in codes:
            itf = (_get(codes["DUPLICATE_ITF"], "metadata") or {}).get("itf")
            texts.append(f"Varrer a base de processos pelo código de barras {itf} e pelas linhas digitáveis impressas "
                         "nos documentos, para localizar outros comprovantes do mesmo modelo.")
        if "PIX_DYNAMIC_REUSED" in codes:
            metadata = _get(codes["PIX_DYNAMIC_REUSED"], "metadata") or {}
            texts.append(f"Consultar o PSP {metadata.get('psp')} sobre a cobrança Pix txid {metadata.get('txid')} "
                         "(recebedor, valor, data de criação e pagamentos) e varrer a base por esse identificador.")
        prefixes = [c for c in comparisons if c.get("relation") == "SHARED_PREFIX"]
        for prefix in prefixes:
            kinds = str(prefix.get("label") or "").lower().replace(" × ", " ou ")
            texts.append(f"Varrer a base por identificadores ({kinds}) que comecem por {prefix.get('value')}.")
        unstamped = [self._name(a) for a in analyses if not (a.get("provenance") or {}).get("has_filing_stamp")]
        if unstamped:
            texts.append("Obter no sistema do tribunal a origem da juntada (signatário, data e número do documento) "
                         "dos arquivos sem carimbo: " + ", ".join(unstamped) + ".")
        return texts
