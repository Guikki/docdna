"""Etapa 6: textos de conclusão por modelos determinísticos (sem texto livre de LLM).

Cada frase vem de um modelo fixo preenchido com dados já extraídos e
rastreáveis. A ressalva ("não substitui perícia oficial", "depende de
confirmação da operadora") aparece UMA vez, em ``batch["caveat"]``, para as
abas de conclusão e limitações; os textos por documento não a repetem.
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Iterable

from app.domain.services import finding_catalog as C
from app.domain.services.convergence_engine import holder_of
from app.domain.services.payment_instrument_service import brl

CAVEAT = (
    "Os resultados são indícios técnicos extraídos do próprio arquivo, com a origem de cada leitura "
    "registrada. Não substituem perícia oficial, e os identificadores cadastrais dependem de confirmação "
    "da operadora."
)


def _get(item: Any, name: str, default=None):
    if isinstance(item, dict):
        return item.get(name, default)
    return getattr(item, name, default)


def _join(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " e " + items[-1]


_PROPER_TERMS = ("Inscrição Estadual",)


def _lower_first(text: str) -> str:
    """Minúscula inicial no meio da frase, preservando siglas (QR) e termos próprios."""
    if not text or text.startswith(_PROPER_TERMS) or (len(text) > 1 and text[1].isupper()):
        return text
    return text[:1].lower() + text[1:]


def _join_items(items: list[str]) -> str:
    """Lista longa com vírgulas internas: separa por ponto e vírgula."""
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return "; ".join(items[:-1]) + "; e " + items[-1]


def _plural(count: int, singular: str, plural: str) -> str:
    return f"{count} {singular if count == 1 else plural}"


class ConclusionWriter:

    # ------------------------------------------------------------ documento
    def document(self, analysis: dict, convergence: dict) -> str:
        fields = analysis.get("invoice_fields") or {}
        provenance = analysis.get("provenance") or {}
        holder = holder_of(analysis)
        city, uf = (fields.get("holder_city") or {}).get("value"), (fields.get("holder_uf") or {}).get("value")
        place = f" ({city}/{uf})" if city and uf else ""
        court = provenance.get("court")
        head = f"Comprovante de {holder}{place}" if holder else "Comprovante sem titular confirmado"
        head += f", juntado no {court}" if court else ""
        band = convergence["relevance"]
        indicators = convergence.get("indicators") or []
        by_severity = {s: [_lower_first(i["label"]) for i in indicators if i["severity"] == s]
                       for s in (C.ALTA, C.MEDIA, C.BAIXA)}
        parts = []
        if by_severity[C.ALTA]:
            parts.append(f"{_plural(len(by_severity[C.ALTA]), 'indício independente', 'indícios independentes')} "
                         f"de gravidade alta ({_join(by_severity[C.ALTA])})")
        if by_severity[C.MEDIA]:
            parts.append(f"{_plural(len(by_severity[C.MEDIA]), 'indício', 'indícios')} de gravidade média "
                         f"({_join(by_severity[C.MEDIA])})")
        if by_severity[C.BAIXA]:
            parts.append(f"{_plural(len(by_severity[C.BAIXA]), 'indício', 'indícios')} de gravidade baixa "
                         f"({_join(by_severity[C.BAIXA])})")
        if parts:
            body = f"Relevância {band}: {'; '.join(parts)}."
        elif band == "ANÁLISE LIMITADA":
            body = ("Análise limitada: código de barras não decodificado e linha digitável não lida; "
                    "nenhum indício pôde ser avaliado.")
        else:
            body = "Sem indícios acima de informativo nas verificações aplicadas."
        return f"{head}. {body}"

    # ------------------------------------------------------------------ lote
    def batch(self, analyses: list[dict], convergences: dict[str, dict], cross_findings: Iterable[Any],
              identifier_comparisons: Iterable[dict]) -> dict:
        analyses = [a for a in analyses if isinstance(a, dict) and a.get("id")]
        ids = {str(a["id"]) for a in analyses}
        total = len(analyses)
        names = {str(a["id"]): holder_of(a) or str(a.get("original_filename") or a["id"]) for a in analyses}
        cross_findings = list(cross_findings or ())
        common = self._common(analyses, ids, cross_findings)
        pairs = self._pairs(identifier_comparisons, names)
        near = [c for c in identifier_comparisons or () if c.get("relation") in
                {"TRANSPOSITION", "HAMMING", "SAME_MULTISET", "SHARED_PREFIX"}]
        reinforcement = [c for c in identifier_comparisons or () if c.get("relation") == "FAMILY_NEAR_MATCH"]
        families = [f for f in cross_findings if _get(f, "code") == "TEMPLATE_FAMILY"]
        bands = Counter(c["relevance"] for c in convergences.values())

        sentences = []
        sentences.append(
            f"Foram analisados {_plural(total, 'comprovante', 'comprovantes')}; "
            + _join([f"{count} com relevância {band}" for band, count in sorted(
                bands.items(), key=lambda x: ["ALTA", "MÉDIA", "BAIXA", "ANÁLISE LIMITADA", "SEM INDÍCIOS"].index(x[0])
                if x[0] in ["ALTA", "MÉDIA", "BAIXA", "ANÁLISE LIMITADA", "SEM INDÍCIOS"] else 9)]) + ".")
        if common:
            sentences.append(f"Comum a {'todos' if total > 1 else 'o documento'}: {_join_items(common)}.")
        for pair in pairs:
            sentences.append(pair)
        if near:
            sentences.append(
                f"Numeração quase idêntica: {_plural(len(near), 'relação', 'relações')} entre identificadores "
                "(dígitos invertidos, poucas posições diferentes, algarismos rearranjados ou prefixo longo comum).")
        if families:
            largest = max(len(_get(f, "document_ids") or []) for f in families)
            found = "identificada" if len(families) == 1 else "identificadas"
            lead = "ela reúne" if len(families) == 1 else "a maior reúne"
            sentences.append(
                f"{_plural(len(families), 'família de modelo', 'famílias de modelo')} {found}; {lead} "
                f"{largest} documentos ligados por artefatos compartilhados.")
        if reinforcement:
            sentences.append(
                f"Reforço dentro da família: {_plural(len(reinforcement), 'relação', 'relações')} de numeração "
                f"próxima (6 ou mais algarismos iniciais comuns e até 3 diferentes), registrada"
                f"{'' if len(reinforcement) == 1 else 's'} sem contar como indício.")
        hypothesis = self._hypothesis(cross_findings, ids, {str(a["id"]): holder_of(a) for a in analyses})
        if hypothesis:
            sentences.append(hypothesis)
        return {"text": " ".join(sentences), "sentences": sentences, "hypothesis": hypothesis,
                "common_elements": common, "repeated_pairs": pairs, "bands": dict(bands), "caveat": CAVEAT}

    @staticmethod
    def _covers_all(finding, ids: set[str]) -> bool:
        return ids <= {str(x) for x in _get(finding, "document_ids") or []}

    def _common(self, analyses, ids, cross_findings) -> list[str]:
        common = []
        for finding in cross_findings:
            code = _get(finding, "code")
            metadata = _get(finding, "metadata") or {}
            if code == "DUPLICATE_ITF" and self._covers_all(finding, ids):
                itf = next((a["payment_instruments"]["itf"] for a in analyses
                            if (a.get("payment_instruments") or {}).get("itf")), {})
                amount = f", valor {brl(itf['amount'])}" if itf.get("amount") else ""
                common.append(f"o mesmo código de barras (ITF {metadata.get('itf')}{amount})")
            if code == "PIX_DYNAMIC_REUSED" and self._covers_all(finding, ids):
                common.append(f"o mesmo QR Code Pix dinâmico (txid {metadata.get('txid')})")
        printed = set()
        for analysis in analyses:
            for evidence in analysis.get("evidences") or []:
                if str(getattr(_get(evidence, "code"), "value", _get(evidence, "code"))) == \
                        "PRINTED_AMOUNT_DIVERGES_FROM_ENCODED":
                    printed.add((str(analysis["id"]), ((_get(evidence, "evidence_details") or {}).get("printed") or {})
                                 .get("amount")))
        amounts = {amount for _, amount in printed}
        if len({aid for aid, _ in printed}) == len(ids) and len(amounts) == 1:
            common.append(f"o mesmo total impresso ({brl(amounts.pop())}), diferente dos valores codificados")
        invalid = {str(a["id"]) for a in analyses for e in a.get("evidences") or []
                   if str(getattr(_get(e, "code"), "value", _get(e, "code"))) == "BARCODE_LINE_MISMATCH"}
        if invalid == ids and len(ids) > 1:
            common.append("a linha digitável impressa, inválida e incompatível com as barras em todos")
        return common

    @staticmethod
    def _pairs(comparisons, names) -> list[str]:
        groups: dict[tuple, list[str]] = {}
        for comparison in comparisons or ():
            if comparison.get("relation") != "EXACT":
                continue
            documents = tuple(sorted({str(p.get("analysis_id")) for p in comparison.get("participants") or []}))
            groups.setdefault(documents, []).append(str(comparison.get("label") or "").lower())
        sentences = []
        for documents, labels in groups.items():
            who = " × ".join(names.get(aid, aid) for aid in documents)
            labels = sorted(set(labels))
            what = f"o mesmo {labels[0]}" if len(labels) == 1 else f"{_join(labels)} idênticos"
            sentences.append(f"Repetição integral: {who} têm {what}.")
        return sentences

    @staticmethod
    def _hypothesis(cross_findings, ids, holders) -> str | None:
        """Só com ITF E Pix repetidos em documentos de titulares distintos (confirmados)."""
        codes = set()
        for finding in cross_findings:
            documents = set(map(str, _get(finding, "document_ids") or [])) & ids
            if len({holders.get(aid) for aid in documents} - {None}) >= 2:
                codes.add(_get(finding, "code"))
        if {"DUPLICATE_ITF", "PIX_DYNAMIC_REUSED"} <= codes:
            return ("Hipótese técnica: documentos montados sobre um mesmo modelo, com os dados do titular trocados "
                    "e o código de barras e o QR Code mantidos.")
        return None
