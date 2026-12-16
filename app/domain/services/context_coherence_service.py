"""Etapa 5: coerência de contexto entre os campos cadastrais da própria fatura.

Só usa campos CONFIRMADOS de ``invoice_fields`` (Etapa 3); cada achado cita
os campos, valores, páginas e caixas que o sustentam.

Regras determinísticas (plano de numeração e calendário):
  MOBILE_PHONE_8_DIGITS     celular com 8 dígitos no assinante: desde 2016
                            todo celular brasileiro tem 9 dígitos (nono dígito,
                            Resolução Anatel 553/2010, implantação concluída em 2016).
  PHONE_AREA_CODE_INVALID   DDD inexistente no plano nacional.
  DATE_ORDER_INCONSISTENT   emissão depois do vencimento, ou mês de referência
                            posterior ao mês de emissão.
Regras contextuais (incomuns, não impossíveis):
  STORE_UF_DIFFERS_FROM_HOLDER  loja emissora em UF diferente da UF da titular.
  PHONE_AREA_CODE_OTHER_UF      DDD do celular de outra UF que não a da titular.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date
from typing import Any

# Plano nacional de numeração (Anatel): DDD → UF.
DDD_UF = {
    **dict.fromkeys(("11", "12", "13", "14", "15", "16", "17", "18", "19"), "SP"),
    **dict.fromkeys(("21", "22", "24"), "RJ"), **dict.fromkeys(("27", "28"), "ES"),
    **dict.fromkeys(("31", "32", "33", "34", "35", "37", "38"), "MG"),
    **dict.fromkeys(("41", "42", "43", "44", "45", "46"), "PR"),
    **dict.fromkeys(("47", "48", "49"), "SC"), **dict.fromkeys(("51", "53", "54", "55"), "RS"),
    "61": "DF", **dict.fromkeys(("62", "64"), "GO"), "63": "TO", **dict.fromkeys(("65", "66"), "MT"),
    "67": "MS", "68": "AC", "69": "RO", **dict.fromkeys(("71", "73", "74", "75", "77"), "BA"),
    "79": "SE", **dict.fromkeys(("81", "87"), "PE"), "82": "AL", "83": "PB", "84": "RN",
    **dict.fromkeys(("85", "88"), "CE"), **dict.fromkeys(("86", "89"), "PI"),
    **dict.fromkeys(("91", "93", "94"), "PA"), "92": "AM", "97": "AM", "95": "RR", "96": "AP",
    **dict.fromkeys(("98", "99"), "MA"),
}
_PHONE = re.compile(r"^\(?(\d{2})\)?[\s-]*(\d{4,5})-?(\d{4})$")


def _fold(text: Any) -> str:
    text = unicodedata.normalize("NFKD", str(text or ""))
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).upper().split())


def _date(text: str | None) -> date | None:
    match = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", str(text or ""))
    if not match:
        return None
    day, month, year = map(int, match.groups())
    try:
        return date(year, month, day)
    except ValueError:
        return None


class ContextCoherenceService:

    def check(self, invoice_fields: dict[str, dict] | None) -> list[dict]:
        fields = {k: v for k, v in (invoice_fields or {}).items()
                  if isinstance(v, dict) and v.get("status") == "CONFIRMED" and v.get("value")}
        findings: list[dict] = []
        findings += self._store_uf(fields)
        findings += self._phone(fields)
        findings += self._dates(fields)
        return findings

    # -------------------------------------------------------------- regras
    def _store_uf(self, fields) -> list[dict]:
        store, holder = fields.get("store_uf"), fields.get("holder_uf")
        if not store or not holder or _fold(store["value"]) == _fold(holder["value"]):
            return []
        city = fields.get("store_city", {}).get("value")
        holder_city = fields.get("holder_city", {}).get("value")
        return [self._finding(
            "STORE_UF_DIFFERS_FROM_HOLDER", "contextual",
            "Loja emissora em UF diferente da titular",
            f"A loja indicada no cabeçalho fica em {city + '/' if city else ''}{store['value']}, mas a "
            f"titular reside em {holder_city + '/' if holder_city else ''}{holder['value']}"
            + (" (cidade homônima em outra UF)" if city and holder_city and _fold(city) == _fold(holder_city) else "")
            + ". Faturas trazem o endereço da regional que atende a linha; UF diferente é incomum.",
            {k: fields[k] for k in ("store_city", "store_uf", "holder_city", "holder_uf") if k in fields},
        )]

    def _phone(self, fields) -> list[dict]:
        phone = fields.get("phone")
        if not phone:
            return []
        match = _PHONE.match(str(phone["value"]).strip())
        if not match:
            return []
        ddd, first, last = match.groups()
        subscriber = first + last
        support = {"phone": phone}
        findings = []
        if ddd not in DDD_UF:
            findings.append(self._finding(
                "PHONE_AREA_CODE_INVALID", "determinística", "DDD inexistente",
                f"O DDD {ddd} do celular {phone['value']} não existe no plano nacional de numeração.", support))
        if len(subscriber) == 8:
            findings.append(self._finding(
                "MOBILE_PHONE_8_DIGITS", "determinística", "Celular com 8 dígitos",
                f"O celular {phone['value']} tem 8 dígitos após o DDD. Desde 2016 todo número de celular no "
                "Brasil tem 9 dígitos (nono dígito, Anatel); o formato impresso não existe no plano vigente.",
                support))
        holder_uf = fields.get("holder_uf")
        if ddd in DDD_UF and holder_uf and DDD_UF[ddd] != _fold(holder_uf["value"]):
            findings.append(self._finding(
                "PHONE_AREA_CODE_OTHER_UF", "contextual", "DDD de outra UF",
                f"O DDD {ddd} do celular pertence a {DDD_UF[ddd]}, e a titular reside em {holder_uf['value']}. "
                "Portabilidade e mudança de endereço explicam casos legítimos.",
                {"phone": phone, "holder_uf": holder_uf}))
        return findings

    def _dates(self, fields) -> list[dict]:
        issue = _date(fields.get("issue_date", {}).get("value"))
        due = _date(fields.get("due_date", {}).get("value"))
        reference = fields.get("reference_month", {}).get("value")
        problems, support = [], {}
        if issue and due and issue > due:
            problems.append(f"emissão {fields['issue_date']['value']} depois do vencimento {fields['due_date']['value']}")
            support.update(issue_date=fields["issue_date"], due_date=fields["due_date"])
        match = re.fullmatch(r"(\d{2})/(\d{4})", str(reference or ""))
        if match and issue:
            month, year = int(match.group(1)), int(match.group(2))
            if (year, month) > (issue.year, issue.month):
                problems.append(f"mês de referência {reference} posterior à emissão {fields['issue_date']['value']}")
                support.update(reference_month=fields["reference_month"], issue_date=fields["issue_date"])
        if not problems:
            return []
        return [self._finding("DATE_ORDER_INCONSISTENT", "determinística", "Datas fora de ordem",
                              "Datas da fatura fora de ordem: " + "; ".join(problems) + ".", support)]

    @staticmethod
    def _finding(code, nature, title, description, support: dict) -> dict:
        return {
            "code": code, "title": title, "nature": nature,
            "description": description + " Indício técnico; não substitui perícia oficial.",
            "fields": {
                kind: {k: record.get(k) for k in ("value", "page_number", "bounds_ocr", "source", "confidence")}
                for kind, record in support.items()
            },
        }
