"""Etapa 5: proveniência processual do arquivo (D5).

Fontes, em ordem de força:
  1. carimbo de juntada no próprio texto (Projudi: processo, movimento,
     signatário, data, evento e arquivo; PJe: "Assinado eletronicamente por …
     Num."); cada campo guarda a página e a linha de onde saiu;
  2. número CNJ (Resolução CNJ 65/2008) no título do PDF ou no nome do
     arquivo: NNNNNNN-DD.AAAA.J.TR.OOOO, com o DV conferido por módulo 97
     (ISO 7064), o que dá o tribunal de forma determinística;
  3. metadados do PDF (título "Processo Judicial Eletrônico", gerador de
     impressão do navegador).
Sem carimbo, registra "arquivo sem carimbo de juntada": o signatário de uma
consulta externa (ex.: PJe) não está no arquivo e não é inferido.
O CPF do signatário, quando impresso, é mascarado.
"""
from __future__ import annotations

import re
from typing import Any

_CNJ = re.compile(r"(?<!\d)(\d{7})-(\d{2})\.(\d{4})\.(\d)\.(\d{2})\.(\d{4})(?!\d)")
_STATE_COURTS = {
    "01": "AC", "02": "AL", "03": "AP", "04": "AM", "05": "BA", "06": "CE", "07": "DFT", "08": "ES",
    "09": "GO", "10": "MA", "11": "MT", "12": "MS", "13": "MG", "14": "PA", "15": "PB", "16": "PR",
    "17": "PE", "18": "PI", "19": "RJ", "20": "RN", "21": "RS", "22": "RO", "23": "RR", "24": "SC",
    "25": "SE", "26": "SP", "27": "TO",
}
_SEGMENTS = {
    "1": "Supremo Tribunal Federal", "2": "Conselho Nacional de Justiça", "3": "Superior Tribunal de Justiça",
    "4": "Justiça Federal", "5": "Justiça do Trabalho", "6": "Justiça Eleitoral", "7": "Justiça Militar da União",
    "8": "Justiça dos Estados e do DF", "9": "Justiça Militar Estadual",
}
_PROJUDI = re.compile(
    r"PROJUDI\s*-\s*Processo:\s*(?P<process>[\d.\-]+)\s*-\s*Ref\.\s*mov\.\s*(?P<movement>[\d.]+)\s*-\s*"
    r"Assinado\s+digitalmente\s+por\s+(?P<signer>[^:\n]+?)\s*:\s*(?P<document>\d{11})?", re.I)
_PROJUDI_EVENT = re.compile(
    r"(?P<date>\d{2}/\d{2}/\d{4})\s*:\s*(?P<event>[^\n]+?)\.?\s+Arq:\s*(?P<file>[^\n]+)", re.I)
_PROJUDI_VALIDATION = re.compile(
    r"Valida[çc][ãa]o\s+deste\s+em\s+(?P<url>\S+)\s*-\s*Identificador:\s*(?P<id>[A-Z0-9 ]{10,40})", re.I)
_PJE = re.compile(
    r"Assinado\s+eletronicamente\s+por:?\s*(?P<signer>[^\n-]+?)\s*-\s*(?P<date>\d{2}/\d{2}/\d{4})"
    r"[^\n]*?Num\.\s*(?P<num>\d+)", re.I)


def cnj_check_digit(sequence: str, year: str, segment: str, court: str, origin: str) -> str:
    """DV do número CNJ: 98 − (NNNNNNN AAAA J TR OOOO 00 mod 97)."""
    return f"{98 - int(f'{sequence}{year}{segment}{court}{origin}00') % 97:02d}"


def court_name(segment: str, court: str) -> str | None:
    if segment == "8" and court in _STATE_COURTS:
        return "TJ" + _STATE_COURTS[court]
    if segment == "4":
        return f"TRF{int(court)}"
    if segment == "5":
        return f"TRT{int(court)}"
    return None


def mask_cpf(document: str | None) -> str | None:
    if not document or len(document) != 11:
        return None
    return f"{document[:3]}.***.***-{document[-2:]}"


def _get(item: Any, name: str):
    return item.get(name) if isinstance(item, dict) else getattr(item, name, None)


