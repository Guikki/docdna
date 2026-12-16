"""Camada de leitura do golden test: extrai FATOS do resultado do pipeline.

As asserções falam sobre dados do documento; estas funções sabem onde cada
fato mora. Para funcionalidades ainda não implementadas, a função lê o
CONTRATO PLANEJADO da etapa e devolve None/vazio enquanto ele não existe.

Contratos planejados (benchmark/DIAGNOSTICO.md, seção 5):

Etapa 1 — validador determinístico
  NumericLineValidation.status            INVALID para regra violada
  NumericLineValidation.violations        tuple[str] (FIRST_DIGIT_NOT_8, SEGMENT_MISMATCH_ITF, VALUE_ID_INVALID, ...)
  NumericLineValidation.check_digits_by_module  {"modulo_10": int, "modulo_11": int}
  BarcodeLineComparison.status            MISMATCH (divergência confirmada)
  BarcodeLineComparison.evidence_details  {"positional_distance": int, "derived_line": str,
                                           "derived_line_found_in_document": bool, ...}
Etapa 2 — instrumentos de pagamento
  analysis["payment_instruments"] = {"itf": {...}, "pix": {...}}
  Evidence PRINTED_AMOUNT_DIVERGES_FROM_ENCODED (severity high)
Etapa 3 — campos da fatura
  analysis["invoice_fields"][kind] = {"value", "source", "confidence", "page_number", "bbox"}
  débito automático no formato NNNNNNNNNNN-N
Etapa 4 — similaridade e fabricação
  analysis["fabrication_signals"] = [{"code", "target", "detail"}]
  identifier_comparisons com relation ∈ {EXACT, HAMMING, TRANSPOSITION, SHARED_PREFIX, SAME_MULTISET}
Etapa 5 — contexto e proveniência
  analysis["context_findings"] = [{"code", ...}]; analysis["provenance"] = {...}
  CrossValidationFinding STATE_REGISTRATION_ACROSS_UFS
Etapa 6 — convergência
  analysis["relevance"] ∈ {"ALTA", "MÉDIA", "BAIXA", "SEM INDÍCIOS", "ANÁLISE LIMITADA"}
Etapa 7 — planilha (abas 01-06)
"""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal
from typing import Any, Iterable


