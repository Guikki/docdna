"""Etapa 4: famílias de modelo, os grupos de documentos ligados por artefatos compartilhados.

Dois documentos ficam ligados quando compartilham ao menos um artefato FORTE:
  - o mesmo ITF de 44 dígitos (conteúdo do código de barras);
  - o mesmo Pix (txid do dinâmico, ou o payload inteiro do estático);
  - o mesmo identificador cadastral (relação EXACT do comparador por tipo).
A família é o componente conexo desse grafo. Relações aproximadas
(transposição, Hamming, rearranjo, prefixo) não criam ligação sozinhas, mas
são listadas na família como reforço. Cada ligação registra o artefato e o
valor que a sustenta, o que torna o agrupamento rastreável.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

from app.domain.models.cross_validation_finding import CrossValidationFinding, CrossValidationSeverity

_ARTIFACT_LABELS = {"ITF": "mesmo código de barras (ITF)", "PIX": "mesmo Pix", "IDENTIFIER": "mesmo identificador"}


class _UnionFind:
    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, item: str) -> str:
        self.parent.setdefault(item, item)
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, a: str, b: str) -> None:
        self.parent[self.find(a)] = self.find(b)


class TemplateFamilyService:

    def build(self, analyses: Iterable[dict[str, Any]],
              identifier_comparisons: Iterable[dict[str, Any]] = ()) -> list[CrossValidationFinding]:
        analyses = [a for a in analyses or () if isinstance(a, dict) and a.get("id")]
        names = {str(a["id"]): str(a.get("original_filename") or a["id"]) for a in analyses}
        links: list[dict] = []

        artifacts: dict[tuple[str, str], set[str]] = defaultdict(set)
        for analysis in analyses:
            aid = str(analysis["id"])
            instruments = analysis.get("payment_instruments") or {}
            itf = instruments.get("itf") or {}
            if itf.get("content"):
                artifacts[("ITF", str(itf["content"]))].add(aid)
            pix = instruments.get("pix") or {}
            if pix.get("crc_ok"):
                key = str(pix.get("txid") or "") if pix.get("dynamic") else ""
                key = key or f"{pix.get('key') or ''}|{pix.get('amount') or ''}|{pix.get('crc') or ''}"
                artifacts[("PIX", key)].add(aid)
        for (artifact, value), documents in sorted(artifacts.items()):
            if len(documents) >= 2:
                links.append({"artifact": artifact, "label": _ARTIFACT_LABELS[artifact], "value": value,
                              "documents": sorted(documents)})

        near: list[dict] = []
        for comparison in identifier_comparisons or ():
            documents = sorted({str(p.get("analysis_id")) for p in comparison.get("participants") or []
                                if str(p.get("analysis_id")) in names})
            if comparison.get("relation") == "EXACT" and len(documents) >= 2:
                links.append({"artifact": "IDENTIFIER", "label": f"mesmo {str(comparison.get('label') or '').lower()}",
                              "value": comparison.get("value"), "documents": documents})
            elif comparison.get("relation") in {"TRANSPOSITION", "HAMMING", "SAME_MULTISET", "SHARED_PREFIX"}:
                near.append({"relation": comparison.get("relation"), "value": comparison.get("value"),
                             "other_value": comparison.get("other_value"), "documents": documents})

        union = _UnionFind()
        for aid in names:
            union.find(aid)
        for link in links:
            first, *rest = link["documents"]
            for other in rest:
                union.union(first, other)
        components: dict[str, list[str]] = defaultdict(list)
        for aid in names:
            components[union.find(aid)].append(aid)

        findings = []
        for members in sorted(components.values(), key=lambda m: (-len(m), sorted(m))):
            if len(members) < 2:
                continue
            member_set = set(members)
            family_links = [l for l in links if set(l["documents"]) <= member_set]
            family_near = [n for n in near if n["documents"] and set(n["documents"]) <= member_set]
            kinds = sorted({l["artifact"] for l in family_links})
            ordered = sorted(members, key=lambda aid: names[aid].casefold())
            summary = "; ".join(f"{l['label']} em {len(l['documents'])} documentos" for l in family_links[:6])
            findings.append(CrossValidationFinding(
                code="TEMPLATE_FAMILY",
                title="Família de modelo",
                description=(
                    f"{len(members)} documentos ligados por artefatos compartilhados ({summary})"
                    + ((f"; {len(family_near)} relações de quase igualdade entre identificadores reforçam o grupo"
                        if len(family_near) > 1 else
                        "; 1 relação de quase igualdade entre identificadores reforça o grupo")
                       if family_near else "")
                    + ". Documentos independentes não compartilham esses artefatos; o grupo sugere origem "
                    "comum. Indício técnico; não substitui perícia oficial."
                ),
                severity=CrossValidationSeverity.INFO,
                confidence=1.0,
                comparator=self.__class__.__name__,
                document_ids=ordered,
                metadata={
                    "document_count": len(members), "document_names": [names[aid] for aid in ordered],
                    "artifact_kinds": kinds, "links": family_links, "near_relations": family_near,
                },
            ))
        return findings
