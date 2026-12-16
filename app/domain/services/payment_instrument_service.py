"""Instrumentos de pagamento do documento: ITF e Pix decompostos + achado de valor.

decompose(): leitura posição a posição do ITF de arrecadação e do BR Code Pix,
com a origem de cada leitura (página, índice e caixa do código).

amount_divergence_evidences(): transforma a comparação de valores da mesma
página (FinancialReconciliationService) em achado quando o total impresso
difere de todos os valores codificados (Alto) ou de apenas um deles (Médio,
decisão do usuário na Etapa 5). Os valores codificados só entram na
reconciliação após conferência de integridade (DV geral do ITF, CRC16 do Pix),
logo a diferença não é erro de leitura do código: é regra determinística.
"""
from __future__ import annotations

import re
from types import SimpleNamespace
from decimal import Decimal
from typing import Any, Iterable

from app.domain.evidence.evidence import Evidence, EvidenceSeverity
from app.domain.rules import febraban, pix_br_code

_ITF_FORMATS = frozenset({"itf", "interleaved2of5", "i2of5"})
_QR_FORMATS = frozenset({"qr", "qrcode"})
_SOURCE_LABEL = {"ITF": "no código de barras", "PIX": "no QR Code Pix"}
_INTEGRITY_LABEL = {"ITF": "DV geral confere", "PIX": "CRC16 confere"}


def _format(barcode) -> str:
    return re.sub(r"[^a-z0-9]", "", str(getattr(barcode, "format", "") or "").lower().rsplit(".", 1)[-1])


def _occurrence(barcode) -> dict:
    location = getattr(barcode, "location", None)
    box = getattr(location, "bounding_box", None)
    return {
        "page_number": getattr(barcode, "page_number", None),
        "barcode_index": getattr(barcode, "barcode_index", None),
        # Caixa do símbolo em pontos PDF (x, y, largura, altura).
        "bounds_pdf": (box.x, box.y, box.width, box.height) if box is not None else None,
    }


def brl(amount: Decimal | str) -> str:
    value = f"{Decimal(str(amount)):,.2f}"
    return "R$ " + value.replace(",", "_").replace(".", ",").replace("_", ".")


