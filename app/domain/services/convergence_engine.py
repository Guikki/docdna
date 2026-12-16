"""Etapa 6: relevância por convergência de indícios independentes (D2, v1).

Entrada por documento: as evidências da análise, os sinais de fabricação, a
coerência de contexto e (no lote) os achados de cruzamento e as relações
entre identificadores que envolvem o documento. Cada achado é normalizado
pelo catálogo (rótulo do laudo, gravidade, fonte de dado) e leva a sua
referência de origem. Indícios da mesma fonte de dado contam UMA vez, com a
maior gravidade entre eles. A faixa sai das regras em ``BANDS_RULE``.

A relevância é um campo novo (``relevance``): não substitui o status
analítico existente nem a triagem da tela.
"""
from __future__ import annotations

from typing import Any, Iterable

from app.domain.services import finding_catalog as C

ALTA_BAND, MEDIA_BAND, BAIXA_BAND = "ALTA", "MÉDIA", "BAIXA"
NONE_BAND, LIMITED_BAND = "SEM INDÍCIOS", "ANÁLISE LIMITADA"


def _get(item: Any, name: str, default=None):
    if isinstance(item, dict):
        return item.get(name, default)
    return getattr(item, name, default)


def _text(value: Any) -> str:
    return str(getattr(value, "value", value) or "")


def holder_of(analysis: dict) -> str | None:
    holder = (analysis.get("invoice_fields") or {}).get("holder") or {}
    if holder.get("status") == "CONFIRMED" and holder.get("value"):
        return " ".join(str(holder["value"]).upper().split())
    return None


