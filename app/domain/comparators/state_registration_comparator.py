"""Etapa 5: a mesma Inscrição Estadual impressa em faturas de lojas de UFs diferentes.

A I.E. é atribuída por cada Secretaria da Fazenda ao estabelecimento do
contribuinte naquela UF; a fatura a imprime junto ao endereço da loja/regional
emissora. Um mesmo número em cabeçalhos de UFs distintas indica cabeçalho
reaproveitado. Só entram I.E. e UF da loja CONFIRMADAS; leituras de baixa
confiança do mesmo número ficam listadas à parte, sem pesar no achado.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.domain.comparators.base_comparator import BaseComparator
from app.domain.models.cross_validation_finding import CrossValidationFinding, CrossValidationSeverity


class StateRegistrationAcrossUfsComparator(BaseComparator):

    def compare(self, analyses: list[dict[str, Any]]) -> list[CrossValidationFinding]:
        confirmed: dict[str, dict[str, dict]] = defaultdict(dict)
        weak: dict[str, dict[str, dict]] = defaultdict(dict)
        for analysis in analyses or []:
            if not isinstance(analysis, dict) or not analysis.get("id"):
                continue
            fields = analysis.get("invoice_fields") or {}
            registration, store_uf = fields.get("state_registration") or {}, fields.get("store_uf") or {}
            if not registration.get("value") or not store_uf.get("value"):
                continue
            entry = {
                "analysis_id": str(analysis["id"]),
                "filename": str(analysis.get("original_filename") or analysis["id"]),
                "store_uf": str(store_uf["value"]).upper(), "store_city": (fields.get("store_city") or {}).get("value"),
                "page_number": registration.get("page_number"), "bounds_ocr": registration.get("bounds_ocr"),
                "source": registration.get("source"), "confidence": registration.get("confidence"),
                "status": registration.get("status"),
            }
            target = confirmed if registration.get("status") == "CONFIRMED" and store_uf.get("status") == "CONFIRMED" else weak
            target[str(registration["value"])][entry["analysis_id"]] = entry
        findings = []
        for value, documents in sorted(confirmed.items()):
            ufs = sorted({d["store_uf"] for d in documents.values()})
            if len(ufs) < 2:
                continue
            others = list(weak.get(value, {}).values())
            all_ufs = sorted(set(ufs) | {d["store_uf"] for d in others})
            names = [d["filename"] for d in documents.values()]
            findings.append(CrossValidationFinding(
                code="STATE_REGISTRATION_ACROSS_UFS",
                title="Mesma Inscrição Estadual em UFs diferentes",
                description=(
                    f"A Inscrição Estadual {value} aparece no cabeçalho de {len(documents)} documentos com loja "
                    f"emissora em {len(ufs)} UFs ({', '.join(ufs)})"
                    + (f"; também lida, com baixa confiança, em {len(others)} documento(s) de "
                       f"{', '.join(sorted({d['store_uf'] for d in others}))}" if others else "")
                    + ". A I.E. é atribuída por UF ao estabelecimento emissor; o mesmo número em UFs "
                    "distintas indica cabeçalho reaproveitado. Indício técnico; não substitui perícia oficial."
                ),
                severity=CrossValidationSeverity.MEDIUM,
                confidence=1.0,
                comparator=self.__class__.__name__,
                document_ids=list(documents),
                metadata={"value": value, "ufs": ufs, "ufs_including_low_confidence": all_ufs,
                          "document_count": len(documents), "document_names": names,
                          "documents": list(documents.values()), "low_confidence_documents": others},
            ))
        return findings