class PaymentInstrumentService:
    DETECTOR = "PaymentInstrumentService"

    def decompose(self, barcodes: Iterable[Any], *, region_reader=None) -> dict:
        """``region_reader(page, bounds_pdf) -> [leituras]`` relê o ITF em outras escalas."""
        result = self._decompose(barcodes)
        itf = result["itf"]
        if itf:
            itf["reads"] = self._itf_reads(itf, region_reader)
            contents = {read["content"] for read in itf["reads"]}
            itf["reads_agree"] = len(itf["reads"]) >= 2 and contents == {itf["content"]}
        return result

    @staticmethod
    def _itf_reads(itf: dict, region_reader) -> list[dict]:
        reads = [{"scale": 3.0, "page_number": occurrence["page_number"],
                  "barcode_index": occurrence["barcode_index"], "bounds_pdf": occurrence["bounds_pdf"],
                  "content": itf["content"], "method": "leitura principal (página inteira)"}
                 for occurrence in itf["occurrences"]]
        if region_reader is None:
            return reads
        for occurrence in itf["occurrences"]:
            if not occurrence.get("bounds_pdf"):
                continue
            for read in region_reader(occurrence["page_number"], occurrence["bounds_pdf"]):
                if _format(SimpleNamespace(format=read.get("format"))) in _ITF_FORMATS:
                    reads.append({**read, "barcode_index": occurrence["barcode_index"],
                                  "method": "releitura do recorte do símbolo"})
        return reads

    def _decompose(self, barcodes: Iterable[Any]) -> dict:
        itf: dict[str, dict] = {}
        pix: dict[str, dict] = {}
        for barcode in barcodes or ():
            content = str(getattr(barcode, "content", "") or "").strip()
            fmt = _format(barcode)
            if fmt in _ITF_FORMATS:
                item = febraban.decompose_barcode(content)
                if item is not None:
                    entry = itf.setdefault(content, self._itf_dict(item))
                    entry["occurrences"].append(_occurrence(barcode))
            elif fmt in _QR_FORMATS:
                item = pix_br_code.decompose(content)
                if item is not None:
                    entry = pix.setdefault(content, {**item.to_dict(), "occurrences": []})
                    entry["occurrences"].append(_occurrence(barcode))
        return {
            # Um único conteúdo distinto ⇒ decomposição; vários ⇒ ambíguo (vazio).
            "itf": next(iter(itf.values())) if len(itf) == 1 else {},
            "pix": next(iter(pix.values())) if len(pix) == 1 else {},
            "itf_distinct_contents": len(itf),
            "pix_distinct_contents": len(pix),
        }

    @staticmethod
    def _itf_dict(item: febraban.CollectionBarcode) -> dict:
        effective = febraban.VALUE_IDS.get(item.value_id, (None, False))[1]
        return {
            "content": item.content,
            "product": item.product,
            "segment": item.segment,
            "segment_name": item.segment_name,
            "value_id": item.value_id,
            "value_kind": (
                "valor efetivo em reais" if effective else
                "referência (não é valor em reais)" if item.value_id in febraban.VALUE_IDS else None
            ),
            "module": item.module,
            "general_dv": item.general_dv,
            "general_dv_ok": item.general_dv_ok,
            "value_field": item.value_field,
            "amount": str(item.amount) if item.amount is not None else None,
            "company": item.company,
            "free_field": item.free_field,
            "derived_line": item.derived_line,
            "occurrences": [],
        }

    def amount_divergence_evidences(self, financial_result, *, sha256: str | None = None) -> list[Evidence]:
        values = list(getattr(financial_result, "values", None) or ())
        evidences = []
        for comparison in getattr(financial_result, "comparisons", None) or ():
            if comparison.relation != "DIFFERENT_VALUES" or "PRINTED" not in comparison.sources:
                continue
            observed = [values[i - 1] for i in comparison.observation_indices if 0 < i <= len(values)]
            printed = [v for v in observed if v.source == "PRINTED"]
            encoded = [v for v in observed if v.source in ("ITF", "PIX")]
            if not printed or not encoded:
                continue
            printed_amount = printed[0].amount
            matching = [value for value in encoded if value.amount == printed_amount]
            diverging = [value for value in encoded if value.amount != printed_amount]
            if not diverging:
                continue
            if matching:
                # Decisão do usuário (Etapa 5): bate com um valor codificado e
                # diverge de outro → achado Médio, com os dois lados registrados.
                evidences.append(self._partial_evidence(
                    comparison.page_number, printed[0], matching, diverging, sha256))
            else:
                evidences.append(self._evidence(comparison.page_number, printed[0], encoded, sha256))
        return evidences

    def _partial_evidence(self, page, printed, matching, diverging, sha256) -> Evidence:
        evidence = self._evidence(page, printed, diverging, sha256)
        details = dict(evidence.evidence_details)
        details["matching"] = [
            {"source": v.source, "amount": str(v.amount), "barcode_index": v.barcode_index,
             "integrity": _INTEGRITY_LABEL[v.source], "provenance": v.provenance}
            for v in matching
        ]
        matching_text = " e ".join(f"{_SOURCE_LABEL[v.source]} ({_INTEGRITY_LABEL[v.source]})" for v in matching)
        diverging_text = " e ".join(
            f"{_SOURCE_LABEL[v.source]} ({brl(v.amount)}; {_INTEGRITY_LABEL[v.source]})" for v in diverging)
        reading = evidence.description.split("(", 1)[1].split(")", 1)[0]
        return Evidence(
            code="PRINTED_AMOUNT_DIVERGES_FROM_ONE_ENCODED",
            title="Valor impresso coincide com um valor codificado e diverge de outro",
            description=(
                f"Na página {page}, o total impresso ({reading}) coincide com o valor codificado "
                f"{matching_text}, mas difere do valor codificado {diverging_text}. Os valores "
                "codificados só são aceitos após a conferência de integridade do próprio código. "
                "Indício técnico de instrumentos de pagamento que não pertencem à mesma cobrança."
            ),
            severity=EvidenceSeverity.MEDIUM,
            detector=self.DETECTOR,
            confidence=evidence.confidence,
            evidence_details=details,
        )

    def _evidence(self, page, printed, encoded, sha256) -> Evidence:
        bounds = (
            (printed.left, printed.top, printed.width, printed.height)
            if None not in (printed.left, printed.top, printed.width, printed.height) else None
        )
        reading = (
            f"leitura OCR com confiança {printed.confidence:g}/100" if printed.confidence is not None
            else "leitura de texto"
        ) + (f" em (x, y, largura, altura) = {tuple(round(v) for v in bounds)} px 2×" if bounds else "")
        encoded_text = " e ".join(
            f"{_SOURCE_LABEL[v.source]} ({brl(v.amount)}; {_INTEGRITY_LABEL[v.source]})" for v in encoded
        )
        return Evidence(
            code="PRINTED_AMOUNT_DIVERGES_FROM_ENCODED",
            title="Valor impresso diverge dos valores codificados",
            description=(
                f"Na página {page}, o total impresso ({brl(printed.amount)}; {reading}) difere do valor "
                f"codificado {encoded_text}. Os valores codificados só são aceitos após a conferência "
                "de integridade do próprio código, portanto a diferença não decorre de erro de leitura "
                "do código. Indício técnico de que o valor impresso não corresponde aos instrumentos "
                "de pagamento do documento."
            ),
            severity=EvidenceSeverity.HIGH,
            detector=self.DETECTOR,
            confidence=(
                round(min(printed.confidence / 100, 1.0), 4) if printed.confidence is not None else None
            ),
            evidence_details={
                "value_reference": f"{sha256 or 'sem-sha256'}:valores:pagina:{page}",
                "pdf_sha256": sha256,
                "page": page,
                "printed": {
                    "amount": str(printed.amount),
                    "raw_content": printed.raw_content,
                    "provenance": printed.provenance,
                    "ocr_confidence": printed.confidence,
                    "bounds_ocr": bounds,
                },
                "encoded": [
                    {
                        "source": v.source, "amount": str(v.amount), "barcode_index": v.barcode_index,
                        "integrity": _INTEGRITY_LABEL[v.source], "provenance": v.provenance,
                    }
                    for v in encoded
                ],
                "technical_rule": (
                    "Total impresso localizado junto ao rótulo de valor a pagar comparado aos valores "
                    "codificados na mesma página (ITF: DV geral; Pix: CRC16)"
                ),
            },
        )