def get(obj: Any, name: str, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def enum_value(value) -> str | None:
    if value is None:
        return None
    return str(get(value, "value", value)).lower()


def fold(text: str | None) -> str:
    text = unicodedata.normalize("NFKD", str(text or ""))
    return re.sub(r"\s+", " ", "".join(c for c in text if not unicodedata.combining(c))).strip().upper()


# --------------------------------------------------------------------- códigos
def barcodes(analysis: dict, kind: str) -> list:
    wanted = {"itf": "itf", "qr": "qr"}[kind]
    return [b for b in analysis.get("barcodes", [])
            if wanted in str(get(b, "format", "")).lower().replace(" ", "")]


def itf_contents(analysis: dict) -> set[str]:
    return {get(b, "content") for b in barcodes(analysis, "itf")}


def financial_amounts(analysis: dict, source: str) -> set[Decimal]:
    values = (analysis.get("financial_reconciliation") or {}).get("values", [])
    return {Decimal(v["amount"]) for v in values if v.get("source") == source}


def payment_instruments(analysis: dict) -> dict:
    return analysis.get("payment_instruments") or {}


def itf_decomposition(analysis: dict) -> dict:
    return payment_instruments(analysis).get("itf") or {}


def pix(analysis: dict) -> dict:
    return payment_instruments(analysis).get("pix") or {}


# ----------------------------------------------------------- linha digitável
def payment_line_validation(analysis: dict, digits: str):
    """Validação da linha impressa com os dígitos esperados (única)."""
    matches = [v for v in analysis.get("numeric_line_validations", [])
               if get(v, "normalized_content") == digits]
    return matches[0] if matches else None


def payment_line_comparisons(analysis: dict, digits: str) -> list:
    return [c for c in analysis.get("barcode_line_comparisons", [])
            if get(c, "printed_numeric_line") == digits]


def comparison_detail(analysis: dict, digits: str, key: str):
    for comparison in payment_line_comparisons(analysis, digits):
        value = (get(comparison, "evidence_details") or {}).get(key)
        if value is not None:
            return value
    return None


def payment_line_kind(analysis: dict, digits: str) -> str | None:
    for line in analysis.get("printed_numeric_lines", []):
        if get(line, "normalized_content") == digits:
            return get(line, "contextual_kind")
    return None


# -------------------------------------------------------------- evidências
def evidences(analysis: dict, code: str) -> list:
    return [e for e in analysis.get("evidences", []) if get(e, "code") == code]


# --------------------------------------------------------- campos da fatura
def field(analysis: dict, kind: str) -> str | None:
    """Valor de um campo cadastral confirmado.

    Etapa 3: analysis["invoice_fields"][kind]["value"].
    Hoje: document_identifiers com selection_status CONFIRMED (sem formato do DV).
    """
    structured = (analysis.get("invoice_fields") or {}).get(kind)
    if structured:
        return structured.get("value")
    values = {
        item.get("formatted_value") or item.get("selected_value")
        for item in analysis.get("document_identifiers") or []
        if item.get("kind") == kind and item.get("selection_status") == "CONFIRMED"
    }
    values.discard(None)
    return next(iter(values)) if len(values) == 1 else None


def field_readings(analysis: dict, kind: str) -> set[str]:
    """Todas as leituras (dígitos) registradas para o campo: principal e alternativas."""
    values = set()
    for item in analysis.get("document_identifiers") or []:
        if item.get("kind") != kind:
            continue
        values.add(item.get("value"))
        for key in ("alternative_readings", "supporting_readings", "superseded_readings"):
            values.update(reading.get("value") for reading in item.get(key) or [])
    values.discard(None)
    return values


def invoice_field(analysis: dict, kind: str) -> dict:
    return (analysis.get("invoice_fields") or {}).get(kind) or {}


def field_statuses(analysis: dict, kind: str) -> set[str]:
    return {item.get("selection_status") for item in analysis.get("document_identifiers") or []
            if item.get("kind") == kind}


# ------------------------------------------------------- sinais e contexto
def fabrication_signals(analysis: dict, code: str, target: str | None = None) -> list[dict]:
    return [s for s in analysis.get("fabrication_signals") or []
            if s.get("code") == code and (target is None or s.get("target") == target)]


def context_findings(analysis: dict, code: str) -> list[dict]:
    return [f for f in analysis.get("context_findings") or [] if f.get("code") == code]


def provenance(analysis: dict) -> dict:
    return analysis.get("provenance") or {}


def relevance(analysis: dict) -> str | None:
    return analysis.get("relevance")


# ----------------------------------------------------------------- lote
def identifier_relations(comparisons: Iterable[dict], relation: str) -> list[dict]:
    return [c for c in comparisons if c.get("relation") == relation]


def participant_ids(item: dict) -> set[str]:
    return {str(p.get("analysis_id")) for p in item.get("participants") or []}


def cross_findings(findings: Iterable, code: str) -> list:
    return [f for f in findings if get(f, "code") == code]


# -------------------------------------------------------------- planilha
def sheet(workbook, suffix: str):
    """Aba pelo nome sem prefixo numérico (sobrevive à renumeração da Etapa 7)."""
    for worksheet in workbook.worksheets:
        if re.sub(r"^\d+\s*-\s*", "", worksheet.title) == suffix:
            return worksheet
    return None


def summary_value(workbook, label: str):
    worksheet = sheet(workbook, "Resumo técnico") or sheet(workbook, "Resumo")
    for row in worksheet.iter_rows(values_only=True):
        if row and row[0] == label:
            return row[1]
    return None