class ProvenanceExtractor:

    def extract(self, *, filename: str | None, pdf_info: Any = None, native_text: Any = None,
                ocr_text: Any = None) -> dict:
        title = str(_get(pdf_info, "title") or "") if pdf_info is not None else ""
        creator = str(_get(pdf_info, "creator") or "") if pdf_info is not None else ""
        producer = str(_get(pdf_info, "producer") or "") if pdf_info is not None else ""
        result: dict[str, Any] = {
            "pdf_title": title or None, "pdf_creator": creator or None, "pdf_producer": producer or None,
        }
        result.update(self._cnj(title, filename))
        result["browser_print"] = bool(re.search(r"Mozilla/|Chrome/|Skia/PDF", creator + " " + producer))

        stamp = None
        for source, text in (("texto nativo", _get(native_text, "content")), ("OCR", _get(ocr_text, "content"))):
            stamp = self._projudi(str(text or ""), source) or self._pje(str(text or ""), source)
            if stamp:
                break
        if stamp:
            result.update(stamp)
            result["has_filing_stamp"] = True
            if stamp.get("process_number") and result.get("cnj_number") \
                    and stamp["process_number"] != result["cnj_number"]:
                result["process_number_matches_cnj"] = False
            elif stamp.get("process_number"):
                result["process_number_matches_cnj"] = True
        else:
            result["has_filing_stamp"] = False
            if re.search(r"Processo Judicial Eletr[oô]nico", title, re.I):
                result["system"] = "PJe (pelo título do PDF)"
            result["filing_stamp_note"] = (
                "Arquivo sem carimbo de juntada" + (
                    " (impressão de tela do navegador, sem assinatura incorporada)"
                    if result["browser_print"] else "")
                + ": signatário e data de juntada não constam do arquivo."
            )
        return result

    # --------------------------------------------------------------- partes
    @staticmethod
    def _cnj(title: str, filename: str | None) -> dict:
        for source, text in (("título do PDF", title), ("nome do arquivo", str(filename or ""))):
            match = _CNJ.search(text)
            if not match:
                continue
            sequence, dv, year, segment, court, origin = match.groups()
            expected = cnj_check_digit(sequence, year, segment, court, origin)
            return {
                "cnj_number": match.group(0), "cnj_source": source, "cnj_check_digit_ok": dv == expected,
                "cnj_expected_check_digit": expected, "year": year,
                "justice_segment": _SEGMENTS.get(segment), "court_code": court, "origin_unit": origin,
                "court": court_name(segment, court) if dv == expected else None,
                "court_source": f"número CNJ ({source})" if dv == expected else None,
            }
        return {"cnj_number": None, "court": None}

    @staticmethod
    def _line_of(text: str, position: int) -> int:
        return text.count("\n", 0, position) + 1

    def _projudi(self, text: str, source: str) -> dict | None:
        match = _PROJUDI.search(text)
        if not match:
            return None
        raw = " ".join(match.group(0).split())
        if match.group("document"):
            raw = raw.replace(match.group("document"), mask_cpf(match.group("document")))
        stamp = {
            "system": "Projudi", "stamp_source": source, "stamp_line": self._line_of(text, match.start()),
            "stamp_raw": raw[:200],
            "process_number": match.group("process"), "movement": match.group("movement"),
            "signer": " ".join(match.group("signer").split()),
            "signer_document_masked": mask_cpf(match.group("document")),
        }
        tail = text[match.end(): match.end() + 400]
        event = _PROJUDI_EVENT.search(tail)
        if event:
            stamp.update(filed_at=event.group("date"), filing_event=" ".join(event.group("event").split()),
                         file_label=event.group("file").strip())
        validation = _PROJUDI_VALIDATION.search(text)
        if validation:
            stamp.update(validation_url=validation.group("url"),
                         validation_identifier=" ".join(validation.group("id").split()))
        return stamp

    def _pje(self, text: str, source: str) -> dict | None:
        match = _PJE.search(text)
        if not match:
            return None
        return {
            "system": "PJe", "stamp_source": source, "stamp_line": self._line_of(text, match.start()),
            "stamp_raw": " ".join(match.group(0).split())[:200], "signer": " ".join(match.group("signer").split()),
            "filed_at": match.group("date"), "document_number": match.group("num"),
        }
