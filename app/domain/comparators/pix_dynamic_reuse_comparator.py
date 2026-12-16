"""Etapa 4: o mesmo Pix DINÂMICO (mesmo txid) em vários documentos, como achado único.

Um BR Code dinâmico aponta para uma cobrança específica no PSP (o txid é o
último segmento da URL do campo 26.25). Faturas legítimas de titulares
diferentes não compartilham a mesma cobrança. O achado só considera BR Codes
com CRC16 conferido, para não confundir leitura com conteúdo.

Os achados por par (QRCODE_EXACT_MATCH / QRCODE_REGENERATED) continuam
existindo; este agrega o lote em uma linha legível.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.domain.comparators.base_comparator import BaseComparator
from app.domain.models.cross_validation_finding import CrossValidationFinding, CrossValidationSeverity
from app.domain.services.payment_instrument_service import brl


def _holder(analysis: dict) -> str | None:
    holder = (analysis.get("invoice_fields") or {}).get("holder") or {}
    if holder.get("status") == "CONFIRMED" and holder.get("value"):
        return " ".join(str(holder["value"]).upper().split())
    return None


class PixDynamicReuseComparator(BaseComparator):

    def compare(self, analyses: list[dict[str, Any]]) -> list[CrossValidationFinding]:
        groups: dict[str, list[tuple[dict, dict]]] = defaultdict(list)
        for analysis in analyses or []:
            if not isinstance(analysis, dict) or not analysis.get("id"):
                continue
            pix = (analysis.get("payment_instruments") or {}).get("pix") or {}
            if pix.get("dynamic") and pix.get("crc_ok") and pix.get("txid"):
                groups[str(pix["txid"])].append((analysis, pix))
        findings = []
        for txid, members in sorted(groups.items()):
            documents = {str(analysis["id"]): (analysis, pix) for analysis, pix in members}
            if len(documents) < 2:
                continue
            holders = {_holder(analysis) for analysis, _ in documents.values()}
            known = holders - {None}
            distinct_holders = len(known) >= 2
            pix = members[0][1]
            names = [str(a.get("original_filename") or a["id"]) for a, _ in documents.values()]
            occurrences = [
                {"analysis_id": aid, "filename": str(a.get("original_filename") or aid),
                 "holder": _holder(a), "occurrences": p.get("occurrences") or []}
                for aid, (a, p) in documents.items()
            ]
            findings.append(CrossValidationFinding(
                code="PIX_DYNAMIC_REUSED",
                title="Mesmo Pix dinâmico em documentos distintos",
                description=(
                    f"O mesmo QR Code Pix dinâmico (txid {txid}, PSP {pix.get('psp') or 'não identificado'}, "
                    f"valor {brl(pix['amount']) if pix.get('amount') else 'não informado'}, CRC16 conferido) aparece em "
                    f"{len(documents)} documentos"
                    + (f" de {len(known)} titulares distintos" if distinct_holders else "")
                    + ". Um Pix dinâmico identifica uma cobrança específica; não é esperado em faturas "
                    "de clientes diferentes. Indício técnico; não substitui perícia oficial."
                ),
                severity=CrossValidationSeverity.HIGH if distinct_holders else CrossValidationSeverity.MEDIUM,
                confidence=1.0,
                comparator=self.__class__.__name__,
                document_ids=list(documents),
                metadata={
                    "txid": txid, "psp": pix.get("psp"), "url": pix.get("url"), "amount": pix.get("amount"),
                    "merchant_name": pix.get("merchant_name"), "crc": pix.get("crc"),
                    "document_count": len(documents), "document_names": names,
                    "distinct_holders": sorted(known), "documents": occurrences,
                },
            ))
        return findings
