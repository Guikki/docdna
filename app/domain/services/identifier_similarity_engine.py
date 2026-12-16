"""Etapa 4: quase igualdade entre identificadores (conta, cliente, fatura, débito).

Complementa ``DocumentIdentifierService.compare`` (coincidência EXATA por tipo):
aqui os pares podem ser de TIPOS diferentes e do MESMO documento, como no
laudo (fatura de um documento × conta de outro; conta × fatura na mesma folha).

Relações (uma por par, na ordem de prioridade):
  TRANSPOSITION   uma única troca de dígitos adjacentes;
  HAMMING         mesmo comprimento, 1 a ``MAX_HAMMING`` posições diferentes,
                  limitado a 1 diferença a cada ``DIGITS_PER_DIFFERENCE``
                  algarismos significativos (zeros à esquerda não contam);
  SAME_MULTISET   mesmos algarismos rearranjados em 2 a ``MAX_HAMMING`` posições
                  (≥ ``MIN_MULTISET_DIGITS`` dígitos). Rearranjo global não entra:
                  identificadores com algarismos pouco repetidos o produziriam
                  por acaso (ver sinais de fabricação).
Agrupamento:
  SHARED_PREFIX   ≥ ``MIN_PREFIX`` algarismos significativos iniciais comuns a
                  valores distintos de ≥ 2 documentos (registra o maior prefixo).

Reforço dentro da família (decisão do usuário após a Etapa 8):
  FAMILY_NEAR_MATCH  só entre documentos de uma MESMA família de modelo
                  (já ligados por ITF, Pix ou identificadores idênticos):
                  ≥ ``FAMILY_MIN_PREFIX`` algarismos significativos iniciais
                  comuns e 1 a ``MAX_HAMMING`` posições diferentes, sem o limite
                  de 1 diferença a cada 4 algarismos. Corrobora uma ligação já
                  provada; não está no catálogo de relevância e não conta como
                  indício. Numeração de operadora é emitida em faixas, então o
                  critério frouxo, aplicado ao lote inteiro, produziria pares
                  entre clientes legítimos.

Só entram leituras CONFIRMADAS (texto nativo, OCR ≥ 80 ou leituras
concordantes). Cada participante leva página, fonte, confiança e trecho.
É observação técnica: semelhança não comprova adulteração.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations
from typing import Any, Iterable

from app.domain.services.document_identifier_service import DocumentIdentifierService

KINDS = ("account", "customer", "invoice", "automatic_debit")


def significant(value: str) -> str:
    return value.lstrip("0")


def hamming(a: str, b: str) -> int | None:
    if len(a) != len(b):
        return None
    return sum(x != y for x, y in zip(a, b))


def adjacent_transposition(a: str, b: str) -> int | None:
    """Posição (1-based) da única troca adjacente que leva ``a`` em ``b``."""
    if len(a) != len(b) or a == b:
        return None
    diff = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
    if len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]:
        return diff[0] + 1
    return None


def common_prefix(values: Iterable[str]) -> str:
    values = list(values)
    if not values:
        return ""
    first, last = min(values), max(values)
    size = 0
    while size < min(len(first), len(last)) and first[size] == last[size]:
        size += 1
    return first[:size]


class IdentifierSimilarityEngine:
    MAX_HAMMING = 3
    DIGITS_PER_DIFFERENCE = 4
    MIN_PREFIX = 7
    MIN_MULTISET_DIGITS = 10
    MAX_RESULTS = 500
    FAMILY_MIN_PREFIX = 6

    LABELS = DocumentIdentifierService.LABELS

    def __init__(self) -> None:
        self._identifiers = DocumentIdentifierService()

    # ------------------------------------------------------------------ API
    def compare(self, analyses: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        observations = self._observations(analyses)
        results = self._pairs(observations)
        results += self._shared_prefixes(observations)
        return results[: self.MAX_RESULTS]

    def family_reinforcement(self, analyses: Iterable[dict[str, Any]], families: Iterable[Any],
                             existing: Iterable[dict] = ()) -> list[dict[str, Any]]:
        """Quase igualdade com critério frouxo, só entre documentos da mesma família."""
        observations = self._observations(analyses)
        related = {frozenset((c.get("value"), c.get("other_value"))) for c in existing or ()
                   if isinstance(c, dict) and c.get("other_value")}
        results, seen = [], set()
        for family in families or ():
            members = {str(x) for x in (getattr(family, "document_ids", None) or [])}
            if len(members) < 2:
                continue
            inside = [o for o in observations if o["analysis_id"] in members]
            for first, second in combinations(inside, 2):
                a, b = first["value"], second["value"]
                if first["analysis_id"] == second["analysis_id"] or a == b:
                    continue
                pair = frozenset((a, b))
                if pair in related or pair in seen or self._relation(a, b) is not None:
                    continue
                distance = hamming(a, b)
                core = common_prefix([significant(a), significant(b)])
                if distance is None or not 1 <= distance <= self.MAX_HAMMING \
                        or len(significant(a)) != len(significant(b)) or len(core) < self.FAMILY_MIN_PREFIX:
                    continue
                seen.add(pair)
                a, b = sorted((a, b))
                participants = [o for o in inside if o["value"] in (a, b)]
                detail = {"distance": distance, "prefix_length": len(core),
                          "differing_positions": [i + 1 for i, (x, y) in enumerate(zip(a, b)) if x != y],
                          "family_documents": sorted(members)}
                results.append(self._record("FAMILY_NEAR_MATCH", a, b, participants, detail))
        return sorted(results, key=lambda r: (r["value"], r["other_value"]))

    # ----------------------------------------------------------- observações
    def _observations(self, analyses) -> list[dict]:
        """Uma observação por (documento, tipo, valor), a de melhor qualidade."""
        best: dict[tuple, dict] = {}
        for analysis in analyses or ():
            if not isinstance(analysis, dict):
                continue
            analysis_id = str(analysis.get("id") or analysis.get("analysis_id") or "")
            raw = analysis.get("document_identifiers")
            if not analysis_id or not isinstance(raw, list):
                continue
            filename = str(analysis.get("original_filename") or analysis_id)
            items = self._identifiers.reconcile(
                x for x in raw if isinstance(x, dict) and x.get("kind") in KINDS and x.get("value"))
            for item in items:
                if item["selection_status"] != "CONFIRMED" or item["reading_status"] != "CONFIRMED":
                    continue
                value = str(item["value"])
                if not (value.isascii() and value.isdecimal() and 6 <= len(value) <= 24):
                    continue
                key = (analysis_id, item["kind"], value)
                ranked = self._identifiers._comparison_observation_key(item)
                if key not in best or ranked < best[key]["_rank"]:
                    best[key] = {
                        "analysis_id": analysis_id, "filename": filename, "kind": item["kind"],
                        "label": self.LABELS[item["kind"]], "value": value,
                        "formatted_value": item.get("formatted_value"),
                        "page_number": item.get("page_number"), "source": item.get("source"),
                        "confidence": item.get("confidence"), "raw_excerpt": item.get("raw_excerpt"),
                        "_rank": ranked,
                    }
        return sorted(best.values(), key=lambda o: (o["filename"].casefold(), o["kind"], o["value"]))

    # ----------------------------------------------------------------- pares
    def _relation(self, a: str, b: str) -> tuple[str, dict] | None:
        if a == b:
            return None
        position = adjacent_transposition(a, b)
        if position is not None:
            return "TRANSPOSITION", {"position": position, "distance": 2}
        distance = hamming(a, b)
        if distance is None or not 1 <= distance <= self.MAX_HAMMING:
            return None
        digits = max(len(significant(a)), len(significant(b)))
        if distance * self.DIGITS_PER_DIFFERENCE > digits:
            return None
        detail = {"distance": distance,
                  "differing_positions": [i + 1 for i, (x, y) in enumerate(zip(a, b)) if x != y]}
        if len(a) >= self.MIN_MULTISET_DIGITS and Counter(a) == Counter(b):
            # Rearranjo local: os mesmos algarismos trocados de lugar em ≤ 3 posições.
            return "SAME_MULTISET", detail
        return "HAMMING", detail

    def _pairs(self, observations: list[dict]) -> list[dict]:
        # Índice por (comprimento, multiconjunto) e por (comprimento, máscara de 1
        # posição) evitaria O(n²); aqui o volume é de 4 campos × documentos do
        # lote, e os pares só são avaliados entre valores distintos.
        by_value: dict[str, list[dict]] = defaultdict(list)
        for observation in observations:
            by_value[observation["value"]].append(observation)
        by_length: dict[int, list[str]] = defaultdict(list)
        for value in by_value:
            by_length[len(value)].append(value)
        results = []
        for values in by_length.values():
            for a, b in combinations(sorted(values), 2):
                found = self._relation(a, b)
                if found is None:
                    continue
                relation, detail = found
                participants = [*by_value[a], *by_value[b]]
                results.append(self._record(relation, a, b, participants, detail))
        order = {"TRANSPOSITION": 0, "SAME_MULTISET": 1, "HAMMING": 2}
        return sorted(results, key=lambda r: (order[r["relation"]], r["value"], r["other_value"]))

    # -------------------------------------------------------------- prefixos
    def _shared_prefixes(self, observations: list[dict]) -> list[dict]:
        groups: dict[str, list[dict]] = defaultdict(list)
        for observation in observations:
            core = significant(observation["value"])
            if len(core) > self.MIN_PREFIX:
                groups[core[: self.MIN_PREFIX]].append(observation)
        results = []
        for members in groups.values():
            values = {significant(m["value"]) for m in members}
            documents = {m["analysis_id"] for m in members}
            if len(values) < 2 or len(documents) < 2:
                continue
            prefix = common_prefix(values)
            results.append(self._record("SHARED_PREFIX", prefix, None, members, {
                "prefix_length": len(prefix), "distinct_values": sorted(values),
            }))
        return sorted(results, key=lambda r: r["value"])

    # ---------------------------------------------------------------- saída
    _CODES = {
        "TRANSPOSITION": "DOCUMENT_IDENTIFIER_TRANSPOSITION",
        "HAMMING": "DOCUMENT_IDENTIFIER_NEAR_MATCH",
        "SAME_MULTISET": "DOCUMENT_IDENTIFIER_SAME_DIGITS",
        "SHARED_PREFIX": "DOCUMENT_IDENTIFIER_SHARED_PREFIX",
        "FAMILY_NEAR_MATCH": "DOCUMENT_IDENTIFIER_FAMILY_NEAR_MATCH",
    }

    @staticmethod
    def _positions(detail) -> str:
        positions = detail.get("differing_positions", [])
        word = "posição" if len(positions) == 1 else "posições"
        return f"{len(positions)} {word} ({', '.join(map(str, positions))})"

    def _record(self, relation, value, other, participants, detail) -> dict:
        participants = [{k: v for k, v in p.items() if not k.startswith("_")} for p in participants]
        documents = sorted({p["analysis_id"] for p in participants})
        kinds = sorted({p["kind"] for p in participants})
        labels = " × ".join(self.LABELS[k] for k in kinds)
        scope = "no mesmo documento" if len(documents) == 1 else f"em {len(documents)} documentos"
        text = {
            "TRANSPOSITION": f"{value} e {other} diferem só pela troca de dois dígitos vizinhos "
                             f"(posições {detail.get('position')} e {(detail.get('position') or 0) + 1})",
            "HAMMING": f"{value} e {other} diferem em {self._positions(detail)}",
            "SAME_MULTISET": f"{value} e {other} usam os mesmos algarismos, rearranjados nas posições "
                             f"{', '.join(map(str, detail.get('differing_positions', [])))}",
            "SHARED_PREFIX": f"{len(detail.get('distinct_values', []))} valores distintos começam por {value} "
                             f"({detail.get('prefix_length')} algarismos significativos)",
            "FAMILY_NEAR_MATCH": f"{value} e {other} têm os {detail.get('prefix_length')} primeiros algarismos "
                                 f"significativos iguais e diferem em {self._positions(detail)}",
        }[relation]
        if relation == "FAMILY_NEAR_MATCH":
            return {
                "code": self._CODES[relation], "relation": relation,
                "kind": kinds[0] if len(kinds) == 1 else "mixed", "kinds": kinds, "label": labels,
                "value": value, "other_value": other, "detail": detail,
                "description": f"{labels}: {text}, {scope} da mesma família de modelo. Reforço da ligação já "
                               "estabelecida por artefatos compartilhados; isoladamente, semelhança desse grau "
                               "pode ocorrer entre clientes legítimos e não conta como indício.",
                "participants": participants, "document_count": len(documents),
                "same_document": False, "cross_kind": len(kinds) > 1, "reinforcement": True,
                "severity": "Informativo", "detector": "IdentifierSimilarityEngine (reforço na família)",
            }
        return {
            "code": self._CODES[relation], "relation": relation,
            "kind": kinds[0] if len(kinds) == 1 else "mixed", "kinds": kinds, "label": labels,
            "value": value, "other_value": other, "detail": detail,
            "description": f"{labels}: {text}, {scope}. Semelhança entre identificadores é indício "
                           "técnico de numeração não independente; não comprova adulteração.",
            "participants": participants, "document_count": len(documents),
            "same_document": len(documents) == 1, "cross_kind": len(kinds) > 1,
            "severity": "Informativo", "detector": "IdentifierSimilarityEngine (observacional)",
        }