class ConvergenceEngine:

    # ------------------------------------------------------------------ API
    def evaluate(self, analysis: dict, *, cross_findings: Iterable[Any] = (),
                 identifier_comparisons: Iterable[dict] = (), holders: dict[str, str | None] | None = None,
                 scope: str = "lote") -> dict:
        analysis_id = str(analysis.get("id") or "")
        holders = holders or {}
        findings = [
            *self._document_findings(analysis),
            *self._cross_findings(analysis_id, cross_findings, holders),
            *self._identifier_findings(analysis_id, identifier_comparisons, holders),
        ]
        indicators = self._indicators(findings)
        counts = {severity: sum(1 for i in indicators if i["severity"] == severity)
                  for severity in (C.ALTA, C.MEDIA, C.BAIXA)}
        limited = self._limited(analysis)
        return {
            "relevance": self._band(counts, limited), "scope": scope,
            "independent_counts": {"alta": counts[C.ALTA], "media": counts[C.MEDIA], "baixa": counts[C.BAIXA]},
            "indicators": indicators, "findings": findings, "limited_analysis": limited,
            "rule": C.BANDS_RULE, "catalog_version": C.CATALOG_VERSION,
        }

    # --------------------------------------------------------------- faixas
    @staticmethod
    def _band(counts: dict, limited: bool) -> str:
        if counts[C.ALTA] >= 3:
            return ALTA_BAND
        if counts[C.ALTA] >= 1 or counts[C.MEDIA] >= 3:
            return MEDIA_BAND
        if limited:
            return LIMITED_BAND
        if counts[C.MEDIA] or counts[C.BAIXA]:
            return BAIXA_BAND
        return NONE_BAND

    @staticmethod
    def _limited(analysis: dict) -> bool:
        itf = (analysis.get("payment_instruments") or {}).get("itf") or {}
        lines = analysis.get("printed_numeric_lines") or []
        return not itf and not lines

    @staticmethod
    def _indicators(findings: list[dict]) -> list[dict]:
        """Um indício por fonte de dado, com a maior gravidade e todos os achados que o sustentam."""
        grouped: dict[str, list[dict]] = {}
        for finding in findings:
            if C.RANK.get(finding["severity"], 0) > 0:
                grouped.setdefault(finding["data_source"], []).append(finding)
        indicators = []
        for source, items in grouped.items():
            items = sorted(items, key=lambda f: -C.RANK[f["severity"]])
            labels = list(dict.fromkeys(f["label"] for f in items))
            indicators.append({
                "data_source": source, "source_label": C.SOURCE_LABELS.get(source, source),
                "severity": items[0]["severity"], "label": labels[0], "labels": labels,
                "reinforced": len(items) > 1, "supporting_findings": len(items),
            })
        return sorted(indicators, key=lambda i: (-C.RANK[i["severity"]], i["data_source"]))

    # ----------------------------------------------------------- documento
    def _document_findings(self, analysis: dict) -> list[dict]:
        findings, seen = [], set()
        for evidence in analysis.get("evidences") or []:
            code = _text(_get(evidence, "code"))
            entry = C.entry(code)
            if entry is None:
                continue
            details = _get(evidence, "evidence_details") or {}
            reference = details.get("reference") or details.get("value_reference") or code
            if (code, reference) in seen:
                continue
            seen.add((code, reference))
            findings.append(self._normalized(entry, entry.severity, "documento",
                                             _get(evidence, "description"), {
                                                 "kind": "evidência", "reference": reference,
                                                 "page": details.get("page") or details.get("page_number"),
                                                 "detector": _get(evidence, "detector")}))
        for signal in analysis.get("fabrication_signals") or []:
            entry = C.entry(signal.get("code"))
            if entry is not None:
                findings.append(self._normalized(entry, entry.severity, "documento", signal.get("description"), {
                    "kind": "sinal estatístico", "target": signal.get("target"), "value": signal.get("value"),
                    "page": signal.get("page_number"), "bounds": signal.get("bounds_ocr"),
                    "random_probability": (signal.get("detail") or {}).get("random_probability")}))
        for context in analysis.get("context_findings") or []:
            entry = C.entry(context.get("code"))
            if entry is not None:
                findings.append(self._normalized(entry, entry.severity, "documento", context.get("description"), {
                    "kind": "coerência de contexto", "fields": context.get("fields")}))
        return findings

    # ----------------------------------------------------------------- lote
    def _cross_findings(self, analysis_id: str, cross_findings, holders) -> list[dict]:
        findings = []
        for finding in cross_findings or ():
            document_ids = [str(x) for x in _get(finding, "document_ids") or []]
            if analysis_id not in document_ids:
                continue
            code = _text(_get(finding, "code"))
            entry = C.entry(code)
            if entry is None:
                continue
            severity = entry.severity
            distinct = self._distinct_holders(document_ids, holders)
            if code in C.REQUIRES_DISTINCT_HOLDERS and distinct < 2:
                severity = C.MEDIA
            metadata = _get(finding, "metadata") or {}
            findings.append(self._normalized(entry, severity, "lote", _get(finding, "description"), {
                "kind": "cruzamento", "documents": len(document_ids), "distinct_holders": distinct,
                "value": metadata.get("itf") or metadata.get("txid") or metadata.get("value")}))
        return findings

    def _identifier_findings(self, analysis_id: str, comparisons, holders) -> list[dict]:
        findings = []
        for comparison in comparisons or ():
            participants = [str(p.get("analysis_id")) for p in comparison.get("participants") or []]
            if analysis_id not in participants:
                continue
            code = str(comparison.get("code") or "")
            entry = C.entry(code)
            if entry is None:
                continue
            documents = sorted(set(participants))
            severity = entry.severity
            if code in C.REQUIRES_DISTINCT_HOLDERS and self._distinct_holders(documents, holders) < 2:
                severity = C.MEDIA
            if code in C.NEAR_RELATION_CODES:
                # Alta só quando o par está inteiro neste documento.
                own = [p for p in comparison.get("participants") or [] if str(p.get("analysis_id")) == analysis_id]
                values = {p.get("value") for p in own}
                in_document = {comparison.get("value"), comparison.get("other_value")} <= values
                severity = C.ALTA if in_document else C.MEDIA
            findings.append(self._normalized(entry, severity, "lote" if len(documents) > 1 else "documento",
                                             comparison.get("description"), {
                                                 "kind": "identificadores", "relation": comparison.get("relation"),
                                                 "value": comparison.get("value"),
                                                 "other_value": comparison.get("other_value"),
                                                 "documents": len(documents)}))
        return findings

    @staticmethod
    def _distinct_holders(document_ids: Iterable[str], holders: dict) -> int:
        return len({holders.get(aid) for aid in document_ids} - {None})

    @staticmethod
    def _normalized(entry: C.CatalogEntry, severity: str, scope: str, description, origin: dict) -> dict:
        return {
            "code": entry.code, "label": entry.label, "severity": severity, "data_source": entry.data_source,
            "scope": scope, "rule": entry.rule, "provisional": entry.provisional,
            "description": str(description or ""), "origin": origin,
        }
